"""Admin-only tags on jobs and candidates. Recruiters never receive the names."""

from app.admin.assistant.tools import ToolContext, find_jobs
from app.admin.tags import set_tags
from app.core.crawler import MapFetcher, run_crawl
from app.models import Job, Submission
from tests.fakes import RecordingEmbedder, RecordingLLM
from tests.test_roles import _admin, _message, _recruiter, _seed


def test_admin_tags_a_job_and_a_candidate(db):
    job, person = _seed(db)
    admin = _admin()

    saved = admin.put(f"/admin/jobs/{job.requisition_code}/tags", json={"tags": ["Leidos", "leidos"]})
    assert saved.status_code == 200, saved.text
    assert saved.json()["tags"] == ["Leidos"]

    again = admin.put(f"/admin/resumes/{person.id}/tags", json={"tags": ["Leidos"]})
    assert again.status_code == 200, again.text
    assert again.json()["tags"] == ["Leidos"]

    listed = admin.get("/admin/jobs").json()["jobs"]
    match = next(row for row in listed if row["requisition_code"] == "A1001")
    assert match["tags"] == ["Leidos"]

    people = admin.get("/admin/resumes", params={"tag": "leidos"}).json()
    assert people["total"] == 1
    assert people["candidates"][0]["tags"] == ["Leidos"]
    assert admin.get("/admin/resumes", params={"tag": "GDIT"}).json()["total"] == 0

    catalog = admin.get("/admin/tags")
    assert catalog.status_code == 200
    assert catalog.json()["tags"][0]["name"] == "Leidos"


def test_recruiter_cannot_see_or_set_tags(db):
    job, person = _seed(db)
    set_tags(db, "job", job.id, ["Leidos"])
    set_tags(db, "candidate", person.id, ["Leidos"])
    db.commit()
    recruiter = _recruiter(db)

    listed = recruiter.get("/admin/jobs").json()["jobs"]
    match = next(row for row in listed if row["requisition_code"] == "A1001")
    assert "tags" not in match

    people = recruiter.get("/admin/resumes").json()["candidates"]
    assert people and "tags" not in people[0]

    denied = recruiter.put(f"/admin/jobs/{job.requisition_code}/tags", json={"tags": ["SAIC"]})
    assert denied.status_code == 403
    assert "Ask an admin" in _message(denied)

    filtered = recruiter.get("/admin/resumes", params={"tag": "Leidos"})
    assert filtered.status_code == 403
    assert recruiter.get("/admin/pipeline", params={"tag": "Leidos"}).status_code == 403
    assert recruiter.get("/admin/tags").status_code == 403


def test_bad_tag_is_rejected_and_leaves_the_saved_set(db):
    job, _person = _seed(db)
    admin = _admin()
    assert admin.put(f"/admin/jobs/{job.requisition_code}/tags", json={"tags": ["Leidos"]}).status_code == 200
    rejected = admin.put(f"/admin/jobs/{job.requisition_code}/tags", json={"tags": ["***"]})
    assert rejected.status_code == 400
    assert admin.get(f"/admin/jobs/{job.requisition_code}").json()["tags"] == ["Leidos"]


def test_pipeline_matches_a_job_tag(db):
    job, person = _seed(db)
    other = Job(requisition_code="B2002", title="Analyst", location="Reston, VA", status="open", must_have_skills=[], nice_to_have_skills=[])
    db.add(other)
    db.flush()
    db.add(Submission(candidate_id=person.id, job_id=job.id, stage="submitted"))
    db.add(Submission(candidate_id=person.id, job_id=other.id, stage="submitted"))
    set_tags(db, "job", job.id, ["Leidos"])
    db.commit()
    admin = _admin()

    rows = admin.get("/admin/pipeline", params={"tag": "Leidos", "scope": "active"}).json()["submissions"]
    assert [row["job"]["requisition_code"] for row in rows] == ["A1001"]
    assert rows[0]["job"]["tags"] == ["Leidos"]


def test_crawl_tags_a_new_leidos_job_with_its_prime(db):
    listing = """
    <p><a href="https://janus-soft.com/jobs/4011"><span>L4011 - Senior Cyber Threat Analyst - Herndon VA (STAR 4738-02)</span></a>
    <span>(proposal - 1 Opening)</span></p>
    """
    detail = "<html><body><h1>Senior Cyber Threat Analyst</h1><p>Analyze cyber threats for a federal customer in Herndon.</p></body></html>"
    fetcher = MapFetcher(
        {
            "https://www.janus-soft.com/career": listing,
            "https://janus-soft.com/jobs/4011": detail,
        }
    )
    state = run_crawl(db, fetcher, "https://www.janus-soft.com/career", RecordingLLM(), RecordingEmbedder())
    assert state.last_ok is True
    job = db.query(Job).filter(Job.requisition_code == "L4011").one()
    assert job.funding == "proposed"
    admin = _admin()
    listed = admin.get("/admin/jobs").json()["jobs"]
    match = next(row for row in listed if row["requisition_code"] == "L4011")
    assert match["tags"] == ["Leidos"]
    assert match["funding"] == "proposed"


def test_assistant_finds_jobs_by_a_prime_the_admin_named(db):
    job, _person = _seed(db)
    other = Job(requisition_code="B2002", title="Analyst", location="Reston, VA", status="open", must_have_skills=[], nice_to_have_skills=[])
    db.add(other)
    set_tags(db, "job", job.id, ["Leidos"])
    db.commit()

    db.info["role"] = "admin"
    found = find_jobs(ToolContext(session=db, grounding="Show me the Leidos jobs"), {"tags": ["Leidos"], "query": ""})
    assert [row["code"] for row in found.data["jobs"]] == ["A1001"]
    assert found.data["jobs"][0]["tags"] == ["Leidos"]

    db.info["role"] = "recruiter"
    hidden = find_jobs(ToolContext(session=db, grounding="Show me the Leidos jobs"), {"tags": ["Leidos"], "query": ""})
    assert {row["code"] for row in hidden.data["jobs"]} == {"A1001", "B2002"}
    assert all("tags" not in row for row in hidden.data["jobs"])
    assert "Leidos" not in " ".join(hidden.data.get("ignored_filters") or [])
