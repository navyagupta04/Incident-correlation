from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from urllib.parse import quote_plus

import psycopg2
from dotenv import load_dotenv
from psycopg2 import sql
from sqlalchemy import create_engine, text


def _require_env(name: str) -> str:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value.strip()


def _db_exists(host: str, port: int, user: str, password: str, db_name: str) -> bool:
    with psycopg2.connect(
        dbname="postgres",
        host=host,
        port=port,
        user=user,
        password=password,
    ) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (db_name,))
            return cur.fetchone() is not None


def _create_database_if_needed(host: str, port: int, user: str, password: str, db_name: str) -> None:
    if _db_exists(host, port, user, password, db_name):
        print(f"Database already exists: {db_name}")
        return

    conn = psycopg2.connect(
        dbname="postgres",
        host=host,
        port=port,
        user=user,
        password=password,
    )
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(db_name)))
        print(f"Created database: {db_name}")
    finally:
        conn.close()


def _postgres_sqlalchemy_url(host: str, port: int, user: str, password: str, db_name: str) -> str:
    encoded_user = quote_plus(user)
    encoded_password = quote_plus(password)
    return f"postgresql+psycopg2://{encoded_user}:{encoded_password}@{host}:{port}/{db_name}"


def _ensure_schema(engine) -> None:
    with engine.begin() as conn:
        conn.execute(text("CREATE SCHEMA IF NOT EXISTS icre"))
    print("Ensured schema exists: icre")


def _drop_icre_tables(engine) -> None:
    with engine.begin() as conn:
        rows = conn.execute(
            text(
                """
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'icre'
                  AND table_type = 'BASE TABLE'
                ORDER BY table_name
                """
            )
        ).all()

        if not rows:
            print("Reset requested: no existing tables under schema icre.")
            return

        for (table_name,) in rows:
            conn.execute(text(f'DROP TABLE IF EXISTS icre."{table_name}" CASCADE'))
            print(f"Dropped table: icre.{table_name}")


def _list_tables(engine, allowed_names: set[tuple[str, str]]) -> list[tuple[str, str]]:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                """
                SELECT table_schema, table_name
                FROM information_schema.tables
                WHERE table_type = 'BASE TABLE'
                  AND table_schema NOT IN ('pg_catalog', 'information_schema')
                ORDER BY table_schema, table_name
                """
            )
        ).all()

    filtered = []
    for table_schema, table_name in rows:
        key = (str(table_schema), str(table_name))
        if key in allowed_names:
            filtered.append(key)
    return filtered


def main() -> None:
    parser = argparse.ArgumentParser(description="Set up PostgreSQL DB and ORM tables for ICRE")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Drop and recreate all tables under schema icre before create_all.",
    )
    args = parser.parse_args()

    backend_root = Path(__file__).resolve().parents[1]
    if str(backend_root) not in sys.path:
        sys.path.insert(0, str(backend_root))

    load_dotenv(backend_root / ".env")

    host = _require_env("DB_HOST")
    port = int(_require_env("DB_PORT"))
    user = _require_env("DB_USER")
    password = _require_env("DB_PASSWORD")
    db_name = _require_env("DB_NAME")

    _create_database_if_needed(host, port, user, password, db_name)

    url = _postgres_sqlalchemy_url(host, port, user, password, db_name)
    engine = create_engine(url, future=True, pool_pre_ping=True, echo=False)

    _ensure_schema(engine)

    if args.reset:
        _drop_icre_tables(engine)
        _ensure_schema(engine)

    # Import all model files so Base.metadata is fully populated.
    import app.infrastructure.models.alert  # noqa: F401
    import app.infrastructure.models.icre_alert  # noqa: F401
    import app.infrastructure.models.incident  # noqa: F401
    import app.infrastructure.models.review_queue  # noqa: F401

    from app.infrastructure.database.base import Base

    Base.metadata.create_all(bind=engine, checkfirst=True)
    print("Ensured SQLAlchemy tables are created (idempotent).")

    allowed_table_names = {
        (table.schema or "public", table.name)
        for table in Base.metadata.sorted_tables
    }

    created_tables = _list_tables(engine, allowed_table_names)
    print("Tables confirmed in information_schema:")
    for table_schema, table_name in created_tables:
        print(f"- {table_schema}.{table_name}")

    print("PostgreSQL setup completed successfully.")


if __name__ == "__main__":
    main()
