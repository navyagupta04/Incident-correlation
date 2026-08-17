"""Application services for deterministic incident orchestration."""

from __future__ import annotations

import logging
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from uuid import NAMESPACE_URL, uuid5
from typing import Any

from sqlalchemy import select

from app.domain.entities import Alert as DomainAlert
from app.domain.entities import Incident as DomainIncident
from app.domain.services import THRESHOLD, compute_score, severity_label
from app.infrastructure.database.session import db_session_manager
from app.infrastructure.models.alert import Alert as AlertModel
from app.infrastructure.models.incident import IncidentAlertMap
from app.infrastructure.repositories.alert_repository import AlertRepository
from app.infrastructure.repositories.incident_repository import IncidentRepository
from app.ml.features import build_pair_features
from app.ml.inference import predict_same_incident_probability, use_ml_correlation

WINDOW_MINUTES = 360
CANDIDATE_WINDOW_MINUTES = 60
MAX_INCIDENT_TIME_GAP_MINUTES = 60
MODEL_THRESHOLD = 0.60
REVIEW_THRESHOLD = 0.60
MERGE_THRESHOLD = 0.93
_SEVERITY_PRIORITY = {"info": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}
_LOGGER = logging.getLogger(__name__)


@dataclass(slots=True)
class _ClusterState:
    site_code: str
    alerts: list[DomainAlert] = field(default_factory=list)
    alert_ids: list[int] = field(default_factory=list)
    start_time: datetime | None = None
    end_time: datetime | None = None

    @property
    def last_alert(self) -> DomainAlert:
        return self.alerts[-1]


def _combine_model_timestamp(model: AlertModel) -> datetime | None:
    return AlertRepository._combine_occurred_timestamp(model)


def _quarantine_details(model: AlertModel) -> str:
    site = (model.sicode or "").strip()
    return (
        f"site={site or '<empty>'}; "
        f"occurreddate={model.occurreddate}; "
        f"occuredtime={model.occuredtime}"
    )


def _alert_rejection_reason(model: AlertModel) -> str | None:
    if model.sicode is None or not model.sicode.strip():
        return "invalid site"

    if model.occurreddate is None:
        return "missing timestamp"

    raw_time = model.occuredtime
    if raw_time is not None:
        if not isinstance(raw_time, str):
            return "malformed data"
        try:
            time.fromisoformat(raw_time)
        except ValueError:
            return "malformed data"

    occurred_at = _combine_model_timestamp(model)
    if occurred_at is None:
        return "missing timestamp"
    return None


def to_domain_alert_with_reason(model: AlertModel) -> tuple[DomainAlert | None, str | None]:
    """Convert ORM alert model to domain entity or classify rejection reason."""
    rejection_reason = _alert_rejection_reason(model)
    if rejection_reason is not None:
        return None, rejection_reason

    occurred_at = _combine_model_timestamp(model)
    if occurred_at is None:
        return None, "missing timestamp"

    return (
        DomainAlert(
            alert_id=model.incrowid,
            site_code=model.sicode or "",
            occurred_at=occurred_at,
            zone_name=model.zname,
            location_name=model.lname,
            level_name=model.levelname,
            priority=model.priority,
            incident_type=model.incidenttypename,
            incident_category=model.incidentcatname,
        ),
        None,
    )


def to_domain_alert(model: AlertModel) -> DomainAlert | None:
    """Convert ORM alert model to domain entity."""
    converted, _reason = to_domain_alert_with_reason(model)
    return converted


def _recent_mapped_alerts_by_incident(
    incident_repo: IncidentRepository,
    incident_ids: list[str],
    *,
    limit_per_incident: int = 10,
) -> dict[str, list[AlertModel]]:
    """Return up to `limit_per_incident` most recent mapped alerts per incident."""
    if not incident_ids:
        return {}

    rows = incident_repo._session.execute(
        select(IncidentAlertMap.incident_id, AlertModel)
        .join(AlertModel, AlertModel.incrowid == IncidentAlertMap.alert_id)
        .where(IncidentAlertMap.incident_id.in_(incident_ids))
    ).all()

    by_incident: dict[str, list[tuple[datetime, AlertModel]]] = defaultdict(list)
    for incident_id, alert_model in rows:
        occurred_at = _combine_model_timestamp(alert_model)
        if occurred_at is None:
            continue
        by_incident[incident_id].append((occurred_at, alert_model))

    result: dict[str, list[AlertModel]] = {}
    for incident_id, dated_alerts in by_incident.items():
        dated_alerts.sort(key=lambda item: item[0], reverse=True)
        result[incident_id] = [alert for _ts, alert in dated_alerts[:limit_per_incident]]

    return result


