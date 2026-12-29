"""Publish gate: public pages stay public, the desk stays signed-in, and uploads stay bounded."""

from datetime import date, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from app.careers_apply import reset_apply_limit
from app.main import create_app
from app.models import Candidate, Job, JobApplication, Submission
from app.public.resume_check import MAX_BYTES, reset_check_limit
from app.public.routes import reset_rate_limit
from tests.fakes import RecordingEmbedder, RecordingLLM

ROOT = Path(__file__).resolve().parents[2]
RESUME = (
    "Alex Rivera is a software engineer in Chantilly who builds services with Java and AWS. "
    "Active TOP SECRET/SCI with Full Scope Polygraph."
)
ADMIN_PATHS = (
    ("get", "/admin/overview"),
    ("get", "/admin/settings"),
    ("get", "/admin/resumes"),
    ("get", "/admin/pipeline"),
    ("get", "/admin/jobs"),
    ("get", "/admin/knowledge"),
    ("get", "/admin/reports?start=2026-01-01T00:00:00Z&end=2026-02-01T00:00:00Z"),
    ("post", "/admin/jobs/recrawl"),
    ("get", "/admin/team"),
    ("get", "/admin/visitors?start=2026-01-01T00:00:00Z&end=2026-02-01T00:00:00Z"),
)


def _client() -> TestClient:
    app = create_app()
    client = TestClient(app)
    client.__enter__()
    app.state.llm = RecordingLLM()
    app.state.embedder = RecordingEmbedder()
    return client


def _job(db, code: str = "A1001") -> Job:
    job = Job(
        requisition_code=code,
        title="UI/UX Developer",
        location="Chantilly, VA",
        status="open",
        description_text="Internal bill rate 190. STAR 2330-04.",
        careers_description_text="Build interfaces with JavaScript. STAR 2330-04.",
        description_source="careers_page",
        external_req="STAR 2330-04",
        source_line="A1001 - UI/UX Developer (STAR 2330-04)",
        must_have_skills=["JavaScript"],
        nice_to_have_skills=[],
    )
    db.add(job)
    db.commit()
    return job


def _form(**extra) -> dict:
    start = (date.today() + timedelta(days=21)).isoformat()
    base = {
        "requisition_code": "A1001",
        "full_name": "Alex Rivera",
        "email": "alex.rivera@example.com",
        "phone": "703-555-0100",
        "location": "Chantilly, VA",
        "salary_usd": "170000",
        "start_on": start,
        "years_experience": "6",
        "fsp": "yes",
        "last_fsp_on": "2024-06-01",
        "last_tssci_on": "2023-04-01",
        "note": "Happy to interview next week.",
    }
    base.update(extra)
    return base


def test_health_and_public_config_hide_secrets(db):
    del db
    client = _client()
    try:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json() == {"ok": True}
        config = client.get("/public/config")
        assert config.status_code == 200, config.text
        body = config.json()
        blob = config.text.lower()
        for secret in ("password", "session_secret", "api_key", "smtp", "database"):
            assert secret not in blob
        assert "company_name" in body
        assert "careers_pay" in body
    finally:
        client.__exit__(None, None, None)


def test_public_jobs_hide_internal_ids_and_candidate_fields(db):
    _job(db)
    db.add(
        Candidate(
            file_sha256="casey",
            full_name="Casey Nguyen",
            email="casey@example.com",
            status="confirmed",
            redacted_text="Casey Nguyen knows Java.",
        )
    )
    db.commit()
    client = _client()
    try:
        listed = client.get("/public/jobs")
        assert listed.status_code == 200, listed.text
        row = listed.json()["jobs"][0]
        assert set(row) <= {"requisition_code", "title", "location", "blurb", "funding", "proposal_deadline"}
        assert "STAR" not in listed.text
        assert "Casey Nguyen" not in listed.text
        assert "casey@example.com" not in listed.text
        assert "190" not in listed.text
        detail = client.get("/public/jobs/A1001")
        assert detail.status_code == 200, detail.text
        assert "STAR" not in detail.text
        assert "Internal" not in detail.text
        assert "external_req" not in detail.json()
        hidden = client.get("/public/jobs", params={"q": "STAR"})
        assert hidden.json()["jobs"] == []
    finally:
        client.__exit__(None, None, None)


