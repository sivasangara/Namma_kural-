"""Application configuration.

Reads settings from environment variables and an optional backend/.env file.
No external settings library is required so the prototype stays lightweight.
"""
from __future__ import annotations

import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BACKEND_DIR.parent


def _load_dotenv() -> None:
    """Minimal .env loader (KEY=VALUE lines). Does not override real env vars."""
    env_file = BACKEND_DIR / ".env"
    if not env_file.exists():
        return
    for raw in env_file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


_load_dotenv()


def _get(key: str, default: str = "") -> str:
    return os.environ.get(key, default)


def _get_bool(key: str, default: bool = False) -> bool:
    val = os.environ.get(key)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


def _get_int(key: str, default: int) -> int:
    try:
        return int(os.environ.get(key, str(default)))
    except ValueError:
        return default


class Settings:
    # Database
    DATABASE_URL: str = _get(
        "DATABASE_URL",
        "mysql+pymysql://root:root@localhost:3306/nammaseolution?charset=utf8mb4",
    )
    USE_SQLITE_FALLBACK: bool = _get_bool("USE_SQLITE_FALLBACK", True)
    SQLITE_PATH: str = _get("SQLITE_PATH", "nammaseolution.sqlite")

    # AI
    AI_MODE: str = _get("AI_MODE", "prototype").lower()
    YOLO_MODEL_PATH: str = _get("YOLO_MODEL_PATH", "ai/model/best.pt")

    # Reverse geocoding
    NOMINATIM_URL: str = _get(
        "NOMINATIM_URL", "https://nominatim.openstreetmap.org/reverse"
    )
    NOMINATIM_EMAIL: str = _get("NOMINATIM_EMAIL", "")
    ENABLE_REVERSE_GEOCODE: bool = _get_bool("ENABLE_REVERSE_GEOCODE", True)

    # Offline map tiles
    # Tiles are proxied through /api/tiles and cached on disk, so the live map
    # keeps working (from cache) when there is no internet. When neither the
    # cache nor the upstream server has a tile, a neutral grid tile is served.
    OSM_TILE_URL: str = _get("OSM_TILE_URL", "https://tile.openstreetmap.org")
    TILE_CACHE_DIR: Path = (PROJECT_ROOT / _get("TILE_CACHE_DIR", "tile_cache")).resolve()
    TILE_UPSTREAM_TIMEOUT: int = _get_int("TILE_UPSTREAM_TIMEOUT", 6)

    # App
    UPLOAD_DIR: Path = (PROJECT_ROOT / _get("UPLOAD_DIR", "frontend/uploads")).resolve()
    CORS_ORIGINS: str = _get("CORS_ORIGINS", "*")

    # Admin access (Authority Dashboard / Analytics / Admin configuration pages)
    ADMIN_PASSWORD: str = _get("ADMIN_PASSWORD", "nammasolution").strip()
    # Optional extra secret used to sign admin session tokens. When empty, a
    # deterministic value derived from ADMIN_PASSWORD is used instead.
    ADMIN_SECRET: str = _get("ADMIN_SECRET", "")
    ADMIN_TOKEN_HOURS: int = _get_int("ADMIN_TOKEN_HOURS", 12)

    # Pilot area
    PILOT_ZONE: str = _get("PILOT_ZONE", "Zone XV - Sholinganallur")
    PILOT_TALUK: str = _get("PILOT_TALUK", "Sholinganallur")
    PILOT_DISTRICT: str = _get("PILOT_DISTRICT", "Chennai")

    # Paths
    PROJECT_ROOT: Path = PROJECT_ROOT
    FRONTEND_DIR: Path = PROJECT_ROOT / "frontend"


settings = Settings()
settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
settings.TILE_CACHE_DIR.mkdir(parents=True, exist_ok=True)
