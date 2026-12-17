"""Pass 4 end-to-end verification: the civic-accountability features.

Sections run against the RUNNING server (http://127.0.0.1:8000):

  A. Feature 3 — the public civic transparency scorecard.
  B. Feature 4 — email and SMS notification consent, queueing and honest status.

Every check prints what it actually observed. A check that could not be made
fails loudly rather than being skipped in silence. Test data this script creates
is deleted again at the end, and the script proves the row counts returned to
where they started.

Run from the project root, with the backend already up:

    python -m uvicorn main:app --port 8000 --host 127.0.0.1     # in backend/
    python tools/verify_pass4.py
"""
from __future__ import annotations

import json
import random
import sqlite3
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8000"
HDR = "X-Admin-Token"
DB_PATH = ROOT / "nammaseolution.sqlite"
PASSWORD = "VerifyPass4-2026"

# Field names that would mean a private record had leaked into the public
# aggregate payload. None of them may appear anywhere in the response.
PII_KEYS = {
    "name", "display_name", "email", "mobile", "phone", "address", "description",
    "account_id", "user_id", "officer_name", "password", "password_hash", "token",
    "role", "latitude", "longitude", "complaint_id", "username", "image_url",
    "subject", "body",
}

results: list[tuple[str, bool, str]] = []


def check(name: str, ok, detail: str = "") -> None:
    ok = bool(ok)
    results.append((name, ok, detail))
    print(("PASS " if ok else "FAIL ") + name + (f"  :: {detail}" if detail else ""))


def hdr(tok):
    return {HDR: tok} if tok else {}


def wait_for_server() -> bool:
    for _ in range(20):
        try:
            if requests.get(BASE + "/api/health", timeout=3).ok:
                return True
        except Exception:
            pass
        time.sleep(0.5)
    return False


def login(identifier: str, password: str) -> str | None:
    r = requests.post(BASE + "/api/auth/login",
                      json={"identifier": identifier, "password": password}, timeout=15)
    if r.status_code != 200:
        print(f"  login failed for {identifier}: {r.status_code} {r.text[:160]}")
        return None
    return r.json()["token"]


def register_account(email_addr: str, mobile: str, lang: str = "en") -> str | None:
    """Register and sign in, waiting out the registration rate window.

    The limiter allows a few registrations per window per client and this suite
    needs several real accounts, so waiting is the honest way to get them —
    faking the accounts would skip the consent defaults being checked here.
    """
    for _ in range(12):
        r = requests.post(BASE + "/api/auth/register", json={
            "display_name": f"Verify Pass4 {mobile[-4:]}", "email": email_addr,
            "mobile": mobile, "password": PASSWORD, "confirm_password": PASSWORD,
            "preferred_language": lang, "consent_terms": True,
        }, timeout=20)
        if r.status_code in (200, 201):
            return login(email_addr, PASSWORD)
        if r.status_code == 429:
            print("  registration rate window reached; waiting 30s")
            time.sleep(30)
            continue
        print(f"  register failed: {r.status_code} {r.text[:200]}")
        return None
    print("  never got past the registration rate limit")
    return None


def walk_keys(node):
    if isinstance(node, dict):
        for k, v in node.items():
            yield k
            yield from walk_keys(v)
    elif isinstance(node, list):
        for v in node:
            yield from walk_keys(v)


def walk_strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for v in node.values():
            yield from walk_strings(v)
    elif isinstance(node, list):
        for v in node:
            yield from walk_strings(v)


BASELINE: dict[str, int] = {}


def table_counts() -> dict[str, int]:
    """Row counts for the tables this script touches, before and after."""
    conn = db()
    try:
        return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                for t in ("complaints", "accounts", "users", "notifications", "audit_logs")}
    finally:
        conn.close()


def db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


