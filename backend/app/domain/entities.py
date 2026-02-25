"""Domain entities for deterministic incident correlation."""

from dataclasses import dataclass, field
from datetime import datetime


@dataclass(slots=True)
class Alert:
    """Framework-agnostic alert entity mapped from immutable ledger rows."""

    alert_id: int
    site_code: str
    occurred_at: datetime
    zone_name: str | None = None
    location_name: str | None = None
    level_name: str | None = None
    priority: str | None = None
    incident_type: str | None = None
    incident_category: str | None = None


@dataclass(slots=True)
class Incident:
    """Deterministic incident aggregate produced from clustered alerts."""

    incident_id: str
    site_code: str
    start_time: datetime
    end_time: datetime
    severity: str
    alert_ids: tuple[int, ...] = field(default_factory=tuple)
    explanation: str | None = None
