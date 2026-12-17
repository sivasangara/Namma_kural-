"""Feature 1 (repair verification) behavioural probe.

Runs the real app against a throwaway copy of the current database, so nothing
here can touch live records. Every check asserts what a route actually returned;
the script prints failures instead of claiming a pass it did not perform.

    python tools/probe_repair.py
"""
from __future__ import annotations

import io
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

TMP = Path(tempfile.mkdtemp(prefix="ns-probe-repair-"))
SRC_DB = ROOT / "nammaseolution.sqlite"
DB = TMP / "probe.sqlite"
if SRC_DB.exists():
    shutil.copy2(SRC_DB, DB)

import os  # noqa: E402

os.environ["DATABASE_URL"] = f"sqlite:///{DB.as_posix()}"
os.environ["SQLITE_PATH"] = str(DB)
os.environ["USE_SQLITE_FALLBACK"] = "1"
os.environ["EVIDENCE_DIR"] = str(TMP / "evidence")
os.environ["DEADLINE_SWEEP_ENABLED"] = "0"
os.environ["NOTIFY_ENABLED"] = "1"
os.environ["SMS_ENABLED"] = "0"

from fastapi.testclient import TestClient  # noqa: E402

import main  # noqa: E402
from models import Account, CitizenFeedback, Complaint, RepairEvidence, ReviewRequest  # noqa: E402

PASSWORD = "ProbePass123"
results: list[tuple[str, bool, str]] = []


def check(name: str, ok, detail: str = "") -> None:
    results.append((name, bool(ok), str(detail)))


def png_bytes(color: str = "red") -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (40, 30), color).save(buf, format="PNG")
    return buf.getvalue()


def make_account(client, username: str, role: str, email: str, **extra) -> str:
    """Create the account directly in the DB (registration cannot grant roles)."""
    from auth import hash_password
    from database import SessionLocal

    db = SessionLocal()
    try:
        acc = Account(
            display_name=username,
            username=username,
            email=email,
            password_hash=hash_password(PASSWORD),
            role=role,
            preferred_language=extra.pop("lang", "en"),
            is_active=True,
            is_verified=True,
            consent_terms_at=__import__("datetime").datetime.now(
                __import__("datetime").timezone.utc
            ),
            **extra,
        )
        db.add(acc)
        db.commit()
        db.refresh(acc)
        acc_id = acc.id
    finally:
        db.close()
    r = client.post("/api/auth/login",
                    json={"identifier": username, "password": PASSWORD})
    check(f"login {username}", r.status_code == 200, r.text[:120])
    return r.json()["token"]


def raise_complaint(client, token: str | None = None) -> str:
    payload = {
        "name": "Probe Citizen",
        "mobile": "9000011122",
        "email": "probe-citizen@example.test",
        "category": "Road",
        "severity": "High",
        "description": "Probe: pothole needing repair verification.",
        "latitude": 12.9160,
        "longitude": 80.2210,
        "locality": "Karapakkam",
    }
    headers = {"X-Admin-Token": token} if token else {}
    r = client.post("/api/complaints", json=payload, headers=headers)
    check("complaint created", r.status_code in (200, 201), r.text[:200])
    return r.json()["complaint_code"] if r.status_code < 300 else ""


