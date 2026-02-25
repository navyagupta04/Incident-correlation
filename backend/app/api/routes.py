"""FastAPI route definitions for ICRE.

This module should contain request/response handling only.
Business orchestration belongs in app.application.
"""

from fastapi import APIRouter

from app.api.schemas import HealthCheckResponse

api_router = APIRouter()


@api_router.get("/health", response_model=HealthCheckResponse, tags=["system"])
def health_check() -> HealthCheckResponse:
    """Liveness endpoint for smoke checks and orchestration probes."""
    return HealthCheckResponse(status="ok", service="icre-backend")
