"""Public transparency scorecard (feature 3).

GET  /api/transparency               public: the aggregate scorecard
GET  /api/admin/transparency         admin: the publication switches
PUT  /api/admin/transparency         admin: change the switches (audited)

The public read carries no complaint records — only counts grouped by status,
category, severity, internal department and locality — and is rate limited per
client like any other public endpoint. It is deliberately NOT behind an auth
dependency: a citizen has to be able to read it without an account, which is
the point of a public scorecard. The privacy guarantee lives in the payload
itself (see services/transparency_service.py), not in a role check. Writes are
the opposite — admin only, and audited.

When an administrator switches the scorecard off, the public read stays 200 and
returns `published: false` with every figure omitted, rather than a 404 the page
would have to invent an explanation for.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from auth import client_ip, require_admin
from config import settings
from database import get_db
from models import Account
from schemas import PublicationSettingsIn, PublicationSettingsOut, TransparencyOut
from services import audit, rate_limit, transparency_service

router = APIRouter(prefix="/api", tags=["transparency"])


@router.get("/transparency", response_model=TransparencyOut)
def transparency(request: Request, db: Session = Depends(get_db)) -> TransparencyOut:
    """The scorecard for the configured reporting window.

    When an administrator has closed the scorecard, `build()` withholds every
    figure itself, so there is no path through this endpoint that computes a
    number and then forgets to hide it.
    """
    rate_limit.enforce(request, "transparency", settings.RATE_LIMIT_TRANSPARENCY)
    return transparency_service.build(db)


@router.get("/admin/transparency", response_model=PublicationSettingsOut)
def get_publication(
    db: Session = Depends(get_db),
    _: Account = Depends(require_admin),
) -> PublicationSettingsOut:
    return transparency_service.get_settings(db)


@router.put("/admin/transparency", response_model=PublicationSettingsOut)
def put_publication(
    payload: PublicationSettingsIn,
    request: Request,
    admin: Account = Depends(require_admin),
    db: Session = Depends(get_db),
) -> PublicationSettingsOut:
    before = transparency_service.get_settings(db)
    cfg = transparency_service.save_settings(db, payload, admin=admin)
    audit.record(
        db,
        action="transparency.settings_updated",
        account=admin,
        entity_type="app_settings",
        entity_id="transparency",
        detail={
            "before": before.model_dump(exclude={"updated_at"}),
            "after": cfg.model_dump(exclude={"updated_at"}),
        },
        ip=client_ip(request),
    )
    return cfg

