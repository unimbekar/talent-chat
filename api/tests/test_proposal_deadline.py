"""Public jobs say whether a role is funded or for a proposal, and admins set proposal deadlines."""

from fastapi.testclient import TestClient

from app.main import create_app
from app.models import Job
from tests.fakes import RecordingEmbedder, RecordingLLM
from tests.test_roles import _admin, _recruiter


def _public() -> TestClient:
    app = create_app()
    client = TestClient(app)
    client.__enter__()
    app.state.llm = RecordingLLM()
    app.state.embedder = RecordingEmbedder()
    return client


def _job(db, code: str, funding: str) -> Job:
    job = Job(
        requisition_code=code,
        title="Analyst",
        location="Reston, VA",
        status="open",
        funding=funding,
        description_text="Analyze data.",
        description_source="careers_page",
        must_have_skills=[],
        nice_to_have_skills=[],
    )
    db.add(job)
    db.commit()
    return job


def test_public_jobs_name_funding_and_the_proposal_deadline(db):
    _job(db, "P1001", "proposed")
    _job(db, "F1001", "funded")
    admin = _admin()
    try:
        saved = admin.put("/admin/jobs/P1001", json={"proposal_deadline": "2027-03-15"})
        assert saved.status_code == 200, saved.text
        assert saved.json()["proposal_deadline"] == "2027-03-15"
        refused = admin.put("/admin/jobs/F1001", json={"proposal_deadline": "2027-03-15"})
        assert refused.status_code == 400
    finally:
        admin.__exit__(None, None, None)

    public = _public()
    try:
        rows = {row["requisition_code"]: row for row in public.get("/public/jobs").json()["jobs"]}
        assert rows["P1001"]["funding"] == "proposed"
        assert rows["P1001"]["proposal_deadline"] == "2027-03-15"
        assert rows["F1001"]["funding"] == "funded"
        assert rows["F1001"]["proposal_deadline"] is None
        detail = public.get("/public/jobs/P1001").json()
        assert detail["funding"] == "proposed"
        assert detail["proposal_deadline"] == "2027-03-15"
    finally:
        public.__exit__(None, None, None)

    admin = _admin()
    try:
        cleared = admin.put("/admin/jobs/P1001", json={"proposal_deadline": None})
        assert cleared.status_code == 200, cleared.text
        assert cleared.json()["proposal_deadline"] is None
    finally:
        admin.__exit__(None, None, None)


def test_recruiter_cannot_set_a_proposal_deadline(db):
    _job(db, "P1002", "proposed")
    recruiter = _recruiter(db)
    try:
        denied = recruiter.put("/admin/jobs/P1002", json={"proposal_deadline": "2027-04-01"})
        assert denied.status_code == 403
        listed = {row["requisition_code"]: row for row in recruiter.get("/admin/jobs").json()["jobs"]}
        assert listed["P1002"]["funding"] == "proposed"
    finally:
        recruiter.__exit__(None, None, None)
