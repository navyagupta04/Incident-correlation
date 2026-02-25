"""Immutable alert ledger model mapped to existing SQL Server table.

The source alert table (`dbo.OL_INCIDENTS`) is immutable and must never be
created/dropped by ICRE migrations.
"""

from datetime import date, datetime

from sqlalchemy import Date, Integer, String, event
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.database import Base


class Alert(Base):
    """ORM mapping to existing immutable alert ledger."""

    __tablename__ = "OL_INCIDENTS"
    __table_args__ = {"schema": "dbo"}

    incrowid: Mapped[int] = mapped_column("INCROWID", Integer, primary_key=True)
    sicode: Mapped[str | None] = mapped_column("SICODE", String(64), nullable=True)
    zname: Mapped[str | None] = mapped_column("ZNAME", String(255), nullable=True)
    lname: Mapped[str | None] = mapped_column("LNAME", String(255), nullable=True)
    levelname: Mapped[str | None] = mapped_column("LEVELNAME", String(255), nullable=True)
    priority: Mapped[str | None] = mapped_column("PRIORITY", String(64), nullable=True)
    incidenttypename: Mapped[str | None] = mapped_column("INCIDENTTYPENAME", String(255), nullable=True)
    incidentcatname: Mapped[str | None] = mapped_column("INCIDENTCATNAME", String(255), nullable=True)
    occurreddate: Mapped[date | datetime | None] = mapped_column("OCCUREDDATE", Date, nullable=True)
    # Source DB stores time-like values as strings (e.g., "17:00"), not SQL TIME.
    occuredtime: Mapped[str | None] = mapped_column("OCCUREDTIME", String(16), nullable=True)
    reportedtime: Mapped[str | None] = mapped_column("REPORTEDTIME", String(16), nullable=True)
    lastupdatedtime: Mapped[str | None] = mapped_column("LASTUPDATEDTIME", String(16), nullable=True)


def _prevent_alert_ddl(*_: object, **__: object) -> None:
    raise RuntimeError("DDL is blocked for immutable table dbo.OL_INCIDENTS.")


event.listen(Alert.__table__, "before_create", _prevent_alert_ddl)
event.listen(Alert.__table__, "before_drop", _prevent_alert_ddl)
