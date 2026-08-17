"""FastAPI route definitions for ICRE.

This module should contain request/response handling only.
Business orchestration belongs in app.application.
"""

import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_db_session
from app.api.schemas import (
    AlertResponse,
    HealthCheckResponse,
    IncidentResponse,
    IncidentSummaryResponse,
    IncidentTimelineAlert,
    IncidentTimelineResponse,
    ProcessAlertRequest,
    ProcessAlertResponse,
    ReviewQueueResponse,
    ReviewResolveRequest,
    ReviewQueueItem,
    TopIncidentSummary,
)
from app.application.services import run_agent_for_alert
from app.infrastructure.models.alert import Alert
from app.infrastructure.models.icre_alert import IcreAlert
from app.infrastructure.models.incident import Incident
from app.infrastructure.models.review_queue import ReviewQueueItem as ReviewQueueItemModel
from app.infrastructure.repositories.alert_repository import AlertRepository
from app.infrastructure.repositories.incident_repository import IncidentRepository

api_router = APIRouter()


@api_router.get("/health", response_model=HealthCheckResponse, tags=["system"])
def health_check() -> HealthCheckResponse:
    """Liveness endpoint for smoke checks and orchestration probes."""
    return HealthCheckResponse(status="ok", service="icre-backend")


def _to_incident_response(incident: Incident) -> IncidentResponse:
    return IncidentResponse(
        id=incident.id,
        site_code=incident.site_code,
        start_time=incident.start_time,
        end_time=incident.end_time,
        severity=incident.severity,
        explanation=incident.explanation,
        created_at=incident.created_at,
    )


def _to_alert_response(alert: Alert) -> AlertResponse:
    return AlertResponse(
        alert_id=alert.incrowid,
        site_code=alert.sicode,
        zone_name=alert.zname,
        location_name=alert.lname,
        level_name=alert.levelname,
        priority=alert.priority,
        incident_type=alert.incidenttypename,
        incident_category=alert.incidentcatname,
        occurred_date=alert.occurreddate,
        occurred_time=alert.occuredtime,
        reported_time=alert.reportedtime,
        last_updated_time=alert.lastupdatedtime,
        source_type="LEGACY",
    )


def _to_icre_alert_response(alert: IcreAlert) -> AlertResponse:
    return AlertResponse(
        alert_id=int(alert.numeric_alert_id),
        site_code=alert.site_code,
        zone_name=alert.zone_name,
        location_name=alert.location_id,
        priority=alert.severity,
        incident_type=alert.event_type,
        incident_category=alert.source_type,
        occurred_date=alert.timestamp,
        source_type=alert.source_type,
        device_id=alert.device_id,
        geo_lat=alert.geo_lat,
        geo_lng=alert.geo_lng,
    )


@api_router.get("/incidents", response_model=list[IncidentResponse], tags=["incidents"])
def list_incidents(db: Session = Depends(get_db_session)) -> list[IncidentResponse]:
    """List all derived incidents."""
    incident_repo = IncidentRepository(db)
    incidents = incident_repo.list_incidents()
    return [_to_incident_response(incident) for incident in incidents]


@api_router.get("/incidents/summary", response_model=IncidentSummaryResponse, tags=["incidents"])
def incidents_summary(db: Session = Depends(get_db_session)) -> IncidentSummaryResponse:
    """Return aggregate correlation summary metrics for demo dashboards."""
    incident_repo = IncidentRepository(db)
    alert_repo = AlertRepository(db)

    total_alerts_processed = alert_repo.count_valid_alerts()
    total_incidents = incident_repo.count_incidents()
    alerts_merged = max(0, total_alerts_processed - total_incidents)
    reduction_rate = (
        1.0 - (total_incidents / total_alerts_processed)
        if total_alerts_processed > 0
        else 0.0
    )
    top_incidents_rows = incident_repo.list_top_incidents_by_alert_count(limit=10)
    source_type_breakdown = incident_repo.get_source_type_breakdown()

    return IncidentSummaryResponse(
        total_alerts_processed=total_alerts_processed,
        total_incidents=total_incidents,
        alerts_merged=alerts_merged,
        reduction_rate=round(float(reduction_rate), 4),
        top_incidents=[TopIncidentSummary(**row) for row in top_incidents_rows],
        source_type_breakdown=source_type_breakdown,
    )


@api_router.get("/incidents/source-breakdown", tags=["incidents"])
def incidents_source_breakdown(db: Session = Depends(get_db_session)) -> dict[str, int]:
    """Return counts of alerts grouped by source_type from icre.alerts."""
    incident_repo = IncidentRepository(db)
    return incident_repo.get_source_type_breakdown()


@api_router.get("/incidents/{incident_id}", response_model=IncidentResponse, tags=["incidents"])
def get_incident(incident_id: str, db: Session = Depends(get_db_session)) -> IncidentResponse:
    """Get one incident by id."""
    incident_repo = IncidentRepository(db)
    incident = incident_repo.get_incident(incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail=f"Incident {incident_id} not found.")
    return _to_incident_response(incident)


