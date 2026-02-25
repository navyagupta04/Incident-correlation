"""API schema definitions.

These models represent external request/response contracts and should stay
stable compared to internal domain entities.
"""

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
