"""Assigned volunteers can work ordinary complaints without staff access."""
from __future__ import annotations

import struct
import zlib

from conftest import admin_token, login, register


def _verified_volunteer(client, suffix: str) -> tuple[int, str]:
    email = f"volunteer-{suffix}@example.test"
    created = register(client, email=email, mobile=f"944400{suffix:0>4}")
    assert created.status_code == 201, created.text
    account_id = created.json()["account"]["id"]
    admin = {"X-Admin-Token": admin_token(client)}
    promoted = client.patch(
        f"/api/admin/accounts/{account_id}",
        json={"role": "volunteer"},
        headers=admin,
    )
    assert promoted.status_code == 200, promoted.text
    token = login(client, email).json()["token"]
    headers = {"X-Admin-Token": token}
    profile = client.get("/api/volunteer/me", headers=headers)
    assert profile.status_code == 200, profile.text
    verified = client.post(
        f"/api/admin/volunteers/{account_id}/verify",
        json={"note": "Test identity verification"},
        headers=admin,
    )
    assert verified.status_code == 200, verified.text
    return account_id, token


def _complaint(client, suffix: str) -> str:
    response = client.post(
        "/api/complaints",
        json={
            "name": f"Reporter {suffix}",
            "mobile": "9444112233",
            "email": f"reporter-{suffix}@example.test",
            "category": "Road",
            "description": "A pothole needs repair near the bus stop.",
            "severity": "High",
            "severity_reason": "A safety concern was reported.",
            "ai_detected_issue": "Pothole",
            "latitude": 12.9155,
            "longitude": 80.2211,
            "locality": "Sholinganallur",
            "district": "Chennai",
            "taluk": "Sholinganallur",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()["complaint_code"]


def _png() -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    pixels = b"\x00" + b"\x00\x80\x00" * 2 + b"\x00" + b"\x00\x80\x00" * 2
    header = struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(pixels))
        + chunk(b"IEND", b"")
    )


