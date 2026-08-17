"""Feature engineering for alert-pair correlation models."""

from __future__ import annotations

import math
from difflib import SequenceMatcher
from datetime import date, datetime, time
from typing import Any

FEATURE_NAMES: tuple[str, ...] = (
    "time_diff_seconds",
    "hour_difference",
    "same_site",
    "same_zone",
    "location_similarity",
    "same_level",
    "event_type_match",
    "category_match",
    "severity_diff",
    "distance_m",
    "within_5min_flag",
    "same_source_type",
    "event_severity_numeric",
)

_SEVERITY_ORDER = {
    "critical": 1.0,
    "sev1": 1.0,
    "p1": 1.0,
    "high": 0.85,
    "sev2": 0.85,
    "p2": 0.85,
    "medium": 0.6,
    "moderate": 0.6,
    "sev3": 0.6,
    "p3": 0.6,
    "low": 0.3,
    "sev4": 0.3,
    "p4": 0.3,
    "info": 0.1,
    "informational": 0.1,
    "sev5": 0.1,
    "p5": 0.1,
}


def _norm(value: Any) -> str:
    return str(value or "").strip().lower()


def _get_attr(alert: Any, *names: str) -> Any:
    for name in names:
        if isinstance(alert, dict):
            value = alert.get(name)
        else:
            value = getattr(alert, name, None)
        if value is not None:
            return value
    return None


def _resolve_timestamp(alert: Any) -> datetime | None:
    occurred_at = _get_attr(alert, "occurred_at")
    if isinstance(occurred_at, datetime):
        return occurred_at

    occurred_date = _get_attr(alert, "occurreddate")
    occurred_time = _get_attr(alert, "occuredtime")

    if occurred_date is None:
        return None

    if isinstance(occurred_date, datetime):
        date_part = occurred_date.date()
    elif isinstance(occurred_date, date):
        date_part = occurred_date
    else:
        return None

    time_part = occurred_time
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


def _severity_value(alert: Any) -> float:
    priority = _norm(_get_attr(alert, "priority"))
    level = _norm(_get_attr(alert, "level_name", "levelname"))
    for candidate in (priority, level):
        if candidate in _SEVERITY_ORDER:
            return _SEVERITY_ORDER[candidate]
    for candidate in (priority, level):
        for token, value in _SEVERITY_ORDER.items():
            if token in candidate:
                return value
    return 0.5


def _eq(alert_a: Any, alert_b: Any, *field_names: str) -> float:
    left = _norm(_get_attr(alert_a, *field_names))
    right = _norm(_get_attr(alert_b, *field_names))
    return 1.0 if left and right and left == right else 0.0


def _location_similarity(a: str | None, b: str | None) -> float:
    if not a or not b:
        return 0.0
    a = str(a).strip().lower()
    b = str(b).strip().lower()
    return SequenceMatcher(None, a, b).ratio()


def build_pair_features(alert_a: Any, alert_b: Any) -> list[float]:
    """Build ordered feature vector for an alert pair."""

    ts_a = _resolve_timestamp(alert_a)
    ts_b = _resolve_timestamp(alert_b)
    time_diff_seconds = abs((ts_a - ts_b).total_seconds()) if ts_a and ts_b else 0.0
    hour_difference = abs(ts_a.hour - ts_b.hour) if ts_a and ts_b else 0.0

    same_site = _eq(alert_a, alert_b, "site_code", "sicode")
    same_zone = _eq(alert_a, alert_b, "zone_name", "zname")
    location_a = _get_attr(alert_a, "location_name", "lname")
    location_b = _get_attr(alert_b, "location_name", "lname")
    location_similarity = _location_similarity(location_a, location_b)
    same_level = _eq(alert_a, alert_b, "level_name", "levelname")
    event_type_match = _eq(alert_a, alert_b, "incident_type", "incidenttypename")
    category_match = _eq(alert_a, alert_b, "incident_category", "incidentcatname")
    severity_diff = abs(_severity_value(alert_a) - _severity_value(alert_b))

    geo_a = _get_attr(alert_a, "geo")
    geo_b = _get_attr(alert_b, "geo")
    lat_a = geo_a.get("lat") if isinstance(geo_a, dict) else _get_attr(alert_a, "geo_lat")
    lng_a = geo_a.get("lng") if isinstance(geo_a, dict) else _get_attr(alert_a, "geo_lng")
    lat_b = geo_b.get("lat") if isinstance(geo_b, dict) else _get_attr(alert_b, "geo_lat")
    lng_b = geo_b.get("lng") if isinstance(geo_b, dict) else _get_attr(alert_b, "geo_lng")
    try:
        lat1 = float(lat_a)
        lon1 = float(lng_a)
        lat2 = float(lat_b)
        lon2 = float(lng_b)
        r = 6371000.0
        phi1 = math.radians(lat1)
        phi2 = math.radians(lat2)
        dphi = math.radians(lat2 - lat1)
        dlambda = math.radians(lon2 - lon1)
        hav = (math.sin(dphi / 2.0) ** 2) + (math.cos(phi1) * math.cos(phi2) * (math.sin(dlambda / 2.0) ** 2))
        distance_m = 2.0 * r * math.atan2(math.sqrt(hav), math.sqrt(1.0 - hav))
    except (TypeError, ValueError):
        distance_m = 0.0

    within_5min_flag = 1.0 if time_diff_seconds <= 300 else 0.0

    left_source = str(_get_attr(alert_a, "source_type") or "").strip().lower()
    right_source = str(_get_attr(alert_b, "source_type") or "").strip().lower()
    same_source_type = 1.0 if left_source and right_source and left_source == right_source else 0.0

    sev_value = str(_get_attr(alert_a, "severity") or _get_attr(alert_a, "priority") or "").strip().upper()
    severity_numeric_map = {
        "CRITICAL": 4.0,
        "HIGH": 3.0,
        "MEDIUM": 2.0,
        "LOW": 1.0,
    }
    event_severity_numeric = float(severity_numeric_map.get(sev_value, 0.0))

    return [
        float(time_diff_seconds),
        float(hour_difference),
        float(same_site),
        float(same_zone),
        float(location_similarity),
        float(same_level),
        float(event_type_match),
        float(category_match),
        float(severity_diff),
        float(distance_m),
        float(within_5min_flag),
        float(same_source_type),
        float(event_severity_numeric),
    ]
