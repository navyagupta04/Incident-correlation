"""SQLAlchemy 2.0 database setup for persistence adapters.

Notes:
- The alert ledger (`dbo.OL_INCIDENTS`) is immutable and only queried.
- ICRE tables are derived data and live under schema `icre`.
- To switch from SQL Server to PostgreSQL later, only `DATABASE_URL` changes.
- Domain layer must not import ORM models from this package.
"""

from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    """Declarative base for infrastructure ORM models."""


_settings = get_settings()
engine = create_engine(
    _settings.database_url,
    future=True,
    pool_pre_ping=True,
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, class_=Session)


def ensure_icre_schema() -> None:
    """Create the `icre` schema when needed.

    This keeps DDL portable by selecting SQL by active dialect.
    """
    dialect = engine.dialect.name
    with engine.begin() as connection:
        if dialect == "mssql":
            connection.execute(
                text(
                    "IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = 'icre') "
                    "EXEC('CREATE SCHEMA icre')"
                )
            )
            return
        if dialect == "postgresql":
            connection.execute(text("CREATE SCHEMA IF NOT EXISTS icre"))


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency provider for SQLAlchemy sessions."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
