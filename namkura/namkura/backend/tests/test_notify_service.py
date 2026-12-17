from __future__ import annotations

import base64
import urllib.parse

from services import notify_service


class _Response:
    status = 201

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


def test_twilio_sends_indian_mobile_as_e164(monkeypatch):
    from config import settings

    monkeypatch.setattr(settings, "SMS_ENABLED", True)
    monkeypatch.setattr(settings, "SMS_PROVIDER", "twilio")
    monkeypatch.setattr(settings, "TWILIO_ACCOUNT_SID", "ACtest")
    monkeypatch.setattr(settings, "TWILIO_AUTH_TOKEN", "test-token")
    monkeypatch.setattr(settings, "TWILIO_FROM_NUMBER", "+15005550006")
    monkeypatch.setattr(settings, "TWILIO_MESSAGING_SERVICE_SID", "")
    captured = {}

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["body"] = urllib.parse.parse_qs(request.data.decode("ascii"))
        captured["auth"] = request.get_header("Authorization")
        captured["timeout"] = timeout
        return _Response()

    monkeypatch.setattr(notify_service.urllib.request, "urlopen", fake_urlopen)
    result = notify_service.SmsGatewayProvider().send("9444112233", "Complaint received")

    expected_auth = base64.b64encode(b"ACtest:test-token").decode("ascii")
    assert result.status == "sent"
    assert captured["url"].endswith("/Accounts/ACtest/Messages.json")
    assert captured["body"]["To"] == ["+919444112233"]
    assert captured["body"]["From"] == ["+15005550006"]
    assert captured["body"]["Body"] == ["Complaint received"]
    assert captured["auth"] == f"Basic {expected_auth}"


def test_twilio_rejects_invalid_mobile_without_network(monkeypatch):
    from config import settings

    monkeypatch.setattr(settings, "SMS_ENABLED", True)
    monkeypatch.setattr(settings, "SMS_PROVIDER", "twilio")
    monkeypatch.setattr(settings, "TWILIO_ACCOUNT_SID", "ACtest")
    monkeypatch.setattr(settings, "TWILIO_AUTH_TOKEN", "test-token")
    monkeypatch.setattr(settings, "TWILIO_FROM_NUMBER", "+15005550006")
    monkeypatch.setattr(settings, "TWILIO_MESSAGING_SERVICE_SID", "")

    def unexpected_urlopen(*_args, **_kwargs):
        raise AssertionError("invalid phone number must not be sent")

    monkeypatch.setattr(notify_service.urllib.request, "urlopen", unexpected_urlopen)
    result = notify_service.SmsGatewayProvider().send("not-a-phone", "Complaint received")

    assert result.status == "failed"
    assert result.code == "invalid_phone"
