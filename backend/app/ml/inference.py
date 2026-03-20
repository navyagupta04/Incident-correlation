"""Model loading and pairwise probability inference for incident correlation."""

from __future__ import annotations

import pickle
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.ml.features import build_pair_features

_MODEL_CACHE: dict[str, Any] | None = None
_MODEL_CACHE_PATH: Path | None = None


def _resolve_model_path(model_path: str | Path | None = None) -> Path:
    if model_path is not None:
        candidate = Path(model_path)
    else:
        candidate = Path(get_settings().model_path)

    if candidate.is_absolute():
        return candidate.resolve()

    project_root = Path(__file__).resolve().parents[3]
    return (project_root / candidate).resolve()


def get_model_threshold() -> float:
    return float(get_settings().model_threshold)


def use_ml_correlation() -> bool:
    return bool(get_settings().use_ml_correlation)


def load_model(model_path: str | Path | None = None) -> dict[str, Any]:
    """Load and cache trained model payload from disk."""

    global _MODEL_CACHE
    global _MODEL_CACHE_PATH

    resolved = _resolve_model_path(model_path)

    if _MODEL_CACHE is not None and _MODEL_CACHE_PATH == resolved:
        return _MODEL_CACHE

    if not resolved.exists():
        raise FileNotFoundError(f"Model file not found at: {resolved}")

    with resolved.open("rb") as fh:
        payload = pickle.load(fh)

    if not isinstance(payload, dict) or "model" not in payload:
        raise ValueError("Invalid model payload format. Expected dict containing 'model'.")

    _MODEL_CACHE = payload
    _MODEL_CACHE_PATH = resolved
    return payload


def predict_same_incident_probability(
    alert_a: Any,
    alert_b: Any,
    *,
    model_path: str | Path | None = None,
) -> float:
    """Predict P(same_incident | alert_a, alert_b)."""

    payload = load_model(model_path=model_path)
    model = payload["model"]
    vector = build_pair_features(alert_a, alert_b)

    if hasattr(model, "predict_proba"):
        probability = float(model.predict_proba([vector])[0][1])
    elif hasattr(model, "decision_function"):
        import math

        score = float(model.decision_function([vector])[0])
        probability = 1.0 / (1.0 + math.exp(-score))
    else:
        raise TypeError("Loaded model does not support probability inference.")

    return max(0.0, min(1.0, probability))
