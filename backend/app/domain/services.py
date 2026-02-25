"""Deterministic domain scoring services for incident correlation."""

from __future__ import annotations

import math
from collections.abc import Sequence

from app.domain.entities import Alert

THRESHOLD = 0.75
TEMPORAL_HALF_LIFE_SECONDS = 300.0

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


def _norm(value: str | None) -> str:
    return (value or "").strip().lower()


def _field_match_score(left: str | None, right: str | None, weight: float) -> float:
    lval = _norm(left)
    rval = _norm(right)
    if not lval and not rval:
        return weight * 0.5
    if lval and rval and lval == rval:
        return weight
    return 0.0


def _severity_value(alert: Alert) -> float:
    candidates: Sequence[str] = (_norm(alert.priority), _norm(alert.level_name))
    for candidate in candidates:
        if candidate in _SEVERITY_ORDER:
            return _SEVERITY_ORDER[candidate]
    for candidate in candidates:
        for token, numeric in _SEVERITY_ORDER.items():
            if token in candidate:
                return numeric
    return 0.5


def severity_label(alert: Alert) -> str:
    value = _severity_value(alert)
    if value >= 0.925:
        return "critical"
    if value >= 0.725:
        return "high"
    if value >= 0.45:
        return "medium"
    if value >= 0.2:
        return "low"
    return "info"


def temporal_similarity(alert_a: Alert, alert_b: Alert) -> float:
    """Exponential decay by absolute timestamp delta."""

    delta_seconds = abs((alert_a.occurred_at - alert_b.occurred_at).total_seconds())
    if delta_seconds <= 0:
        return 1.0

    decay = math.log(2) / TEMPORAL_HALF_LIFE_SECONDS
    return math.exp(-decay * delta_seconds)


def spatial_similarity(alert_a: Alert, alert_b: Alert) -> float:
    """Composite score using site, zone, and location match confidence."""

    if _norm(alert_a.site_code) != _norm(alert_b.site_code):
        return 0.0

    score = 0.4
    score += _field_match_score(alert_a.zone_name, alert_b.zone_name, 0.35)
    score += _field_match_score(alert_a.location_name, alert_b.location_name, 0.25)
    return min(1.0, score)


def semantic_similarity(alert_a: Alert, alert_b: Alert) -> float:
    """Semantic alignment from incident type and category values."""

    score = 0.0
    score += _field_match_score(alert_a.incident_type, alert_b.incident_type, 0.6)
    score += _field_match_score(alert_a.incident_category, alert_b.incident_category, 0.4)
    return min(1.0, score)


def severity_similarity(alert_a: Alert, alert_b: Alert) -> float:
    """Normalized similarity based on inferred numeric severity distance."""

    left = _severity_value(alert_a)
    right = _severity_value(alert_b)
    return max(0.0, 1.0 - abs(left - right))


def certainty_score(alert_a: Alert, alert_b: Alert) -> float:
    """Deterministic confidence score from field completeness and consistency."""

    important_fields = (
        alert_a.site_code,
        alert_a.zone_name,
        alert_a.location_name,
        alert_a.incident_type,
        alert_a.incident_category,
        alert_a.priority,
        alert_b.site_code,
        alert_b.zone_name,
        alert_b.location_name,
        alert_b.incident_type,
        alert_b.incident_category,
        alert_b.priority,
    )
    populated = sum(1 for value in important_fields if _norm(value))
    completeness = populated / len(important_fields)

    consistency_parts = (
        1.0 if _norm(alert_a.site_code) == _norm(alert_b.site_code) else 0.0,
        1.0 if _norm(alert_a.incident_type) == _norm(alert_b.incident_type) else 0.0,
        1.0 if _norm(alert_a.incident_category) == _norm(alert_b.incident_category) else 0.0,
    )
    consistency = sum(consistency_parts) / len(consistency_parts)

    return (completeness * 0.6) + (consistency * 0.4)


def compute_score(alert_a: Alert, alert_b: Alert) -> dict[str, float | bool]:
    """Return deterministic weighted score and component breakdown."""

    temporal = temporal_similarity(alert_a, alert_b)
    spatial = spatial_similarity(alert_a, alert_b)
    semantic = semantic_similarity(alert_a, alert_b)
    severity = severity_similarity(alert_a, alert_b)
    certainty = certainty_score(alert_a, alert_b)

    final_score = (
        (temporal * 0.30)
        + (spatial * 0.25)
        + (semantic * 0.20)
        + (severity * 0.15)
        + (certainty * 0.10)
    )

    return {
        "temporal": round(temporal, 4),
        "spatial": round(spatial, 4),
        "semantic": round(semantic, 4),
        "severity": round(severity, 4),
        "certainty": round(certainty, 4),
        "score": round(final_score, 4),
        "threshold": THRESHOLD,
        "is_match": final_score >= THRESHOLD,
    }
