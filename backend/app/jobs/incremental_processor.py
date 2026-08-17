"""Incremental incident processor for enriched ICRE alerts."""

from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy import select, update

from app.infrastructure.database.session import db_session_manager

LOGGER = logging.getLogger(__name__)


def run_incremental_cycle(batch_size: int = 100) -> dict:
    from app.infrastructure.models.icre_alert import IcreAlert
    from app.infrastructure.models.incident import IncidentAlertMap
    from sqlalchemy import exists, not_
    from app.jobs.correlation_consumer import run_agent_for_icre_alert

    _ = IncidentAlertMap
    _ = not_
    _ = exists

    results = {"processed": 0, "merged": 0, "created": 0, "review": 0, "failed": 0}

    with db_session_manager.session_scope() as session:
        stmt = (
            select(IcreAlert)
            .where(IcreAlert.processed_at.is_(None))
            .order_by(IcreAlert.created_at.asc())
            .limit(batch_size)
        )
        unprocessed = list(session.scalars(stmt).all())

    for icre_alert in unprocessed:
        try:
            decision = run_agent_for_icre_alert(icre_alert.id)
            results["processed"] += 1
            results[decision["decision"]] = results.get(decision["decision"], 0) + 1
            LOGGER.info(
                "Incremental | alert_id=%s decision=%s score=%.4f",
                icre_alert.id,
                decision["decision"],
                float(decision["score"]),
            )
            with db_session_manager.session_scope() as session:
                session.execute(
                    update(IcreAlert)
                    .where(IcreAlert.id == icre_alert.id)
                    .values(processed_at=datetime.utcnow())
                )
        except Exception as exc:
            results["failed"] += 1
            LOGGER.exception("Incremental failed | alert_id=%s error=%s", icre_alert.id, str(exc))

    LOGGER.info("Incremental cycle complete | %s", results)
    return results


if __name__ == "__main__":
    from app.core.logging import configure_logging

    configure_logging("INFO")
    print(run_incremental_cycle())
