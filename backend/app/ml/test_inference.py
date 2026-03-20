"""Quick script to test correlation model inference on real DB alerts."""

from __future__ import annotations

import logging
import random
import sys
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import select

# Allow direct script execution: `python backend/app/ml/test_inference.py`
BACKEND_ROOT = Path(__file__).resolve().parents[2]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

# Load backend/.env
load_dotenv(BACKEND_ROOT / ".env")

from app.infrastructure.database.session import db_session_manager
from app.infrastructure.models.alert import Alert
from app.ml.inference import predict_same_incident_probability
from app.ml.utils import alert_to_dict

LOGGER = logging.getLogger(__name__)


def _sample_pairs(alerts: list[dict], pair_count: int = 10, seed: int = 42) -> list[tuple[dict, dict]]:
    rng = random.Random(seed)
    if len(alerts) < 2:
        return []

    target = min(pair_count, (len(alerts) * (len(alerts) - 1)) // 2)
    pairs: list[tuple[dict, dict]] = []
    used: set[tuple[int, int]] = set()

    max_attempts = target * 20
    attempts = 0

    while len(pairs) < target and attempts < max_attempts:
        left_idx, right_idx = rng.sample(range(len(alerts)), 2)
        key = tuple(sorted((left_idx, right_idx)))
        if key in used:
            attempts += 1
            continue
        used.add(key)
        pairs.append((alerts[left_idx], alerts[right_idx]))
        attempts += 1

    return pairs


def run_inference_smoke_test(pair_count: int = 10) -> None:
    with db_session_manager.session_scope() as session:
        orm_alerts = session.scalars(
            select(Alert).where(Alert.sicode.is_not(None), Alert.occurreddate.is_not(None))
        ).all()
        alert_dicts = [alert_to_dict(alert) for alert in orm_alerts]

    pairs = _sample_pairs(alert_dicts, pair_count=pair_count)

    if not pairs:
        LOGGER.warning("Not enough alerts available to sample inference pairs.")
        return

    for alert_a, alert_b in pairs:
        probability = predict_same_incident_probability(alert_a, alert_b)
        LOGGER.info(
            "AlertA=%s AlertB=%s probability=%.2f",
            alert_a["incrowid"],
            alert_b["incrowid"],
            probability,
        )


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    run_inference_smoke_test(pair_count=10)
