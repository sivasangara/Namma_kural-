"""Complaint endpoints: anonymous reporting still works, accounts link up,
staff actions are authorised and recorded."""
from __future__ import annotations

from conftest import admin_token, login, register, user_token

BASE_PAYLOAD = {
    "name": "Ravi Kumar",
    "mobile": "9444112233",
    "email": "ravi@example.test",
    "category": "Road",
    "description": "Deep pothole near the bus stop.",
    "severity": "High",
    "severity_reason": "Two-wheeler accidents reported here.",
    "ai_detected_issue": "Pothole",
    "ai_confidence": 81.5,
    "latitude": 12.9155,
    "longitude": 80.2211,
    "locality": "Sholinganallur",
    "zone": "Zone XV - Sholinganallur",
    "district": "Chennai",
    "taluk": "Sholinganallur",
}


def create(client, payload=None, token=None, **overrides):
    body = {**BASE_PAYLOAD, **(payload or {}), **overrides}
    headers = {"X-Admin-Token": token} if token else {}
    return client.post("/api/complaints", json=body, headers=headers)


def test_road_analysis_hints_map_to_road_damage_types(fresh_client):
    for hint, issue, category in (
        ("road crack", "Road Crack", "Road"),
        ("waterlogging", "Waterlogging", "Drainage"),
    ):
        response = fresh_client.post("/api/ai/analyze", data={"hint": hint})
        assert response.status_code == 200, response.text
        result = response.json()
        assert result["detected_issue"] == issue
        assert result["category"] == category
        assert result["label"] == "Prototype AI Analysis"


# ------------------------------------------------------------- anonymous flow
def test_anonymous_citizen_can_still_report(fresh_client):
    response = create(fresh_client)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["complaint_code"].startswith("NS-2026-")
    assert body["message"] == "complaint_registered"
    assert body["complaint"]["status"] == "Reported"
    # Demo routing is always labelled, never presented as an official handoff.
    assert "Demo Routing" in body["complaint"]["suggested_authority"]


def test_sms_receipt_is_queued_only_after_explicit_consent(fresh_client):
    from database import SessionLocal
    from models import Complaint, Notification

    response = create(
        fresh_client,
        mobile="9444112299",
        sms_consent=True,
    )
    assert response.status_code == 200, response.text

    db = SessionLocal()
    try:
        complaint = db.query(Complaint).filter_by(
            complaint_code=response.json()["complaint_code"]
        ).one()
        assert complaint.sms_consent_at is not None
        assert db.query(Notification).filter_by(
            complaint_id=complaint.id, channel="sms"
        ).count() == 1
    finally:
        db.close()

    without_consent = create(
        fresh_client,
        mobile="9444112288",
        sms_consent=False,
    )
    assert without_consent.status_code == 200, without_consent.text
    db = SessionLocal()
    try:
        complaint = db.query(Complaint).filter_by(
            complaint_code=without_consent.json()["complaint_code"]
        ).one()
        assert complaint.sms_consent_at is None
        assert db.query(Notification).filter_by(
            complaint_id=complaint.id, channel="sms"
        ).count() == 0
    finally:
        db.close()


def test_public_views_never_expose_citizen_contact(fresh_client):
    code = create(fresh_client).json()["complaint_code"]

    tracked = fresh_client.get(f"/api/complaints/{code}")
    assert tracked.status_code == 200
    for field in ("citizen_name", "citizen_mobile", "citizen_email", "name", "mobile", "email"):
        assert field not in tracked.json()

    listed = fresh_client.get("/api/complaints").json()
    assert all("mobile" not in row for row in listed)

    markers = fresh_client.get("/api/complaints/map").json()
    assert all("mobile" not in m and "description" not in m for m in markers)


