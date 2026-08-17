from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class RawMessage(BaseModel):
    source_type: str
    payload: dict


class CanonicalAlert(BaseModel):
    alert_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    source_type: str
    event_type: str
    timestamp: datetime
    location_id: str
    zone_id: str
    zone_name: str = ""
    severity: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    geo: dict = Field(default_factory=lambda: {"lat": 0.0, "lng": 0.0})
    device_id: str
    site_code: str = ""
    payload: dict

    model_config = ConfigDict(extra="ignore")
