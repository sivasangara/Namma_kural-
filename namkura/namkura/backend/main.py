"""Namma Kural — FastAPI application.

Serves the REST API and the static frontend. On startup it creates missing
tables, applies additive column/index changes to existing ones (no data is ever
dropped), then seeds reference data, clearly-labelled demo complaints and the
bootstrap administrator account.

Run from the backend/ directory:
    uvicorn main:app --reload --port 8000
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from config import settings
from database import SessionLocal, engine, get_db_backend, init_db
from migrations import run_migrations
from seed import seed_all
from services import llm_service, notify_service, scheduler

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("nammaseolution")

FRONTEND_DIR = settings.FRONTEND_DIR


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    try:
        changed = run_migrations(engine, get_db_backend())
        if changed:
            logger.info("Schema updated (additive only): %s", ", ".join(changed))
    except Exception as exc:
        logger.error("Migration step failed (%s). Continuing with current schema.", exc)
    db = SessionLocal()
    try:
        seed_all(db)
    finally:
        db.close()
    # Deadlines, escalations and queued notifications advance on this lease-backed
    # thread, so an overdue complaint is recorded even with no browser open.
    scheduler.start()
    logger.info("Namma Kural backend ready (db=%s, ai=%s).", get_db_backend(), settings.AI_MODE)
    try:
        yield
    finally:
        scheduler.stop()


app = FastAPI(
    title="Namma Kural API",
    description=(
        "AI-powered public problem reporting & resolution prototype. "
        "Pilot: Sholinganallur, Chennai, Tamil Nadu. Prototype / Demo Routing only."
    ),
    version="1.1.0",
    lifespan=lifespan,
)

# CORS
origins = ["*"] if settings.CORS_ORIGINS.strip() == "*" else [
    o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _error_code(error: dict) -> str:
    """Turn one pydantic error into a stable, translatable code."""
    msg = str(error.get("msg", ""))
    if msg.startswith("Value error, "):
        return msg.split("Value error, ", 1)[1]
    location = [part for part in error.get("loc", []) if part not in ("body", "query")]
    field = location[-1] if location else "request"
    kind = error.get("type", "invalid")
    if kind == "missing":
        return f"{field}_required"
    if kind in {"string_too_short", "string_too_long", "too_short", "too_long"}:
        return f"{field}_length"
    return f"{field}_{kind.replace('_', '-')}"


@app.exception_handler(RequestValidationError)
def _validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Return validation problems as codes, not nested pydantic structures.

    The frontend renders these codes through its translation dictionary, so a
    form error reads correctly in Tamil or English instead of leaking Python
    internals.
    """
    codes = []
    for error in exc.errors():
        code = _error_code(error)
        if code not in codes:
            codes.append(code)
    detail = ", ".join(codes) if codes else "invalid_request"
    return JSONResponse({"detail": detail}, status_code=422)


# Routers
from routes import (  # noqa: E402
    admin, ai, analytics, assistant, auth, complaints, deadlines, location,
    route_planner, traffic, water, jobs,
    projects, resolution, tiles, transparency, volunteers,
)

app.include_router(complaints.router)
app.include_router(ai.router)
app.include_router(analytics.router)
app.include_router(location.router)
app.include_router(route_planner.router)
app.include_router(traffic.router)
app.include_router(water.router)
app.include_router(jobs.router)
app.include_router(admin.router)
app.include_router(auth.router)
app.include_router(projects.router)
app.include_router(assistant.router)
app.include_router(tiles.router)
app.include_router(volunteers.router)
app.include_router(resolution.router)
app.include_router(deadlines.router)
app.include_router(transparency.router)


@app.get("/api/health", tags=["meta"])
def health() -> JSONResponse:
    return JSONResponse(
        {
            "status": "ok",
            "service": "Namma Kural",
            "database_backend": get_db_backend(),
            "ai_mode": settings.AI_MODE,
            "auth": {
                "mode": "accounts",
                "roles": ["citizen", "volunteer", "gov_staff", "project_manager", "admin"],
                "email_delivery": notify_service.providers_status()["email"] == "configured",
            },
            "assistant": {
                "mode": settings.ASSISTANT_MODE,
                # True only when a call would actually be made: mode, key,
                # endpoint and model all present.
                "llm_configured": llm_service.is_configured(),
                "languages": ["en", "ta"],
            },
            "rapid_response": {
                "enabled": bool(settings.RAPID_RESPONSE_ENABLED),
                "target_seconds": settings.RAPID_RESPONSE_TARGET_SECONDS,
                "note": (
                    "The target is a measured goal, not a guarantee; an "
                    "unanswered report is escalated to the authority queue."
                ),
            },
            "budget": {"enabled": bool(settings.BUDGET_ENABLED), "currency": "INR"},
            "repair": {
                "enabled": True,
                # A resolved complaint is only ever accepted with proof on file.
                "evidence_required_to_resolve": True,
                "max_bytes": settings.EVIDENCE_MAX_BYTES,
                "storage": "private-directory",
            },
            "deadlines": scheduler.status(),
            "notifications": notify_service.providers_status(),
            "public_assets": {
                "enabled": bool(settings.QR_ENABLED),
                "identifier": "opaque asset code, not a database id",
            },
            "pilot": {
                "district": settings.PILOT_DISTRICT,
                "taluk": settings.PILOT_TALUK,
                "zone": settings.PILOT_ZONE,
            },
            "prototype": True,
            "note": (
                "Prototype build. Routing is Demo Routing; authorities shown are "
                "Suggested Authorities, not confirmed government integrations."
            ),
        }
    )


# Static: uploaded images
app.mount("/uploads", StaticFiles(directory=str(settings.UPLOAD_DIR)), name="uploads")

# Static: frontend (mounted last so /api routes take precedence)
if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
