"""Admin login endpoint.

POST /api/auth/login  {"password": "..."}

Validates the admin password and returns a signed token (see backend/auth.py).
The frontend stores it and sends it back as the X-Admin-Token header on every
authority API call (dashboard, analytics, admin configuration).
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from auth import issue_token, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    password: str


@router.post("/login")
def login(payload: LoginRequest) -> dict:
    if not verify_password(payload.password):
        raise HTTPException(status_code=401, detail="Incorrect admin password.")
    return {"message": "Admin login successful.", **issue_token()}
