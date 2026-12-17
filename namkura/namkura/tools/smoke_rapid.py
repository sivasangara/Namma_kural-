"""In-process smoke test for the rapid-report + volunteer API.

Runs against a throwaway SQLite file (never the live database) and uses the
real endpoints, so a PASS means the role checks and the lifecycle actually
happened - not that a helper was mocked.

    python tools/smoke_rapid.py
"""
import os
import sys
import tempfile
import time

TMP_DB = os.path.join(tempfile.mkdtemp(prefix="ns_smoke_"), "smoke.sqlite")
os.environ["SQLITE_PATH"] = TMP_DB
os.environ["USE_SQLITE_FALLBACK"] = "true"
os.environ["DATABASE_URL"] = f"sqlite:///{TMP_DB}"
os.environ["RAPID_RESPONSE_TARGET_SECONDS"] = "2"
for scope in ("RATE_LIMIT_RAPID", "RATE_LIMIT_REGISTER", "RATE_LIMIT_LOGIN",
              "RATE_LIMIT_ASSISTANT", "RATE_LIMIT_COMPLAINT"):
    os.environ[scope] = "200"

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend"))

from fastapi.testclient import TestClient  # noqa: E402

import main  # noqa: E402
from config import settings  # noqa: E402

client = TestClient(main.app)
# Entering the context runs the same lifespan the real server does
# (create tables -> additive migrations -> seed), so this test exercises the
# app exactly as it boots.
client.__enter__()
FAILS = []


def check(label, cond, extra=""):
    print(f"{'PASS' if cond else 'FAIL'}  {label}")
    if not cond:
        FAILS.append(f"{label} :: {str(extra)[:300]}")


def hdr(tok):
    return {"X-Admin-Token": tok}


PASSWORD = "Smoketest99!"


def make_citizen(name, mobile, email):
    reg = client.post("/api/auth/register", json={
        "display_name": name, "mobile": mobile, "email": email,
        "password": PASSWORD, "confirm_password": PASSWORD,
        "consent_terms": True, "preferred_language": "en"})
    if reg.status_code not in (200, 201):
        return None, reg
    login = client.post("/api/auth/login", json={"identifier": email, "password": PASSWORD})
    return login.json()["token"], reg


# --- accounts are created the way a real user creates them -----------------
tok_c, r1 = make_citizen("Smoke Citizen", "9876500001", "smoke1@test.in")
check("citizen can register and sign in", r1.status_code in (200, 201) and bool(tok_c), r1.text)
tok_c2, r2 = make_citizen("Smoke Citizen Two", "9876500002", "smoke2@test.in")
check("second citizen can register", bool(tok_c2), r2.text)
tok_sa, r3 = make_citizen("Smoke Staff Wannabe", "9876500003", "smoke3@test.in")
check("third citizen can register", bool(tok_sa), r3.text)

# --- registration can never hand out a role -------------------------------
sneaky = client.post("/api/auth/register", json={
    "display_name": "Sneaky", "mobile": "9876500009", "email": "sneaky@test.in",
    "password": PASSWORD, "confirm_password": PASSWORD, "consent_terms": True,
    "role": "admin"})
check("a role sent by the browser is ignored",
      sneaky.status_code in (200, 201) and sneaky.json()["account"]["role"] == "citizen",
      sneaky.text)

# --- the bootstrap admin is the only account that can approve -------------
admin = client.post("/api/auth/login", json={
    "identifier": settings.ADMIN_USERNAME or "admin",
    "password": settings.ADMIN_PASSWORD or "nammasolution"})
check("bootstrap admin can log in", admin.status_code == 200, admin.text)
tok_a = admin.json()["token"]

# --- RBAC on the write path ------------------------------------------------
anon = client.post("/api/rapid-reports", json={
    "kind": "fight", "description": "Fighting near the bus stop",
    "latitude": 12.985, "longitude": 80.220})
check("an anonymous visitor cannot raise a rapid report", anon.status_code == 401, anon.text)

outside = client.post("/api/rapid-reports", headers=hdr(tok_c), json={
    "kind": "crowd", "description": "A crowd somewhere else entirely",
    "latitude": 28.61, "longitude": 77.21})
