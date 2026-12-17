from __future__ import annotations

import re
from types import SimpleNamespace

import requests


def test_traffic_pulse_page_serves_dashboard_bundle_and_site_shell(client):
    response = client.get("/traffic-pulse.html")

    assert response.status_code == 200
    assert 'id="site-header"' in response.text
    assert 'id="site-footer"' in response.text
    assert 'data-page-title="page.traffic_pulse"' in response.text

    assets = re.findall(r'(?:src|href)="(/traffic-pulse-assets/[^"]+)', response.text)
    assert len(assets) == 2
    assert all(client.get(asset).status_code == 200 for asset in assets)


def test_traffic_proxy_forwards_payload_and_returns_api_response(client, monkeypatch):
    from routes import traffic

    captured = {}

    def fake_request(method, url, **kwargs):
        captured.update(method=method, url=url, **kwargs)
        return SimpleNamespace(
            content=b'{"ok":true}',
            status_code=200,
            headers={"content-type": "application/json"},
        )

    monkeypatch.setattr(traffic.requests, "request", fake_request)

    response = client.post(
        "/api/traffic/route?source=test",
        json={"origin_id": "tambaram", "destination_id": "egmore"},
    )

    assert response.status_code == 200
    assert response.json() == {"ok": True}
    assert captured["method"] == "POST"
    assert captured["url"] == "http://127.0.0.1:8001/route"
    assert captured["params"] == [("source", "test")]
    assert captured["headers"]["content-type"] == "application/json"


def test_traffic_proxy_reports_unavailable_service(client, monkeypatch):
    from routes import traffic

    def failed_request(*_args, **_kwargs):
        raise requests.ConnectionError("service offline")

    monkeypatch.setattr(traffic.requests, "request", failed_request)

    response = client.get("/api/traffic/places")

    assert response.status_code == 503
    assert response.json()["detail"] == "traffic_service_unavailable"
