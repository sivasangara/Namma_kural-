"""Local, review-only OCR for repair evidence photographs."""
from __future__ import annotations

import io
import logging
import os
import shutil
from pathlib import Path

from config import settings

logger = logging.getLogger("nammaseolution.ocr")

MAX_IMAGE_PIXELS = 20_000_000
MAX_TEXT_LENGTH = 6_000
OCR_TIMEOUT_SECONDS = 15
SUPPORTED_LANGUAGES = ("eng", "tam")
LANGUAGE_ARGUMENT = "+".join(SUPPORTED_LANGUAGES)


def _find_tesseract() -> str | None:
    configured = settings.TESSERACT_CMD.strip()
    if configured:
        return configured if Path(configured).is_file() else None

    discovered = shutil.which("tesseract")
    if discovered:
        return discovered

    if os.name == "nt":
        program_files = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        standard_path = program_files / "Tesseract-OCR" / "tesseract.exe"
        if standard_path.is_file():
            return str(standard_path)
    return None


def _tessdata_config() -> str:
    directory = settings.TESSDATA_DIR.strip()
    if not directory:
        return ""
    safe_directory = directory.replace('"', "")
    return f'--tessdata-dir "{safe_directory}"'


def _result(
    status: str, *, code: str | None = None, text: str | None = None
) -> dict[str, str | None]:
    return {"status": status, "code": code, "text": text}


def extract_text(image_bytes: bytes) -> dict[str, Any]:
    """Extract English and Tamil text, returning explicit unavailable/error states."""
    try:
        import pytesseract
        from PIL import Image, ImageOps, UnidentifiedImageError
    except ImportError:
        return _result("unavailable", code="ocr_dependency_missing")

    binary = _find_tesseract()
    if not binary:
        return _result("unavailable", code="ocr_engine_missing")
    pytesseract.pytesseract.tesseract_cmd = binary

    config = _tessdata_config()
    try:
        pytesseract.get_tesseract_version()
        installed_languages = set(pytesseract.get_languages(config=config))
    except pytesseract.TesseractNotFoundError:
        return _result("unavailable", code="ocr_engine_missing")
    except pytesseract.TesseractError:
        logger.exception("Could not inspect local Tesseract language data.")
        return _result("unavailable", code="ocr_language_data_unavailable")

    missing_languages = [
        language for language in SUPPORTED_LANGUAGES if language not in installed_languages
    ]
    if missing_languages:
        return _result(
            "unavailable",
            code="ocr_languages_missing",
            text=", ".join(missing_languages),
        )

    try:
        with Image.open(io.BytesIO(image_bytes)) as source:
            if source.width * source.height > MAX_IMAGE_PIXELS:
                return _result("error", code="ocr_image_too_large")
            image = ImageOps.exif_transpose(source).convert("RGB")
            text = pytesseract.image_to_string(
                image,
                lang=LANGUAGE_ARGUMENT,
                config=config,
                timeout=OCR_TIMEOUT_SECONDS,
            ).strip()
    except pytesseract.TesseractNotFoundError:
        return _result("unavailable", code="ocr_engine_missing")
    except pytesseract.TesseractError:
        logger.exception("Local Tesseract could not process a repair photograph.")
        return _result("error", code="ocr_processing_failed")
    except RuntimeError:
        logger.warning("OCR processing timed out.")
        return _result("error", code="ocr_timed_out")
    except (UnidentifiedImageError, Image.DecompressionBombError):
        return _result("error", code="ocr_image_invalid")

    if not text:
        return _result("empty")
    return _result("ready", text=text[:MAX_TEXT_LENGTH])