def _incident_id_from_cluster(cluster: _ClusterState) -> str:
    seed_alert = cluster.alerts[0]
    semantic_key = f"{(seed_alert.incident_type or '').strip().lower()}|{(seed_alert.incident_category or '').strip().lower()}"
    seed = f"{cluster.site_code.strip().lower()}|{seed_alert.alert_id}|{semantic_key}"
    return str(uuid5(NAMESPACE_URL, seed))


def _cluster_severity(cluster: _ClusterState) -> str:
    best = "info"
    for alert in cluster.alerts:
        label = severity_label(alert)
        if _SEVERITY_PRIORITY[label] > _SEVERITY_PRIORITY[best]:
            best = label
    return best


def _cluster_explanation(cluster: _ClusterState) -> str:
    return (
        f"Deterministic cluster over {len(cluster.alert_ids)} alerts "
        f"within {WINDOW_MINUTES}m window at site {cluster.site_code}."
    )


def _cluster_to_incident(cluster: _ClusterState) -> DomainIncident:
    assert cluster.start_time is not None
    assert cluster.end_time is not None
    return DomainIncident(
        incident_id=_incident_id_from_cluster(cluster),
        site_code=cluster.site_code,
        start_time=cluster.start_time,
        end_time=cluster.end_time,
        severity=_cluster_severity(cluster),
        alert_ids=tuple(sorted(set(cluster.alert_ids))),
        explanation=_cluster_explanation(cluster),
    )


def _build_explanation(alert_a: Any, alert_b: Any, *, reason: str | None = None) -> dict[str, Any]:
    vector = build_pair_features(alert_a, alert_b)
    explanation: dict[str, Any] = {
        "same_site": bool(vector[2] >= 0.5),
        "same_zone": bool(vector[3] >= 0.5),
        "event_type_match": bool(vector[6] >= 0.5),
        "category_match": bool(vector[7] >= 0.5),
        "severity_difference": round(float(vector[8]), 4),
        "time_difference_minutes": round(float(vector[0]) / 60.0, 2),
    }
    if reason is not None:
        explanation["reason"] = reason
    return explanation


def cluster_alerts(alert_list: list[DomainAlert]) -> list[DomainIncident]:
    """Cluster alerts deterministically by site and time-bounded similarity."""
    if not alert_list:
        return []

    grouped: dict[str, list[DomainAlert]] = defaultdict(list)
    for alert in alert_list:
        grouped[alert.site_code.strip().lower()].append(alert)

    incidents: list[DomainIncident] = []
    window = timedelta(minutes=WINDOW_MINUTES)

    for site_key, site_alerts in grouped.items():
        site_alerts.sort(key=lambda item: item.occurred_at)

        active: deque[_ClusterState] = deque()
        completed: list[_ClusterState] = []

        for alert in site_alerts:
            while active and alert.occurred_at - (active[0].end_time or alert.occurred_at) > window:
                completed.append(active.popleft())

            best_cluster: _ClusterState | None = None
            best_score = 0.0
            for cluster in active:
                score_card = compute_score(cluster.last_alert, alert)
                score = float(score_card["score"])
                if score >= THRESHOLD and score > best_score:
                    best_score = score
                    best_cluster = cluster

            if best_cluster is None:
                active.append(
                    _ClusterState(
                        site_code=site_key,
                        alerts=[alert],
                        alert_ids=[alert.alert_id],
                        start_time=alert.occurred_at,
                        end_time=alert.occurred_at,
                    )
                )
                continue

            best_cluster.alerts.append(alert)
            best_cluster.alert_ids.append(alert.alert_id)
            best_cluster.end_time = max(best_cluster.end_time or alert.occurred_at, alert.occurred_at)

        completed.extend(list(active))
        incidents.extend(_cluster_to_incident(cluster) for cluster in completed)

    incidents.sort(key=lambda item: item.start_time)
    return incidents


