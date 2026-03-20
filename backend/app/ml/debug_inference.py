"""Debug script for running ML inference on real alerts."""

from __future__ import annotations

import sys
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import select

# Allow direct script execution: `python app/ml/debug_inference.py`
BACKEND_ROOT = Path(__file__).resolve().parents[2]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

# Load backend/.env
load_dotenv(BACKEND_ROOT / ".env")

from app.infrastructure.database.session import db_session_manager
from app.infrastructure.models.alert import Alert
from app.ml.inference import predict_same_incident_probability
from app.ml.utils import alert_to_dict


def run_debug() -> None:
    with db_session_manager.session_scope() as session:
        alerts = session.scalars(
            select(Alert).where(Alert.sicode == "VALL").limit(20)
        ).all()
        alert_dicts = [alert_to_dict(a) for a in alerts]

        pair_count = min(5, max(0, len(alert_dicts) - 1))
        for idx in range(pair_count):
            alert_a = alert_dicts[idx]
            alert_b = alert_dicts[idx + 1]
            probability = predict_same_incident_probability(alert_dicts[idx], alert_dicts[idx + 1])
            print(
                f"AlertA={alert_a['incrowid']} "
                f"AlertB={alert_b['incrowid']} "
                f"probability={probability:.2f}"
            )


if __name__ == "__main__":
    run_debug()
