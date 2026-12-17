"""API endpoint integration tests using FastAPI TestClient."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from api.main import app
from data.network import GRAPH_PATH
from model.predict import DEFAULT_BUNDLE_PATH


@pytest.fixture(scope="module")
def client():
    if not GRAPH_PATH.exists() or not DEFAULT_BUNDLE_PATH.exists():
        pytest.skip("Cached graph or model bundle not built yet")
    with TestClient(app) as c:
        yield c


def test_health_and_places(client: TestClient):
    r_health = client.get("/health")
    assert r_health.status_code == 200
    h = r_health.json()
    assert h["status"] == "ok"
    assert h["graph_loaded"] is True
    assert h["model_loaded"] is True
    assert h["is_simulated"] is True
    assert h["num_places"] == 24
    assert h["num_corridors"] == 14

    r_places = client.get("/places")
    assert r_places.status_code == 200
    p = r_places.json()
    assert len(p["places"]) == 24
    assert len(p["corridors"]) == 14


def test_predict_route_forecast_and_validation(client: TestClient):
    r_pred = client.post("/predict", json={"hour": 9, "is_weekend": False, "rain_intensity": 0.0})
    assert r_pred.status_code == 200
    assert len(r_pred.json()["forecasts"][0]["segments"]) > 0

    r_route = client.post(
        "/route",
        json={
            "origin_id": "tambaram",
            "destination_id": "egmore",
            "departure_hour": 9,
            "is_weekend": False,
            "rain_intensity": 0.0,
        },
    )
    assert r_route.status_code == 200
    body = r_route.json()
    assert body["fastest_route"]["travel_time_min"] > 0
    assert body["alternative_route"]["travel_time_min"] > 0

    r_fc = client.post(
        "/forecast",
        json={"origin_id": "tambaram", "destination_id": "egmore", "start_hour": 0},
    )
    assert r_fc.status_code == 200
    assert len(r_fc.json()["hourly_forecast"]) == 24

    # Invalid identical OD should fail Pydantic validation (422)
    r_bad = client.post("/route", json={"origin_id": "egmore", "destination_id": "egmore", "departure_hour": 9})
    assert r_bad.status_code == 422
