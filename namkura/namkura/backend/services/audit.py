"""Audit trail for security events and privileged changes.

Stored in `audit_logs`. Never write passwords, tokens or API keys into `detail`.
"""
from __future__ import annotations

import json
import logging

from sqlalchemy.orm import Session

from models import Account, AuditLog

logger = logging.getLogger("nammaseolution.audit")

# Keys that must never reach the audit trail, at any nesting level.
_REDACT = {"password", "current_password", "new_password", "token", "access_token",
           "reset_token", "verification_token", "password_hash", "secret", "api_key"}


def _safe(detail: dict | None) -> str | None:
    if not detail:
        return None
    cleaned = {k: v for k, v in detail.items() if k.lower() not in _REDACT}
    try:
        return json.dumps(cleaned, default=str, ensure_ascii=False)[:4000]
    except (TypeError, ValueError):
        return None


def record(
    db: Session,
    *,
    action: str,
    account: Account | None = None,
    actor_label: str | None = None,
    entity_type: str | None = None,
    entity_id: str | int | None = None,
    detail: dict | None = None,
    ip: str | None = None,
) -> None:
    """Append one audit entry and commit it.

    Committing separately means the trail survives even when the caller's own
    transaction rolls back — that is the event we most want to keep.
    """
    entry = AuditLog(
        account_id=account.id if account else None,
        actor_label=actor_label or (account.display_name if account else "anonymous"),
        role=account.role if account else None,
        action=action[:64],
        entity_type=entity_type[:64] if entity_type else None,
        entity_id=str(entity_id)[:64] if entity_id is not None else None,
        detail=_safe(detail),
        ip=ip[:60] if ip else None,
    )
    db.add(entry)
    try:
        db.commit()
    except Exception as exc:  # never let logging break a user-facing action
        db.rollback()
        logger.error("Audit write failed for %s: %s", action, exc)
