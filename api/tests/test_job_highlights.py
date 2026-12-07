"""The jobs list shows everyone at the saved bar, and a must-have skill narrows them."""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.main import create_app
from app.models import Candidate, Job


def _client() -> TestClient:
    client = TestClient(create_app())
    client.__enter__()
    assert client.post("/admin/login", json={"password": "correct-horse"}).status_code == 200
    return client


def _person(name: str, skills: list[str]) -> Candidate:
    return Candidate(
        file_sha256=uuid.uuid4().hex,
        full_name=name,
        email=f"{name.split()[0].lower()}@example.com",
        status="confirmed",
        skills=[{"name": skill} for skill in skills],
        titles=[],
        redacted_text="",
    )


def _reset(db) -> None:
    db.execute(text("DELETE FROM settings WHERE key IN ('job_match_top', 'job_match_min_pct')"))
    db.commit()


def test_open_jobs_show_everyone_at_the_saved_bar(db):
    _reset(db)
    lines = ["Java", "Kubernetes", "Terraform", "AWS"]
    ada = _person("Ada Rivera", lines + ["Python"])
    bea = _person("Bea Chen", lines[:3])
    dee = _person("Dee Ortiz", lines[:3])
    cam = _person("Cam Diaz", lines[:2])
    closed = Job(
        requisition_code="H9000",
        title="Closed role",
        location="Reston, VA",
        status="closed",
        description_text="Closed.",
        must_have_skills=lines,
        nice_to_have_skills=[],
    )
    open_job = Job(
        requisition_code="H1001",
        title="Platform Engineer",
        location="McLean, VA",
        status="open",
        description_text="Build platforms.",
        must_have_skills=lines,
        nice_to_have_skills=[],
    )
    db.add_all([ada, bea, dee, cam, closed, open_job])
    db.commit()
    client = _client()
    try:
        view = client.post("/admin/jobs/highlights", json={"skills": {}}).json()
        assert view["top"] == 3
        assert view["min_pct"] == 75
        assert [row["requisition_code"] for row in view["jobs"]] == ["H1001"]
        names = [person["full_name"] for person in view["jobs"][0]["matches"]]
        assert names == ["Ada Rivera", "Bea Chen", "Dee Ortiz"]
        assert view["jobs"][0]["eligible"] == 3
        assert view["jobs"][0]["matches"][0]["mandatory_pct"] == 1
        assert view["jobs"][0]["matches"][1]["mandatory_pct"] == 0.75

        skilled = client.post("/admin/jobs/highlights", json={"skills": {"H1001": "Python"}}).json()
        assert skilled["jobs"][0]["must_have"] == "Python"
        assert [person["full_name"] for person in skilled["jobs"][0]["matches"]] == ["Ada Rivera"]

        both = client.post("/admin/jobs/highlights", json={"skills": {"H1001": "Java and Python"}})
        assert both.status_code == 400

        saved = client.put("/admin/settings", json={"job_match_top": 1, "job_match_min_pct": 90})
        assert saved.status_code == 200
        assert saved.json()["job_match_top"] == 1
        assert saved.json()["job_match_min_pct"] == 90
        narrowed = client.post("/admin/jobs/highlights", json={"skills": {}}).json()
        assert [person["full_name"] for person in narrowed["jobs"][0]["matches"]] == ["Ada Rivera"]

        capped = client.put("/admin/settings", json={"job_match_top": 1, "job_match_min_pct": 75})
        assert capped.status_code == 200
        everyone = client.post("/admin/jobs/highlights", json={"skills": {}}).json()
        assert [person["full_name"] for person in everyone["jobs"][0]["matches"]] == ["Ada Rivera", "Bea Chen", "Dee Ortiz"]

        too_many = client.put("/admin/settings", json={"job_match_top": 40})
        assert too_many.status_code == 422
        too_low = client.put("/admin/settings", json={"job_match_min_pct": 10})
        assert too_low.status_code == 422
    finally:
        _reset(db)