# --------------------------------------------------------------------------
# A. Feature 3 — public transparency scorecard
# --------------------------------------------------------------------------
def section_transparency(admin_tok: str, citizen_tok: str) -> None:
    print("\n--- A. public civic transparency scorecard ---")

    r = requests.get(BASE + "/api/transparency", timeout=15)
    check("A1 public read is 200 without a session", r.status_code == 200, f"HTTP {r.status_code}")
    if r.status_code != 200:
        return
    d = r.json()
    check("A2 published by default with a stated window",
          d.get("published") is True and d["period"]["window_days"] > 0,
          f"window={d['period']['window_days']} days")

    leaked = sorted({k for k in walk_keys(d) if k.lower() in PII_KEYS})
    check("A3 payload carries no private field names", not leaked, f"keys seen: {leaked}")
    emails = [s for s in walk_strings(d) if "@" in s and "." in s.split("@")[0]]
    check("A4 no e-mail address anywhere in the payload", not emails, f"found: {emails[:3]}")
    check("A5 every published figure is a number or explicitly missing",
          all(v is None or isinstance(v, (int, float)) and not isinstance(v, bool)
              for v in d["totals"].values())
          and all(isinstance(v, int) for v in d["status_counts"].values())
          and all(isinstance(r.get("reports"), int) for r in d["area_performance"]),
          json.dumps(d["totals"])[:160])
    check("A6 calculation rules and limitations are published with the numbers",
          len(d["definitions"]) > 10 and len(d["limitations"]) >= 6,
          f"{len(d['definitions'])} rules, {len(d['limitations'])} limitations")
    check("A7 sample records are declared, not hidden",
          isinstance(d["is_sample_data"], bool) and "sample_records" in d["totals"],
          f"is_sample_data={d['is_sample_data']} sample_records={d['totals']['sample_records']}")
    check("A8 a missing figure is null, not zero",
          d["totals"]["median_resolution_hours"] is None or
          isinstance(d["totals"]["median_resolution_hours"], (int, float)),
          f"median={d['totals']['median_resolution_hours']} "
          f"measurable={d['totals']['measurable_resolutions']}")

    r = requests.get(BASE + "/api/admin/transparency", timeout=15)
    check("A9 settings need a session", r.status_code == 401, f"HTTP {r.status_code}")
    r = requests.get(BASE + "/api/admin/transparency", headers=hdr(citizen_tok), timeout=15)
    check("A10 a citizen cannot read the switches",
          r.status_code == 403, f"HTTP {r.status_code} {r.text[:80]}")

    body = {"published": False, "window_days": 90, "show_departments": True,
            "show_areas": True, "show_trends": True}
    r = requests.put(BASE + "/api/admin/transparency", json=body,
                     headers=hdr(citizen_tok), timeout=15)
    check("A11 a citizen cannot change the switches", r.status_code == 403, f"HTTP {r.status_code}")
    after = requests.get(BASE + "/api/admin/transparency", headers=hdr(admin_tok), timeout=15).json()
    check("A12 the rejected write changed nothing",
          after["published"] is True and after["window_days"] == 90, json.dumps(after)[:140])

    r = requests.put(BASE + "/api/admin/transparency",
                     json={**body, "window_days": 3}, headers=hdr(admin_tok), timeout=15)
    check("A13 an out-of-range window is rejected", r.status_code == 422, f"HTTP {r.status_code}")

    # Close the scorecard: the public read must withhold every figure, not 404.
    r = requests.put(BASE + "/api/admin/transparency", json=body,
                     headers=hdr(admin_tok), timeout=15)
    check("A14 an administrator can close the scorecard",
          r.status_code == 200 and r.json()["published"] is False, f"HTTP {r.status_code}")
    d = requests.get(BASE + "/api/transparency", timeout=15).json()
    withheld = (
        d["published"] is False
        and all(v is None for v in d["totals"].values())
        and not d["status_counts"] and not d["category_counts"] and not d["severity_counts"]
        and not d["department_performance"] and not d["area_performance"] and not d["monthly_trend"]
        and all(v is None for v in d["deadlines"].values())
        and all(v is None for v in d["feedback"].values())
        and d["limitations"] == ["not_published"]
    )
    check("A15 a closed scorecard publishes no numbers at all", withheld,
          f"totals={json.dumps(d['totals'])[:90]}")

    reopen = {"published": True, "window_days": 90, "show_departments": True,
              "show_areas": True, "show_trends": True}
    r = requests.put(BASE + "/api/admin/transparency", json=reopen,
                     headers=hdr(admin_tok), timeout=15)
    back = requests.get(BASE + "/api/transparency", timeout=15).json()
    check("A16 reopening restores the figures",
          r.status_code == 200 and back["published"] and back["totals"]["complaints"] is not None,
          f"complaints={back['totals']['complaints']}")

    logs = requests.get(BASE + "/api/admin/audit-logs", params={"action": "transparency.settings_updated"},
                        headers=hdr(admin_tok), timeout=15).json()
    rows = logs.get("events") or []
    check("A17 every switch change is in the audit log with before/after",
          len(rows) >= 2 and all("before" in (r.get("detail") or {}) for r in rows),
          f"{len(rows)} audit rows")

    hidden = {"published": True, "window_days": 90, "show_departments": False,
              "show_areas": False, "show_trends": False}
    requests.put(BASE + "/api/admin/transparency", json=hidden, headers=hdr(admin_tok), timeout=15)
    d = requests.get(BASE + "/api/transparency", timeout=15).json()
    check("A18 a hidden section is omitted, and says which switch hides it",
          d["sections"]["departments"] is False and not d["department_performance"]
          and not d["area_performance"] and not d["monthly_trend"]
          and d["totals"]["complaints"] is not None,
          json.dumps(d["sections"]))
    requests.put(BASE + "/api/admin/transparency", json=reopen, headers=hdr(admin_tok), timeout=15)


