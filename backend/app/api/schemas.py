"""API schema definitions.

These models represent external request/response contracts and should stay
stable compared to internal domain entities.
"""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field


class HealthCheckResponse(BaseModel):
    """Response contract for the service liveness endpoint."""

    status: str = Field(description="Service health status.")
    service: str = Field(description="Logical service identifier.")


class CorrelationRequest(BaseModel):
    """Placeholder request model for future incident correlation APIs.

    Correlation logic is intentionally not implemented in this scaffold.
    """

    incident_id: str = Field(description="Unique incident identifier.")


class IncidentResponse(BaseModel):
    """Public incident response model."""

    id: str = Field(description="Incident identifier.")
    site_code: str = Field(description="Site code associated with the incident.")
    start_time: datetime = Field(description="Incident start timestamp.")
    end_time: datetime = Field(description="Incident end timestamp.")
    severity: str = Field(description="Incident severity label.")
    explanation: str | None = Field(default=None, description="Human-readable incident explanation.")
    created_at: datetime = Field(description="Incident creation timestamp.")


class TopIncidentSummary(BaseModel):
    """Top incident item for summary view."""

    incident_id: str = Field(description="Incident identifier.")
    site_code: str = Field(description="Site code associated with the incident.")
    alerts_count: int = Field(description="Number of alerts mapped to this incident.")
    start_time: datetime = Field(description="Incident start timestamp.")
    end_time: datetime = Field(description="Incident end timestamp.")


class IncidentSummaryResponse(BaseModel):
    """Aggregate incident correlation summary for demo usage."""

    total_alerts_processed: int = Field(description="Total valid alerts considered by the system.")
    total_incidents: int = Field(description="Total derived incidents.")
    alerts_merged: int = Field(description="Number of alerts merged into existing incidents.")
    reduction_rate: float = Field(description="Correlation reduction rate.")
    top_incidents: list[TopIncidentSummary] = Field(description="Top 10 incidents by mapped alert count.")
    source_type_breakdown: dict[str, int] | None = Field(default=None, description="Alert source type counts.")


class IncidentTimelineAlert(BaseModel):
    """Alert item for incident timeline visualization."""

    alert_id: int = Field(description="Source alert identifier.")
    timestamp: datetime = Field(description="Resolved alert timestamp.")
    incident_type: str | None = Field(default=None, description="Incident type.")
    incident_category: str | None = Field(default=None, description="Incident category.")
    site_code: str | None = Field(default=None, description="Site code.")
    zone_name: str | None = Field(default=None, description="Zone name.")


class IncidentTimelineResponse(BaseModel):
    """Incident timeline response for demo visualization."""

    incident_id: str = Field(description="Incident identifier.")
    site_code: str = Field(description="Incident site code.")
    start_time: datetime = Field(description="Incident start timestamp.")
    end_time: datetime = Field(description="Incident end timestamp.")
    alerts: list[IncidentTimelineAlert] = Field(description="Chronological alert timeline.")


class AlertResponse(BaseModel):
    """Public alert response model."""

    alert_id: int = Field(description="Source alert identifier.")
    site_code: str | None = Field(default=None, description="Site code of the alert.")
    zone_name: str | None = Field(default=None, description="Zone name.")
    location_name: str | None = Field(default=None, description="Location name.")
    level_name: str | None = Field(default=None, description="Level name.")
    priority: str | None = Field(default=None, description="Priority value.")
    incident_type: str | None = Field(default=None, description="Incident type.")
    incident_category: str | None = Field(default=None, description="Incident category.")
    occurred_date: date | datetime | None = Field(default=None, description="Occurred date from source.")
    occurred_time: str | None = Field(default=None, description="Occurred time from source.")
    reported_time: str | None = Field(default=None, description="Reported time from source.")
    last_updated_time: str | None = Field(default=None, description="Last updated time from source.")
    source_type: str | None = Field(default=None, description="Source type (CCTV/SENSOR/ACCESS/LEGACY).")
    device_id: str | None = Field(default=None, description="Device identifier.")
    merge_score: float | None = Field(default=None, description="Merge score for the alert if available.")
    geo_lat: float | None = Field(default=None, description="Latitude coordinate.")
    geo_lng: float | None = Field(default=None, description="Longitude coordinate.")


class ReviewQueueItem(BaseModel):
    id: int
    alert_id: str
    candidate_incident_id: str
    score: float
    explanation: dict | None
    status: str
    created_at: datetime


class ReviewQueueResponse(BaseModel):
    items: list[ReviewQueueItem]
    total: int


class ReviewResolveRequest(BaseModel):
    action: Literal["merge", "create_new"]
    operator_id: str | None = None


class ProcessAlertRequest(BaseModel):
    """Request payload to process a single alert through the correlation agent."""

    alert_id: int = Field(description="Source alert identifier to process.")


class ProcessAlertExplanation(BaseModel):
    """Structured explanation for merge/create decisioning."""

    same_site: bool | None = Field(default=None, description="Whether compared alerts belong to the same site.")
    same_zone: bool | None = Field(default=None, description="Whether compared alerts belong to the same zone.")
    event_type_match: bool | None = Field(default=None, description="Whether incident types match.")
    category_match: bool | None = Field(default=None, description="Whether incident categories match.")
    severity_difference: float | None = Field(default=None, description="Absolute severity delta between alerts.")
    time_difference_minutes: float | None = Field(default=None, description="Absolute time difference in minutes.")
    reason: str | None = Field(default=None, description="Human-readable decision reason.")


class ProcessAlertResponse(BaseModel):
    """Agent decision response payload."""

    alert_id: int = Field(description="Processed alert id.")
    incident_id: str = Field(description="Incident selected or created by the agent.")
    decision: str = Field(description="Decision outcome: merge/create.")
    score: float = Field(description="Best correlation score/probability.")
    threshold: float = Field(description="Decision threshold used by the agent.")
    explanation: ProcessAlertExplanation = Field(description="Structured explanation of the decision.")
