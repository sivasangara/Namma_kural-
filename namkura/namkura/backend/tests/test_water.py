def test_water_endpoints_use_bundled_historical_dataset(fresh_client):
    availability = fresh_client.get("/api/water/availability")
    predictions = fresh_client.get("/api/water/predictions")
    consumption = fresh_client.get("/api/water/consumption")
    alerts = fresh_client.get("/api/water/alerts")
    recommendations = fresh_client.get("/api/water/recommendations")

    assert availability.status_code == 200
    assert availability.json()["mode"] == "historical_dataset"
    assert availability.json()["last_updated_at"] == "2020-12-03"
    assert availability.json()["measurements"]["reservoir_level_percent"] == 85.7
    assert availability.json()["measurements"]["reservoir_storage_mcft"] == 9472.0
    assert availability.json()["measurements"]["recent_rainfall_mm"] == 117.0
    assert availability.json()["source"]["license"] == "CC0: Public Domain"
    assert len(availability.json()["trend"]) == 30
    assert availability.json()["checked_at"]
    assert predictions.json()["available"] is True
    assert predictions.json()["is_historical"] is True
    assert predictions.json()["confidence"] is None
    assert [row["horizon_days"] for row in predictions.json()["forecasts"]] == [7, 15]
    assert consumption.json()["available"] is False
    assert alerts.json()["classification_available"] is True
    assert alerts.json()["classification"]["level"] == "green"
    assert alerts.json()["classification"]["historical"] is True
    assert recommendations.json()["personalized"] is True
    assert recommendations.json()["alert_level"] == "green"
    assert recommendations.json()["item_codes"]


def test_water_reports_reuse_existing_complaint_tracking_and_exclude_demo(fresh_client):
    response = fresh_client.post(
        "/api/complaints",
        json={
            "name": "Water Test Citizen",
            "mobile": "9444112301",
            "category": "Water",
            "description": "No water supply since yesterday in the street.",
            "severity": "Medium",
            "latitude": 12.9155,
            "longitude": 80.2211,
            "locality": "Sholinganallur",
            "district": "Chennai",
        },
    )
    assert response.status_code == 200, response.text
    code = response.json()["complaint_code"]

    reports = fresh_client.get("/api/water/reports?locality=Sholinganallur")
    assert reports.status_code == 200
    item = next(row for row in reports.json()["reports"] if row["complaint_code"] == code)
    assert item["latitude"] == 12.9155
    assert item["locality"] == "Sholinganallur"

    from database import SessionLocal
    from models import Complaint

    db = SessionLocal()
    try:
        db.query(Complaint).filter_by(complaint_code=code).one().is_demo = True
        db.commit()
    finally:
        db.close()

    reports = fresh_client.get("/api/water/reports?locality=Sholinganallur")
    assert code not in [row["complaint_code"] for row in reports.json()["reports"]]
