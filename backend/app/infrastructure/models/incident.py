"""Derived incident storage models for ICRE (`icre` schema).

Incidents and related tables are derived artifacts computed from immutable
alerts; they can be created and managed by ICRE.
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, PrimaryKeyConstraint, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.database.base import Base


class Incident(Base):
    """Derived incident record."""

    __tablename__ = "incident"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_incident"),
        {"schema": "icre"},
    )

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    site_code: Mapped[str] = mapped_column(String(64), nullable=False)
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    end_time: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    severity: Mapped[str] = mapped_column(String(64), nullable=False)
    explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False, server_default=func.now())


class IncidentAlertMap(Base):
    """Map table between derived incidents and immutable alerts."""

    __tablename__ = "incident_alert_map"
    __table_args__ = (
        UniqueConstraint("incident_id", "alert_id", name="uq_incident_alert_map_incident_alert"),
        UniqueConstraint("alert_id", name="uq_incident_alert_map_alert_id"),
        {"schema": "icre"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("icre.incident.id"),
        nullable=False,
        index=True,
    )
    # No FK to dbo.OL_INCIDENTS because source table key constraints are not guaranteed.
    alert_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)


class Checkpoint(Base):
    """Incremental processing checkpoint."""

    __tablename__ = "checkpoint"
    __table_args__ = {"schema": "icre"}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    last_processed_timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=False), nullable=True)


class AlertQuarantine(Base):
    """Rejected source alerts stored for operational visibility."""

    __tablename__ = "alert_quarantine"
    __table_args__ = (
        UniqueConstraint("alert_id", name="uq_alert_quarantine_alert_id"),
        {"schema": "icre"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    alert_id: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(String(64), nullable=False)
    details: Mapped[str | None] = mapped_column(Text, nullable=True)
    quarantined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False),
        nullable=False,
        server_default=func.now(),
    )