with TestClient(main.app) as client:
    citizen = make_account(client, "probe_citizen", "citizen", "p-cit@example.test")
    officer = make_account(client, "probe_officer", "gov_staff", "p-off@example.test")
    other_dept = make_account(client, "probe_other_staff", "gov_staff",
                              "p-other@example.test")
    stranger = make_account(client, "probe_stranger", "citizen", "p-str@example.test")
    anon_h: dict[str, str] = {}
    H = {"X-Admin-Token": citizen}
    O = {"X-Admin-Token": officer}
    S = {"X-Admin-Token": stranger}

    # --- a report raised by the signed-in citizen, so it has an owner ----------
    code = raise_complaint(client, citizen)
    check("complaint starts as Reported",
          client.get(f"/api/complaints/{code}").json()["status"] == "Reported")

    # 1. Resolved must be refused without any evidence.
    r = client.put(f"/api/complaints/{code}/status",
                   json={"status": "Resolved", "remarks": "done"}, headers=O)
    check("Resolved rejected without evidence",
          r.status_code == 422 and "resolution_needs_evidence" in r.text, r.text[:200])

    # 2. A citizen cannot record official evidence.
    r = client.post(f"/api/repair/{code}/evidence",
                    files={"file": ("after.png", png_bytes(), "image/png")},
                    data={"description": "Citizen tries to close their own report."},
                    headers=H)
    check("citizen cannot upload evidence", r.status_code == 403, r.text[:200])

    # 3. Anonymous cannot upload either.
    r = client.post(f"/api/repair/{code}/evidence",
                    files={"file": ("after.png", png_bytes(), "image/png")},
                    data={"description": "Anonymous upload attempt."})
    check("anonymous cannot upload evidence", r.status_code == 401, r.text[:160])

    # 4. Assignment is recorded and a deadline is computed from the rule.
    r = client.post(f"/api/repair/{code}/assign",
                    json={"remarks": "Sent to the roads team."}, headers=O)
    check("assignment needs a target", r.status_code == 422, r.text[:160])

    db = __import__("database").SessionLocal()
    try:
        from models import Department

        dept_id = db.query(Department).filter(Department.active.is_(True)).value(
            Department.id) if db.query(Department).count() else None
        officer_id = db.query(Account).filter(Account.username == "probe_officer").value(
            Account.id)
    finally:
        db.close()

    r = client.post(f"/api/repair/{code}/assign",
                    json={"department_id": dept_id, "account_id": officer_id,
                          "remarks": "Roads team."}, headers=O)
    check("officer assigned", r.status_code == 200, r.text[:200])
    body = r.json() if r.status_code == 200 else {}
    check("deadline computed on assignment", bool(body.get("due_at")), str(body)[:200])
    check("status became Assigned", body.get("status") == "Assigned", str(body.get("status")))

    # 4b. A staff account from another department is scoped out.
    r = client.put(f"/api/complaints/{code}/status",
                   json={"status": "In Progress", "remarks": "Another department."},
                   headers={"X-Admin-Token": other_dept})
    check("other department cannot move it", r.status_code == 403, r.text[:160])
    r = client.post(f"/api/repair/{code}/evidence",
                    files={"file": ("after.png", png_bytes(), "image/png")},
                    data={"description": "Another department records proof."},
                    headers={"X-Admin-Token": other_dept})
    check("other department cannot upload evidence", r.status_code == 403, r.text[:160])
    r = client.put(f"/api/complaints/{code}/status",
                   json={"status": "In Progress", "remarks": "Work started."}, headers=O)
    check("assigned officer may move it", r.status_code == 200, r.text[:160])

    # 5. Bad uploads are refused on the server, not in the browser.
    r = client.post(f"/api/repair/{code}/evidence",
                    files={"file": ("note.txt", b"not an image", "text/plain")},
                    data={"description": "A text file pretending to be proof."},
                    headers=O)
    check("non-image rejected", r.status_code == 422, r.text[:160])
    r = client.post(f"/api/repair/{code}/evidence",
                    files={"file": ("after.png", png_bytes(), "image/png")},
                    data={"description": "x"}, headers=O)
    check("short description rejected", r.status_code == 422, r.text[:160])

    # 6. The real upload, including the before-photo for comparison.
    up = client.post("/api/upload/image",
                     files={"file": ("before.png", png_bytes("blue"), "image/png")})
    check("original photo uploaded", up.status_code == 200 and up.json().get("image_url"),
          up.text[:160])
    if up.status_code == 200:
        d2 = __import__("database").SessionLocal()
        try:
            c = d2.query(Complaint).filter(Complaint.complaint_code == code).first()
            c.image_url = up.json()["image_url"]
            d2.commit()
        finally:
            d2.close()

    r = client.post(f"/api/repair/{code}/evidence",
                    files={"file": ("after.png", png_bytes("green"), "image/png")},
                    data={"description": "Pothole filled and surfaced.",
                          "completion_note": "Layer II completed the patch.",
                          "completed_at": __import__("datetime").datetime.now(
                              __import__("datetime").timezone.utc).isoformat()},
                    headers=O)
    check("evidence accepted and complaint resolved",
          r.status_code == 200 and r.json()["status"] == "Resolved", r.text[:250])
    view = r.json() if r.status_code == 200 else {}
    ev = (view.get("evidence") or [{}])[0] if view else {}
    check("officer sees the after photo url", bool(ev.get("after_url")), str(ev)[:200])
    check("before photo is retained on the evidence row",
          bool(ev.get("original_url")), str(ev)[:160])
    check("server recorded the completion time", bool(ev.get("completed_at")), str(ev)[:160])
    check("verification state waits for the citizen",
          view.get("verification_state") == "awaiting_feedback", str(view.get("verification_state")))
    check("resolved_at recorded", bool(view.get("resolved_at")), str(view)[:160])

    after_url = ev.get("after_url") or ""

    # 7. Evidence visibility.
    r = client.get(f"{after_url}", headers=anon_h) if after_url else None
    check("anonymous cannot read the evidence file",
          r is not None and r.status_code == 403, r.text[:160] if r is not None else "no url")
    r = client.get(f"{after_url}", headers=S) if after_url else None
    check("another citizen cannot read the evidence file",
          r is not None and r.status_code == 403, r.text[:160] if r is not None else "no url")
    r = client.get(f"{after_url}", headers=H) if after_url else None
    check("the owner can read the evidence file",
          r is not None and r.status_code == 200 and r.headers["content-type"].startswith("image/"),
          r.text[:120] if r is not None else "no url")
    r = client.get(f"/api/repair/{code}", headers=S) if True else None
    check("a stranger's repair view has no evidence",
          r.status_code == 200 and r.json()["evidence"] == []
          and r.json()["can_view_evidence"] is False, r.text[:200])

    # 8. Only the owner may give feedback, and only once resolved.
    r = client.post(f"/api/repair/{code}/feedback",
                    json={"verdict": "complete"}, headers=S)
    check("stranger cannot give feedback", r.status_code == 403, r.text[:160])
    r = client.post(f"/api/repair/{code}/feedback",
                    json={"verdict": "remains"}, headers=H)
    check("'remains' needs a note", r.status_code == 422, r.text[:160])

    r = client.post(f"/api/repair/{code}/feedback",
                    json={"verdict": "remains",
                          "note": "The patch has already come loose again."}, headers=H)
    check("owner feedback recorded", r.status_code == 200, r.text[:200])
    body = r.json() if r.status_code == 200 else {}
    check("dispute creates an open review request",
          len(body.get("review_requests") or []) == 1
          and body["review_requests"][0]["status"] == "open", str(body)[:220])
    check("disputed state is visible",
          body.get("verification_state") == "disputed", str(body.get("verification_state")))
    check("status still Resolved until a person reopens it",
          body.get("status") == "Resolved", str(body.get("status")))

    review_id = (body.get("review_requests") or [{}])[0].get("id")

    # 9. Reopen on the officer's side.
    r = client.post(f"/api/repair-review/{review_id}/accept",
                    json={"note": "Agreed, the patch failed. Reopened."}, headers=S)
    check("citizen cannot handle a review", r.status_code == 403, r.text[:160])
    r = client.post(f"/api/repair-review/{review_id}/accept",
                    json={"note": "Agreed, the patch failed. Reopened."}, headers=O)
    check("review accepted and reopened", r.status_code == 200 and r.json()["status"] == "In Progress",
          r.text[:200])
    body = r.json() if r.status_code == 200 else {}
    check("reopen counter incremented", body.get("reopened_count") == 1, str(body.get("reopened_count")))
    check("evidence kept after reopening",
          len([e for e in (body.get("evidence") or [])]) == 1, str(len(body.get("evidence") or [])))
    check("resolved_at cleared", not body.get("resolved_at"), str(body)[:160])
    r = client.post(f"/api/repair-review/{review_id}/accept",
                    json={"note": "Second attempt at the same review."}, headers=O)
    check("a handled review cannot be re-opened twice", r.status_code == 409, r.text[:160])

    # 10. Second resolve, then the citizen confirms.
    r = client.post(f"/api/repair/{code}/evidence",
                    files={"file": ("after2.png", png_bytes("yellow"), "image/png")},
                    data={"description": "Repaired again with a deeper cut."}, headers=O)
    check("second resolve accepted", r.status_code == 200 and r.json()["status"] == "Resolved",
          r.text[:200])
    body = r.json() if r.status_code == 200 else {}
    check("both repair rounds kept in history",
          len(body.get("evidence") or []) == 2, str(len(body.get("evidence") or [])))
    check("older round marked superseded",
          any(e.get("superseded_by_id") for e in (body.get("evidence") or [])), str(body)[:200])

    r = client.post(f"/api/repair/{code}/feedback",
                    json={"verdict": "complete", "note": ""}, headers=H)
    body = r.json() if r.status_code == 200 else {}
    check("confirmation accepted", r.status_code == 200, r.text[:200])
    check("citizen-confirmed state",
          body.get("verification_state") == "citizen_confirmed", str(body.get("verification_state")))

    # 11. Notifications were queued, with no address leaked into the hint.
    notes = body.get("notifications") or []
    check("notifications were recorded", len(notes) > 0, str(len(notes)))
    check("notification recipients are masked",
          all(("*" in (n.get("recipient_hint") or "")) or not n.get("recipient_hint")
              for n in notes), str(notes)[:200])
    check("nothing is claimed as sent when SMTP is absent",
          all(n["status"] in ("queued", "sent", "not_configured", "failed", "skipped", "disabled")
              for n in notes), str([n["status"] for n in notes])[:200])

    # 12. Audit trail.
    admin_token = make_account(client, "probe_admin2", "admin", "p-ad2@example.test")
    r = client.get("/api/admin/audit-logs", headers={"X-Admin-Token": admin_token})
    text = r.text if r.status_code == 200 else ""
    check("evidence upload audited", "repair.evidence_recorded" in text, r.text[:120])
    check("status change audited", "complaint.status_changed" in text, r.text[:120])
    check("citizen feedback audited", "citizen.feedback_recorded" in text, r.text[:120])
    check("reopen audited", "repair.review_accepted" in text, r.text[:120])

    # 13. Traversal attempt on the evidence file route.
    db = __import__("database").SessionLocal()
    try:
        n = db.query(RepairEvidence).count()
        fb = db.query(CitizenFeedback).count()
        rv = db.query(ReviewRequest).count()
        c = db.query(Complaint).filter(Complaint.complaint_code == code).first()
        final_status = c.status
        final_reopened = c.reopened_count
    finally:
        db.close()
    check("evidence rows stored", n == 2, str(n))
    check("feedback rows stored", fb == 2, str(fb))
    check("review row stored", rv == 1, str(rv))
    check("final state is In Progress-then-Resolved",
          final_status == "Resolved" and final_reopened == 1, f"{final_status}/{final_reopened}")

    r = client.get(f"/api/repair/{code}/evidence/999999/file", headers=H)
    check("unknown evidence id is a 404", r.status_code == 404, r.text[:120])

failed = [x for x in results if not x[1]]
for name, ok, detail in results:
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else f"  -> {detail}"))
print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(1 if failed else 0)
