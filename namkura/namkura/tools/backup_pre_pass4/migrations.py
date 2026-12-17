"""Additive schema maintenance.

`Base.metadata.create_all()` creates missing *tables* but never adds a column
to a table that already exists. This module closes that gap for the columns and
indexes this project adds over time, so an existing SQLite file (or MySQL
database) with real records can be upgraded in place.

Rules, deliberately non-negotiable:
  * additive only — this module never drops, renames or re-types anything;
  * every step is guarded by an introspection check, so it is idempotent and
    safe to run on every startup;
  * if a step fails it is logged and reported, and the offending column simply
    stays absent rather than silently corrupting data.

New columns are always NULL-able with no backfill: historical rows are left
untouched instead of being assigned invented values.
"""
from __future__ import annotations

import logging

from sqlalchemy import inspect, text

logger = logging.getLogger("nammaseolution.migrations")

# table -> {column: SQL type}  (keep NULL-able; no destructive changes here)
ADD_COLUMNS: dict[str, dict[str, str]] = {
    "complaints": {"account_id": "INTEGER"},
}

# table -> (index name, [columns]) for lookups the API needs
ADD_INDEXES: dict[str, list[tuple[str, list[str]]]] = {
    "complaints": [("ix_complaints_account_id", ["account_id"])],
    "audit_logs": [("ix_audit_logs_created_at", ["created_at"])],
}


def _quote(table: str, backend: str) -> str:
    return f"`{table}`" if backend == "mysql" else f'"{table}"'


def run_migrations(engine, backend: str) -> list[str]:
    """Apply missing columns/indexes. Returns the list of changes applied."""
    applied: list[str] = []
    try:
        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
    except Exception as exc:  # pragma: no cover - introspection failure
        logger.error("Schema introspection failed: %s", exc)
        return applied

    with engine.begin() as conn:
        for table, columns in ADD_COLUMNS.items():
            if table not in tables:
                continue  # created fresh by create_all, already complete
            existing = {c["name"] for c in inspector.get_columns(table)}
            for column, sql_type in columns.items():
                if column in existing:
                    continue
                stmt = (
                    f"ALTER TABLE {_quote(table, backend)} "
                    f"ADD COLUMN {column} {sql_type} NULL"
                )
                try:
                    conn.execute(text(stmt))
                    applied.append(f"{table}.{column}")
                    logger.info("Added column %s.%s", table, column)
                except Exception as exc:
                    logger.error("Could not add %s.%s: %s", table, column, exc)

        for table, indexes in ADD_INDEXES.items():
            if table not in tables:
                continue
            have = {i["name"] for i in inspector.get_indexes(table)}
            for name, columns in indexes:
                if name in have:
                    continue
                cols = ", ".join(columns)
                try:
                    conn.execute(
                        text(f'CREATE INDEX {name} ON {_quote(table, backend)} ({cols})')
                    )
                    applied.append(f"index {name}")
                    logger.info("Added index %s on %s(%s)", name, table, cols)
                except Exception as exc:
                    logger.error("Could not add index %s: %s", name, exc)

    return applied
