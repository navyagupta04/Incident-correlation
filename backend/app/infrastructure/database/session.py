from collections.abc import Generator
from contextlib import contextmanager
from typing import Optional

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


class DatabaseSessionManager:
    """Lazy SQLAlchemy engine/session factory manager."""

    def __init__(self, database_url: str | None, enabled: bool) -> None:
        self._database_url = database_url
        self._enabled = enabled
        self._engine: Optional[Engine] = None
        self._session_factory: Optional[sessionmaker[Session]] = None

    def _initialize(self) -> None:
        """Initialize engine and session factory on first use."""
        if not self._enabled:
            raise RuntimeError("Database access is disabled. Set DATABASE_ENABLED=true to enable it.")
        if not self._database_url:
            raise RuntimeError("Database URL is missing. Configure DB_HOST/DB_PORT/DB_USER/DB_PASSWORD/DB_NAME.")

        if self._engine is None:
            self._engine = create_engine(self._database_url, future=True, pool_pre_ping=True, echo=False)
            self._session_factory = sessionmaker(bind=self._engine, autoflush=False, autocommit=False)

    @contextmanager
    def session_scope(self) -> Generator[Session, None, None]:
        """Yield a transactional session and handle commit/rollback.

        This method initializes the engine lazily and therefore does not trigger
        DB connectivity during application startup.
        """

        self._initialize()
        assert self._session_factory is not None

        session = self._session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()


_settings = get_settings()
db_session_manager = DatabaseSessionManager(
    database_url=_settings.database_url,
    enabled=_settings.database_enabled,
)
