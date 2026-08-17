
from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.orm import Session

from app.infrastructure.database import ensure_icre_schema
from app.infrastructure.models.alert import Alert
from app.infrastructure.models.incident import AlertQuarantine, Checkpoint, Incident, IncidentAlertMap
from app.infrastructure.repositories.alert_repository import AlertRepository


class IncidentRepository:
    """Persistence operations for derived incidents/checkpoints."""

    def __init__(self, session: Session) -> None:
        self._session = session
        ensure_icre_schema(self._session)

    def insert_incident(self, incident: Incident) -> bool:
        """Insert incident only when `id` does not already exist."""
        existing = self._session.scalar(select(Incident.id).where(Incident.id == incident.id))
        if existing is not None:
            return False

        self._session.add(incident)
        self._session.flush()
        return True

    def get_incident(self, incident_id: str) -> Incident | None:
        """Return an incident by id."""
        return self._session.scalar(select(Incident).where(Incident.id == incident_id))

    def get_incident_by_alert_id(self, alert_id: int) -> Incident | None:
        """Return the incident currently mapped to an alert, if any."""
        stmt = (
            select(Incident)
            .join(IncidentAlertMap, IncidentAlertMap.incident_id == Incident.id)
            .where(IncidentAlertMap.alert_id == alert_id)
            .limit(1)
        )
        return self._session.scalar(stmt)

    def list_incidents(self) -> list[Incident]:
        """Return all incidents sorted by recency."""
        stmt = select(Incident).order_by(Incident.end_time.desc(), Incident.id.asc())
        return list(self._session.scalars(stmt).all())

    def list_alerts_for_incident(self, incident_id: str) -> list[Alert]:
        """Return alerts mapped to a specific incident."""
        stmt = (
            select(Alert)
            .join(IncidentAlertMap, IncidentAlertMap.alert_id == Alert.incrowid)
            .where(IncidentAlertMap.incident_id == incident_id)
            .order_by(Alert.occurreddate.desc(), Alert.occuredtime.desc(), Alert.incrowid.desc())
        )
        return list(self._session.scalars(stmt).all())

    def list_alert_ids_for_incident(self, incident_id: str) -> list[int]:
        """Return mapped alert ids for a specific incident."""
        stmt = (
            select(IncidentAlertMap.alert_id)
            .where(IncidentAlertMap.incident_id == incident_id)
            .order_by(IncidentAlertMap.alert_id.asc())
        )
        return [int(alert_id) for alert_id in self._session.scalars(stmt).all()]

    def count_incidents(self) -> int:
        """Return total number of derived incidents."""
        return int(self._session.scalar(select(func.count(Incident.id))) or 0)

    def count_mapped_alerts(self) -> int:
        """Return total number of alert mappings."""
        return int(self._session.scalar(select(func.count(IncidentAlertMap.alert_id))) or 0)

    def list_top_incidents_by_alert_count(self, limit: int = 10) -> list[dict[str, Any]]:
        """Return top incidents by mapped alert count."""
        if limit <= 0:
            return []

        stmt = (
            select(
                Incident.id,
                Incident.site_code,
                Incident.start_time,
                Incident.end_time,
                func.count(IncidentAlertMap.alert_id).label("alerts_count"),
            )
            .join(IncidentAlertMap, IncidentAlertMap.incident_id == Incident.id)
            .group_by(
                Incident.id,
                Incident.site_code,
                Incident.start_time,
                Incident.end_time,
            )
            .order_by(func.count(IncidentAlertMap.alert_id).desc(), Incident.end_time.desc(), Incident.id.asc())
            .limit(limit)
        )
        rows = self._session.execute(stmt).all()
        return [
            {
                "incident_id": row.id,
                "site_code": row.site_code,
                "alerts_count": int(row.alerts_count),
                "start_time": row.start_time,
                "end_time": row.end_time,
            }
            for row in rows
        ]

    def list_active_incidents_for_site(
        self,
        site_code: str,
        pivot_time: datetime,
        window_minutes: int,
    ) -> list[Incident]:
        """Return same-site incidents whose end_time is within +/- window of pivot_time."""
        lower = pivot_time - timedelta(minutes=window_minutes)
        upper = pivot_time + timedelta(minutes=window_minutes)
        stmt = (
            select(Incident)
            .where(
                func.lower(Incident.site_code) == site_code.strip().lower(),
                Incident.end_time >= lower,
                Incident.end_time <= upper,
            )
            .order_by(Incident.end_time.desc())
        )
        return list(self._session.scalars(stmt).all())

    def get_latest_mapped_alerts_by_incident(self, incident_ids: list[str]) -> dict[str, Alert]:
        """Return latest mapped alert per incident in one query."""
        if not incident_ids:
            return {}

        stmt = (
            select(IncidentAlertMap.incident_id, Alert)
            .join(Alert, Alert.incrowid == IncidentAlertMap.alert_id)
            .where(IncidentAlertMap.incident_id.in_(incident_ids))
        )
        rows = self._session.execute(stmt).all()

        latest_by_incident: dict[str, tuple[datetime, Alert]] = {}
        for incident_id, alert in rows:
            occurred_at = AlertRepository._combine_occurred_timestamp(alert)
            if occurred_at is None:
                continue

            current = latest_by_incident.get(incident_id)
            if current is None or occurred_at > current[0]:
                latest_by_incident[incident_id] = (occurred_at, alert)

        return {incident_id: pair[1] for incident_id, pair in latest_by_incident.items()}

    def upsert_incident_with_alerts(
        self,
        incident_id: str,
        site_code: str,
        start_time: datetime,
        end_time: datetime,
        severity: str,
        explanation: str | None,
        alert_ids: list[int],
    ) -> Incident:
        """Idempotently create/update an incident and attach alert mappings."""
        existing_incident_id = self._session.scalar(
            select(Incident.id).where(Incident.id == incident_id)
        )
        if existing_incident_id is None:
            # Ensure parent row exists before inserting any incident_alert_map rows.
            incident = Incident(
                id=incident_id,
                site_code=site_code,
                start_time=start_time,
                end_time=end_time,
                severity=severity,
                explanation=explanation,
            )
            self._session.add(incident)
            self._session.flush()
        else:
            incident = self.get_incident(incident_id)
            assert incident is not None
            incident.start_time = min(incident.start_time, start_time)
            incident.end_time = max(incident.end_time, end_time)
            incident.severity = severity
            incident.explanation = explanation
            self._session.flush()

        unique_alert_ids = sorted(set(alert_ids))
        if unique_alert_ids:
            existing_rows = self._session.execute(
                select(IncidentAlertMap.alert_id, IncidentAlertMap.incident_id).where(
                    IncidentAlertMap.alert_id.in_(unique_alert_ids)
                )
            ).all()
            mapped_alert_ids = {alert_id for alert_id, _mapped_incident_id in existing_rows}

            unmapped_alert_ids = [alert_id for alert_id in unique_alert_ids if alert_id not in mapped_alert_ids]
            if unmapped_alert_ids:
                self._session.execute(
                    insert(IncidentAlertMap),
                    [{"incident_id": incident_id, "alert_id": alert_id} for alert_id in unmapped_alert_ids],
                )

        self._session.flush()
        return incident

    def consolidate_into_primary_incident(self, primary_incident_id: str, secondary_incident_ids: list[str]) -> None:
        """Move secondary incident mappings into primary and delete secondaries."""
        secondary_ids = sorted(set(secondary_incident_ids))
        if not secondary_ids:
            return

        involved_ids = [primary_incident_id, *secondary_ids]
        rows = self._session.execute(
            select(IncidentAlertMap.incident_id, IncidentAlertMap.alert_id).where(
                IncidentAlertMap.incident_id.in_(involved_ids)
            )
        ).all()

        primary_alert_ids = {alert_id for incident_id, alert_id in rows if incident_id == primary_incident_id}
        reassignable_alert_ids = sorted(
            {
                alert_id
                for incident_id, alert_id in rows
                if incident_id in secondary_ids and alert_id not in primary_alert_ids
            }
        )

        if reassignable_alert_ids:
            self._session.execute(
                update(IncidentAlertMap)
                .where(
                    IncidentAlertMap.incident_id.in_(secondary_ids),
                    IncidentAlertMap.alert_id.in_(reassignable_alert_ids),
                )
                .values(incident_id=primary_incident_id)
            )

        # Remove duplicate/remaining mappings for secondaries, then delete secondaries.
        self._session.execute(delete(IncidentAlertMap).where(IncidentAlertMap.incident_id.in_(secondary_ids)))
        self._session.execute(delete(Incident).where(Incident.id.in_(secondary_ids)))

    def get_checkpoint(self) -> Checkpoint | None:
        """Return single checkpoint row used for incremental processing."""
        return self._session.scalar(select(Checkpoint).order_by(Checkpoint.id.asc()).limit(1))

    def quarantine_alert(self, alert_id: int, reason: str, details: str | None = None) -> AlertQuarantine:
        """Insert/update a quarantined alert record with deterministic reason."""
        existing = self._session.scalar(
            select(AlertQuarantine).where(AlertQuarantine.alert_id == alert_id).limit(1)
        )
        if existing is None:
            existing = AlertQuarantine(
                alert_id=alert_id,
                reason=reason,
                details=details,
            )
            self._session.add(existing)
        else:
            existing.reason = reason
            existing.details = details

        self._session.flush()
        return existing

    def add_to_review_queue(
        self,
        alert_id: str,
        candidate_incident_id: str | None,
        score: float,
        explanation: dict | None,
    ) -> None:
        from app.infrastructure.models.review_queue import ReviewQueueItem
        import json

        existing = self._session.scalar(
            select(ReviewQueueItem)
            .where(ReviewQueueItem.alert_id == str(alert_id))
            .where(ReviewQueueItem.status == "PENDING")
            .limit(1)
        )
        if existing is not None:
            return

        item = ReviewQueueItem(
            alert_id=str(alert_id),
            candidate_incident_id=candidate_incident_id,
            score=score,
            explanation=json.dumps(explanation) if explanation else None,
            status="PENDING",
        )
        self._session.add(item)
        self._session.flush()

    def update_checkpoint(self, timestamp: datetime) -> Checkpoint:
        """Create/update checkpoint with latest processed timestamp."""
        checkpoint = self.get_checkpoint()
        if checkpoint is None:
            checkpoint = Checkpoint(last_processed_timestamp=timestamp)
            self._session.add(checkpoint)
        else:
            if checkpoint.last_processed_timestamp is None or timestamp > checkpoint.last_processed_timestamp:
                checkpoint.last_processed_timestamp = timestamp

        self._session.flush()
        self._session.refresh(checkpoint)
        return checkpoint

    def list_review_queue(self, status: str = "PENDING") -> list["ReviewQueueItem"]:
        from app.infrastructure.models.review_queue import ReviewQueueItem

        stmt = select(ReviewQueueItem)
        if status:
            stmt = stmt.where(ReviewQueueItem.status == status)
        stmt = stmt.order_by(ReviewQueueItem.created_at.desc(), ReviewQueueItem.id.desc())
        return list(self._session.scalars(stmt).all())

    def resolve_review_item(self, item_id: int, action: str, operator_id: str | None) -> bool:
        from app.application.services import _ClusterState, _cluster_to_incident
        from app.domain.services import severity_label
        from app.infrastructure.models.icre_alert import IcreAlert
        from app.infrastructure.models.review_queue import ReviewQueueItem
        from app.infrastructure.repositories.alert_repository import AlertRepository

        item = self._session.scalar(select(ReviewQueueItem).where(ReviewQueueItem.id == item_id).limit(1))
        if item is None:
            return False

        icre_alert = self._session.scalar(
            select(IcreAlert).where(IcreAlert.id == item.alert_id).limit(1)
        )
        if icre_alert is None:
            return False

        alert_repo = AlertRepository(self._session)
        domain_alert = alert_repo.to_domain_alert_from_icre(icre_alert)
        if domain_alert is None:
            return False

        numeric_alert_id = int(icre_alert.numeric_alert_id)
        if action == "merge":
            if not item.candidate_incident_id:
                return False
            candidate = self.get_incident(item.candidate_incident_id)
            if candidate is None:
                return False

            merged_start = min(domain_alert.occurred_at, candidate.start_time)
            merged_end = max(domain_alert.occurred_at, candidate.end_time)
            merged_severity = max(
                [severity_label(domain_alert), candidate.severity],
                key=lambda label: {"info": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}.get(label, 0),
            )
            self.upsert_incident_with_alerts(
                incident_id=candidate.id,
                site_code=candidate.site_code,
                start_time=merged_start,
                end_time=merged_end,
                severity=merged_severity,
                explanation=f"Resolved from review queue item {item_id} by merge.",
                alert_ids=[numeric_alert_id],
            )
            item.status = "RESOLVED_MERGE"
        elif action == "create_new":
            single_cluster = _ClusterState(
                site_code=domain_alert.site_code.strip().lower(),
                alerts=[domain_alert],
                alert_ids=[numeric_alert_id],
                start_time=domain_alert.occurred_at,
                end_time=domain_alert.occurred_at,
            )
            incident = _cluster_to_incident(single_cluster)
            self.upsert_incident_with_alerts(
                incident_id=incident.incident_id,
                site_code=incident.site_code,
                start_time=incident.start_time,
                end_time=incident.end_time,
                severity=incident.severity,
                explanation=f"Resolved from review queue item {item_id} by create_new.",
                alert_ids=list(incident.alert_ids),
            )
            item.candidate_incident_id = incident.incident_id
            item.status = "RESOLVED_NEW"
        else:
            return False

        item.operator_id = operator_id
        item.resolved_at = datetime.utcnow()
        self._session.flush()
        return True

    def get_source_type_breakdown(self) -> dict[str, int]:
        from app.infrastructure.models.icre_alert import IcreAlert

        rows = self._session.execute(
            select(IcreAlert.source_type, func.count(IcreAlert.id))
            .group_by(IcreAlert.source_type)
            .order_by(IcreAlert.source_type.asc())
        ).all()
        return {str(source_type or "UNKNOWN"): int(count) for source_type, count in rows}
