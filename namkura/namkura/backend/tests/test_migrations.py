"""Additive migrations must upgrade an old database without losing rows."""
from __future__ import annotations

import sqlite3

from sqlalchemy import create_engine, inspect

from migrations import ADD_COLUMNS, run_migrations

LEGACY_SCHEMA = """
CREATE TABLE complaints (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    complaint_code VARCHAR(32) NOT NULL UNIQUE,
    user_id INTEGER NOT NULL,
    category VARCHAR(64) NOT NULL,
    description TEXT,
    severity VARCHAR(16) NOT NULL,
    latitude FLOAT NOT NULL,
    longitude FLOAT NOT NULL,
    status VARCHAR(32) NOT NULL DEFAULT 'Reported',
    is_demo BOOLEAN NOT NULL DEFAULT 0,
    created_at DATETIME,
    updated_at DATETIME
);
"""


def build_legacy_db(path) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.executescript(LEGACY_SCHEMA)
    conn.execute(
        "INSERT INTO complaints (complaint_code, user_id, category, description, severity,"
        " latitude, longitude, status, is_demo, created_at, updated_at)"
        " VALUES ('NS-2026-0009', 2, 'Water', 'Existing citizen report', 'Medium',"
        " 12.91, 80.22, 'Reported', 0, '2026-10-01 10:00:00', '2026-10-01 10:00:00')"
    )
    conn.commit()
    return conn


def test_legacy_column_is_added_and_rows_survive(tmp_path):
    db_path = tmp_path / "legacy.sqlite"
    conn = build_legacy_db(db_path)
    conn.close()

    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    assert "account_id" not in {c["name"] for c in inspect(engine).get_columns("complaints")}

    applied = run_migrations(engine, "sqlite")

    columns = {c["name"] for c in inspect(engine).get_columns("complaints")}
    assert "account_id" in columns
    assert any("account_id" in step for step in applied)

    # The pre-existing complaint is untouched.
    check = sqlite3.connect(db_path)
    try:
        row = check.execute(
            "SELECT complaint_code, description, status, account_id FROM complaints"
        ).fetchone()
    finally:
        check.close()
    assert row == ("NS-2026-0009", "Existing citizen report", "Reported", None)


def test_migrations_are_idempotent(tmp_path):
    db_path = tmp_path / "legacy.sqlite"
    build_legacy_db(db_path).close()
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")

    first = run_migrations(engine, "sqlite")
    second = run_migrations(engine, "sqlite")

    assert first and not second, (first, second)


def test_before_photo_columns_are_added_to_existing_tables(tmp_path):
    db_path = tmp_path / "before-photo.sqlite"
    conn = sqlite3.connect(db_path)
    conn.executescript(
        "CREATE TABLE rapid_responses (id INTEGER PRIMARY KEY);"
        "CREATE TABLE repair_evidence (id INTEGER PRIMARY KEY);"
    )
    conn.close()
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")

    run_migrations(engine, "sqlite")

    for table in ("rapid_responses", "repair_evidence"):
        columns = {c["name"] for c in inspect(engine).get_columns(table)}
        assert {"before_file", "before_mime", "before_bytes"} <= columns


def test_nothing_is_dropped(tmp_path):
    db_path = tmp_path / "legacy.sqlite"
    build_legacy_db(db_path).close()
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")

    before = inspect(engine)
    tables_before = set(before.get_table_names())
    columns_before = {c["name"] for c in before.get_columns("complaints")}

    run_migrations(engine, "sqlite")

    after = inspect(engine)
    assert tables_before <= set(after.get_table_names())
    assert columns_before <= {c["name"] for c in after.get_columns("complaints")}


def test_missing_table_is_skipped_not_created():
    """Migrations only touch tables the app already has; create_all owns those."""
    engine = create_engine("sqlite:///:memory:")
    assert run_migrations(engine, "sqlite") == []
    assert ADD_COLUMNS  # the plan is not empty, it simply had nothing to do
