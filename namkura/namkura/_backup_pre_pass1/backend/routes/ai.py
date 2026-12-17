"""AI analysis endpoint.

POST /api/ai/analyze
  Accepts an optional uploaded image (multipart field `file`) and an optional
  `hint`. Returns a detection result. In the default prototype mode the response
  is clearly labelled "Prototype AI Analysis" and makes no accuracy claims.

POST /api/upload/image
  Stores an uploaded image and returns a public URL for the complaint record.
"""
from __future__ import annotations

import logging
import time
import uuid
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from config import settings
from services import ai_service

logger = logging.getLogger("nammaseolution.ai")
router = APIRouter(prefix="/api", tags=["ai"])

ALLOWED_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
# Safety net only: the web client downscales photos before upload, so this
# limit is rarely reached. Raised from 8 MB because modern phone photos are
# routinely larger.
MAX_BYTES = 15 * 1024 * 1024  # 15 MB


def _save_upload(upload: UploadFile, data: bytes) -> str:
    ext = Path(upload.filename or "image.jpg").suffix.lower()
    if ext not in ALLOWED_EXT:
        raise HTTPException(status_code=400, detail=f"Unsupported image type: {ext}")
    name = f"{int(time.time())}-{uuid.uuid4().hex[:8]}{ext}"
    dest = settings.UPLOAD_DIR / name
    dest.write_bytes(data)
    return f"/uploads/{name}"


@router.post("/ai/analyze")
async def analyze(
    file: Optional[UploadFile] = File(None),
    hint: Optional[str] = Form(None),
) -> dict:
    image_bytes: Optional[bytes] = None
    image_url: Optional[str] = None
    if file is not None and file.filename:
        image_bytes = await file.read()
        if len(image_bytes) > MAX_BYTES:
            raise HTTPException(status_code=413, detail="Image too large (max 15 MB).")
        if not image_bytes:
            raise HTTPException(status_code=400, detail="Uploaded image is empty.")
        image_url = _save_upload(file, image_bytes)

    result = ai_service.analyze_image(image_bytes, hint)
    result["image_url"] = image_url
    return result


@router.post("/upload/image")
async def upload_image(file: UploadFile = File(...)) -> dict:
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="Uploaded image is empty.")
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="Image too large (max 15 MB).")
    url = _save_upload(file, data)
    return {"image_url": url}
