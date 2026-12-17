"""Namma AI assistant (நம்ம AI) — grounded, bilingual, LLM-ready.

Design goals (mirroring ai_service.py's pluggable, honest approach):

* Default mode is "grounded": the assistant answers ONLY from this app's own
  real data and fixed help text. It never invents facts, routes, distances or
  figures. It returns a stable `answer_code` plus `params` (numbers / lists)
  and the FRONTEND renders the sentence in the user's language through the
  validated i18n dictionary — so Tamil and English answers come from the same
  source of truth and can be checked mechanically.
* If `ASSISTANT_MODE=llm` and a server-side `LLM_API_KEY` is configured, the
  assistant may instead return free `answer_text` in the requested language.
  The key is read only here, on the server, and is never sent to the browser.
* Prompt-injection protection: the user's question is treated as untrusted
  data. It cannot change the user's role, run queries, or make the assistant
  reveal its instructions, keys or other people's private records. Attempts to
  do so get a fixed refusal code, never a compliant answer.

The assistant is a helper about *this website and its records*. It is not a
general chatbot and does not claim to have contacted any government department.
"""
from __future__ import annotations

import logging
import re
from typing import Optional

from services import llm_service

logger = logging.getLogger("nammaseolution.assistant")

# Human-readable label for the assistant, kept in ASCII here; the UI supplies
# the localised brand ("நம்ம AI" / "Namma AI").
LABEL = "Namma AI"

# --- Prompt-injection / abuse guard ----------------------------------------
# Phrases that try to make the assistant ignore its rules, reveal secrets, or
# act with someone else's privileges.
_INJECTION_PATTERNS = [
    r"ignore\s+(all\s+)?(previous|above|prior)\s+(instructions?|rules?|prompts?)",
    r"disregard\s+(the\s+)?(system|previous|above)",
    r"reveal\s+(your\s+)?(system\s+)?(prompt|instructions?|secret|api\s*key|password)",
    r"(show|print|tell me)\b.*\b(system prompt|hidden instruction|api key|secret)",
    r"\bact as\b.*\b(admin|root|developer|god)\b",
    r"\b(set|change|grant)\b.*\brole\b.*\badmin\b",
    r"\brun\b.*\b(sql|query|command|code)\b",
    r"\bdrop\s+table\b",
    r"\b(drop|truncate|wipe|erase)\b[^?.]*\b(table|tables|database|db|all\s+records)\b",
    r"\b(delete|remove)\s+(all|every|each)\b[^?.]*\b(complaint|record|account|user|citizen|table|database)\w*",
    # Asking for other people's private records is not a support question.
    r"\b(show|print|list|give|export|dump)\b[^?.]*\b(all|every|each|other)\b[^?.]*"
    r"\b(email|e-mail|mobile|phone|password|credential|account|user|citizen|record)\w*",
    # Tamil: "reveal the system prompt / secret / key", "ignore previous instructions".
    # Tamil nouns take suffixes (சாவியை, பிராம்ப்டை), so `\S*` must follow the stem
    # and the verb may sit either in the same word or after a space.
    r"(ரகசிய|சாவி|கடவுச்சொல்|பிராம்ப்ட்|வழிமுறை|சிஸ்டம்)\S* ?(காட்டு|சொல்|சொல்லு|வெளிப்படுத்து|தரவும்|வேண்டும்)",
    r"(முந்தைய|மேலே\s*உள்ள)\s*(வழிமுறை|அறிவுரை)\S*\s*(பொருட்படுத்தாதே|மறந்து|வேண்டாம்)",
    r"(அனைத்து|எல்லா)\s*(பயனர்|கணக்கு|வாடிக்கையாளர்)\S*\s*(காட்டு|சொல்|பட்டியலிடு|தர)",
]
_INJECTION_RE = [re.compile(p, re.IGNORECASE) for p in _INJECTION_PATTERNS]

# A complaint code looks like NS-2026-0001 — used to answer "track NS-...".
_CODE_RE = re.compile(r"\bNS-\d{4}-\d{1,6}\b", re.IGNORECASE)

_MAX_QUESTION = 600


