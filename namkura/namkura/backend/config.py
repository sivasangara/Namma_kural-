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
    # Leave DATABASE_URL blank for the default local SQLite demo. A populated
    # MySQL URL is only used when a real database is intentionally configured.
    DATABASE_URL: str = _get("DATABASE_URL", "")
    USE_SQLITE_FALLBACK: bool = _get_bool("USE_SQLITE_FALLBACK", True)
    SQLITE_PATH: str = _get("SQLITE_PATH", "nammaseolution.sqlite")

    # AI
    AI_MODE: str = _get("AI_MODE", "prototype").lower()
    YOLO_MODEL_PATH: str = _get("YOLO_MODEL_PATH", "ai/model/best.pt")
    TESSERACT_CMD: str = _get("TESSERACT_CMD", "")
    TESSDATA_DIR: str = _get("TESSDATA_DIR", "")

    # --- Namma AI assistant (நம்ம AI) -------------------------------------
    # "grounded" answers from this app's own real data and help text, in the
    # language the user asked in, with no external service. Switch to "llm"
    # only when a key is provided below; the key stays on the server and is
    # never sent to the browser. With no key the assistant stays grounded.
    ASSISTANT_MODE: str = _get("ASSISTANT_MODE", "grounded").lower()
    LLM_API_KEY: str = _get("LLM_API_KEY", "")
    LLM_BASE_URL: str = _get("LLM_BASE_URL", "")
    LLM_MODEL: str = _get("LLM_MODEL", "")
    LLM_TIMEOUT_SECONDS: int = _get_int("LLM_TIMEOUT_SECONDS", 20)
    # Shared/free endpoints answer 429 and 503 between bursts of load, so one
    # short retry is cheaper than dropping to the fallback on a transient blip.
    LLM_MAX_ATTEMPTS: int = _get_int("LLM_MAX_ATTEMPTS", 2)
    # Replies stay short: this is an assistant inside a civic form, not an
    # essay tool, and a bounded reply is easier to render safely.
    LLM_MAX_OUTPUT_TOKENS: int = _get_int("LLM_MAX_OUTPUT_TOKENS", 500)
    # Cap the assistant's rate so it cannot be used as a free text oracle.
    RATE_LIMIT_ASSISTANT: int = _get_int("RATE_LIMIT_ASSISTANT", 20)

    # --- Public budget transparency ---------------------------------------
    # The budget page is read-only for citizens and written only by staff/admin.
    BUDGET_ENABLED: bool = _get_bool("BUDGET_ENABLED", True)
    # When true, seed.py adds a few clearly-labelled SAMPLE projects so the
    # page is not empty in a fresh prototype. These are never real figures.
    SEED_SAMPLE_PROJECTS: bool = _get_bool("SEED_SAMPLE_PROJECTS", True)

    # --- Citizen rapid reports + volunteer response ------------------------
    # RAPID_RESPONSE_TARGET_SECONDS is a measured service TARGET, not a
    # promise: the record says "we aimed for 5 minutes" and, when nobody
    # accepts in time, the incident is escalated instead of pretending help
    # arrived. The target is never presented to a citizen as a guarantee.
    RAPID_RESPONSE_ENABLED: bool = _get_bool("RAPID_RESPONSE_ENABLED", True)
    RAPID_RESPONSE_TARGET_SECONDS: int = _get_int("RAPID_RESPONSE_TARGET_SECONDS", 300)
    # How far from the incident an on-duty volunteer is still offered the
    # match. Straight-line distance only — this app does not know Chennai's
    # roads, traffic or travel times, so it never guesses them.
    RAPID_RESPONSE_RADIUS_KM: float = float(_get("RAPID_RESPONSE_RADIUS_KM", "3.0"))
    # Maximum open rapid reports one account may hold, so the queue cannot be
    # flooded by repeat submissions.
    RATE_LIMIT_RAPID: int = _get_int("RATE_LIMIT_RAPID", 6)

    # Reverse geocoding
    NOMINATIM_URL: str = _get(
        "NOMINATIM_URL", "https://nominatim.openstreetmap.org/reverse"
    )
    NOMINATIM_SEARCH_URL: str = _get(
        "NOMINATIM_SEARCH_URL", "https://nominatim.openstreetmap.org/search"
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

    # --- Repair evidence -----------------------------------------------------
    # Deliberately OUTSIDE the frontend directory: `main.py` mounts the frontend
    # at "/", so anything stored there is world-readable by URL. Evidence files
    # are only ever returned through the authorization-checked evidence route.
    EVIDENCE_DIR: Path = (PROJECT_ROOT / _get("EVIDENCE_DIR", "evidence")).resolve()
    EVIDENCE_MAX_BYTES: int = _get_int("EVIDENCE_MAX_BYTES", 8 * 1024 * 1024)

    # --- Deadlines and escalation -------------------------------------------
    # A service target for this prototype, not a statutory deadline. The sweep
    # runs in-process on SWEEP_INTERVAL_SECONDS with a database lease, so it
    # keeps working after a restart and never runs twice for the same tick.
    DEADLINE_SWEEP_ENABLED: bool = _get_bool("DEADLINE_SWEEP_ENABLED", True)
    DEADLINE_SWEEP_INTERVAL_SECONDS: int = _get_int("DEADLINE_SWEEP_INTERVAL_SECONDS", 60)
    DEADLINE_LEASE_SECONDS: int = _get_int("DEADLINE_LEASE_SECONDS", 120)
    DEADLINE_DEFAULT_HOURS: int = _get_int("DEADLINE_DEFAULT_HOURS", 72)
    ESCALATION_INTERVAL_HOURS: int = _get_int("ESCALATION_INTERVAL_HOURS", 24)
    ESCALATION_MAX_LEVEL: int = _get_int("ESCALATION_MAX_LEVEL", 2)

    # --- Notifications -------------------------------------------------------
    # Off unless a provider is configured. A message that could not be handed
    # to a provider is recorded as not_configured/failed and the UI says so —
    # the app never reports a notification it did not send.
    NOTIFY_ENABLED: bool = _get_bool("NOTIFY_ENABLED", True)
    NOTIFY_MAX_ATTEMPTS: int = _get_int("NOTIFY_MAX_ATTEMPTS", 3)
    SITE_NAME: str = _get("SITE_NAME", "Namma Kural")
    # SMS gateway: an HTTP endpoint this app POSTs to. Left unconfigured in the
    # prototype, so SMS is reported as unavailable rather than simulated.
    SMS_ENABLED: bool = _get_bool("SMS_ENABLED", False)
    SMS_PROVIDER: str = _get("SMS_PROVIDER", "generic").strip().lower()
    SMS_GATEWAY_URL: str = _get("SMS_GATEWAY_URL", "")
    SMS_API_KEY: str = _get("SMS_API_KEY", "")
    SMS_SENDER_ID: str = _get("SMS_SENDER_ID", "")
    TWILIO_ACCOUNT_SID: str = _get("TWILIO_ACCOUNT_SID", "")
    TWILIO_AUTH_TOKEN: str = _get("TWILIO_AUTH_TOKEN", "")
    TWILIO_FROM_NUMBER: str = _get("TWILIO_FROM_NUMBER", "")
    TWILIO_MESSAGING_SERVICE_SID: str = _get("TWILIO_MESSAGING_SERVICE_SID", "")
    SMS_TIMEOUT_SECONDS: int = _get_int("SMS_TIMEOUT_SECONDS", 10)

    # --- Public transparency scorecard --------------------------------------
    # The public scorecard is aggregate-only and reads the live database on
    # every request, so it is limited per client like any other public endpoint.
    # `TRANSPARENCY_MIN_SAMPLE` is the honesty threshold: below it the page says
    # the period is too small for the rates to mean anything.
    TRANSPARENCY_WINDOW_DAYS: int = _get_int("TRANSPARENCY_WINDOW_DAYS", 90)
    TRANSPARENCY_MIN_SAMPLE: int = _get_int("TRANSPARENCY_MIN_SAMPLE", 10)
    RATE_LIMIT_TRANSPARENCY: int = _get_int("RATE_LIMIT_TRANSPARENCY", 60)

    # --- Public assets and QR codes -----------------------------------------
    QR_ENABLED: bool = _get_bool("QR_ENABLED", True)
    # Where a scanned code points. Must be reachable by the citizen's phone;
    # a localhost default keeps the prototype honest on a single machine.
    PUBLIC_ASSET_BASE_URL: str = _get("PUBLIC_ASSET_BASE_URL", "") or _get(
        "PUBLIC_SITE_URL", "http://localhost:8000"
    )

    # --- Accounts, sessions and roles -------------------------------------
    # Signing secret for session tokens. Leave SECRET_KEY empty for local demo
    # runs and a random secret is generated once and stored in
    # backend/.session_secret (chmod 600, never served over HTTP). Set it
    # explicitly in production so sessions survive restarts and can be shared
    # across workers.
    SECRET_KEY: str = _get("SECRET_KEY", "")
    SESSION_SECRET_FILE: Path = BACKEND_DIR / ".session_secret"

    # Access tokens carry the account id + role and expire after TOKEN_HOURS.
    TOKEN_HOURS: int = _get_int("TOKEN_HOURS", 12)
    # "remember me" sessions live longer (still bounded, still signed).
    TOKEN_REMEMBER_HOURS: int = _get_int("TOKEN_REMEMBER_HOURS", 24 * 14)

    # Bootstrap administrator, created on first run so the authority pages are
    # reachable without hand-editing the database. CHANGE THIS PASSWORD.
    ADMIN_PASSWORD: str = _get("ADMIN_PASSWORD", "nammasolution").strip()
    ADMIN_USERNAME: str = _get("ADMIN_USERNAME", "admin").strip().lower()
    ADMIN_EMAIL: str = _get("ADMIN_EMAIL", "").strip().lower()
    ADMIN_SECRET: str = _get("ADMIN_SECRET", "")  # legacy alias for SECRET_KEY
    ADMIN_TOKEN_HOURS: int = _get_int("ADMIN_TOKEN_HOURS", 12)

    # Password policy
    PASSWORD_MIN_LENGTH: int = _get_int("PASSWORD_MIN_LENGTH", 10)
    PASSWORD_MAX_LENGTH: int = _get_int("PASSWORD_MAX_LENGTH", 200)
    BCRYPT_ROUNDS: int = _get_int("BCRYPT_ROUNDS", 12)

    # Account lockout after repeated failed logins
    LOGIN_MAX_ATTEMPTS: int = _get_int("LOGIN_MAX_ATTEMPTS", 8)
    LOGIN_LOCKOUT_MINUTES: int = _get_int("LOGIN_LOCKOUT_MINUTES", 15)

    # Sliding-window rate limits (requests per WINDOW per client per endpoint).
    RATE_LIMIT_WINDOW_SECONDS: int = _get_int("RATE_LIMIT_WINDOW_SECONDS", 300)
    RATE_LIMIT_LOGIN: int = _get_int("RATE_LIMIT_LOGIN", 10)
    RATE_LIMIT_REGISTER: int = _get_int("RATE_LIMIT_REGISTER", 5)
    RATE_LIMIT_PASSWORD_RESET: int = _get_int("RATE_LIMIT_PASSWORD_RESET", 5)
    RATE_LIMIT_COMPLAINT: int = _get_int("RATE_LIMIT_COMPLAINT", 12)

    # Email verification / password recovery delivery. Disabled until an SMTP
    # host is configured; the API then reports honestly that mail delivery is
    # unavailable instead of pretending a message was sent.
    EMAIL_ENABLED: bool = _get_bool("EMAIL_ENABLED", False)
    SMTP_HOST: str = _get("SMTP_HOST", "")
    SMTP_PORT: int = _get_int("SMTP_PORT", 587)
    SMTP_USERNAME: str = _get("SMTP_USERNAME", "")
    SMTP_PASSWORD: str = _get("SMTP_PASSWORD", "")
    SMTP_USE_TLS: bool = _get_bool("SMTP_USE_TLS", True)
    MAIL_FROM: str = _get("MAIL_FROM", "")
    PUBLIC_SITE_URL: str = _get("PUBLIC_SITE_URL", "http://localhost:8000")
    VERIFY_TOKEN_HOURS: int = _get_int("VERIFY_TOKEN_HOURS", 48)
    RESET_TOKEN_HOURS: int = _get_int("RESET_TOKEN_HOURS", 1)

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
settings.EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
