"""Model loading and pairwise probability inference for incident correlation."""

from __future__ import annotations

import math
import pickle
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.ml.features import build_pair_features


@dataclass
class PredictionResult:
    label: int
    probability: float

    def __float__(self) -> float:
        return float(self.probability)


_MODEL_CACHE: Any | None = None
_SCALER_CACHE: Any | None = None
_MODEL_CACHE_PATH: Path | None = None
_SCALER_CACHE_PATH: Path | None = None

TRAINING_FEATURE_ORDER = [
    "f_time_delta_minutes",
    "f_same_site",
    "f_same_zone",
    "f_zone_adjacent",
    "f_source_match",
    "f_source_complement",
    "f_severity_delta",
    "f_alert_type_match",
    "f_alert_type_semantic_sim",
    "f_distance_meters",
    "f_time_window_score",
    "f_severity_score",
    "f_certainty_delta",
]

LEGACY_TO_TRAINING_INDEX = {
    0: 0,   # time_diff_seconds -> f_time_delta_minutes (converted)
    2: 1,   # same_site
    3: 2,   # same_zone
    11: 4,  # same_source_type -> f_source_match
    9: 9,   # distance_m
    10: 10, # within_5min_flag -> time_window proxy
    8: 6,   # severity_diff
}
SCALED_INDICES = [0, 9, 6, 12]


def _resolve_model_path(model_path: str | Path | None = None) -> Path:
    if model_path is not None:
        candidate = Path(model_path)
    else:
        candidate = Path(get_settings().model_path)

    if candidate.is_absolute():
        return candidate.resolve()

    project_root = Path(__file__).resolve().parents[3]
    return (project_root / candidate).resolve()


def _resolve_scaler_path(model_path: str | Path | None = None) -> Path:
    model_resolved = _resolve_model_path(model_path)
    return model_resolved.parent / "scaler.pkl"


def get_model_threshold() -> float:
    return float(get_settings().model_threshold)


def use_ml_correlation() -> bool:
    return bool(get_settings().use_ml_correlation)


def load_model(model_path: str | Path | None = None) -> Any:
    global _MODEL_CACHE
    global _MODEL_CACHE_PATH

    resolved = _resolve_model_path(model_path)

    if _MODEL_CACHE is not None and _MODEL_CACHE_PATH == resolved:
        return _MODEL_CACHE

    if not resolved.exists():
        raise FileNotFoundError(f"Model file not found at: {resolved}")

    with resolved.open("rb") as fh:
        payload = pickle.load(fh)

    model_obj = payload["model"] if isinstance(payload, dict) and "model" in payload else payload
    _MODEL_CACHE = model_obj
    _MODEL_CACHE_PATH = resolved
    return model_obj


def load_scaler(model_path: str | Path | None = None) -> Any:
    global _SCALER_CACHE
    global _SCALER_CACHE_PATH

    resolved = _resolve_scaler_path(model_path)

    if _SCALER_CACHE is not None and _SCALER_CACHE_PATH == resolved:
        return _SCALER_CACHE

    if not resolved.exists():
        raise FileNotFoundError(f"Scaler file not found at: {resolved}")

    with resolved.open("rb") as fh:
        scaler = pickle.load(fh)

    _SCALER_CACHE = scaler
    _SCALER_CACHE_PATH = resolved
    return scaler


def _legacy_vector_to_training_vector(vector: list[float]) -> list[float]:
    out = [0.0] * len(TRAINING_FEATURE_ORDER)

    # mapped legacy fields
    for legacy_idx, train_idx in LEGACY_TO_TRAINING_INDEX.items():
        value = float(vector[legacy_idx]) if legacy_idx < len(vector) else 0.0
        if legacy_idx == 0:
            value = value / 60.0  # seconds -> minutes
        out[train_idx] = value

    # derived features not present in legacy vector
    out[3] = 1.0 if out[2] == 0.0 and out[1] == 1.0 else 0.0  # zone adjacent heuristic
    out[5] = 0.0  # source complement unknown in runtime legacy path
    out[7] = float(vector[6]) if len(vector) > 6 else 0.0  # alert type exact match proxy
    out[8] = float(vector[6]) if len(vector) > 6 else 0.0  # semantic sim proxy

    minutes = out[0]
    if minutes <= 10.0:
        out[10] = 1.0
    elif minutes <= 20.0:
        out[10] = 0.85
    elif minutes <= 30.0:
        out[10] = 0.65
    elif minutes <= 45.0:
        out[10] = 0.45
    elif minutes <= 60.0:
        out[10] = 0.25
    elif minutes <= 90.0:
        out[10] = 0.10
    else:
        out[10] = 0.0

    sev1 = float(vector[12]) if len(vector) > 12 else 0.0
    out[11] = max(0.0, min(1.0, sev1 / 4.0))  # severity score proxy
    out[12] = 0.0  # certainty delta unknown at runtime

    return out


def _apply_scaler(vector: list[float], scaler: Any) -> list[float]:
    transformed = vector[:]
    cont = [[transformed[idx] for idx in SCALED_INDICES]]
    scaled = scaler.transform(cont)
    for j, idx in enumerate(SCALED_INDICES):
        transformed[idx] = float(scaled[0][j])
    return transformed


def predict_same_incident(
    alert_a: Any,
    alert_b: Any,
    *,
    model_path: str | Path | None = None,
) -> PredictionResult:
    model = load_model(model_path=model_path)
    scaler = load_scaler(model_path=model_path)

    legacy_vector = build_pair_features(alert_a, alert_b)
    train_vector = _legacy_vector_to_training_vector(legacy_vector)
    final_vector = _apply_scaler(train_vector, scaler)

    if hasattr(model, "predict_proba"):
        probability = float(model.predict_proba([final_vector])[0][1])
    elif hasattr(model, "decision_function"):
        score = float(model.decision_function([final_vector])[0])
        probability = 1.0 / (1.0 + math.exp(-score))
    else:
        raise TypeError("Loaded model does not support probability inference.")

    probability = max(0.0, min(1.0, probability))
    label = 1 if probability >= 0.5 else 0
    return PredictionResult(label=label, probability=probability)


def predict_same_incident_probability(
    alert_a: Any,
    alert_b: Any,
    *,
    model_path: str | Path | None = None,
) -> PredictionResult:
    """Predict label + P(same_incident | alert_a, alert_b).

    Returned object is float-compatible (casts to probability),
    so existing call sites using `float(...)` remain compatible.
    """

    return predict_same_incident(alert_a, alert_b, model_path=model_path)