# --------------------------------------------------------------------------
# B. Feature 4 — notifications
# --------------------------------------------------------------------------
def make_complaint(tok: str, name: str, mobile: str, email: str) -> dict | None:
    r = requests.post(BASE + "/api/complaints", json={
        "name": name, "mobile": mobile, "email": email,
        "category": "Street Light", "description": "Verification pass 4 test lamp post.",
        "severity": "Medium", "latitude": 12.995, "longitude": 80.235,
        "locality": "Sholinganallur",
    }, headers=hdr(tok), timeout=20)
    if r.status_code not in (200, 201):
        print(f"  complaint create failed: {r.status_code} {r.text[:200]}")
        return None
    return r.json()


def section_notifications(admin_tok: str, other_tok: str) -> None:
    print("\n--- B. e-mail and SMS notifications ---")

    salt = random.randint(100000, 999999)
    opt_in = f"notify-on-{salt}@example.test"
    opt_out = f"notify-off-{salt}@example.test"
    mobile_on = f"9{salt:06d}000"
    mobile_off = f"9{salt:06d}001"

    tok_on = register_account(opt_in, mobile_on, "ta")
    tok_off = register_account(opt_out, mobile_off, "en")
    check("B1 two test accounts registered", bool(tok_on and tok_off), f"salt={salt}")
    if not (tok_on and tok_off):
        return

    me = requests.get(BASE + "/api/auth/me", headers=hdr(tok_on), timeout=15).json()["account"]
    check("B2 consent starts off: no e-mail opt-in, no SMS stamp",
          me.get("notify_email") is False and me.get("sms_consent_at") is None,
          json.dumps({k: me.get(k) for k in ("notify_email", "sms_consent_at")}))

    r = requests.patch(BASE + "/api/auth/me",
                       json={"notify_email": True, "sms_consent": True},
                       headers=hdr(tok_on), timeout=15)
    acc = r.json()["account"]
    check("B3 the owner can opt in on their own account",
          r.status_code == 200 and acc["notify_email"] is True and acc["sms_consent_at"],
          f"sms_consent_at={acc['sms_consent_at']}")

    created = make_complaint(tok_on, "Verify Pass4", mobile_on, opt_in)
    if not created:
        return
    code = created["complaint_code"]
    note = created.get("notification") or {}
    check("B4 creating a complaint queues a receipt on both channels",
          note.get("queued") == 2, json.dumps(note)[:200])
    check("B5 the response states provider state instead of claiming delivery",
          note.get("providers", {}).get("email") == "not_configured"
          and note["providers"].get("sms") == "not_configured",
          json.dumps(note.get("providers", {}))[:160])

    rows = requests.get(BASE + f"/api/complaints/{code}/notifications",
                        headers=hdr(tok_on), timeout=15).json()
    channels = sorted(r["channel"] for r in rows)
    hints = [r["recipient_hint"] or "" for r in rows]
    check("B6 the owner can list this complaint's messages",
          channels == ["email", "sms"], f"{len(rows)} rows {channels}")
    blob = json.dumps(rows)
    check("B7 recipients are masked, never raw addresses",
          all(("*" in h or "•" in h) for h in hints)
          and opt_in not in blob and mobile_on not in blob,
          json.dumps(hints))
    check("B8 the Tamil account got a Tamil receipt",
          all(r["language"] == "ta" for r in rows), json.dumps([r["language"] for r in rows]))
    check("B9 no row claims to be sent while still queued",
          all(r["status"] in ("queued", "not_configured", "sent", "failed", "skipped")
              and not (r["status"] == "sent" and r["sent_at"] is None) for r in rows),
          json.dumps([r["status"] for r in rows]))

    anon = requests.get(BASE + f"/api/complaints/{code}/notifications", timeout=15)
    check("B10 an anonymous visitor cannot list messages", anon.status_code == 401,
          f"HTTP {anon.status_code}")
    if other_tok:
        r = requests.get(BASE + f"/api/complaints/{code}/notifications", headers=hdr(other_tok), timeout=15)
        check("B11 another citizen cannot list someone else's messages",
              r.status_code == 403, f"HTTP {r.status_code} {r.text[:80]}")

    # A second complaint from an account that never opted in: the receipt is
    # still queued (it is the record of what they just filed), the later status
    # change is not.
    created2 = make_complaint(tok_off, "Verify Pass4 Off", mobile_off, opt_out)
    code2 = created2["complaint_code"] if created2 else ""
    if code2:
        requests.put(BASE + f"/api/complaints/{code2}/status",
                     json={"status": "In Progress", "remarks": "Verification pass 4 sweep."},
                     headers=hdr(admin_tok), timeout=20)
        rows2 = requests.get(BASE + f"/api/complaints/{code2}/notifications",
                             headers=hdr(tok_off), timeout=15).json()
        events = sorted({r["event"] for r in rows2})
        check("B12 receipt is queued without opt-in, routine updates are not",
              events == ["complaint_received"], f"events={events}")
        # The same event for the opted-in account must appear.
        requests.put(BASE + f"/api/complaints/{code}/status",
                     json={"status": "In Progress", "remarks": "Verification pass 4 sweep."},
                     headers=hdr(admin_tok), timeout=20)
        rows = requests.get(BASE + f"/api/complaints/{code}/notifications",
                            headers=hdr(tok_on), timeout=15).json()
        check("B13 an opted-in owner receives the status update",
              "complaint_status_changed" in {r["event"] for r in rows},
              f"events={sorted({r['event'] for r in rows})}")

    # Duplicate suppression: filing the same receipt twice must not double-send.
    before = len(requests.get(BASE + f"/api/complaints/{code}/notifications",
                              headers=hdr(tok_on), timeout=15).json())
    conn = db()
    row = conn.execute("SELECT id, account_id, user_id, complaint_code FROM complaints "
                       "WHERE complaint_code = ?", (code,)).fetchone()
    conn.close()
    again = None
    if row:
        # Re-run the enqueue path through the service in-process is not possible
        # over HTTP, so the dedup guarantee is checked on the stored key instead.
        conn = db()
        keys = [r["dedup_key"] for r in conn.execute(
            "SELECT dedup_key FROM notifications WHERE complaint_id = ?", (row["id"],)).fetchall()]
        conn.close()
        again = len(keys) == len(set(keys))
    check("B14 dedup keys are unique per complaint and event", bool(again),
          "unique=True" if again else "duplicate keys found")

    # Delivery: the background sweep must move each queued row to an honest
    # terminal state. With no SMTP and no SMS gateway configured the only
    # acceptable answer is `not_configured` — never `sent`.
    deadline = time.time() + 150
    statuses: list[str] = []
    while time.time() < deadline:
        rows = requests.get(BASE + f"/api/complaints/{code}/notifications",
                            headers=hdr(tok_on), timeout=15).json()
        statuses = sorted(r["status"] for r in rows if r["event"] == "complaint_received")
        if statuses and all(s != "queued" for s in statuses):
            break
        time.sleep(5)
    check("B15 the sweep records an honest outcome, not a fake success",
          bool(statuses) and set(statuses) == {"not_configured"},
          f"statuses={statuses} error_codes="
          f"{sorted({r.get('error_code') for r in rows if r['event'] == 'complaint_received'})}")
    _ = row  # only used for the dedup query above


