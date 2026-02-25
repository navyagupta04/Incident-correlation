"""SQLAlchemy declarative base for ORM mappings.

Model declarations should inherit from `Base` in this module.
"""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Shared declarative base for all ORM models."""

    pass