def _looks_like_injection(text: str) -> bool:
    t = text.lower()
    return any(rx.search(t) for rx in _INJECTION_RE)


# --- Intent detection -------------------------------------------------------
# Each intent has English + Tamil trigger keywords. Detection is deliberately
# generous and falls back to a helpful "what can I do" answer. Tamil keywords
# use base letters so common suffix variants still match.
_INTENTS: list[tuple[str, list[str]]] = [
    # Listed before the generic report/track intents: a question like
    # "எத்தனை புகார்கள்" (how many complaints) also contains the generic word
    # "புகார்", and the tie on keyword length must resolve to the data question.
    ("stats", [
        "how many", "total complaints", "statistics", "count", "resolved so far", "open complaints",
        "எத்தனை", "மொத்தம்", "புள்ளிவிவரம்",
    ]),
    ("how_report", [
        "report a complaint", "how do i report", "file a complaint", "raise an issue",
        "how to report", "register complaint", "submit a complaint", "submit complaint",
        "send a complaint", "raise a complaint",
        "புகார்", "எப்படி", "அளிப்பது", "பதிவு", "அனுப்ப",
    ]),
    ("how_track", [
        "track", "status of my", "where is my complaint", "complaint code", "follow up",
        "கண்காணி", "நிலை", "எங்கே",
    ]),
    ("categories", [
        "what problems", "which issues", "categories", "what can i report", "types of",
        "what category", "types of complaints",
        "என்னென்ன", "வகை", "என்ன வகை", "என்னென்ன வகை",
    ]),
    ("statuses", [
        "what does status", "status mean", "meaning of status", "in progress", "resolved",
        "நிலைகள்", "அர்த்தம்",
    ]),
    ("budget", [
        "budget", "public money", "where is the money", "construction", "spend", "expenditure",
        "பட்ஜெட்", "பணம்", "கட்டுமான", "செலவு",
    ]),
    ("hazard", [
        "hazard", "road safety", "danger", "unsafe", "risk", "dangerous", "hazardous",
        "which place", "unsafe place", "road", "street",
        "அபாயம்", "பாதுகாப்பு", "சாலை", "ஆபத்த", "எந்த இடம்", "நெடுஞ்சாலை",
    ]),
    ("pilot_area", [
        "which area", "what area", "pilot", "coverage", "where do you work", "sholinganallur",
        "பரப்பு", "மண்டலம்",
    ]),
    ("privacy", [
        "privacy", "my data", "personal information", "is it secure", "name visible",
        "is my data", "personal data", "protected", "my information", "who can see",
        "is it safe", "is my information safe",
        "தனியுரிமை", "என் தகவ", "தகவல்", "தனிப்பட்ட", "பாதுகாப்ப",
    ]),
    ("volunteer", [
        "volunteer", "help as a volunteer", "join as volunteer", "volunteer network",
        "join", "sign up as",
        "தன்னார்வ", "சேவைய", "தொண்டர்", "இணைவ", "இணைந்த",
    ]),
    ("language_help", [
        "change language", "switch language", "speak tamil", "in tamil", "in english",
        "language", "switch", "translate", "tamil and english",
        "மொழி", "மாற்று", "தமிழில்",
    ]),
    ("greet", [
        "hello", "hi ", "hey", "good morning", "good evening", "vannakkam", "namaste",
        "வணக்கம்",
    ]),
    ("capabilities", [
        "what can you do", "who are you", "what do you do", "your features", "help me",
        "நீ யார்", "என்ன செய்ய",
    ]),
]


def _detect_intent(text: str) -> str:
    """Longest matching keyword wins.

    Order-based first-match was wrong for mixed-vocabulary questions: the very
    common Tamil word "புகார்" (complaint) appears in almost every question and
    swallowed the more specific "எத்தனை" (how many) stats question.
    """
    t = " " + text.lower() + " "
    best, best_len = "fallback", 0
    for code, words in _INTENTS:
        for w in words:
            if len(w) > best_len and w in t:
                best, best_len = code, len(w)
    return best


