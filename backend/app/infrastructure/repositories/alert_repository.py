"""Alert repository for immutable ledger reads."""

from __future__ import annotations

from datetime import datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.models.alert import Alert


class AlertRepository:
    """Read-only access to immutable alerts."""

    def __init__(self, session: Session) -> None:
        self._session = session

    @staticmethod
    def _combine_occurred_timestamp(alert: Alert) -> datetime | None:
        if alert.occurreddate is None:
            return None

        date_part = alert.occurreddate.date() if isinstance(alert.occurreddate, datetime) else alert.occurreddate
        time_part = alert.occuredtime
        if isinstance(time_part, str):
            try:
                time_part = time.fromisoformat(time_part)
            except ValueError:
                return None
        if time_part is None:
            time_part = time.min
        return datetime.combine(date_part, time_part)

    def get_alert_by_id(self, alert_id: int) -> Alert | None:
        """Return a single immutable alert by primary key."""
        return self._session.scalar(select(Alert).where(Alert.incrowid == alert_id))

    def fetch_alerts_between(self, start: datetime, end: datetime) -> list[Alert]:
        """Fetch alerts in [start, end] based on combined date/time fields."""
        if end < start:
            return []

        candidates = self._session.scalars(
            select(Alert).where(Alert.occurreddate >= start.date(), Alert.occurreddate <= end.date())
        ).all()
        return [
            alert
            for alert in candidates
            if (combined := self._combine_occurred_timestamp(alert)) is not None and start <= combined <= end
        ]

    def fetch_alerts_last_two_days(self) -> list[Alert]:
        """Fetch immutable alerts where (OCCUREDDATE + OCCUREDTIME) is within 2 days."""
        now = datetime.now()
        cutoff = now - timedelta(days=2)
        return self.fetch_alerts_between(cutoff, now)

    def fetch_candidate_alerts(self, pivot_alert: Alert, window_minutes: int = 10, lookback_days: int = 2) -> list[Alert]:
        """Fetch same-site candidate alerts near the pivot alert timestamp."""
        pivot_ts = self._combine_occurred_timestamp(pivot_alert)
        if pivot_ts is None:
            return []

        lower = max(pivot_ts - timedelta(minutes=window_minutes), datetime.now() - timedelta(days=lookback_days))
        upper = pivot_ts + timedelta(minutes=window_minutes)

        candidates = self.fetch_alerts_between(lower, upper)
        return [
            candidate
            for candidate in candidates
            if candidate.incrowid != pivot_alert.incrowid and (candidate.sicode or "") == (pivot_alert.sicode or "")
        ]