def test_road_quality_groups_active_reports_and_excludes_demo_and_resolved(fresh_client):
    from database import SessionLocal
    from models import Complaint

    locality = "Road Analysis Test"
    pothole = create(fresh_client, locality=locality).json()["complaint_code"]
    crack = create(
        fresh_client,
        category="Road",
        ai_detected_issue="Road Crack",
        severity="Medium",
        locality=locality,
    ).json()["complaint_code"]
    waterlogging = create(
        fresh_client,
        category="Drainage",
        ai_detected_issue="Waterlogging",
        severity="High",
        latitude=12.916,
        longitude=80.222,
        locality=locality,
    ).json()["complaint_code"]
    resolved = create(
        fresh_client,
        category="Road",
        ai_detected_issue="Damaged Road",
        severity="High",
        locality=locality,
    ).json()["complaint_code"]
    demo = create(
        fresh_client,
        category="Road",
        ai_detected_issue="Pothole",
        severity="High",
        locality=locality,
    ).json()["complaint_code"]
    create(
        fresh_client,
        category="Garbage",
        ai_detected_issue="Garbage / Waste",
        severity="High",
        locality=locality,
    )

    db = SessionLocal()
    try:
        db.query(Complaint).filter_by(complaint_code=resolved).one().status = "Resolved"
        db.query(Complaint).filter_by(complaint_code=demo).one().is_demo = True
        db.commit()
    finally:
        db.close()

    response = fresh_client.get(
        "/api/complaints/road-quality", params={"locality": locality}
    )
    assert response.status_code == 200, response.text
    scores = response.json()
    same_cell = next(cell for cell in scores if cell["latitude"] == 12.916 and cell["longitude"] == 80.221)
    assert same_cell["active_damage_reports"] == 2
    assert same_cell["high_reports"] == 1
    assert same_cell["road_quality_score"] == 0
    assert len(scores) == 2

    filtered = fresh_client.get(
        "/api/complaints/road-quality", params={"locality": locality.lower()}
    )
    assert filtered.status_code == 200
    assert filtered.json() == scores


def test_road_dna_returns_history_repairs_and_labeled_risk(fresh_client):
    from database import SessionLocal
    from models import Complaint, RepairEvidence

    locality = "Road DNA Test"
    active = create(
        fresh_client,
        category="Road",
        ai_detected_issue="Road Crack",
        severity="Medium",
        locality=locality,
    ).json()["complaint_code"]
    resolved = create(
        fresh_client,
        category="Road",
        ai_detected_issue="Pothole",
        severity="High",
        locality=locality,
    ).json()["complaint_code"]
    db = SessionLocal()
    try:
        complaint = db.query(Complaint).filter_by(complaint_code=resolved).one()
        complaint.status = "Resolved"
        db.add(
            RepairEvidence(
                complaint_id=complaint.id,
                after_file="road-dna-test.jpg",
                description="Pothole repair completed.",
            )
        )
        db.commit()
    finally:
        db.close()

    response = fresh_client.get(
        "/api/complaints/road-dna", params={"locality": locality}
    )
    assert response.status_code == 200, response.text
    cells = response.json()
    assert len(cells) == 1
    cell = cells[0]
    assert cell["total_reports"] == 2
    assert cell["active_damage_reports"] == 1
    assert cell["resolved_reports"] == 1
    assert cell["repair_records"] == 1
    assert cell["issue_history"] == {"Road Crack": 1, "Pothole": 1}
    assert cell["road_quality_score"] == 40
    assert cell["future_risk_score"] == 42
    assert cell["future_risk_level"] == "Moderate"
    assert cell["includes_weather_data"] is False
    assert cell["last_repair_at"] is not None
    assert "description" not in cell and "complaint_code" not in cell


