"""Namma AI assistant endpoint (நம்ம AI).

POST /api/assistant/chat
  Answers a question about this website and its records, in the requested
  language. Grounded by default (returns an `answer_code` + `params` the
  frontend translates); LLM free-text only when configured server-side. The
  endpoint is rate-limited and treats the question as untrusted text — it can
  never change a role, run a query, or leak keys, instructions or another
  person's private records.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from auth import get_current_account
from config import settings
from database import get_db
from models import Account
from schemas import AssistantChatRequest
from services import assistant_service, rate_limit

logger = logging.getLogger("nammaseolution.assistant")
router = APIRouter(prefix="/api/assistant", tags=["assistant"])


@router.post("/chat")
def chat(
    payload: AssistantChatRequest,
    request: Request,
    db: Session = Depends(get_db),
    account: Account | None = Depends(get_current_account),
) -> dict:
    rate_limit.enforce(request, "assistant", settings.RATE_LIMIT_ASSISTANT)
    return assistant_service.answer(
        payload.question, payload.language, db, history=payload.history
    )
