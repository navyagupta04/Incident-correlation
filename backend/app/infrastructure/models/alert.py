"""Legacy alert ledger model."""

from datetime import date, datetime

from sqlalchemy import Date, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.database.base import Base


class Alert(Base):
    """ORM mapping for legacy alerts."""

    __tablename__ = "OL_INCIDENTS"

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
