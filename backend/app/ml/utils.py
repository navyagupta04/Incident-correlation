"""Utility helpers for ML data conversion."""

from __future__ import annotations

from typing import Any


def alert_to_dict(alert: Any) -> dict[str, Any]:
    """Convert an Alert-like ORM object into a plain dictionary."""

    return {
        "incrowid": alert.incrowid,
        "sicode": alert.sicode,
        "zname": alert.zname,
        "lname": alert.lname,
        "levelname": alert.levelname,
        "priority": alert.priority,
        "incidenttypename": alert.incidenttypename,
        "incidentcatname": alert.incidentcatname,
        "occurreddate": alert.occurreddate,
        "occuredtime": alert.occuredtime,
    }