check("a report outside the pilot area is refused, not queued",
      outside.status_code == 422, outside.text)

badkind = client.post("/api/rapid-reports", headers=hdr(tok_c), json={
    "kind": "alien", "description": "Something happened here",
    "latitude": 12.985, "longitude": 80.220})
check("an unknown incident kind is refused", badkind.status_code == 422, badkind.text)

# --- the happy path --------------------------------------------------------
created = client.post("/api/rapid-reports", headers=hdr(tok_c), json={
    "kind": "fight", "description": "Two groups arguing near the bus stop",
    "latitude": 12.9850, "longitude": 80.2200, "locality": "Perungudi"})
check("a signed-in citizen can raise a rapid report", created.status_code == 200, created.text)
body = created.json()
code = body.get("response_code", "")
check("the answer states the target is a target, not a promise",
      "TARGET" in body.get("target_note", ""), body)
check("the emergency numbers are shown", "112" in body.get("emergency_notice", ""), body)
rep = body.get("report", {})
check("the countdown starts from the configured target",
      0 < rep.get("seconds_remaining", 0) <= 2, rep)
check("nothing is claimed about a responder yet",
      rep.get("response_made") is False and rep.get("assigned_name") is None, rep)
check("the timeline holds only the citizen's own action",
      len(rep.get("events", [])) == 1 and rep["events"][0]["status"] == "Reported",
      rep.get("events"))

track = client.get(f"/api/rapid-reports/{code}")
check("the code alone is enough to track it", track.status_code == 200, track.text)
check("tracking leaks no reporter contact",
      "9876500001" not in track.text and "Smoke Citizen" not in track.text, track.text[:200])

mine = client.get("/api/rapid-reports/mine", headers=hdr(tok_c))
check("the reporter sees their own report",
      mine.status_code == 200 and any(x["response_code"] == code for x in mine.json()),
      mine.text[:200])
other = client.get("/api/rapid-reports/mine", headers=hdr(tok_c2))
check("another citizen does not see it",
      other.status_code == 200 and all(x["response_code"] != code for x in other.json()),
      other.text[:200])

# --- applying to volunteer grants nothing ---------------------------------
app = client.post("/api/volunteer-applications", headers=hdr(tok_c), json={
    "full_name": "Smoke Citizen", "service_area": "Perungudi",
    "reason": "I walk this area every evening"})
check("a citizen can apply to volunteer", app.status_code == 200, app.text)
role_after = client.get("/api/auth/me", headers=hdr(tok_c)).json()["account"]["role"]
check("applying did not change the role", role_after == "citizen", role_after)

dupe = client.post("/api/volunteer-applications", headers=hdr(tok_c), json={
    "full_name": "Smoke Citizen", "service_area": "Perungudi", "reason": "again"})
check("a second pending application is refused", dupe.status_code == 409, dupe.text)

as_citizen = client.get("/api/admin/volunteer-applications", headers=hdr(tok_c))
check("a citizen cannot read the approval queue", as_citizen.status_code == 403, as_citizen.text)
app_id = app.json()["id"]
selfapprove = client.post(f"/api/admin/volunteer-applications/{app_id}/approve",
                          headers=hdr(tok_c), json={})
check("a citizen cannot approve anyone, including themselves",
      selfapprove.status_code == 403, selfapprove.text)
wrongadmin = client.post(f"/api/admin/volunteer-applications/{app_id}/approve",
                         headers=hdr(tok_sa), json={})
check("a non-admin account cannot approve", wrongadmin.status_code == 403, wrongadmin.text)

approved = client.post(f"/api/admin/volunteer-applications/{app_id}/approve",
                       headers=hdr(tok_a), json={"note": "documents checked"})
check("an admin approval succeeds", approved.status_code == 200, approved.text)
vol_role = client.get("/api/auth/me", headers=hdr(tok_c)).json()["account"]["role"]
check("the volunteer role is granted server-side", vol_role == "volunteer", vol_role)

# --- duty, matching, and the lifecycle ------------------------------------
notonduty = client.get("/api/volunteer/incidents", headers=hdr(tok_c2))
check("a citizen cannot open the volunteer console", notonduty.status_code == 403, notonduty.text)

