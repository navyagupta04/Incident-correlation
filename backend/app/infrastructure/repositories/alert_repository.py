"""Alert repository for immutable ledger reads."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.infrastructure.models.alert import Alert


class AlertRepository:
    """Read-only access to immutable alerts."""

    def __init__(self, session: Session) -> None:
        self._session = session

    @staticmethod
    def _combine_occurred_timestamp(alert: Alert) -> datetime | None:
        if alert is None:
            return None
        if alert.occurreddate is None:
            return None

        raw_date = alert.occurreddate
        if isinstance(raw_date, datetime):
            date_part = raw_date.date()
        elif isinstance(raw_date, date):
            date_part = raw_date
        elif isinstance(raw_date, str):
            raw_date = raw_date.strip()
            try:
                date_part = datetime.fromisoformat(raw_date).date()
            except ValueError:
                try:
                    date_part = date.fromisoformat(raw_date)
                except ValueError:
                    return None
        else:
            return None

        time_part = alert.occuredtime
        if isinstance(time_part, str):
            try:
                time_part = time.fromisoformat(time_part)
            except ValueError:
                return None
        if time_part is None:
            time_part = time.min
        if not isinstance(time_part, time):
            return None
        return datetime.combine(date_part, time_part)

    def get_alert_by_id(self, alert_id: int) -> Alert | None:
        """Return a single immutable alert by primary key."""
        return self._session.scalar(select(Alert).where(Alert.incrowid == alert_id))

    def get_alerts_by_ids(self, alert_ids: list[int]) -> list[Alert]:
        """Return alerts for a list of ids."""
        if not alert_ids:
            return []
        stmt = select(Alert).where(Alert.incrowid.in_(alert_ids))
        return list(self._session.scalars(stmt).all())

    def count_valid_alerts(self) -> int:
        """Return count of alerts with valid timestamp/date quality constraints."""
        bind = self._session.get_bind()
        dialect = bind.dialect.name if bind is not None else ""

        if dialect == "mssql":
            stmt = text(
                """
                SELECT COUNT(1)
                FROM dbo.OL_INCIDENTS
                WHERE OCCUREDDATE IS NOT NULL
                  AND OCCUREDDATE >= '2000-01-01'
                  AND TRY_CONVERT(
                        datetime2(0),
                        CONVERT(varchar(10), OCCUREDDATE, 23) + ' ' + COALESCE(OCCUREDTIME, '00:00:00'),
                        120
                  ) IS NOT NULL
                """
            )
            return int(self._session.execute(stmt).scalar_one())

        candidates = self._session.scalars(
            select(Alert).where(
                Alert.occurreddate.is_not(None),
                Alert.occurreddate >= datetime(2000, 1, 1).date(),
            )
        ).all()
        return sum(1 for alert in candidates if self._combine_occurred_timestamp(alert) is not None)

    def fetch_alerts_between(self, start: datetime, end: datetime) -> list[Alert]:
        """Fetch alerts in [start, end] based on combined date/time fields."""
        if end < start:
            return []

        bind = self._session.get_bind()
        dialect = bind.dialect.name if bind is not None else ""

        if dialect == "mssql":
            stmt = text(
                """
                SELECT *
                FROM dbo.OL_INCIDENTS
                WHERE OCCUREDDATE IS NOT NULL
                  AND OCCUREDDATE >= '2000-01-01'
                  AND OCCUREDDATE >= :start_date
                  AND OCCUREDDATE <= :end_date
                  AND TRY_CONVERT(
                        datetime2(0),
                        CONVERT(varchar(10), OCCUREDDATE, 23) + ' ' + COALESCE(OCCUREDTIME, '00:00:00'),
                        120
                  ) IS NOT NULL
                  AND TRY_CONVERT(
                        datetime2(0),
                        CONVERT(varchar(10), OCCUREDDATE, 23) + ' ' + COALESCE(OCCUREDTIME, '00:00:00'),
                        120
                  ) BETWEEN :start_dt AND :end_dt
                """
            )
            return list(
                self._session.scalars(
                    select(Alert).from_statement(stmt).params(
                        start_date=start.date(),
                        end_date=end.date(),
                        start_dt=start,
                        end_dt=end,
                    )
                ).all()
            )

        # Fallback path for non-MSSQL dialects.
        candidates = self._session.scalars(
            select(Alert).where(
                Alert.occurreddate >= start.date(),
                Alert.occurreddate <= end.date(),
                Alert.occurreddate >= datetime(2000, 1, 1).date(),
            )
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

    def fetch_alerts_after_timestamp(
        self,
        checkpoint: datetime | None,
        *,
        after_alert_id: int = 0,
        batch_size: int = 1000,
    ) -> list[Alert]:
        """Fetch next chronological batch after the given checkpoint cursor."""
        if batch_size <= 0:
            return []

        bind = self._session.get_bind()
        dialect = bind.dialect.name if bind is not None else ""

        if dialect == "mssql":
            stmt = text(
                """
                SELECT TOP (:batch_size) *
                FROM dbo.OL_INCIDENTS
                WHERE OCCUREDDATE IS NOT NULL
                  AND OCCUREDDATE >= '2000-01-01'
                  AND TRY_CONVERT(
                        datetime2(0),
                        CONVERT(varchar(10), OCCUREDDATE, 23) + ' ' + COALESCE(OCCUREDTIME, '00:00:00'),
                        120
                  ) IS NOT NULL
                  AND (
                    :checkpoint IS NULL
                    OR TRY_CONVERT(
                        datetime2(0),
                        CONVERT(varchar(10), OCCUREDDATE, 23) + ' ' + COALESCE(OCCUREDTIME, '00:00:00'),
                        120
                    ) > :checkpoint
                    OR (
                        TRY_CONVERT(
                            datetime2(0),
                            CONVERT(varchar(10), OCCUREDDATE, 23) + ' ' + COALESCE(OCCUREDTIME, '00:00:00'),
                            120
                        ) = :checkpoint
                        AND INCROWID > :after_alert_id
                    )
                  )
                ORDER BY
                    TRY_CONVERT(
                        datetime2(0),
                        CONVERT(varchar(10), OCCUREDDATE, 23) + ' ' + COALESCE(OCCUREDTIME, '00:00:00'),
                        120
                    ) ASC,
                    INCROWID ASC
                """
            )
            return list(
                self._session.scalars(
                    select(Alert).from_statement(stmt).params(
                        batch_size=batch_size,
                        checkpoint=checkpoint,
                        after_alert_id=after_alert_id,
                    )
                ).all()
            )

        # Fallback path for non-MSSQL dialects.
        candidates = self._session.scalars(
            select(Alert)
            .where(
                Alert.occurreddate.is_not(None),
                Alert.occurreddate >= datetime(2000, 1, 1).date(),
            )
            .order_by(Alert.occurreddate.asc(), Alert.occuredtime.asc(), Alert.incrowid.asc())
        ).all()
        filtered = [
            alert
            for alert in candidates
            if (ts := self._combine_occurred_timestamp(alert)) is not None
            and (
                checkpoint is None
                or ts > checkpoint
                or (ts == checkpoint and alert.incrowid > after_alert_id)
            )
        ]
        return filtered[:batch_size]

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

    def get_icre_alert_by_id(self, alert_uuid: str) -> "IcreAlert | None":
        from app.infrastructure.models.icre_alert import IcreAlert

        return self._session.scalar(select(IcreAlert).where(IcreAlert.id == alert_uuid))

    def to_domain_alert_from_icre(self, model: "IcreAlert") -> "DomainAlert | None":
        from app.domain.entities import Alert as DomainAlert

        if model.timestamp is None:
            return None
        numeric_alert_id = int(model.numeric_alert_id) if getattr(model, "numeric_alert_id", None) is not None else None
        if numeric_alert_id is None:
            # Legacy fallback for rows created before numeric ids were introduced.
            numeric_alert_id = abs(hash(model.id)) % (10**9)

        domain_alert = DomainAlert(
            alert_id=numeric_alert_id,
            site_code=model.site_code or "",
            occurred_at=model.timestamp,
            zone_name=model.zone_name,
            location_name=model.location_id,
            incident_type=model.event_type,
            incident_category=model.source_type,
            priority=model.severity,
        )
        try:
            domain_alert.source_type = model.source_type
            domain_alert.geo = {"lat": model.geo_lat, "lng": model.geo_lng} if model.geo_lat else None
        except AttributeError:
            pass
        return domain_alert

    def get_icre_alerts_by_ids(self, uuids: list[str]) -> list:
        from app.infrastructure.models.icre_alert import IcreAlert

        if not uuids:
            return []
        return list(self._session.scalars(select(IcreAlert).where(IcreAlert.id.in_(uuids))).all())

    def get_icre_alerts_by_numeric_ids(self, numeric_ids: list[int]) -> list:
        from app.infrastructure.models.icre_alert import IcreAlert

        if not numeric_ids:
            return []
        return list(self._session.scalars(select(IcreAlert).where(IcreAlert.numeric_alert_id.in_(numeric_ids))).all())