@api_router.get("/incidents/{incident_id}/alerts", response_model=list[AlertResponse], tags=["incidents"])
def list_incident_alerts(incident_id: str, db: Session = Depends(get_db_session)) -> list[AlertResponse]:
    """List alerts mapped to an incident."""
    incident_repo = IncidentRepository(db)
    alert_repo = AlertRepository(db)
    incident = incident_repo.get_incident(incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail=f"Incident {incident_id} not found.")
    alert_ids = incident_repo.list_alert_ids_for_incident(incident_id)
    legacy_alerts = alert_repo.get_alerts_by_ids(alert_ids)
    icre_alerts = alert_repo.get_icre_alerts_by_numeric_ids(alert_ids)

    merged: list[AlertResponse] = []
    merged.extend(_to_alert_response(alert) for alert in legacy_alerts)
    merged.extend(_to_icre_alert_response(alert) for alert in icre_alerts)
    return merged


@api_router.get("/incidents/{incident_id}/timeline", response_model=IncidentTimelineResponse, tags=["incidents"])
def get_incident_timeline(incident_id: str, db: Session = Depends(get_db_session)) -> IncidentTimelineResponse:
    """Return chronological alert timeline for an incident."""
    incident_repo = IncidentRepository(db)
    alert_repo = AlertRepository(db)

    incident = incident_repo.get_incident(incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail=f"Incident {incident_id} not found.")

    alert_ids = incident_repo.list_alert_ids_for_incident(incident_id)
    alerts = alert_repo.get_alerts_by_ids(alert_ids)

    timeline_alerts: list[IncidentTimelineAlert] = []
    for alert in alerts:
        occurred_at = alert_repo._combine_occurred_timestamp(alert)
        if occurred_at is None:
            continue
        timeline_alerts.append(
            IncidentTimelineAlert(
                alert_id=alert.incrowid,
                timestamp=occurred_at,
                incident_type=alert.incidenttypename,
                incident_category=alert.incidentcatname,
                site_code=alert.sicode,
                zone_name=alert.zname,
            )
        )

    timeline_alerts.sort(key=lambda item: (item.timestamp, item.alert_id))
    return IncidentTimelineResponse(
        incident_id=incident.id,
        site_code=incident.site_code,
        start_time=incident.start_time,
        end_time=incident.end_time,
        alerts=timeline_alerts,
    )


@api_router.get("/alerts/{alert_id}", response_model=AlertResponse, tags=["alerts"])
def get_alert(alert_id: int, db: Session = Depends(get_db_session)) -> AlertResponse:
    """Get one source alert by id."""
    alert_repo = AlertRepository(db)
    alert = alert_repo.get_alert_by_id(alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail=f"Alert {alert_id} not found.")
    return _to_alert_response(alert)


@api_router.post("/alerts/process", response_model=ProcessAlertResponse, tags=["alerts"])
def process_alert(request: ProcessAlertRequest) -> ProcessAlertResponse:
    """Process one alert through the correlation agent."""
    try:
        result = run_agent_for_alert(request.alert_id)
    except ValueError as exc:
        message = str(exc)
        status_code = 404 if "not found" in message.lower() else 400
        raise HTTPException(status_code=status_code, detail=message) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return ProcessAlertResponse(**result)


@api_router.get("/review-queue", response_model=ReviewQueueResponse, tags=["review"])
def get_review_queue(status: str = "PENDING", db: Session = Depends(get_db_session)) -> ReviewQueueResponse:
    """List review queue items by status."""
    incident_repo = IncidentRepository(db)
    rows = incident_repo.list_review_queue(status=status)
    items: list[ReviewQueueItem] = []
    for row in rows:
        parsed_explanation = None
        if row.explanation:
            try:
                parsed_explanation = json.loads(row.explanation)
            except json.JSONDecodeError:
                parsed_explanation = {"raw": row.explanation}
        items.append(
            ReviewQueueItem(
                id=row.id,
                alert_id=row.alert_id,
                candidate_incident_id=row.candidate_incident_id or "",
                score=float(row.score),
                explanation=parsed_explanation,
                status=row.status,
                created_at=row.created_at,
            )
        )
    return ReviewQueueResponse(items=items, total=len(items))


@api_router.patch("/review-queue/{item_id}/resolve", tags=["review"])
def resolve_review_queue_item(
    item_id: int,
    request: ReviewResolveRequest,
    db: Session = Depends(get_db_session),
) -> dict[str, object]:
    """Resolve a review queue item by merge or create_new action."""
    incident_repo = IncidentRepository(db)
    success = incident_repo.resolve_review_item(
        item_id=item_id,
        action=request.action,
        operator_id=request.operator_id,
    )
    if not success:
        raise HTTPException(status_code=404, detail=f"Review queue item {item_id} could not be resolved.")

    refreshed = incident_repo._session.scalar(
        select(ReviewQueueItemModel).where(ReviewQueueItemModel.id == item_id).limit(1)
    )
    incident_id = refreshed.candidate_incident_id if refreshed is not None else None
    return {
        "success": True,
        "action": request.action,
        "incident_id": incident_id,
    }
