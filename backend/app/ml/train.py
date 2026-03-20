from __future__ import annotations
from dotenv import load_dotenv
import logging
import pickle
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

# Load backend/.env
env_path = Path(__file__).resolve().parents[2] / ".env"
load_dotenv(env_path)

# Allow direct script execution: `python backend/app/ml/train.py`
BACKEND_ROOT = Path(__file__).resolve().parents[2]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.infrastructure.database.session import db_session_manager
from app.ml.evaluate import evaluate_binary_classifier
from app.ml.features import FEATURE_NAMES, build_pair_features
from app.ml.training_data import (
    generate_pairs_from_alert_rules,
    generate_negative_pairs,
    generate_positive_pairs,
    load_alerts,
    load_incident_mappings,
)

MODEL_OUTPUT_PATH = BACKEND_ROOT / "models" / "correlation_model.pkl"
LOGGER = logging.getLogger(__name__)


def _build_dataset(
    positive_pairs: list[tuple[Any, Any]],
    negative_pairs: list[tuple[Any, Any]],
) -> tuple[list[list[float]], list[int]]:
    features: list[list[float]] = []
    labels: list[int] = []

    for left, right in positive_pairs:
        features.append(build_pair_features(left, right))
        labels.append(1)
    for left, right in negative_pairs:
        features.append(build_pair_features(left, right))
        labels.append(0)

    return features, labels


def train_model() -> dict[str, Any]:
    """Execute training pipeline and persist model payload."""

    try:
        from sklearn.model_selection import train_test_split
    except ImportError as exc:
        raise RuntimeError(
            "scikit-learn is required for training. Install with: pip install scikit-learn"
        ) from exc

    try:
        from xgboost import XGBClassifier
    except ImportError as exc:
        raise RuntimeError("xgboost is required for training. Install with: pip install xgboost") from exc

    try:
        with db_session_manager.session_scope() as session:
            alert_by_id = load_alerts(session)
            incident_to_alert_ids = load_incident_mappings(session)

        print("Sample alerts used for training:")
        for i, alert in enumerate(alert_by_id.values()):
            if i >= 5:
                break
            print(
                alert.get("incrowid"),
                alert.get("sicode"),
                alert.get("zname"),
                alert.get("lname"),
                alert.get("occurreddate"),
                alert.get("occuredtime"),
            )

        positive_pairs = generate_positive_pairs(
            alert_by_id,
            incident_to_alert_ids,
            max_pairs_per_incident=200,
            sample_seed=42,
        )
        negative_pairs = generate_negative_pairs(
            alert_by_id,
            incident_to_alert_ids,
            target_count=len(positive_pairs),
            max_time_diff_minutes=15,
            sample_seed=42,
        )

        if len(positive_pairs) == 0 or len(negative_pairs) == 0:
            LOGGER.warning("Insufficient mapped pairs. Falling back to rule-based pseudo labels.")
            print("Using rule-based pseudo labels for training dataset.")
            positive_pairs, negative_pairs = generate_pairs_from_alert_rules(alert_by_id)

        loaded_alerts = len(alert_by_id)
        positive_count = len(positive_pairs)
        negative_count = len(negative_pairs)

        LOGGER.info("Loaded alerts: %s", loaded_alerts)
        LOGGER.info("Positive pairs: %s", positive_count)
        LOGGER.info("Negative pairs: %s", negative_count)
        print(f"Loaded alerts: {loaded_alerts}")
        print(f"Positive pairs: {positive_count}")
        print(f"Negative pairs: {negative_count}")

        if positive_count == 0:
            raise RuntimeError("No positive training pairs found in icre.incident_alert_map.")
        if negative_count == 0:
            raise RuntimeError(
                "No negative training pairs found. Loosen sampling/window constraints."
            )

        x, y = _build_dataset(positive_pairs, negative_pairs)
        print("Sample training rows:")
        for i in range(min(5, len(x))):
            print(x[i], y[i])

        x_train, x_test, y_train, y_test = train_test_split(
            x,
            y,
            test_size=0.2,
            random_state=42,
            stratify=y,
        )

        model = XGBClassifier(
            objective="binary:logistic",
            n_estimators=300,
            max_depth=6,
            learning_rate=0.05,
            subsample=0.9,
            colsample_bytree=0.9,
            reg_lambda=1.0,
            random_state=42,
            eval_metric="logloss",
        )
        model.fit(x_train, y_train)

        y_score = model.predict_proba(x_test)[:, 1].tolist()
        metrics = evaluate_binary_classifier(y_test, y_score, threshold=0.5)

        MODEL_OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "model": model,
            "feature_names": list(FEATURE_NAMES),
            "trained_at_utc": datetime.utcnow().isoformat(timespec="seconds"),
            "metrics": metrics,
            "dataset": {
                "loaded_alerts": loaded_alerts,
                "positive_pairs": positive_count,
                "negative_pairs": negative_count,
                "train_rows": len(x_train),
                "test_rows": len(x_test),
            },
        }
        with MODEL_OUTPUT_PATH.open("wb") as fh:
            pickle.dump(payload, fh)

        return payload
    except RuntimeError:
        raise
    except Exception as exc:
        raise RuntimeError(f"Training pipeline failed: {exc}") from exc


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    try:
        result = train_model()
        metrics = result["metrics"]
        print(f"Model saved to: {MODEL_OUTPUT_PATH}")
        print(
            "Metrics:"
            f" ROC-AUC={metrics['roc_auc']:.4f},"
            f" PR-AUC={metrics['pr_auc']:.4f},"
            f" Precision={metrics['precision']:.4f},"
            f" Recall={metrics['recall']:.4f}"
        )
    except Exception as exc:
        LOGGER.error("Training failed: %s", exc)
        print(f"Training failed: {exc}")
        raise SystemExit(1)
