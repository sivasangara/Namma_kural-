"""Pass 1 end-to-end verification. Hits the live API and reports, per check,
what actually happened. Prints PASS/FAIL with observed status codes. Nothing
is claimed unless the request was really made against the running server."""
import sys, time, json, random
import requests

BASE = "http://127.0.0.1:8000"
H = "X-Admin-Token"
results = []
def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + ("  :: " + detail if detail else ""))

def hdr(tok):
    return {H: tok} if tok else {}

# wait for server
for _ in range(20):
    try:
        r = requests.get(BASE + "/api/health", timeout=3)
        if r.ok: break
    except Exception:
        pass
    time.sleep(0.5)
else:
    print("SERVER UNREACHABLE — aborting"); sys.exit(2)

# ---- baseline: existing data preserved ----
before = requests.get(BASE + "/api/complaints/map", timeout=5).json()
n_before = len(before) if isinstance(before, list) else -1
check("readable existing complaints (map endpoint)", n_before >= 0, f"{n_before} markers")

# ---- role enforcement on the backend ----
r = requests.get(BASE + "/api/admin/accounts", params={"limit": 50}, timeout=5)
check("admin endpoint blocks anonymous", r.status_code == 401 and r.json().get("detail") == "login_required",
      f"{r.status_code} {r.text[:60]}")

# register a fresh citizen (self-granted role must be impossible)
tag = str(int(time.time()) % 1000000) + str(random.randint(100, 999))
email = f"verify.{tag}@example.test"
reg = requests.post(BASE + "/api/auth/register", json={
    "display_name": "Verify Bot", "email": email, "password": "Passw0rd1234",
    "confirm_password": "Passw0rd1234", "consent_terms": True,
}, timeout=5)
check("register returns 201", reg.status_code == 201, f"{reg.status_code} {reg.text[:80]}")
# attempt privilege escalation via registration payload
reg2 = requests.post(BASE + "/api/auth/register", json={
    "display_name": "Escalator", "email": f"esc.{tag}@example.test", "password": "Passw0rd1234",
    "confirm_password": "Passw0rd1234", "consent_terms": True, "role": "admin",
}, timeout=5)
try:
    granted = reg2.json().get("account", {}).get("role")
except Exception:
    granted = None
check("registration cannot self-grant admin role", granted == "citizen" or granted is None,
      f"status={reg2.status_code} role={granted}")

cit = requests.post(BASE + "/api/auth/login", json={"identifier": email, "password": "Passw0rd1234"}, timeout=5)
cit_tok = cit.json().get("token") if cit.ok else None
check("citizen login", cit.ok and bool(cit_tok), f"{cit.status_code}")

r = requests.get(BASE + "/api/admin/accounts", headers=hdr(cit_tok), params={"limit": 50}, timeout=5)
check("citizen token rejected on admin accounts endpoint", r.status_code == 403 and r.json().get("detail") == "insufficient_role",
      f"{r.status_code} {r.text[:60]}")
r = requests.get(BASE + "/api/admin/complaints", headers=hdr(cit_tok), timeout=5)
check("citizen token rejected on staff complaints list", r.status_code in (401, 403), f"{r.status_code}")
# the public complaints feed must never leak citizen contact details
r = requests.get(BASE + "/api/complaints", timeout=5)
leaky = isinstance(r.json(), list) and any(
    k in (c or {}) for c in r.json() for k in ("citizen_name", "citizen_mobile", "citizen_email", "name", "mobile", "email")
)
check("public complaints feed carries no citizen PII", r.ok and not leaky, f"{r.status_code} leaky={leaky}")

adm = requests.post(BASE + "/api/auth/login", json={"identifier": "admin", "password": "nammasolution"}, timeout=5)
adm_tok = adm.json().get("token") if adm.ok else None
check("admin login", adm.ok and bool(adm_tok), f"{adm.status_code}")
r = requests.get(BASE + "/api/admin/accounts", headers=hdr(adm_tok), params={"limit": 50}, timeout=5)
ok = r.ok and r.json().get("accounts") and all("is_active" in a and "created_at" in a for a in r.json()["accounts"])
check("admin token reaches accounts + is_active/created_at present", ok, f"{r.status_code}")

# ---- complaint lifecycle: create as citizen, then read it back ----
sample = before[0] if isinstance(before, list) and before else {}
lat = sample.get("latitude", 12.99)
lon = sample.get("longitude", 80.25)
created = requests.post(BASE + "/api/complaints", headers=hdr(cit_tok), json={
    "name": "Verify Bot", "mobile": "9" + tag[:9], "category": "Roads",
    "description": "Automated Pass 1 verification complaint. " + tag,
    "severity": "Low", "latitude": lat, "longitude": lon,
    "address": "Test address", "locality": "Sholinganallur",
}, timeout=8)
code = None
try:
    code = created.json().get("complaint_code") or created.json().get("code")
except Exception:
    pass
check("complaint creation returns a code", created.status_code in (200, 201) and bool(code),
      f"{created.status_code} {created.text[:120]}")

if code:
    back = requests.get(BASE + f"/api/complaints/{code}", timeout=5)
    body = back.json() if back.ok else {}
    persisted = back.ok and body.get("complaint_code") == code and "verification complaint" in (body.get("description") or "")
    check("created complaint is readable back + text preserved verbatim", persisted,
          f"{back.status_code} desc={'yes' if 'verification complaint' in (body.get('description') or '') else 'no'}")
    # citizen cannot change status (staff-only)
    r = requests.put(BASE + f"/api/complaints/{code}/status", headers=hdr(cit_tok),
                     json={"status": "Resolved", "remarks": "x"}, timeout=5)
    check("citizen cannot self-update status", r.status_code in (401, 403), f"{r.status_code}")

# data preserved: count grew by exactly one
after = requests.get(BASE + "/api/complaints/map", timeout=5).json()
n_after = len(after) if isinstance(after, list) else -1
check("existing data preserved + exactly one new marker", n_after == n_before + 1, f"{n_before} -> {n_after}")

# validation: missing required fields rejected
r = requests.post(BASE + "/api/complaints", json={"category": "Roads"}, timeout=5)
check("incomplete complaint rejected (422)", r.status_code == 422, f"{r.status_code}")

# analytics requires a session (role enforcement)
r = requests.get(BASE + "/api/analytics", timeout=5)
check("analytics requires login", r.status_code in (401, 403), f"{r.status_code}")

passed = sum(1 for _, ok, _ in results if ok)
print(f"\n==== {passed}/{len(results)} checks passed ====")
sys.exit(0 if passed == len(results) else 1)