duty = client.put("/api/volunteer/me/duty", headers=hdr(tok_c), json={
    "on_duty": True, "share_location": True,
    "latitude": 12.9860, "longitude": 80.2210, "radius_km": 5})
check("a volunteer can go on duty with an opted-in location",
      duty.status_code == 200 and duty.json()["on_duty"] is True, duty.text)

nudge = client.put("/api/volunteer/me/duty", headers=hdr(tok_c), json={
    "on_duty": True, "share_location": False, "latitude": 1.0, "longitude": 1.0})
check("coordinates are ignored unless the volunteer opts in",
      nudge.status_code == 200 and nudge.json()["latitude"] == 12.986, nudge.text)

near = client.get("/api/volunteer/incidents", headers=hdr(tok_c),
                  params={"latitude": 12.985, "longitude": 80.220, "radius_km": 5})
rows = near.json()
check("the open incident is listed with a straight-line distance",
      near.status_code == 200 and len(rows) >= 1 and rows[0]["distance_km"] < 5, near.text[:200])

far = client.get("/api/volunteer/incidents", headers=hdr(tok_c),
                 params={"latitude": 13.250, "longitude": 80.400, "radius_km": 0.5})
check("an incident outside the search radius is not pushed as nearby",
      far.status_code == 200 and all(x["response_code"] != code for x in far.json()),
      far.text[:200])

early = client.post(f"/api/rapid-reports/{code}/arrived", headers=hdr(tok_c), json={})
check("arrival before accepting is refused", early.status_code == 409, early.text)

ack = client.post(f"/api/rapid-reports/{code}/acknowledge", headers=hdr(tok_c),
                  json={"note": "On my way, two minutes away"})
check("the volunteer can accept it", ack.status_code == 200, ack.text)
check("accepting is what stops the clock",
      ack.json().get("response_made") is True and ack.json().get("status") == "Acknowledged",
      ack.text[:200])

other_take = client.post(f"/api/rapid-reports/{code}/acknowledge", headers=hdr(tok_c2), json={})
check("a plain citizen cannot take any task", other_take.status_code == 403, other_take.text)

# a second approved volunteer, so "already taken" is tested between two peers
app2 = client.post("/api/volunteer-applications", headers=hdr(tok_sa), json={
    "full_name": "Smoke Staff Wannabe", "service_area": "Perungudi",
    "reason": "second applicant"})
app2_id = app2.json()["id"]
client.post(f"/api/admin/volunteer-applications/{app2_id}/approve", headers=hdr(tok_a), json={})
client.put("/api/volunteer/me/duty", headers=hdr(tok_sa), json={"on_duty": True})
peer_take = client.post(f"/api/rapid-reports/{code}/acknowledge", headers=hdr(tok_sa), json={})
check("a second volunteer cannot take an assigned report",
      peer_take.status_code == 409 and peer_take.json()["detail"] == "already_taken",
      peer_take.text)

arrive = client.post(f"/api/rapid-reports/{code}/arrived", headers=hdr(tok_c), json={})
check("the volunteer records arrival",
      arrive.status_code == 200 and arrive.json().get("status") == "On Scene", arrive.text[:200])

blank = client.post(f"/api/rapid-reports/{code}/clear", headers=hdr(tok_c), json={"note": "done"})
check("a one-word 'cleared' is not accepted", blank.status_code == 422, blank.text)

clear = client.post(f"/api/rapid-reports/{code}/clear", headers=hdr(tok_c),
                    json={"note": "The two groups separated before I arrived; area is calm."})
check("the volunteer closes it with their own words",
      clear.status_code == 200 and clear.json().get("status") == "Cleared", clear.text)
timeline = [e["status"] for e in clear.json().get("events", [])]
check("the timeline is the real sequence of recorded actions",
      timeline == ["Reported", "Acknowledged", "On Scene", "Cleared"], timeline)

after_close = client.post(f"/api/rapid-reports/{code}/acknowledge", headers=hdr(tok_sa), json={})
check("a closed incident cannot be reopened by another volunteer",
      after_close.status_code == 409 and after_close.json()["detail"] == "report_closed",
      after_close.text)