def run_agent_for_alert(alert_id: int) -> dict[str, Any]:
    """Run deterministic incident decisioning for one alert id."""
    from app.core.config import get_settings as _get_settings
    model_threshold = _get_settings().model_threshold
    with db_session_manager.session_scope() as session:
        alert_repo = AlertRepository(session)
        incident_repo = IncidentRepository(session)

        pivot_model = alert_repo.get_alert_by_id(alert_id)
        if pivot_model is None:
            raise ValueError(f"Alert {alert_id} not found.")

        existing_for_pivot = incident_repo.get_incident_by_alert_id(alert_id)
        if existing_for_pivot is not None:
            return {
                "alert_id": alert_id,
                "incident_id": existing_for_pivot.id,
                "decision": "merge",
                "score": 1.0,
                "threshold": model_threshold,
                "explanation": _build_explanation(
                    pivot_model,
                    pivot_model,
                    reason="alert already mapped to an existing incident",
                ),
            }

        pivot, pivot_rejection = to_domain_alert_with_reason(pivot_model)
        if pivot is None:
            incident_repo.quarantine_alert(
                alert_id=alert_id,
                reason=pivot_rejection or "malformed data",
                details=_quarantine_details(pivot_model),
            )
            raise ValueError(f"Alert {alert_id} has incomplete timestamp/site values.")

        # Incremental correlation only considers existing same-site incidents
        # that are still "active" in the configured sliding window.
        candidates = incident_repo.list_active_incidents_for_site(
            site_code=pivot.site_code,
            pivot_time=pivot.occurred_at,
            window_minutes=CANDIDATE_WINDOW_MINUTES,
        )
        mapped_alerts_by_incident = _recent_mapped_alerts_by_incident(
            incident_repo,
            [incident.id for incident in candidates]
        )

        incident_scores: list[tuple[object, float, dict[str, Any] | None]] = []

        for candidate in candidates:
            time_gap = pivot.occurred_at - candidate.end_time
            if time_gap.total_seconds() > (MAX_INCIDENT_TIME_GAP_MINUTES * 60):
                _LOGGER.debug(
                    "Skipping incident %s for alert %s due to time gap %.1fs > %ss",
                    candidate.id,
                    alert_id,
                    time_gap.total_seconds(),
                    MAX_INCIDENT_TIME_GAP_MINUTES * 60,
                )
                continue

            mapped_alert_models = mapped_alerts_by_incident.get(candidate.id, [])
            if not mapped_alert_models:
                representative = DomainAlert(
                    alert_id=0,
                    site_code=candidate.site_code,
                    occurred_at=candidate.end_time,
                    priority=candidate.severity,
                    level_name=candidate.severity,
                )
                mapped_alerts: list[DomainAlert] = [representative]
            else:
                mapped_alerts = []
                for mapped_alert in mapped_alert_models:
                    representative, representative_rejection = to_domain_alert_with_reason(mapped_alert)
                    if representative is None:
                        incident_repo.quarantine_alert(
                            alert_id=mapped_alert.incrowid,
                            reason=representative_rejection or "malformed data",
                            details=_quarantine_details(mapped_alert),
                        )
                        continue
                    mapped_alerts.append(representative)

            if not mapped_alerts:
                continue

            incident_score = 0.0
            incident_explanation: dict[str, Any] | None = None
            used_fallback = False
            for representative in mapped_alerts:
                pair_explanation = _build_explanation(pivot, representative)
                if not (pair_explanation["same_site"] and pair_explanation["same_zone"]):
                    continue
                try:
                    if not use_ml_correlation():
                        raise RuntimeError("ML correlation disabled by USE_ML_CORRELATION.")
                    probability = float(predict_same_incident_probability(pivot, representative))
                except Exception as exc:
                    used_fallback = True
                    score_card = compute_score(pivot, representative)
                    probability = float(score_card["score"])
                    _LOGGER.warning(
                        "ML inference failed, using deterministic scoring | alert_id=%s incident_id=%s error=%s",
                        alert_id,
                        candidate.id,
                        str(exc),
                    )

                if probability > incident_score:
                    incident_score = probability
                    incident_explanation = pair_explanation
                if probability > 0.95:
                    break

            _LOGGER.debug(
                "Candidate detail | alert_id=%s incident_id=%s representatives=%s scores=%s",
                alert_id,
                candidate.id,
                len(mapped_alerts),
                [round(score, 4) for candidate_item, score, _explanation in incident_scores if candidate_item is not None],
            )
            _LOGGER.info(
                "Pivot alert %s vs incident %s max_probability=%.3f",
                pivot.alert_id,
                candidate.id,
                incident_score,
            )
            _LOGGER.debug(
                "Incident scoring details | alert_id=%s incident_id=%s threshold=%.2f fallback=%s comparisons=%s",
                alert_id,
                candidate.id,
                model_threshold,
                used_fallback,
                len(mapped_alerts),
            )
            incident_scores.append((candidate, incident_score, incident_explanation))

        best_explanation: dict[str, Any] | None = None
        if incident_scores:
            best_incident, best_score, best_explanation = min(
                incident_scores,
                key=lambda item: (-item[1], item[0].id),
            )

            _LOGGER.info(
                "Selected incident %s with probability %.4f | alert_id=%s candidates=%s",
                best_incident.id,
                best_score,
                alert_id,
                len(incident_scores),
            )

            # Per-source merge threshold adjustment
            _SOURCE_MERGE_THRESHOLDS = {
                "access": _get_settings().merge_threshold_access,
                "cctv": 0.91,
                "sensor": 0.90,
            }
            pivot_source = getattr(pivot, "incident_category", "").strip().lower()
            effective_merge_threshold = _SOURCE_MERGE_THRESHOLDS.get(pivot_source, MERGE_THRESHOLD)

            if best_score >= effective_merge_threshold:
                merged_start = min(pivot.occurred_at, best_incident.start_time)
                merged_end = max(pivot.occurred_at, best_incident.end_time)
                merged_severity = max(
                    [severity_label(pivot), best_incident.severity],
                    key=lambda label: _SEVERITY_PRIORITY.get(label, 0),
                )

                explanation = (
                    f"Merged by probabilistic agent using score {best_score:.4f} "
                    f"for alert {alert_id}."
                )

                incident_repo.upsert_incident_with_alerts(
                    incident_id=best_incident.id,
                    site_code=best_incident.site_code,
                    start_time=merged_start,
                    end_time=merged_end,
                    severity=merged_severity,
                    explanation=explanation,
                    alert_ids=[alert_id],
                )
                return {
                    "alert_id": alert_id,
                    "incident_id": best_incident.id,
                    "decision": "merge",
                    "score": round(best_score, 4),
                    "threshold": model_threshold,
                    "explanation": best_explanation
                    or _build_explanation(
                        pivot,
                        pivot,
                        reason="merged into best candidate incident",
                    ),
                }
            elif best_score >= REVIEW_THRESHOLD:
                incident_repo.add_to_review_queue(
                    alert_id=alert_id,
                    candidate_incident_id=best_incident.id if best_incident else None,
                    score=best_score,
                    explanation=best_explanation,
                )
                return {
                    "alert_id": alert_id,
                    "incident_id": best_incident.id if best_incident else "",
                    "decision": "review",
                    "score": round(best_score, 4),
                    "threshold": model_threshold,
                    "explanation": best_explanation or {},
                }

        # No active incident matched: create a new deterministic incident.
        single_cluster = _ClusterState(
            site_code=pivot.site_code.strip().lower(),
            alerts=[pivot],
            alert_ids=[pivot.alert_id],
            start_time=pivot.occurred_at,
            end_time=pivot.occurred_at,
        )
        incident = _cluster_to_incident(single_cluster)
        incident_repo.upsert_incident_with_alerts(
            incident_id=incident.incident_id,
            site_code=incident.site_code,
            start_time=incident.start_time,
            end_time=incident.end_time,
            severity=incident.severity,
            explanation=f"Created new incident by deterministic agent for alert {alert_id}.",
            alert_ids=list(incident.alert_ids),
        )
        return {
            "alert_id": alert_id,
            "incident_id": incident.incident_id,
            "decision": "create",
            "score": 0.0,
            "threshold": model_threshold,
            "explanation": (
                dict(best_explanation, reason="best candidate below threshold")
                if best_explanation is not None
                else _build_explanation(
                    pivot,
                    pivot,
                    reason="no eligible candidate incident for merge",
                )
            ),
        }
