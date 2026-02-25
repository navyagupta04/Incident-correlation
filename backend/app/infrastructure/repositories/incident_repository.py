
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.infrastructure.database import ensure_icre_schema
from app.infrastructure.models.alert import Alert
from app.infrastructure.models.incident import Checkpoint, Incident, IncidentAlertMap
from app.infrastructure.repositories.alert_repository import AlertRepository


class IncidentRepository:
    """Persistence operations for derived incidents/checkpoints."""

    def __init__(self, session: Session) -> None:
        ensure_icre_schema()
        self._session = session

    def insert_incident(self, incident: Incident) -> bool:
        """Insert incident only when `id` does not already exist."""
        existing = self._session.scalar(select(Incident.id).where(Incident.id == incident.id))
        if existing is not None:
            return False

        self._session.add(incident)
        self._session.commit()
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

    def list_active_incidents_for_site(
        self,
        site_code: str,
        pivot_time: datetime,
        window_minutes: int,
    ) -> list[Incident]:
        """Return same-site incidents with end_time inside the sliding window."""
        lower = pivot_time - timedelta(minutes=window_minutes)
        upper = pivot_time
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
        incident = self.get_incident(incident_id)
        if incident is None:
            incident = Incident(
                id=incident_id,
                site_code=site_code,
                start_time=start_time,
                end_time=end_time,
                severity=severity,
                explanation=explanation,
            )
            self._session.add(incident)
        else:
            incident.start_time = min(incident.start_time, start_time)
            incident.end_time = max(incident.end_time, end_time)
            incident.severity = severity
            incident.explanation = explanation

        for alert_id in sorted(set(alert_ids)):
            existing_map = self._session.scalar(
                select(IncidentAlertMap).where(
                    IncidentAlertMap.incident_id == incident_id,
                    IncidentAlertMap.alert_id == alert_id,
                )
            )
            if existing_map is not None:
                continue

            mapped_elsewhere = self._session.scalar(
                select(IncidentAlertMap).where(IncidentAlertMap.alert_id == alert_id)
            )
            if mapped_elsewhere is not None and mapped_elsewhere.incident_id != incident_id:
                continue

            self._session.add(IncidentAlertMap(incident_id=incident_id, alert_id=alert_id))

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

    def update_checkpoint(self, timestamp: datetime) -> Checkpoint:
        """Create/update checkpoint with latest processed timestamp."""
        checkpoint = self.get_checkpoint()
        if checkpoint is None:
            checkpoint = Checkpoint(last_processed_timestamp=timestamp)
            self._session.add(checkpoint)
        else:
            if checkpoint.last_processed_timestamp is None or timestamp > checkpoint.last_processed_timestamp:
                checkpoint.last_processed_timestamp = timestamp

        self._session.commit()
        self._session.refresh(checkpoint)
        return checkpoint