def test_desk_routes_require_sign_in(db):
    del db
    client = _client()
    try:
        for method, path in ADMIN_PATHS:
            response = getattr(client, method)(path)
            assert response.status_code == 401, f"{method.upper()} {path} answered {response.status_code}"
        missing = client.get("/admin/resumes/00000000-0000-0000-0000-000000000001/file")
        assert missing.status_code == 401
    finally:
        client.__exit__(None, None, None)


def test_login_cookie_is_httponly_and_logout_ends_the_session(db):
    del db
    client = _client()
    try:
        denied = client.post("/admin/login", json={"password": "wrong-password"})
        assert denied.status_code == 401
        signed = client.post("/admin/login", json={"email": "admin@janus-soft.com", "password": "correct-horse"})
        assert signed.status_code == 200, signed.text
        cookie = signed.headers.get("set-cookie", "")
        assert "admin_session=" in cookie
        assert "httponly" in cookie.lower()
        assert "samesite=lax" in cookie.lower()
        assert client.get("/admin/session").status_code == 200
        assert client.post("/admin/logout").status_code == 200
        assert client.get("/admin/session").status_code == 401
    finally:
        client.__exit__(None, None, None)


def test_apply_keeps_the_fsp_gate_and_rejects_bad_uploads(db):
    reset_apply_limit()
    reset_check_limit()
    _job(db)
    client = _client()
    try:
        refused = client.post(
            "/public/apply",
            data=_form(fsp="no"),
            files={"file": ("alex.txt", RESUME.encode(), "text/plain")},
        )
        assert refused.status_code == 400, refused.text
        assert "Full Scope" in refused.json()["detail"]["message"]
        assert db.query(Submission).count() == 0
        assert db.query(JobApplication).count() == 0

        huge = client.post(
            "/public/apply",
            data=_form(),
            files={"file": ("alex.txt", b"x" * (MAX_BYTES + 1), "text/plain")},
        )
        assert huge.status_code == 400, huge.text
        assert "8 MB" in huge.text
        assert db.query(Submission).count() == 0

        wrong = client.post(
            "/public/apply/check",
            data={"requisition_code": "A1001"},
            files={"file": ("alex.exe", RESUME.encode(), "application/octet-stream")},
        )
        assert wrong.status_code == 400, wrong.text
        assert db.query(Candidate).count() == 0
    finally:
        reset_apply_limit()
        reset_check_limit()
        client.__exit__(None, None, None)


def test_public_pay_hides_employer_cost(db):
    del db
    client = _client()
    try:
        response = client.post(
            "/public/pay",
            json={
                "salary": 165000,
                "filing_status": "single",
                "state": "VA",
                "tier": "employee",
                "medical": True,
                "dental": True,
                "vision": True,
                "retirement": True,
                "employee_deferral_pct": 10,
            },
        )
        assert response.status_code == 200, response.text
        body = response.json()
        for key in ("bill_rate", "cost", "margin_pct", "overhead", "fee"):
            assert key not in body
        assert "take_home" in body
    finally:
        client.__exit__(None, None, None)


def test_public_chat_rate_limit_is_per_network(db):
    reset_rate_limit()
    _job(db)
    app = create_app()
    blocked = TestClient(app, client=("10.9.9.9", 5000))
    other = TestClient(app, client=("10.8.8.8", 5000))
    try:
        with blocked, other:
            app.state.llm = RecordingLLM()
            app.state.embedder = RecordingEmbedder()
            for _ in range(30):
                asked = blocked.post("/public/chat", json={"message": "Java jobs", "prior_codes": [], "explain": False})
                assert asked.status_code == 200, asked.text
            limited = blocked.post("/public/chat", json={"message": "Java jobs", "prior_codes": [], "explain": False})
            assert limited.status_code == 429
            allowed = other.post("/public/chat", json={"message": "Java jobs", "prior_codes": [], "explain": False})
            assert allowed.status_code == 200, allowed.text
    finally:
        reset_rate_limit()


def test_compose_keeps_postgres_and_the_api_on_localhost():
    spark = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    prod = (ROOT / "docker-compose.prod.yml").read_text(encoding="utf-8")
    assert "127.0.0.1:5432:5432" in spark
    assert "127.0.0.1:18000:8000" in spark
    assert "127.0.0.1:5432:5432" in prod
