from conftest import admin_token, login, register


def _staff_headers(client):
    return {"X-Admin-Token": admin_token(client)}


def _job_payload():
    return {
        "title": "Water supply assistant",
        "organisation": "Chennai Local Services",
        "description": "Assist with local water supply coordination and citizen updates.",
        "employment_type": "Full-time",
        "work_mode": "On-site",
        "locality": "Sholinganallur",
        "areas": ["Sholinganallur", "Perungudi"],
        "salary_min": 18000,
        "salary_max": 24000,
        "application_url": None,
        "application_contact": "jobs@example.test",
        "closing_date": None,
        "status": "open",
    }


def test_public_job_search_shows_only_staff_verified_openings(fresh_client):
    assert fresh_client.get("/api/jobs").json()["jobs"] == []

    created = fresh_client.post(
        "/api/admin/jobs",
        json=_job_payload(),
        headers=_staff_headers(fresh_client),
    )
    assert created.status_code == 200, created.text
    job = created.json()
    assert job["is_verified"] is True
    assert job["areas"] == ["Sholinganallur", "Perungudi"]

    response = fresh_client.get("/api/jobs?locality=Perungudi")
    assert response.status_code == 200
    assert [row["id"] for row in response.json()["jobs"]] == [job["id"]]
    assert "created_by_account_id" not in response.json()["jobs"][0]

    searched = fresh_client.get("/api/jobs?q=Water")
    assert searched.status_code == 200
    assert [row["organisation"] for row in searched.json()["jobs"]] == [
        "Chennai Local Services"
    ]


def test_job_seeker_profile_is_private_and_staff_can_verify(fresh_client):
    registered = register(
        fresh_client,
        email="job-seeker@example.test",
        mobile="9444009999",
    )
    assert registered.status_code == 201, registered.text
    token = login(fresh_client, "job-seeker@example.test").json()["token"]
    headers = {"X-Admin-Token": token}
    payload = {
        "preferred_areas": ["Sholinganallur", "Perungudi"],
        "skills": "Data entry and Tamil-English communication",
        "education": "Diploma",
        "experience": "One year of local office support.",
        "employment_status": "Seeking work",
    }

    assert fresh_client.get("/api/jobs/profile").status_code == 401
    saved = fresh_client.put("/api/jobs/profile", json=payload, headers=headers)
    assert saved.status_code == 200, saved.text
    profile = saved.json()
    assert profile["preferred_areas"] == ["Sholinganallur", "Perungudi"]
    assert profile["is_verified"] is False

    public_profiles = fresh_client.get("/api/admin/jobs/profiles")
    assert public_profiles.status_code == 401
    staff_profiles = fresh_client.get(
        "/api/admin/jobs/profiles",
        headers=_staff_headers(fresh_client),
    )
    assert staff_profiles.status_code == 200, staff_profiles.text
    assert staff_profiles.json()[0]["email"] == "job-seeker@example.test"

    verified = fresh_client.post(
        f"/api/admin/jobs/profiles/{profile['id']}/verify",
        headers=_staff_headers(fresh_client),
    )
    assert verified.status_code == 200, verified.text
    assert verified.json()["is_verified"] is True

    own = fresh_client.get("/api/jobs/profile", headers=headers)
    assert own.status_code == 200
    assert own.json()["is_verified"] is True


def test_real_job_seed_is_idempotent_and_source_linked(fresh_client, tmp_path, monkeypatch):
    from database import SessionLocal
    from models import Account, LocalJobOpening, ROLE_ADMIN
    from scripts import seed_real_jobs

    monkeypatch.setattr(seed_real_jobs, "SessionLocal", SessionLocal)
    with SessionLocal() as db:
        admin = db.query(Account).filter_by(role=ROLE_ADMIN).first()
        assert admin is not None

    seed_real_jobs.main()
    seed_real_jobs.main()

    with SessionLocal() as db:
        rows = db.query(LocalJobOpening).filter(
            LocalJobOpening.application_url.in_(
                [job["application_url"] for job in seed_real_jobs.JOBS]
            )
        ).all()
        assert len(rows) == 5
        assert all(row.is_verified for row in rows)
        assert all(row.application_url.startswith("https://in.linkedin.com/jobs/view/") for row in rows)
