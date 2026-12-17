"""Area priority votes and immediate complaint reopening from citizen feedback."""
from __future__ import annotations

import struct
import zlib

from conftest import admin_token, login, register


def _report(client, suffix: str, *, token: str | None = None, **overrides) -> str:
    headers = {"X-Admin-Token": token} if token else {}
    payload = {
        "name": f"Reporter {suffix}",
        "mobile": "9444112233",
        "email": f"reporter-{suffix}@example.test",
        "category": "Road",
        "description": f"Problem requiring repair {suffix}.",
        "severity": "Medium",
        "severity_reason": "Needs attention.",
        "ai_detected_issue": "Road damage",
        "latitude": 12.9155,
        "longitude": 80.2211,
        "locality": "Test locality",
        "district": "Chennai",
        "taluk": "Sholinganallur",
        **overrides,
    }
    response = client.post("/api/complaints", json=payload, headers=headers)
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


def _add_repair_evidence(
    client, code: str, token: str, *, include_before: bool = True
) -> dict:
    files = {"file": ("after.png", _png(), "image/png")}
    if include_before:
        files["before_file"] = ("before.png", _png(), "image/png")
    response = client.post(
        f"/api/repair/{code}/evidence",
        headers={"X-Admin-Token": token},
        data={"description": "Completed and inspected the repair work."},
        files=files,
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_priority_vote_is_single_per_account_and_locality(fresh_client):
    voter = register(fresh_client, email="area-voter@example.test")
    assert voter.status_code == 201, voter.text
    token = login(fresh_client, "area-voter@example.test").json()["token"]
    headers = {"X-Admin-Token": token}
    first = _report(fresh_client, "vote1", category="Road", token=token)
    second = _report(fresh_client, "vote2", category="Water")
    different_area = _report(
        fresh_client, "vote3", category="Garbage", locality="Other locality"
    )

    assert fresh_client.post(f"/api/complaints/{first}/priority-vote").status_code == 401

    vote_one = fresh_client.post(
        f"/api/complaints/{first}/priority-vote", headers=headers
    )
    assert vote_one.status_code == 200, vote_one.text
    assert vote_one.json()["priority_vote_count"] == 1
    vote_two = fresh_client.post(
        f"/api/complaints/{second}/priority-vote", headers=headers
    )
    assert vote_two.status_code == 200, vote_two.text
    assert vote_two.json()["priority_vote_count"] == 1

    area_rows = fresh_client.get(
        "/api/complaints/priorities", params={"locality": "Test locality"}, headers=headers
    )
    assert area_rows.status_code == 200, area_rows.text
    by_code = {row["complaint_code"]: row for row in area_rows.json()}
    assert by_code[first]["priority_vote_count"] == 0
    assert by_code[first]["has_voted"] is False
    assert by_code[second]["priority_vote_count"] == 1
    assert by_code[second]["has_voted"] is True
    assert different_area not in by_code

    authority_rows = fresh_client.get(
        "/api/admin/complaints",
        headers={"X-Admin-Token": admin_token(fresh_client)},
    )
    assert authority_rows.status_code == 200, authority_rows.text
    authority_by_code = {
        row["complaint_code"]: row for row in authority_rows.json()
    }
    assert authority_by_code[first]["priority_vote_count"] == 0
    assert authority_by_code[second]["priority_vote_count"] == 1


def test_citizen_remains_feedback_reopens_and_flags_until_new_evidence(
    fresh_client, tmp_path, monkeypatch
):
    from config import settings
    from database import SessionLocal
    from models import CitizenFeedback, Complaint, ReviewRequest, StatusUpdate

    monkeypatch.setattr(settings, "EVIDENCE_DIR", tmp_path)
    registered = register(fresh_client, email="reopen-owner@example.test")
    assert registered.status_code == 201, registered.text
    owner_token = login(fresh_client, "reopen-owner@example.test").json()["token"]
    code = _report(fresh_client, "reopen", token=owner_token)
    admin = admin_token(fresh_client)
    _add_repair_evidence(fresh_client, code, admin)

    feedback = fresh_client.post(
        f"/api/repair/{code}/feedback",
        headers={"X-Admin-Token": owner_token},
        json={"verdict": "remains", "note": "The water still pools beside the repair."},
    )
    assert feedback.status_code == 200, feedback.text
    assert feedback.json()["status"] == "In Progress"

    with SessionLocal() as db:
        complaint = db.query(Complaint).filter_by(complaint_code=code).one()
        assert complaint.reopened_count == 1
        assert complaint.resolved_at is None
        assert db.query(CitizenFeedback).filter_by(complaint_id=complaint.id).one().note == (
            "The water still pools beside the repair."
        )
        review = db.query(ReviewRequest).filter_by(complaint_id=complaint.id).one()
        assert review.status == "open"
        assert db.query(StatusUpdate).filter_by(
            complaint_id=complaint.id, status="In Progress"
        ).count() == 1

    staff_headers = {"X-Admin-Token": admin}
    listed = fresh_client.get("/api/admin/complaints", headers=staff_headers)
    assert listed.status_code == 200, listed.text
    row = next(item for item in listed.json() if item["complaint_code"] == code)
    assert row["citizen_reported_unsolved"] is True
    assert row["unsolved_feedback_note"] == "The water still pools beside the repair."

    _add_repair_evidence(fresh_client, code, admin, include_before=False)
    listed_again = fresh_client.get("/api/admin/complaints", headers=staff_headers)
    row_again = next(item for item in listed_again.json() if item["complaint_code"] == code)
    assert row_again["status"] == "Resolved"
    assert row_again["citizen_reported_unsolved"] is False


def test_linked_reporter_can_view_and_submit_feedback_for_earlier_report(
    fresh_client, tmp_path, monkeypatch
):
    from config import settings

    monkeypatch.setattr(settings, "EVIDENCE_DIR", tmp_path)
    mobile = "9444112799"
    code = _report(fresh_client, "earlier-report", mobile=mobile)
    registered = register(
        fresh_client,
        email="linked-reporter@example.test",
        mobile=mobile,
    )
    assert registered.status_code == 201, registered.text
    owner_token = login(fresh_client, "linked-reporter@example.test").json()["token"]
    admin = admin_token(fresh_client)
    _add_repair_evidence(fresh_client, code, admin)

    repair = fresh_client.get(
        f"/api/repair/{code}", headers={"X-Admin-Token": owner_token}
    )
    assert repair.status_code == 200, repair.text
    assert repair.json()["is_owner"] is True
    assert repair.json()["can_give_feedback"] is True

    feedback = fresh_client.post(
        f"/api/repair/{code}/feedback",
        headers={"X-Admin-Token": owner_token},
        json={"verdict": "complete", "note": "The repaired area looks good."},
    )
    assert feedback.status_code == 200, feedback.text

    mine = fresh_client.get(
        "/api/complaints/mine", headers={"X-Admin-Token": owner_token}
    )
    assert mine.status_code == 200, mine.text
    report = next(item for item in mine.json() if item["complaint_code"] == code)
    assert report["verification_state"] == "citizen_confirmed"
    assert report["feedback_verdict"] == "complete"
    assert report["feedback_note"] == "The repaired area looks good."
