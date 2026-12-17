"""The background tick: deadlines, escalations and queued notifications.

Why a thread instead of browser timers: an overdue complaint is only an
overdue complaint if the server notices it while nobody has a page open. A
frontend interval would stop the moment the tab closes, and a cron job would be
a second deployment mechanism this prototype does not have.

Why the lease: `uvicorn --reload` and any multi-worker setup can briefly hold
two processes over one database. The tick therefore starts by taking a row in
`job_locks` with a conditional update — only the process that moved the expiry
forward runs the sweep, and if a process dies holding the lease it simply
expires, so the next tick still runs after a restart.

The same sweep is also called from the deadlines API read path, which means the
state a user sees is current even in the window between ticks. It is idempotent,
so the two callers cannot double-escalate.
"""
from __future__ import annotations

import atexit
import logging
import socket
import threading
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import or_

from config import settings
from database import SessionLocal
from models import JobLock
from services import deadline_service, notify_service

logger = logging.getLogger("nammaseolution.scheduler")

JOB_NAME = "deadline_and_notifications"
OWNER = f"{socket.gethostname()}:{uuid.uuid4().hex[:8]}"

_thread: threading.Thread | None = None
_stop = threading.Event()
_last_result: dict = {}


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def acquire_lease(db, seconds: int | None = None) -> bool:
    """Take the job lease, or return False when another holder has it."""
    lease = seconds or max(30, settings.DEADLINE_LEASE_SECONDS)
    now = datetime.now(timezone.utc)
    row = db.get(JobLock, JOB_NAME)
    if row is None:
        db.add(
            JobLock(
                name=JOB_NAME, owner=OWNER,
                lease_expires_at=now + timedelta(seconds=lease),
                last_run_at=None, runs=0,
            )
        )
        try:
            db.commit()
            return True
        except Exception:  # another worker inserted it first
            db.rollback()
            return False

    held_until = _utc(row.lease_expires_at)
    free = held_until is None or held_until <= now
    if not free:
        return False
    # Conditional update: whoever moves the expiry from the value they read owns
    # the tick. Two workers racing over one row cannot both win.
    updated = (
        db.query(JobLock)
        .filter(
            JobLock.name == JOB_NAME,
            or_(JobLock.lease_expires_at.is_(None), JobLock.lease_expires_at <= now),
        )
        .update(
            {
                "owner": OWNER,
                "lease_expires_at": now + timedelta(seconds=lease),
            },
            synchronize_session=False,
        )
    )
    db.commit()
    return bool(updated)


def release_lease(db) -> None:
    row = db.get(JobLock, JOB_NAME)
    if row and row.owner == OWNER:
        # Leaving the expiry in the past is what makes the next tick runnable.
        row.lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()


def run_tick() -> dict:
    """One tick: deadlines first (they create notifications), then delivery."""
    global _last_result
    db = SessionLocal()
    result = {"skipped": "lease_held"}
    try:
        if not acquire_lease(db):
            return result
        try:
            sweep = deadline_service.sweep(db)
            delivered = notify_service.deliver_pending(db)
            result = {"sweep": sweep, "delivered": delivered}
            row = db.get(JobLock, JOB_NAME)
            if row:
                row.last_run_at = datetime.now(timezone.utc)
                row.runs = (row.runs or 0) + 1
                row.last_result = (
                    f"checked={sweep['checked']} overdue+={sweep['overdue']} "
                    f"escalated+={sweep['escalated']} sent={delivered.get('sent', 0)}"
                )[:200]
                db.commit()
        finally:
            release_lease(db)
    except Exception as exc:
        logger.error("Background tick failed: %s", exc)
        result = {"error": type(exc).__name__}
    finally:
        db.close()
        _last_result = result
    return result


def _loop(interval: int) -> None:
    logger.info("Background scheduler started (every %ss, owner=%s).", interval, OWNER)
    # First tick shortly after boot, so a restart catches up on its own.
    if _stop.wait(5):
        return
    while not _stop.is_set():
        try:
            run_tick()
        except Exception as exc:  # pragma: no cover - loop must survive
            logger.error("Scheduler loop error: %s", exc)
        if _stop.wait(interval):
            break
    logger.info("Background scheduler stopped.")


def start() -> None:
    global _thread
    if not settings.DEADLINE_SWEEP_ENABLED:
        logger.info("Background sweep is disabled by configuration.")
        return
    if _thread and _thread.is_alive():
        return
    _stop.clear()
    interval = max(15, settings.DEADLINE_SWEEP_INTERVAL_SECONDS)
    _thread = threading.Thread(target=_loop, args=(interval,), daemon=True, name="ns-scheduler")
    _thread.start()
    atexit.register(stop)


def stop() -> None:
    _stop.set()


def status() -> dict:
    """Honest runtime state for /api/health — never a claimed schedule."""
    db = SessionLocal()
    try:
        row = db.get(JobLock, JOB_NAME)
        return {
            "enabled": bool(settings.DEADLINE_SWEEP_ENABLED),
            "running": bool(_thread and _thread.is_alive()),
            "interval_seconds": max(15, settings.DEADLINE_SWEEP_INTERVAL_SECONDS),
            "last_run_at": _utc(row.last_run_at).isoformat() if row and row.last_run_at else None,
            "last_result": row.last_result if row else None,
            "runs": row.runs if row else 0,
        }
    finally:
        db.close()