def test_volunteer_sees_only_assigned_complaints_and_can_resolve_with_evidence(
    fresh_client, tmp_path, monkeypatch
):
    from config import settings

    monkeypatch.setattr(settings, "EVIDENCE_DIR", tmp_path)
    admin = {"X-Admin-Token": admin_token(fresh_client)}
    volunteer_id, volunteer_token = _verified_volunteer(fresh_client, "1101")
    other_id, other_token = _verified_volunteer(fresh_client, "1102")
    code = _complaint(fresh_client, "assigned")
    other_code = _complaint(fresh_client, "other")
    unassigned_code = _complaint(fresh_client, "unassigned")

    for complaint_code, account_id in ((code, volunteer_id), (other_code, other_id)):
        assigned = fresh_client.post(
            f"/api/repair/{complaint_code}/assign",
            json={"account_id": account_id, "remarks": "Volunteer assignment"},
            headers=admin,
        )
        assert assigned.status_code == 200, assigned.text

    volunteer_headers = {"X-Admin-Token": volunteer_token}
    listed = fresh_client.get("/api/volunteer/complaints", headers=volunteer_headers)
    assert listed.status_code == 200, listed.text
    assert [row["complaint_code"] for row in listed.json()] == [code]
    assert "citizen_mobile" not in listed.json()[0]

    own_view = fresh_client.get(f"/api/repair/{code}", headers=volunteer_headers)
    assert own_view.status_code == 200
    assert own_view.json()["can_upload_evidence"] is True
    other_view = fresh_client.get(f"/api/repair/{other_code}", headers=volunteer_headers)
    assert other_view.status_code == 200
    assert other_view.json()["can_upload_evidence"] is False
    assert unassigned_code not in [row["complaint_code"] for row in listed.json()]
    unassigned_view = fresh_client.get(
        f"/api/repair/{unassigned_code}", headers=volunteer_headers
    )
    assert unassigned_view.status_code == 200
    assert unassigned_view.json()["can_upload_evidence"] is False

    for unauthorized_code in (other_code, unassigned_code):
        forbidden = fresh_client.post(
            f"/api/repair/{unauthorized_code}/evidence",
            headers=volunteer_headers,
            data={"description": "Completed repair work."},
            files={"file": ("after.png", _png(), "image/png")},
        )
        assert forbidden.status_code == 403

    resolved = fresh_client.post(
        f"/api/repair/{code}/evidence",
        headers=volunteer_headers,
        data={"description": "Filled and levelled the reported pothole."},
        files={
            "before_file": ("before.png", _png(), "image/png"),
            "file": ("after.png", _png(), "image/png"),
        },
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["status"] == "Resolved"
    assert resolved.json()["can_upload_evidence"] is True

    performance = fresh_client.get("/api/volunteer/me", headers=volunteer_headers)
    assert performance.status_code == 200, performance.text
    assert performance.json()["completed_complaints"] == 1
    assert performance.json()["performance_level"] == 1
    assert performance.json()["government_posting_consideration"] is False


def test_urgent_report_becomes_assigned_repair_with_before_after_and_feedback(
    fresh_client, tmp_path, monkeypatch
):
    from config import settings

    monkeypatch.setattr(settings, "EVIDENCE_DIR", tmp_path)
    reporter = register(fresh_client, email="urgent-reporter@example.test")
    assert reporter.status_code == 201, reporter.text
    reporter_token = login(fresh_client, "urgent-reporter@example.test").json()["token"]
    reporter_headers = {"X-Admin-Token": reporter_token}
    _, volunteer_token = _verified_volunteer(fresh_client, "1103")
    volunteer_headers = {"X-Admin-Token": volunteer_token}
    duty = fresh_client.put(
        "/api/volunteer/me/duty",
        json={"on_duty": True},
        headers=volunteer_headers,
    )
    assert duty.status_code == 200, duty.text

    payload = {
        "kind": "obstruction",
        "description": "A damaged barrier blocks the public path.",
        "latitude": 12.9155,
        "longitude": 80.2211,
        "locality": "Sholinganallur",
    }
    created = fresh_client.post("/api/rapid-reports", json=payload, headers=reporter_headers)
    assert created.status_code == 200, created.text
    code = created.json()["response_code"]
    before = fresh_client.post(
        f"/api/rapid-reports/{code}/before-image",
        headers=reporter_headers,
        files={"file": ("before.png", _png(), "image/png")},
    )
    assert before.status_code == 200, before.text
    assert before.json()["has_before_photo"] is True

    accepted = fresh_client.post(
        f"/api/rapid-reports/{code}/acknowledge",
        json={"note": "Accepted by volunteer."},
        headers=volunteer_headers,
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["complaint_code"] == code
    assigned = fresh_client.get("/api/volunteer/complaints", headers=volunteer_headers)
    assert assigned.status_code == 200, assigned.text
    assert any(row["complaint_code"] == code for row in assigned.json())

    arrived = fresh_client.post(
        f"/api/rapid-reports/{code}/arrived",
        json={"note": "Reached the reported location."},
        headers=volunteer_headers,
    )
    assert arrived.status_code == 200, arrived.text
    premature_clear = fresh_client.post(
        f"/api/rapid-reports/{code}/clear",
        json={"note": "The obstruction has been cleared."},
        headers=volunteer_headers,
    )
    assert premature_clear.status_code == 409
    assert premature_clear.json()["detail"] == "completion_requires_repair_evidence"

    resolved = fresh_client.post(
        f"/api/repair/{code}/evidence",
        headers=volunteer_headers,
        data={"description": "Removed the damaged barrier and reopened the path."},
        files={"file": ("after.png", _png(), "image/png")},
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["status"] == "Resolved"
    evidence = resolved.json()["evidence"][0]
    assert evidence["has_before"] is True
    assert evidence["has_after"] is True
    reporter_view = fresh_client.get(
        f"/api/repair/{code}", headers=reporter_headers
    )
    assert reporter_view.status_code == 200, reporter_view.text
    assert reporter_view.json()["can_give_feedback"] is True
    assert reporter_view.json()["evidence"][0]["has_before"] is True

    public_status = fresh_client.get(f"/api/rapid-reports/{code}")
    assert public_status.status_code == 200
    assert public_status.json()["status"] == "Cleared"
    assert public_status.json()["complaint_code"] == code
    before_file = fresh_client.get(evidence["before_url"], headers=reporter_headers)
    after_file = fresh_client.get(evidence["after_url"], headers=reporter_headers)
    assert before_file.status_code == after_file.status_code == 200
    assert fresh_client.get(evidence["before_url"]).status_code == 401

    feedback = fresh_client.post(
        f"/api/repair/{code}/feedback",
        headers=reporter_headers,
        json={"verdict": "complete", "note": "The path is open now."},
    )
    assert feedback.status_code == 200, feedback.text
    assert feedback.json()["feedback"][0]["verdict"] == "complete"

    no_photo_report = fresh_client.post(
        "/api/rapid-reports", json=payload, headers=reporter_headers
    )
    assert no_photo_report.status_code == 200, no_photo_report.text
    no_photo_code = no_photo_report.json()["response_code"]
    accepted_without_photo = fresh_client.post(
        f"/api/rapid-reports/{no_photo_code}/acknowledge",
        json={"note": "Accepted by volunteer."},
        headers=volunteer_headers,
    )
    assert accepted_without_photo.status_code == 200, accepted_without_photo.text
    missing_before = fresh_client.post(
        f"/api/repair/{no_photo_code}/evidence",
        headers=volunteer_headers,
        data={"description": "Cleared the obstruction from the public path."},
        files={"file": ("after.png", _png(), "image/png")},
    )
    assert missing_before.status_code == 422
    assert missing_before.json()["detail"] == "before_photo_required"
    completed_without_original = fresh_client.post(
        f"/api/repair/{no_photo_code}/evidence",
        headers=volunteer_headers,
        data={"description": "Cleared the obstruction from the public path."},
        files={
            "before_file": ("before.png", _png(), "image/png"),
            "file": ("after.png", _png(), "image/png"),
        },
    )
    assert completed_without_original.status_code == 200, completed_without_original.text
    fallback_evidence = completed_without_original.json()["evidence"][0]
    assert fallback_evidence["has_before"] is True
    assert fresh_client.get(
        fallback_evidence["before_url"], headers=reporter_headers
    ).status_code == 200


def test_legacy_accepted_urgent_report_is_linked_to_assigned_complaints(fresh_client):
    from database import SessionLocal
    from models import RapidResponse, RapidResponseEvent, utcnow

    reporter = register(fresh_client, email="legacy-urgent-reporter@example.test")
    assert reporter.status_code == 201, reporter.text
    reporter_token = login(
        fresh_client, "legacy-urgent-reporter@example.test"
    ).json()["token"]
    volunteer_id, volunteer_token = _verified_volunteer(fresh_client, "1104")
    volunteer_headers = {"X-Admin-Token": volunteer_token}
    created = fresh_client.post(
        "/api/rapid-reports",
        headers={"X-Admin-Token": reporter_token},
        json={
            "kind": "obstruction",
            "description": "A damaged barrier blocks the public path.",
            "latitude": 12.9155,
            "longitude": 80.2211,
            "locality": "Sholinganallur",
        },
    )
    assert created.status_code == 200, created.text
    code = created.json()["response_code"]

    with SessionLocal() as db:
        report = db.query(RapidResponse).filter_by(response_code=code).one()
        now = utcnow()
        report.status = "On Scene"
        report.assigned_account_id = volunteer_id
        report.assigned_at = now
        report.acknowledged_at = now
        report.arrived_at = now
        db.add_all(
            [
                RapidResponseEvent(
                    response_id=report.id,
                    status="Acknowledged",
                    actor_account_id=volunteer_id,
                    actor_label="Test Volunteer",
                    actor_role="volunteer",
                    created_at=now,
                ),
                RapidResponseEvent(
                    response_id=report.id,
                    status="On Scene",
                    actor_account_id=volunteer_id,
                    actor_label="Test Volunteer",
                    actor_role="volunteer",
                    created_at=now,
                ),
            ]
        )
        db.commit()

    assigned = fresh_client.get(
        "/api/volunteer/complaints", headers=volunteer_headers
    )
    assert assigned.status_code == 200, assigned.text
    linked = next(row for row in assigned.json() if row["complaint_code"] == code)
    assert linked["status"] == "In Progress"

    tasks = fresh_client.get("/api/volunteer/my-tasks", headers=volunteer_headers)
    assert tasks.status_code == 200, tasks.text
    task = next(row for row in tasks.json() if row["response_code"] == code)
    assert task["complaint_code"] == code

    citizen_status = fresh_client.get(f"/api/rapid-reports/{code}")
    assert citizen_status.status_code == 200, citizen_status.text
    assert citizen_status.json()["status"] == "On Scene"
    assert citizen_status.json()["complaint_code"] == code


def test_legacy_cleared_report_reopens_until_repair_photos_are_uploaded(fresh_client):
    from database import SessionLocal
    from models import RapidResponse, RapidResponseEvent, utcnow

    reporter = register(fresh_client, email="legacy-cleared-reporter@example.test")
    assert reporter.status_code == 201, reporter.text
    reporter_token = login(
        fresh_client, "legacy-cleared-reporter@example.test"
    ).json()["token"]
    volunteer_id, volunteer_token = _verified_volunteer(fresh_client, "1105")
    volunteer_headers = {"X-Admin-Token": volunteer_token}
    created = fresh_client.post(
        "/api/rapid-reports",
        headers={"X-Admin-Token": reporter_token},
        json={
            "kind": "obstruction",
            "description": "A damaged barrier blocks the public path.",
            "latitude": 12.9155,
            "longitude": 80.2211,
            "locality": "Sholinganallur",
        },
    )
    assert created.status_code == 200, created.text
    code = created.json()["response_code"]

    with SessionLocal() as db:
        report = db.query(RapidResponse).filter_by(response_code=code).one()
        now = utcnow()
        report.status = "Cleared"
        report.assigned_account_id = volunteer_id
        report.assigned_at = now
        report.acknowledged_at = now
        report.arrived_at = now
        report.cleared_at = now
        report.outcome_note = "Cleared under the older workflow."
        db.add(
            RapidResponseEvent(
                response_id=report.id,
                status="Cleared",
                note=report.outcome_note,
                actor_account_id=volunteer_id,
                actor_label="Test Volunteer",
                actor_role="volunteer",
                created_at=now,
            )
        )
        db.commit()

    assigned = fresh_client.get(
        "/api/volunteer/complaints", headers=volunteer_headers
    )
    assert assigned.status_code == 200, assigned.text
    assert any(row["complaint_code"] == code for row in assigned.json())

    repair = fresh_client.get(f"/api/repair/{code}", headers=volunteer_headers)
    assert repair.status_code == 200, repair.text
    assert repair.json()["status"] == "In Progress"
    assert repair.json()["can_upload_evidence"] is True
    assert repair.json()["has_original_photo"] is False

    citizen_status = fresh_client.get(f"/api/rapid-reports/{code}")
    assert citizen_status.status_code == 200, citizen_status.text
    assert citizen_status.json()["status"] == "On Scene"
    assert citizen_status.json()["cleared_at"] is None
    assert "reopened" in citizen_status.json()["events"][-1]["note"].lower()


def test_unverified_volunteer_cannot_be_assigned(fresh_client):
    email = "pending-volunteer@example.test"
    created = register(fresh_client, email=email)
    account_id = created.json()["account"]["id"]
    admin = {"X-Admin-Token": admin_token(fresh_client)}
    promoted = fresh_client.patch(
        f"/api/admin/accounts/{account_id}",
        json={"role": "volunteer"},
        headers=admin,
    )
    assert promoted.status_code == 200, promoted.text
    code = _complaint(fresh_client, "requires-verification")

    assignment = fresh_client.post(
        f"/api/repair/{code}/assign",
        json={"account_id": account_id},
        headers=admin,
    )
    assert assignment.status_code == 422
    assert assignment.json()["detail"] == "volunteer_not_verified"


def test_assigned_complaints_endpoint_requires_volunteer_role(fresh_client):
    assert fresh_client.get("/api/volunteer/complaints").status_code == 401
    citizen = register(fresh_client, email="dashboard-citizen@example.test")
    assert citizen.status_code == 201, citizen.text
    token = login(fresh_client, "dashboard-citizen@example.test").json()["token"]
    response = fresh_client.get(
        "/api/volunteer/complaints",
        headers={"X-Admin-Token": token},
    )
    assert response.status_code == 403


def test_performance_levels_require_twenty_qualifying_complaints_for_level_five():
    from routes.volunteers import _performance_level

    assert _performance_level(0) == 1
    assert _performance_level(4) == 1
    assert _performance_level(5) == 2
    assert _performance_level(19) == 4
    assert _performance_level(20) == 5
    assert _performance_level(25) == 5


def test_repair_photo_ocr_is_on_demand_and_requires_evidence_access(
    fresh_client, tmp_path, monkeypatch
):
    from config import settings
    from services import ocr_service

    monkeypatch.setattr(settings, "EVIDENCE_DIR", tmp_path)
    calls = []

    def fake_extract(image_bytes):
        calls.append(image_bytes)
        return {"status": "ready", "code": None, "text": f"Photo {len(calls)}"}

    monkeypatch.setattr(ocr_service, "extract_text", fake_extract)
    admin = {"X-Admin-Token": admin_token(fresh_client)}
    volunteer_id, volunteer_token = _verified_volunteer(fresh_client, "1201")
    volunteer_headers = {"X-Admin-Token": volunteer_token}
    code = _complaint(fresh_client, "ocr-review")

    assigned = fresh_client.post(
        f"/api/repair/{code}/assign",
        json={"account_id": volunteer_id, "remarks": "Assigned for repair."},
        headers=admin,
    )
    assert assigned.status_code == 200, assigned.text
    view = fresh_client.get(f"/api/repair/{code}", headers=volunteer_headers)
    assert view.status_code == 200, view.text
    assert calls == []

    uploaded = fresh_client.post(
        f"/api/repair/{code}/evidence",
        headers=volunteer_headers,
        data={"description": "Completed the reported repair work."},
        files={
            "before_file": ("before.png", _png(), "image/png"),
            "file": ("after.png", _png(), "image/png"),
        },
    )
    assert uploaded.status_code == 200, uploaded.text
    evidence_id = uploaded.json()["evidence"][0]["id"]

    response = fresh_client.post(
        f"/api/repair/{code}/evidence/{evidence_id}/ocr",
        headers=volunteer_headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["review_only"] is True
    assert response.json()["languages"] == "eng+tam"
    assert response.json()["before"]["text"] == "Photo 1"
    assert response.json()["after"]["text"] == "Photo 2"
    assert len(calls) == 2

    forbidden = fresh_client.post(
        f"/api/repair/{code}/evidence/{evidence_id}/ocr"
    )
    assert forbidden.status_code == 403
    assert len(calls) == 2
