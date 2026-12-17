from __future__ import annotations

from datetime import timedelta


def create_road_complaint(client, **overrides):
    payload = {
        "name": "Route Test Citizen",
        "mobile": "9444112244",
        "email": "route-test@example.test",
        "category": "Road",
        "description": "Road hazard for route planning test.",
        "severity": "High",
        "ai_detected_issue": "Pothole",
        "latitude": 12.9155,
        "longitude": 80.2211,
        "locality": "Sholinganallur",
    }
    payload.update(overrides)
    response = client.post("/api/complaints", json=payload)
    assert response.status_code == 200, response.text
    return response.json()["complaint_code"]


def test_route_hazards_only_include_open_real_road_complaints_and_recent_pointers(
    fresh_client,
):
    from database import SessionLocal
    from models import Complaint, RouteHazardReport, utcnow

    active_point = {"latitude": 13.19, "longitude": 80.42}
    resolved_point = {"latitude": 13.20, "longitude": 80.43}
    demo_point = {"latitude": 13.21, "longitude": 80.44}
    create_road_complaint(fresh_client, **active_point)
    resolved_code = create_road_complaint(
        fresh_client,
        category="Road",
        ai_detected_issue="Road Crack",
        **resolved_point,
    )
    demo_code = create_road_complaint(
        fresh_client,
        category="Road",
        ai_detected_issue="Damaged Road",
        **demo_point,
    )
    db = SessionLocal()
    try:
        db.query(Complaint).filter_by(complaint_code=resolved_code).one().status = "Resolved"
        db.query(Complaint).filter_by(complaint_code=demo_code).one().is_demo = True
        db.add_all(
            [
                RouteHazardReport(
                    hazard_type="roadblock",
                    latitude=12.916,
                    longitude=80.221,
                    created_at=utcnow(),
                    expires_at=utcnow() + timedelta(hours=12),
                ),
                RouteHazardReport(
                    hazard_type="traffic",
                    latitude=12.916,
                    longitude=80.222,
                    created_at=utcnow() - timedelta(hours=13),
                    expires_at=utcnow() - timedelta(hours=1),
                ),
            ]
        )
        db.commit()
    finally:
        db.close()

    response = fresh_client.get("/api/route-planner/hazards")
    assert response.status_code == 200, response.text
    hazards = response.json()
    assert {item["source"] for item in hazards} == {"complaint", "community"}
    complaint = next(
        item
        for item in hazards
        if item["source"] == "complaint"
        and item["latitude"] == active_point["latitude"]
        and item["longitude"] == active_point["longitude"]
    )
    assert not any(
        item["source"] == "complaint"
        and (item["latitude"], item["longitude"]) in {
            (resolved_point["latitude"], resolved_point["longitude"]),
            (demo_point["latitude"], demo_point["longitude"]),
        }
        for item in hazards
    )
    pointer = next(
        item
        for item in hazards
        if item["source"] == "community"
        and item["latitude"] == 12.916
        and item["longitude"] == 80.221
    )
    assert complaint["kind"] == "Pothole"
    assert complaint["verified"] is False
    assert pointer["kind"] == "roadblock"
    assert pointer["verified"] is False
    assert all("description" not in item and "mobile" not in item for item in hazards)
    db = SessionLocal()
    try:
        assert db.query(RouteHazardReport).filter_by(hazard_type="traffic").count() == 0
    finally:
        db.close()


def test_community_hazard_pointer_is_validated_and_expires(fresh_client):
    payload = {
        "hazard_type": "waterlogging",
        "latitude": 12.916,
        "longitude": 80.221,
    }
    created = fresh_client.post("/api/route-planner/hazards", json=payload)
    assert created.status_code == 201, created.text
    assert created.json()["verified"] is False
    assert created.json()["expires_at"]

    listed = fresh_client.get("/api/route-planner/hazards")
    assert listed.status_code == 200
    assert any(item["source"] == "community" for item in listed.json())

    outside = fresh_client.post(
        "/api/route-planner/hazards",
        json={**payload, "latitude": 13.5},
    )
    assert outside.status_code == 422


def test_location_search_uses_nominatim_results_without_losing_place_label(
    fresh_client, monkeypatch
):
    import requests

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return [{"display_name": "Sholinganallur, Chennai", "lat": "12.9", "lon": "80.2"}]

    calls = []

    def fake_get(url, **kwargs):
        calls.append((url, kwargs))
        return FakeResponse()

    monkeypatch.setattr(requests, "get", fake_get)
    response = fresh_client.get("/api/location/search", params={"q": "Sholinganallur"})
    assert response.status_code == 200, response.text
    assert response.json() == [
        {
            "label": "Sholinganallur, Chennai",
            "latitude": 12.9,
            "longitude": 80.2,
        }
    ]
    assert calls[0][1]["params"]["q"] == "Sholinganallur"


def test_location_search_rejects_blank_query(fresh_client):
    response = fresh_client.get("/api/location/search", params={"q": "   "})
    assert response.status_code == 422
