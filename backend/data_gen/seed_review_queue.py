from __future__ import annotations

import json
import random
import sys
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import func, select

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

load_dotenv(BACKEND_ROOT / ".env")

from app.infrastructure.database.session import db_session_manager
from app.infrastructure.models.icre_alert import IcreAlert
from app.infrastructure.models.incident import Incident
from app.infrastructure.models.review_queue import ReviewQueueItem


def _random_ordering():
    return func.random()


def main() -> None:
    rng = random.Random()

    source_targets = {"ACCESS": 3, "CCTV": 3, "SENSOR": 3}
    selected_alerts: list[IcreAlert] = []
    selected_ids: set[str] = set()

    with db_session_manager.session_scope() as session:
        for source_type, target_count in source_targets.items():
            rows = list(
                session.scalars(
                    select(IcreAlert)
                    .where(func.upper(IcreAlert.source_type) == source_type)
                    .order_by(_random_ordering())
                    .limit(target_count)
                ).all()
            )
            for row in rows:
                if row.id not in selected_ids:
                    selected_ids.add(row.id)
                    selected_alerts.append(row)

        if len(selected_alerts) < 10:
            needed = 10 - len(selected_alerts)
            fillers = list(
                session.scalars(
                    select(IcreAlert)
                    .where(IcreAlert.id.not_in(list(selected_ids)) if selected_ids else True)
                    .order_by(_random_ordering())
                    .limit(needed)
                ).all()
            )
            for row in fillers:
                if row.id not in selected_ids:
                    selected_ids.add(row.id)
                    selected_alerts.append(row)

        selected_alerts = selected_alerts[:10]
        if not selected_alerts:
            print("No alerts found in icre.alerts. Nothing seeded.")
            return

        incident_ids = list(
            session.scalars(
                select(Incident.id)
                .order_by(_random_ordering())
                .limit(5)
            ).all()
        )
        if not incident_ids:
            print("No incidents found in icre.incident. Nothing seeded.")
            return

        inserted = 0
        for alert in selected_alerts:
            score = round(rng.uniform(0.61, 0.92), 4)
            candidate_incident_id = rng.choice(incident_ids)
            explanation = {
                "same_site": True,
                "same_zone": True,
                "event_type_match": False,
                "time_difference_minutes": round(rng.uniform(1, 25), 2),
                "severity_difference": round(rng.uniform(0.0, 0.3), 2),
                "reason": "score between review and merge threshold",
            }
            item = ReviewQueueItem(
                alert_id=alert.id,
                candidate_incident_id=candidate_incident_id,
                score=score,
                explanation=json.dumps(explanation),
                status="PENDING",
            )
            session.add(item)
            inserted += 1
            print(
                f"inserted alert_id={alert.id[:12]} source_type={alert.source_type} "
                f"score={score} candidate_incident_id={candidate_incident_id[:12]}"
            )

        session.flush()
        print(f"Seeded {inserted} review queue items")


if __name__ == "__main__":
    main()