# --- escalation: nobody answered in time ---------------------------------
late = client.post("/api/rapid-reports", headers=hdr(tok_c2), json={
    "kind": "unauthorised_barricade",
    "description": "A barricade across the lane with no notice",
    "latitude": 12.9900, "longitude": 80.2300})
late_code = late.json()["response_code"]
time.sleep(3)
ebody = client.get(f"/api/rapid-reports/{late_code}").json()
check("an unanswered report escalates once the target passes",
      ebody["status"] == "Escalated" and ebody["target_passed"] is True
      and ebody["escalated_at"] is not None, ebody)
check("escalation never claims a responder",
      ebody["response_made"] is False and ebody["assigned_name"] is None, ebody)
check("the escalation is visible in the timeline",
      "Escalated" in [x["status"] for x in ebody["events"]], ebody["events"])

queue = client.get("/api/admin/rapid-reports", headers=hdr(tok_a), params={"scope": "escalated"})
check("the authority queue holds it",
      queue.status_code == 200 and any(x["response_code"] == late_code for x in queue.json()),
      queue.text[:200])
check("the authority view carries the reporter for follow-up",
      any(x["response_code"] == late_code and x.get("reporter_mobile") == "9876500002"
          for x in queue.json()), queue.text[:300])

citizen_queue = client.get("/api/admin/rapid-reports", headers=hdr(tok_c2))
check("a citizen cannot read the authority queue", citizen_queue.status_code == 403,
      citizen_queue.text)

still_open = client.post(f"/api/rapid-reports/{late_code}/acknowledge", headers=hdr(tok_c), json={})
check("an escalated report can still be taken late (and the escalation stays)",
      still_open.status_code == 200 and still_open.json()["status"] == "Acknowledged"
      and still_open.json()["escalated_at"] is not None, still_open.text[:200])

# --- cancelling ------------------------------------------------------------
stranger = client.post(f"/api/rapid-reports/{late_code}/cancel", headers=hdr(tok_sa), json={})
check("an unrelated account cannot cancel someone else's report",
      stranger.status_code == 403, stranger.text)
own = client.post(f"/api/rapid-reports/{late_code}/cancel", headers=hdr(tok_c2),
                  json={"note": "It was cleared by the shopkeepers"})
check("the reporter can cancel their own report", own.status_code == 200, own.text)

# --- roster + identity ----------------------------------------------------
roster = client.get("/api/admin/volunteers", headers=hdr(tok_a))
check("the admin roster lists the approved volunteer",
      roster.status_code == 200
      and any(x["display_name"] == "Smoke Citizen" for x in roster.json()), roster.text[:300])
check("the roster does not publish a volunteer's live position",
      "latitude" not in roster.text, roster.text[:200])

volunteer_id = client.get("/api/auth/me", headers=hdr(tok_c)).json()["account"]["id"]
verified = client.post(f"/api/admin/volunteers/{volunteer_id}/verify", headers=hdr(tok_a),
                       json={"note": "ID seen in person"})
me = client.get("/api/volunteer/me", headers=hdr(tok_c))
check("identity verification is recorded and visible to the volunteer",
      verified.status_code == 200 and me.json()["identity_verified"] is True,
      f"{verified.text} {me.text}")
verify_by_nonadmin = client.post(f"/api/admin/volunteers/{volunteer_id}/verify",
                                 headers=hdr(tok_sa), json={})
check("only an admin can mark identity verified",
      verify_by_nonadmin.status_code == 403, verify_by_nonadmin.text)

# --- the existing app still works ----------------------------------------
complaints = client.get("/api/complaints")
check("the complaint endpoints still respond", complaints.status_code == 200,
      complaints.text[:200])
health = client.get("/api/health").json()
check("health stays truthful about the assistant",
      "assistant" in health and health["prototype"] is True, health)

print()
print(f"throwaway database: {TMP_DB}")
print(f"{len(FAILS)} failure(s)")
for f in FAILS:
    print(" -", f)
sys.exit(1 if FAILS else 0)
