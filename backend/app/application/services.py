"""Application services for deterministic incident orchestration."""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import NAMESPACE_URL, uuid5

from app.domain.entities import Alert as DomainAlert
from app.domain.entities import Incident as DomainIncident
from app.domain.services import THRESHOLD, compute_score, severity_label
from app.infrastructure.database.session import db_session_manager
from app.infrastructure.models.alert import Alert as AlertModel
from app.infrastructure.repositories.alert_repository import AlertRepository
from app.infrastructure.repositories.incident_repository import IncidentRepository

WINDOW_MINUTES = 10
_SEVERITY_PRIORITY = {"info": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}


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


def to_domain_alert(model: AlertModel) -> DomainAlert | None:
    """Convert ORM alert model to domain entity."""
    occurred_at = _combine_model_timestamp(model)
    if occurred_at is None or model.sicode is None:
        return None

    return DomainAlert(
        alert_id=model.incrowid,
        site_code=model.sicode,
        occurred_at=occurred_at,
        zone_name=model.zname,
        location_name=model.lname,
        level_name=model.levelname,
        priority=model.priority,
        incident_type=model.incidenttypename,
        incident_category=model.incidentcatname,
    )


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


def run_agent_for_alert(alert_id: int) -> dict[str, str | float | int | bool]:
    """Run deterministic incident decisioning for one alert id."""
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
                "threshold": THRESHOLD,
            }

        pivot = to_domain_alert(pivot_model)
        if pivot is None:
            raise ValueError(f"Alert {alert_id} has incomplete timestamp/site values.")

        # Incremental correlation only considers existing same-site incidents
        # that are still "active" in the configured sliding window.
        candidates = incident_repo.list_active_incidents_for_site(
            site_code=pivot.site_code,
            pivot_time=pivot.occurred_at,
            window_minutes=WINDOW_MINUTES,
        )
        representative_alerts = incident_repo.get_latest_mapped_alerts_by_incident(
            [incident.id for incident in candidates]
        )

        matched_incidents: list[tuple[object, float]] = []

        for candidate in candidates:
            mapped_alert = representative_alerts.get(candidate.id)
            # Use most recent mapped alert as incident representative when
            # available; otherwise fall back to incident end_time/severity.
            if mapped_alert is not None:
                representative = to_domain_alert(mapped_alert)
            else:
                representative = DomainAlert(
                    alert_id=0,
                    site_code=candidate.site_code,
                    occurred_at=candidate.end_time,
                    priority=candidate.severity,
                    level_name=candidate.severity,
                )
            if representative is None:
                continue

            score_card = compute_score(pivot, representative)
            score = float(score_card["score"])
            if score >= THRESHOLD:
                matched_incidents.append((candidate, score))

        if matched_incidents:
            # Deterministic primary: highest score, then lexical incident id.
            primary_incident, primary_score = min(
                matched_incidents,
                key=lambda item: (-item[1], item[0].id),
            )
            secondary_ids = [incident.id for incident, _ in matched_incidents if incident.id != primary_incident.id]

            if secondary_ids:
                incident_repo.consolidate_into_primary_incident(
                    primary_incident_id=primary_incident.id,
                    secondary_incident_ids=secondary_ids,
                )

            merged_start = min(
                [pivot.occurred_at] + [incident.start_time for incident, _ in matched_incidents]
            )
            merged_end = max(
                [pivot.occurred_at] + [incident.end_time for incident, _ in matched_incidents]
            )
            merged_severity = max(
                [severity_label(pivot)] + [incident.severity for incident, _ in matched_incidents],
                key=lambda label: _SEVERITY_PRIORITY.get(label, 0),
            )

            explanation = (
                f"Merged by deterministic agent using score {primary_score:.4f} "
                f"for alert {alert_id}."
            )
            decision = "merge"
            if secondary_ids:
                explanation = (
                    f"Consolidated {1 + len(secondary_ids)} incidents by deterministic agent; "
                    f"primary score {primary_score:.4f} for alert {alert_id}."
                )
                decision = "consolidate"

            incident_repo.upsert_incident_with_alerts(
                incident_id=primary_incident.id,
                site_code=primary_incident.site_code,
                start_time=merged_start,
                end_time=merged_end,
                severity=merged_severity,
                explanation=explanation,
                alert_ids=[alert_id],
            )
            return {
                "alert_id": alert_id,
                "incident_id": primary_incident.id,
                "decision": decision,
                "score": round(primary_score, 4),
                "threshold": THRESHOLD,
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
            "threshold": THRESHOLD,
        }