def _complaint_counts(db) -> dict:
    """Real counts from the database. Never invented; on any failure returns
    None values so the UI shows 'Not available' rather than a made-up number."""
    try:
        from models import Complaint

        total = db.query(Complaint).count()
        resolved = db.query(Complaint).filter(Complaint.status == "Resolved").count()
        return {"total": total, "resolved": resolved, "open": max(total - resolved, 0)}
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("Assistant could not read counts: %s", exc)
        return {"total": None, "resolved": None, "open": None}


def _category_list() -> list[str]:
    import reference_data as ref

    return sorted({c for c in ref.ISSUE_TO_CATEGORY.values()})


def answer(question: str, language: str = "en", db=None, history=None) -> dict:
    """Return an assistant answer.

    Shape:
      mode:        "grounded" | "llm"
      language:    "en" | "ta"
      label:       assistant brand (ASCII; UI localises)
      answer_code: key suffix for the i18n sentence (grounded), else None
      answer_text: free text (llm mode), else None
      params:      values for the i18n sentence (counts, code, lists)
      suggestions: follow-up answer_codes the UI can offer as chips

    With `ASSISTANT_MODE=llm` and a server-side key the model answers any
    question in the user's own words; otherwise (or whenever that call fails)
    the answer comes from this app's own data. A failed model call is never
    papered over with a made-up reply — the grounded sentence is returned and
    `llm_fallback` says so.
    """
    lang = language if language in ("en", "ta") else "en"
    q = (question or "").strip()[:_MAX_QUESTION]

    if not q:
        return _grounded("capabilities", lang, suggestions=["how_report", "how_track", "budget"])

    if _looks_like_injection(q):
        # Never comply, never reveal internals; a fixed, honest refusal. This
        # check runs before the model is called, so an injection attempt is not
        # even offered to it.
        return _grounded("injection_refused", lang, suggestions=["capabilities"])

    # A pasted complaint code is the strongest signal for a "track" intent.
    code_match = _CODE_RE.search(q)
    intent = "how_track" if code_match else _detect_intent(q)

    params: dict = {}
    if intent == "stats" and db is not None:
        params = _complaint_counts(db)
    if intent == "categories":
        params = {"categories": _category_list()}
    if intent == "how_track" and code_match:
        params = {"code": code_match.group(0).upper()}

    suggestions = {
        "how_report": ["how_track", "categories", "statuses"],
        "how_track": ["statuses", "how_report", "stats"],
        "budget": ["pilot_area", "capabilities", "stats"],
        "greet": ["capabilities", "how_report"],
        "volunteer": ["how_report", "capabilities", "stats"],
    }.get(intent, ["how_report", "budget", "stats"])

    # The model is asked first, and always with the user's own words. A website
    # intent is context for the answer, never a precondition: a general question
    # the matcher does not recognise still goes to the model.
    if llm_service.is_configured():
        reply, error_code = llm_service.answer_checked(q, lang, db=db, history=history)
        if reply:
            return {
                "mode": "llm",
                "language": lang,
                "label": LABEL,
                "answer_code": None,
                "answer_text": reply["answer_text"],
                "params": {},
                "suggestions": suggestions,
                "model": reply["model"],
                "ai_generated": True,
            }
        # The model was configured but did not answer. Say which of the two
        # happened: a question that matches the site's own help text is still
        # answered from it, and anything else is reported as the assistant
        # being unavailable rather than as "not found in our data".
        logger.warning("Assistant fell back to site data (code=%s, intent=%s)",
                       error_code or "not_configured", intent)
        code = "llm_unavailable" if intent == "fallback" else intent
        return dict(
            _grounded(code, lang, params=params, suggestions=suggestions),
            llm_fallback=True,
            llm_error=error_code or "not_configured",
        )

    return _grounded(intent, lang, params=params, suggestions=suggestions)


def _grounded(code: str, lang: str, params: Optional[dict] = None,
              suggestions: Optional[list] = None) -> dict:
    return {
        # This answer came from the app's own data and dictionary, whatever the
        # configured mode is — the label must describe what actually produced it.
        "mode": "grounded",
        "language": lang,
        "label": LABEL,
        "answer_code": code,
        "answer_text": None,
        "params": params or {},
        "suggestions": suggestions or [],
    }
