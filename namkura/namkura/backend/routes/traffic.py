"""Same-origin proxy for the Chennai Traffic Pulse service."""
from __future__ import annotations

import asyncio
import logging
import os

import requests
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/traffic", tags=["traffic pulse"])

TRAFFIC_API_BASE_URL = os.getenv(
    "TRAFFIC_API_BASE_URL", "http://127.0.0.1:8001"
).rstrip("/")
ALLOWED_ENDPOINTS = {"health", "places", "predict", "route", "forecast", "metrics"}


@router.api_route("/{endpoint}", methods=["GET", "POST"])
async def proxy_traffic_request(endpoint: str, request: Request) -> Response:
    if endpoint not in ALLOWED_ENDPOINTS:
        raise HTTPException(status_code=404, detail="traffic_endpoint_not_found")

    headers = {}
    content_type = request.headers.get("content-type")
    if content_type:
        headers["content-type"] = content_type

    try:
        upstream = await asyncio.to_thread(
            requests.request,
            request.method,
            f"{TRAFFIC_API_BASE_URL}/{endpoint}",
            params=request.query_params.multi_items(),
            data=await request.body(),
            headers=headers,
            timeout=(3.05, 20),
        )
    except requests.RequestException as exc:
        logger.warning("Traffic Pulse API unavailable: %s", exc)
        raise HTTPException(
            status_code=503, detail="traffic_service_unavailable"
        ) from exc

    return Response(
        content=upstream.content,
        status_code=upstream.status_code,
        headers={"content-type": upstream.headers.get("content-type", "application/json")},
    )
