"""Import government works / budget records from a CSV into the projects table.

Why this exists: the budget page must never be filled with invented figures.
Sample rows come from the seed; everything else has to be *imported from a
source a human can point at*. This tool is that path.

Behaviour:
  * Dry-run by default. Nothing is written until `--apply`.
  * Additive only. It never updates or deletes an existing project — a row that
    already exists (same reference_code, or same title + locality) is skipped
    and reported. Editing goes through the admin UI, which audit-logs.
  * `source_label` is REQUIRED for every imported row. A record with no stated
    origin is exactly the thing that must not appear as official data.
  * Blank money cells stay NULL, so the UI shows "Not available" rather than 0.

Usage:
    python tools/import_projects.py path/to/projects.csv            # preview
    python tools/import_projects.py path/to/projects.csv --apply    # write

Run from the repository root with the backend virtualenv active.
"""
from __future__ import annotations

import argparse
import csv
import os
import sys

BACKEND = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backend")
sys.path.insert(0, BACKEND)

from database import SessionLocal  # noqa: E402
from models import Department, Project  # noqa: E402
from schemas import PROJECT_STATUSES  # noqa: E402

REQUIRED_COLUMNS = ["title", "category", "source_label"]
OPTIONAL_TEXT = [
    "description", "reference_code", "executing_agency", "contractor",
    "locality", "taluk", "district", "zone", "ward",
    "financial_year", "status", "source_url",
]
MONEY_COLUMNS = ["sanctioned_amount", "released_amount", "spent_amount"]
NUMERIC_COLUMNS = ["latitude", "longitude", "completion_percent"]
BOOL_COLUMNS = ["is_verified", "is_demo"]


def _blank(value) -> bool:
    return value is None or str(value).strip() == ""


def _money(row: dict, key: str, errors: list[str]):
    raw = str(row.get(key) or "").strip().replace(",", "").replace("₹", "").replace("Rs.", "").replace("Rs", "")
    if not raw:
        return None
    try:
        amount = float(raw)
    except ValueError:
        errors.append(f"{key}={raw!r} is not a number")
        return None
    if amount < 0:
        errors.append(f"{key} is negative")
        return None
    return round(amount, 2)


def _num(row: dict, key: str, errors: list[str]):
    raw = str(row.get(key) or "").strip()
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError:
        errors.append(f"{key}={raw!r} is not a number")
        return None


def _flag(row: dict, key: str) -> bool:
    return str(row.get(key) or "").strip().lower() in {"1", "true", "yes", "y"}


def parse_rows(path: str) -> tuple[list[dict], list[str]]:
    """Return (records, problems). A record is a dict ready for Project(**..)."""
    problems: list[str] = []
    records: list[dict] = []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        headers = reader.fieldnames or []
        missing = [c for c in REQUIRED_COLUMNS if c not in headers]
        if missing:
            return [], [f"CSV is missing required column(s): {', '.join(missing)}"]
        for line, row in enumerate(reader, start=2):
            errors: list[str] = []
            title = str(row.get("title") or "").strip()
            category = str(row.get("category") or "").strip()
            source_label = str(row.get("source_label") or "").strip()
            if not title:
                errors.append("title is empty")
            if not category:
                errors.append("category is empty")
            if not source_label:
                errors.append("source_label is empty — imported records must state their origin")
            status = str(row.get("status") or "Planned").strip() or "Planned"
            if status not in PROJECT_STATUSES:
                errors.append(f"status {status!r} is not one of {sorted(PROJECT_STATUSES)}")

            rec = {k: (str(row.get(k) or "").strip() or None) for k in OPTIONAL_TEXT}
            rec["title"] = title
            rec["category"] = category
            rec["source_label"] = source_label
            rec["status"] = status
            for key in MONEY_COLUMNS:
                rec[key] = _money(row, key, errors)
            for key in NUMERIC_COLUMNS:
                rec[key] = _num(row, key, errors)
            for key in BOOL_COLUMNS:
                rec[key] = _flag(row, key)
            lat, lon = rec.get("latitude"), rec.get("longitude")
            if (lat is None) != (lon is None):
                errors.append("latitude and longitude must come as a pair")

            pct = rec.get("completion_percent")
            if pct is not None and not (0 <= pct <= 100):
                errors.append("completion_percent must be between 0 and 100")

            if errors:
                problems.extend(f"line {line}: {e}" for e in errors)
                continue
            records.append(rec)
    return records, problems


def _existing(db, rec: dict):
    code = rec.get("reference_code")
    if code:
        found = db.query(Project).filter(Project.reference_code == code).first()
        if found:
            return f"reference_code {code}"
    found = db.query(Project).filter(
        Project.title == rec["title"],
        Project.locality == rec.get("locality"),
    ).first()
    return "same title + locality" if found else None


def main() -> int:
    ap = argparse.ArgumentParser(description="Import project/budget records from CSV (additive only).")
    ap.add_argument("csv_path")
    ap.add_argument("--apply", action="store_true", help="actually write rows (default is a dry run)")
    ap.add_argument("--limit", type=int, default=None, help="stop after N new rows")
    args = ap.parse_args()

    if not os.path.exists(args.csv_path):
        print(f"NOT FOUND: {args.csv_path}")
        return 2

    records, problems = parse_rows(args.csv_path)
    print(f"Parsed {len(records)} row(s) from {args.csv_path}")
    if problems:
        print(f"{len(problems)} validation problem(s) — those rows will NOT be imported:")
        for p in problems:
            print("  - " + p)

    db = SessionLocal()
    try:
        dept_ids = {d.category.lower(): d.id for d in db.query(Department).all()}
        new, skipped = [], 0
        for rec in records:
            why = _existing(db, rec)
            if why:
                skipped += 1
                print(f"  SKIP (already exists by {why}): {rec['title'][:60]}")
                continue
            new.append(rec)
            if args.limit and len(new) >= args.limit:
                break

        print(f"Would import {len(new)} row(s), skip {skipped} existing row(s).")
        if not args.apply:
            print("DRY RUN — nothing was written. Re-run with --apply to import.")
            return 0

        for rec in new:
            rec = dict(rec)
            dept_id = dept_ids.get((rec.get("category") or "").lower())
            rec.setdefault("department_id", None)
            rec["department_id"] = dept_id
            db.add(Project(**rec))
        db.commit()
        print(f"Imported {len(new)} row(s). Every imported row keeps its source_label; "
              f"is_demo={sum(1 for r in new if r['is_demo'])}, "
              f"is_verified={sum(1 for r in new if r['is_verified'])}.")
        return 0
    except Exception as exc:  # noqa: BLE001 - report, roll back, never half-write
        db.rollback()
        print(f"IMPORT FAILED, rolled back: {exc}")
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
