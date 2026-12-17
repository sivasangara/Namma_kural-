"""In-process sliding-window rate limiting.

Protects login, registration, password reset and complaint submission from
brute force and spam. The counters live in memory, which is the right scope for
a single-process prototype: state is bounded, needs no extra infrastructure,
and resets on restart. Behind multiple workers, front the app with a rate
limiting proxy (or swap this for a shared store) — the call sites stay the same.
"""
from __future__ import annotations

import threading
import time
from collections import deque

from fastapi import HTTPException, Request

_lock = threading.Lock()
_buckets: dict[str, deque[float]] = {}
MAX_TRACKED_KEYS = 50_000


def _prune(now: float, window: int) -> None:
    """Keep the table bounded; drop idle keys and expired timestamps."""
    for key in [k for k, q in _buckets.items() if now - (q[-1] if q else 0) > window * 2]:
        _buckets.pop(key, None)
    if len(_buckets) > MAX_TRACKED_KEYS:
        for key in sorted(_buckets, key=lambda k: _buckets[k][-1] if _buckets[k] else 0)[
            : len(_buckets) - MAX_TRACKED_KEYS
        ]:
            _buckets.pop(key, None)


def hit(scope: str, key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
    """Record one request. Returns (allowed, retry_after_seconds)."""
    now = time.monotonic()
    bucket_key = f"{scope}|{key}"
    with _lock:
        bucket = _buckets.get(bucket_key)
        if bucket is None:
            bucket = _buckets.setdefault(bucket_key, deque())
        while bucket and now - bucket[0] > window_seconds:
            bucket.popleft()
        if len(bucket) >= limit:
            retry_after = int(window_seconds - (now - bucket[0])) + 1
            return False, max(retry_after, 1)
        bucket.append(now)
        if len(_buckets) > MAX_TRACKED_KEYS:
            _prune(now, window_seconds)
        return True, 0


def enforce(
    request: Request,
    scope: str,
    limit: int,
    extra_key: str | None = None,
    window_seconds: int | None = None,
) -> None:
    """Raise 429 when this client exceeded `limit` calls in the window.

    `extra_key` (e.g. a submitted identifier) narrows the bucket so repeated
    password guessing against one account is limited independently of the IP.
    """
    from auth import client_ip  # local import avoids a circular dependency
    from config import settings

    window = window_seconds or settings.RATE_LIMIT_WINDOW_SECONDS
    key = client_ip(request) + (f"|{extra_key.lower()}" if extra_key else "")
    allowed, retry_after = hit(scope, key, limit, window)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="too_many_requests",
            headers={"Retry-After": str(retry_after)},
        )


def reset() -> None:
    """Test helper."""
    with _lock:
        _buckets.clear()