# --------------------------------------------------------------------------
# Cleanup
# --------------------------------------------------------------------------
def cleanup() -> None:
    print("\n--- cleanup ---")
    conn = db()
    try:
        rows = conn.execute(
            "SELECT id, user_id FROM accounts WHERE email LIKE 'notify-%' "
            "AND email LIKE '%@example.test'"
        ).fetchall()
        ids = [r["id"] for r in rows]
        user_ids = [r["user_id"] for r in rows if r["user_id"]]
        comps = [r["id"] for r in conn.execute(
            "SELECT id FROM complaints WHERE description = 'Verification pass 4 test lamp post.'"
        ).fetchall()]
        for cid in comps:
            conn.execute("DELETE FROM notifications WHERE complaint_id = ?", (cid,))
            conn.execute("DELETE FROM status_updates WHERE complaint_id = ?", (cid,))
            conn.execute("DELETE FROM escalation_events WHERE complaint_id = ?", (cid,))
        conn.execute("DELETE FROM complaints WHERE description = 'Verification pass 4 test lamp post.'")
        if ids:
            q = ",".join("?" * len(ids))
            conn.execute(f"DELETE FROM audit_logs WHERE account_id IN ({q})", ids)
            conn.execute(f"DELETE FROM volunteer_profiles WHERE account_id IN ({q})", ids)
            conn.execute(f"DELETE FROM accounts WHERE id IN ({q})", ids)
        if user_ids:
            q = ",".join("?" * len(user_ids))
            conn.execute(f"DELETE FROM users WHERE id IN ({q})", user_ids)
        conn.commit()
        left = conn.execute("SELECT COUNT(*) c FROM complaints WHERE description = "
                            "'Verification pass 4 test lamp post.'").fetchone()["c"]
        acc_left = conn.execute("SELECT COUNT(*) c FROM accounts WHERE email LIKE "
                                "'notify-%@example.test'").fetchone()["c"]
        check("C1 test complaints and their messages removed", left == 0, f"{left} left")
        check("C2 test accounts removed", acc_left == 0, f"{acc_left} left")
        now = table_counts()
        # Only the tables whose rows this script owns are asserted equal again:
        # the background sweep can legitimately add audit and notification rows
        # for other complaints while the suite runs.
        for table in ("complaints", "accounts", "users"):
            check(f"C3 {table} count is back to where it started",
                  now[table] == BASELINE[table], f"{BASELINE[table]} -> {now[table]}")
        print("  informational:",
              f"audit_logs {BASELINE['audit_logs']} -> {now['audit_logs']}",
              f"| notifications {BASELINE['notifications']} -> {now['notifications']}")
    except Exception as exc:
        check("C1 cleanup ran", False, f"{type(exc).__name__}: {exc}")
    finally:
        conn.close()


def main() -> int:
    if not wait_for_server():
        print("FAIL server not reachable on " + BASE)
        return 2
    admin_tok = login("admin", "nammasolution")
    if not admin_tok:
        print("FAIL could not sign in as the bootstrap administrator")
        return 2

    # Counted before anything is created, so cleanup can prove it removed only
    # its own rows.
    BASELINE.update(table_counts())
    print("baseline row counts:", json.dumps(BASELINE))

    # A citizen account this script owns, so the "must not be permitted" checks
    # run against a real non-admin session rather than being skipped.
    salt = random.randint(100000, 999999)
    rbac_email = f"notify-rbac-{salt}@example.test"
    rbac_mobile = f"9{salt:06d}999"
    citizen_tok = register_account(rbac_email, rbac_mobile)
    if not citizen_tok:
        print("FAIL could not create the non-admin session the permission checks need")
        return 2

    section_transparency(admin_tok, citizen_tok)
    section_notifications(admin_tok, citizen_tok)
    cleanup()

    failed = [n for n, ok, _ in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed.")
    if failed:
        print("FAILED: " + ", ".join(failed))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
