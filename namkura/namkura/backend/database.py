"""Database engine and session management.

Per the project spec the production target is MySQL. Because a MySQL server is
not always available for a demo, this module attempts the configured MySQL
DATABASE_URL first and transparently falls back to a local SQLite file so the
prototype remains runnable. The active backend is exposed via `get_db_backend()`.
"""
from __future__ import annotations

import logging
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from config import settings

logger = logging.getLogger("nammaseolution.db")


class Base(DeclarativeBase):
    pass


def _sqlite_url() -> str:
    path = Path(settings.SQLITE_PATH)
    if not path.is_absolute():
        path = settings.PROJECT_ROOT / path
    path.parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{path.as_posix()}"


def _build_engine():
    """Return (engine, backend_name). Prefer MySQL, fall back to SQLite."""
    primary = settings.DATABASE_URL
    if primary and not settings.USE_SQLITE_FALLBACK:
        try:
            engine = create_engine(primary, pool_pre_ping=True, future=True)
            with engine.connect() as conn:
                conn.exec_driver_sql("SELECT 1")
            logger.info("Connected to MySQL database.")
            return engine, "mysql"
        except SQLAlchemyError as exc:
            logger.warning("MySQL connection failed (%s). Trying SQLite fallback.", exc)

    # If the URL already targets sqlite, or fallback is forced / mysql failed.
    if primary.startswith("sqlite"):
        url = primary
        backend = "sqlite"
    else:
        url = _sqlite_url()
        backend = "sqlite"
    engine = create_engine(
        url,
        connect_args={"check_same_thread": False} if backend == "sqlite" else {},
        future=True,
    )
    if backend == "sqlite":

        @event.listens_for(engine, "connect")
        def _fk_pragma(dbapi_conn, _record):  # enable FKs on SQLite
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    logger.info("Using %s database at %s", backend.upper(), url)
    return engine, backend


engine, DB_BACKEND = _build_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


def get_db_backend() -> str:
    return DB_BACKEND


def init_db() -> None:
    """Create all tables."""
    import models  # noqa: F401  ensure models are registered on Base.metadata

    Base.metadata.create_all(bind=engine)


def get_db():
    """FastAPI dependency yielding a database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
