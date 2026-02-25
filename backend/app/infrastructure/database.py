"""Compatibility module for SQLAlchemy database objects.

`app.infrastructure.database` is a package in this codebase, so runtime imports
should use package exports. This module exists to satisfy path-level
requirements while keeping package-based imports stable.
"""

from app.infrastructure.database import Base, SessionLocal, engine, ensure_icre_schema, get_db

__all__ = ["Base", "SessionLocal", "engine", "ensure_icre_schema", "get_db"]
