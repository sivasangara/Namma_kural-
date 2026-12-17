"""Shared pytest fixtures.

Every test runs against a throwaway SQLite file created in tmp_path — never
against the project's nammaseolution.sqlite — and the application's normal
startup (create tables -> additive migrations -> seed) is what boots it, so the
tests exercise the same code path the demo runs.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

TEST_DB = Path(tempfile.mkdtemp(prefix="ns-tests-")) / "test.sqlite"

os.environ["SQLITE_PATH"] = str(TEST_DB)
os.environ["USE_SQLITE_FALLBACK"] = "1"
os.environ["DATABASE_URL"] = ""
os.environ["SECRET_KEY"] = "test-signing-secret-not-for-production"
os.environ["ADMIN_PASSWORD"] = "TestAdminPass123"
os.environ["ADMIN_USERNAME"] = "admin"
os.environ["ADMIN_EMAIL"] = ""
os.environ["EMAIL_ENABLED"] = "0"
os.environ["SMTP_HOST"] = ""
os.environ["RATE_LIMIT_LOGIN"] = "6"
os.environ["RATE_LIMIT_REGISTER"] = "6"
os.environ["RATE_LIMIT_COMPLAINT"] = "40"

from fastapi.testclient import TestClient  # noqa: E402

import main  # noqa: E402  (import after env vars are set)


@pytest.fixture(scope="session")
def client() -> TestClient:
    with TestClient(main.app) as test_client:
        yield test_client


@pytest.fixture()
def fresh_client() -> TestClient:
    """A client with the rate-limit buckets cleared between tests."""
    from services import rate_limit

    rate_limit.reset()
    with TestClient(main.app) as test_client:
        yield test_client
    rate_limit.reset()


def register(client: TestClient, **overrides) -> dict:
    payload = {
        "display_name": "Test Citizen",
        "email": f"citizen{os.urandom(4).hex()}@example.test",
        "mobile": None,
        "password": "StrongPass123",
        "confirm_password": "StrongPass123",
        "preferred_language": "en",
        "consent_terms": True,
    }
    payload.update(overrides)
    payload = {k: v for k, v in payload.items() if v is not None}
    return client.post("/api/auth/register", json=payload)


def login(client: TestClient, identifier: str, password: str = "StrongPass123", **extra):
    return client.post(
        "/api/auth/login",
        json={"identifier": identifier, "password": password, **extra},
    )


def admin_token(client: TestClient) -> str:
    response = login(client, "admin", "TestAdminPass123")
    assert response.status_code == 200, response.text
    return response.json()["token"]


def user_token(client: TestClient, email: str | None = None) -> str:
    if email is None:
        created = register(client)
        assert created.status_code == 201, created.text
        email = created.json()["account"]["email"]
    response = login(client, email)
    assert response.status_code == 200, response.text
    return response.json()["token"]