def test_contact_is_visible_only_to_staff(fresh_client):
    code = create(fresh_client).json()["complaint_code"]
    assert fresh_client.get(f"/api/complaints/admin/{code}").status_code == 401

    token = user_token(fresh_client)
    assert fresh_client.get(
        f"/api/complaints/admin/{code}", headers={"X-Admin-Token": token}
    ).status_code == 403

    admin = {"X-Admin-Token": admin_token(fresh_client)}
    detail = fresh_client.get(f"/api/complaints/admin/{code}", headers=admin)
    assert detail.status_code == 200
    assert detail.json()["citizen_mobile"] == BASE_PAYLOAD["mobile"]


# ------------------------------------------------------------- server validation
def test_unknown_severity_and_category_are_normalised(fresh_client):
    response = create(fresh_client, severity="Catastrophic", category="Alien Artefact")
    assert response.status_code == 200
    complaint = response.json()["complaint"]
    assert complaint["severity"] == "Medium"
    assert complaint["category"] == "Other"


def test_missing_required_fields_return_translatable_codes(fresh_client):
    payload = dict(BASE_PAYLOAD)
    del payload["name"]
    response = fresh_client.post("/api/complaints", json=payload)
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)
    assert "name" in response.json()["detail"]

    coordinates = dict(BASE_PAYLOAD)
    coordinates["latitude"] = "not-a-number"
    bad = fresh_client.post("/api/complaints", json=coordinates)
    assert bad.status_code == 422
    assert isinstance(bad.json()["detail"], str)


def test_complaint_creation_is_rate_limited(fresh_client, monkeypatch):
    from config import settings

    monkeypatch.setattr(settings, "RATE_LIMIT_COMPLAINT", 3)
    statuses = [create(fresh_client).status_code for _ in range(6)]
    assert 429 in statuses, statuses


# ------------------------------------------------------------------- linkage
def test_signed_in_report_is_linked_to_the_account_and_shown_in_mine(fresh_client):
    created = register(fresh_client, email="owner@example.test", mobile="9444000111")
    token = login(fresh_client, "owner@example.test").json()["token"]

    mine = create(fresh_client, token=token, mobile="9444000111", email="owner@example.test")
    assert mine.status_code == 200

    from database import SessionLocal
    from models import Complaint

    db = SessionLocal()
    try:
        row = db.query(Complaint).filter(
            Complaint.complaint_code == mine.json()["complaint_code"]
        ).one()
        assert row.account_id == created.json()["account"]["id"]
    finally:
        db.close()

    listing = fresh_client.get("/api/complaints/mine", headers={"X-Admin-Token": token})
    assert listing.status_code == 200
    codes = [c["complaint_code"] for c in listing.json()]
    assert mine.json()["complaint_code"] in codes


def test_mine_requires_login_and_does_not_show_others(fresh_client):
    assert fresh_client.get("/api/complaints/mine").status_code == 401

    token_a = user_token(fresh_client)
    token_b = user_token(fresh_client)
    code_a = create(fresh_client, token=token_a).json()["complaint_code"]

    listing_b = fresh_client.get("/api/complaints/mine", headers={"X-Admin-Token": token_b})
    assert code_a not in [c["complaint_code"] for c in listing_b.json()]


def test_a_reporters_form_input_cannot_attach_to_another_account(fresh_client):
    """Typing someone else's mobile number must not file a report under their
    signed-in identity — the account's own profile wins."""
    from database import SessionLocal
    from models import Account, Complaint

    victim = register(fresh_client, email="victimmobile@example.test", mobile="9000000001")
    victim_id = victim.json()["account"]["id"]
    attacker_token = user_token(fresh_client)

    response = create(fresh_client, token=attacker_token, mobile="9000000001")
    assert response.status_code == 200

    db = SessionLocal()
    try:
        row = db.query(Complaint).filter(
            Complaint.complaint_code == response.json()["complaint_code"]
        ).one()
        attacker = db.get(Account, row.account_id)
        assert attacker.id != victim_id
    finally:
        db.close()


