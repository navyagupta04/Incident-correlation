"""Dependency providers for FastAPI routes.

Use this module to expose framework-aware dependencies (e.g., auth context,
DB sessions, request-scoped clients) while keeping route handlers thin.
"""

from collections.abc import Generator

from sqlalchemy.orm import Session

from app.infrastructure.database.session import db_session_manager


def get_db_session() -> Generator[Session, None, None]:
    """Yield a database session when persistence is enabled.

    The default scaffold runs with persistence disabled; in that mode this
    dependency raises RuntimeError when used.
    """

    with db_session_manager.session_scope() as session:
        yield session
