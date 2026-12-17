"""NammaSolution — FastAPI application.

Serves the REST API and the static frontend. On startup it creates tables and
seeds configurable reference data plus clearly-labelled demo complaints.

Run from the backend/ directory:
    uvicorn main:app --reload --port 8000
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from config import settings
from database import SessionLocal, get_db_backend, init_db
from seed import seed_all

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("nammaseolution")

FRONTEND_DIR = settings.FRONTEND_DIR


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    db = SessionLocal()
    try:
        seed_all(db)
    finally:
        db.close()
    logger.info("NammaSolution backend ready (db=%s, ai=%s).", get_db_backend(), settings.AI_MODE)
    yield


app = FastAPI(
    title="NammaSolution API",
    description=(
        "AI-powered public problem reporting & resolution prototype. "
        "Pilot: Sholinganallur, Chennai, Tamil Nadu. Prototype / Demo Routing only."
    ),
    version="1.0.0",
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

# Routers
from routes import admin, ai, analytics, auth, complaints, location, tiles  # noqa: E402

app.include_router(complaints.router)
app.include_router(ai.router)
app.include_router(analytics.router)
app.include_router(location.router)
app.include_router(admin.router)
app.include_router(auth.router)
app.include_router(tiles.router)


@app.get("/api/health", tags=["meta"])
def health() -> JSONResponse:
    return JSONResponse(
        {
            "status": "ok",
            "service": "NammaSolution",
            "database_backend": get_db_backend(),
            "ai_mode": settings.AI_MODE,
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
