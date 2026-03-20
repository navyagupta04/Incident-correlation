"""SQLAlchemy 2.0 database setup for persistence adapters.

Notes:
- The alert ledger (`dbo.OL_INCIDENTS`) is immutable and only queried.
- ICRE tables are derived data and live under schema `icre`.
- To switch from SQL Server to PostgreSQL later, only `DATABASE_URL` changes.
- Domain layer must not import ORM models from this package.
"""

from collections.abc import Generator

from sqlalchemy import text
from sqlalchemy.orm import DeclarativeBase, Session
from sqlalchemy.sql.elements import TextClause

from app.infrastructure.database.session import db_session_manager


class Base(DeclarativeBase):
    """Declarative base for infrastructure ORM models."""


def ensure_icre_schema(session: Session) -> None:
    """Create the `icre` schema when needed.

    Uses the active session bind so schema setup stays on the same engine/
    connection lifecycle as `db_session_manager.session_scope()`.
    """
    bind = session.get_bind()
    dialect = bind.dialect.name

    statement: TextClause | None = None
    if dialect == "mssql":
        statement = text(
            "IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = 'icre') "
            "EXEC('CREATE SCHEMA icre')"
        )
    elif dialect == "postgresql":
        statement = text("CREATE SCHEMA IF NOT EXISTS icre")

    if statement is not None:
        session.execute(statement)
        session.flush()


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency provider for transactional SQLAlchemy sessions."""
    with db_session_manager.session_scope() as session:
        yield session
