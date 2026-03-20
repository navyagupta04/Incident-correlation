"""Daily deterministic incident processor over a rolling two-day alert window."""

from __future__ import annotations

from datetime import datetime, time, timedelta

from app.application.services import cluster_alerts, to_domain_alert_with_reason
from app.infrastructure.database.session import db_session_manager
from app.infrastructure.repositories.alert_repository import AlertRepository
from app.infrastructure.repositories.incident_repository import IncidentRepository


def process_two_day_window() -> dict[str, int | str]:
    """Process yesterday+today alerts and persist incidents idempotently."""
    now = datetime.now()
    today_start = datetime.combine(now.date(), time.min)
    window_start = today_start - timedelta(days=1)

    with db_session_manager.session_scope() as session:
        alert_repo = AlertRepository(session)
        incident_repo = IncidentRepository(session)

        checkpoint = incident_repo.get_checkpoint()
        checkpoint_value = checkpoint.last_processed_timestamp if checkpoint is not None else None

        alert_models = alert_repo.fetch_alerts_between(window_start, now)
        domain_alerts = []
        quarantined_alerts = 0
        for model in alert_models:
            converted, rejection_reason = to_domain_alert_with_reason(model)
            if converted is None:
                incident_repo.quarantine_alert(
                    alert_id=model.incrowid,
                    reason=rejection_reason or "malformed data",
                    details=(
                        f"site={(model.sicode or '').strip() or '<empty>'}; "
                        f"occurreddate={model.occurreddate}; "
                        f"occuredtime={model.occuredtime}"
                    ),
                )
                quarantined_alerts += 1
                continue
            domain_alerts.append(converted)

        incidents = cluster_alerts(domain_alerts)

        persisted = 0
        for incident in incidents:
            touches_today = incident.start_time >= today_start or incident.end_time >= today_start
            if not touches_today:
                continue

            incident_repo.upsert_incident_with_alerts(
                incident_id=incident.incident_id,
                site_code=incident.site_code,
                start_time=incident.start_time,
                end_time=incident.end_time,
                severity=incident.severity,
                explanation=incident.explanation,
                alert_ids=list(incident.alert_ids),
            )
            persisted += 1

        latest_processed = max((alert.occurred_at for alert in domain_alerts), default=checkpoint_value or window_start)
        incident_repo.update_checkpoint(latest_processed)

        return {
            "status": "ok",
            "alerts_scanned": len(domain_alerts),
            "incidents_persisted": persisted,
            "alerts_quarantined": quarantined_alerts,
            "checkpoint": latest_processed.isoformat(timespec="seconds"),
        }