# ---------------------------------------------------------------- status flow
def test_staff_can_update_status_and_it_is_audited(fresh_client):
    from database import SessionLocal
    from models import AuditLog

    code = create(fresh_client).json()["complaint_code"]
    admin = {"X-Admin-Token": admin_token(fresh_client)}

    updated = fresh_client.put(
        f"/api/complaints/{code}/status",
        headers=admin,
        json={"status": "Assigned", "remarks": "Sent to roads cell."},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["status"] == "Assigned"
    last = updated.json()["status_history"][-1]
    # The actor comes from the session, not the request body.
    assert last["updated_by"] == "System Administrator (admin)"

    resolved_without_evidence = fresh_client.put(
        f"/api/complaints/{code}/status",
        headers=admin,
        json={"status": "Resolved", "remarks": "ok", "updated_by": "Somebody Else"},
    )
    assert resolved_without_evidence.status_code == 422
    assert resolved_without_evidence.json()["detail"] == "resolution_needs_evidence"
    assert fresh_client.get(f"/api/complaints/{code}").json()["status"] == "Assigned"

    db = SessionLocal()
    try:
        events = db.query(AuditLog).filter(AuditLog.action == "complaint.status_changed").all()
        assert events, "status changes must leave an audit trail"
        assert any(code == e.entity_id for e in events)
    finally:
        db.close()


def test_citizen_cannot_change_status(fresh_client):
    code = create(fresh_client).json()["complaint_code"]
    token = user_token(fresh_client)
    response = fresh_client.put(
        f"/api/complaints/{code}/status",
        headers={"X-Admin-Token": token},
        json={"status": "Resolved", "remarks": "I fixed it myself"},
    )
    assert response.status_code == 403
    assert fresh_client.get(f"/api/complaints/{code}").json()["status"] == "Reported"


def test_rejecting_requires_a_remark(fresh_client):
    code = create(fresh_client).json()["complaint_code"]
    admin = {"X-Admin-Token": admin_token(fresh_client)}

    silent_reject = fresh_client.put(
        f"/api/complaints/{code}/status", headers=admin, json={"status": "Rejected"}
    )
    assert silent_reject.status_code == 422
    assert silent_reject.json()["detail"] == "remark_required_to_reject"

    with_remark = fresh_client.put(
        f"/api/complaints/{code}/status",
        headers=admin,
        json={"status": "Rejected", "remarks": "Duplicate of NS-2026-0001."},
    )
    assert with_remark.status_code == 200


def test_unknown_status_is_refused(fresh_client):
    code = create(fresh_client).json()["complaint_code"]
    admin = {"X-Admin-Token": admin_token(fresh_client)}
    response = fresh_client.put(
        f"/api/complaints/{code}/status", headers=admin, json={"status": "Magic"}
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "invalid_status"


def test_unknown_complaint_code(fresh_client):
    assert fresh_client.get("/api/complaints/NS-9999-9999").status_code == 404
    assert fresh_client.get("/api/complaints/NS-9999-9999").json()["detail"] == "complaint_not_found"


# ------------------------------------------------------------ seeded baseline
def test_seeded_reference_data_is_present(client):
    """The dashboard/analytics pages depend on these; seeding must stay intact."""
    assert client.get("/api/location/localities").status_code == 200
    assert len(client.get("/api/location/localities").json()["localities"]) == 18

    admin = {"X-Admin-Token": admin_token(client)}
    departments = client.get("/api/admin/departments", headers=admin).json()
    assert len(departments) >= 8

    demo = client.get("/api/complaints?include_demo=false").json()
    assert demo == [] or all(c["is_demo"] is False for c in demo)
    everything = client.get("/api/complaints").json()
    assert any(c["is_demo"] for c in everything), "demo records are labelled"


def test_health_reports_account_auth(client):
    health = client.get("/api/health").json()
    assert health["status"] == "ok"
    assert health["auth"]["mode"] == "accounts"
    assert "project_manager" in health["auth"]["roles"]
    assert health["auth"]["email_delivery"] is False
