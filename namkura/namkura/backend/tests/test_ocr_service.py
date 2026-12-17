from __future__ import annotations

import io

import pytest
import pytesseract
from PIL import Image

from services import ocr_service


def _sample_image() -> bytes:
    image = Image.new("RGB", (4, 4), "white")
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def _mock_engine(monkeypatch, languages=("eng", "tam")):
    monkeypatch.setattr(ocr_service, "_find_tesseract", lambda: "tesseract")
    monkeypatch.setattr(pytesseract, "get_tesseract_version", lambda: "5.5")
    monkeypatch.setattr(pytesseract, "get_languages", lambda config="": list(languages))


def test_ocr_reports_a_missing_tesseract_engine(monkeypatch):
    monkeypatch.setattr(ocr_service, "_find_tesseract", lambda: None)

    result = ocr_service.extract_text(_sample_image())

    assert result == {
        "status": "unavailable",
        "code": "ocr_engine_missing",
        "text": None,
    }


def test_ocr_requires_both_english_and_tamil_language_data(monkeypatch):
    _mock_engine(monkeypatch, languages=("eng",))
    monkeypatch.setattr(
        pytesseract,
        "image_to_string",
        lambda *args, **kwargs: pytest.fail("OCR should not run without Tamil data"),
    )

    result = ocr_service.extract_text(_sample_image())

    assert result["status"] == "unavailable"
    assert result["code"] == "ocr_languages_missing"
    assert result["text"] == "tam"


@pytest.mark.parametrize(
    ("recognized_text", "expected_status", "expected_text"),
    [("  Water supply  ", "ready", "Water supply"), (" \n ", "empty", None)],
)
def test_ocr_distinguishes_recognized_text_from_no_text(
    monkeypatch, recognized_text, expected_status, expected_text
):
    _mock_engine(monkeypatch)

    def fake_image_to_string(image, *, lang, config, timeout):
        assert lang == ocr_service.LANGUAGE_ARGUMENT
        assert timeout == ocr_service.OCR_TIMEOUT_SECONDS
        return recognized_text

    monkeypatch.setattr(pytesseract, "image_to_string", fake_image_to_string)

    result = ocr_service.extract_text(_sample_image())

    assert result["status"] == expected_status
    assert result["text"] == expected_text


def test_ocr_reports_processing_timeout(monkeypatch):
    _mock_engine(monkeypatch)

    def timeout(*args, **kwargs):
        raise RuntimeError("timeout")

    monkeypatch.setattr(pytesseract, "image_to_string", timeout)

    result = ocr_service.extract_text(_sample_image())

    assert result["status"] == "error"
    assert result["code"] == "ocr_timed_out"
