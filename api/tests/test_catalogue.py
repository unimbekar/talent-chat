"""Admin candidate catalogue: sync, CRUD, custom columns, export, and the assistant lookup."""

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.admin.assistant.tools import ToolContext, ToolError, candidate_catalogue
from app.admin.team_routes import create_account
from app.main import create_app
from app.models import Candidate, DeskUser

RECRUITER = "recruiter@janus-soft.com"
RECRUITER_PASSWORD = "recruit-test-pass-1"
ADMIN_PASSWORD = "correct-horse"


def _client() -> TestClient:
    app = create_app()
    client = TestClient(app)
    client.__enter__()
    return client


def _admin() -> TestClient:
    client = _client()
    assert client.post("/admin/login", json={"password": ADMIN_PASSWORD}).status_code == 200
    return client


def _recruiter(db) -> TestClient:
    if db.scalar(select(DeskUser).where(DeskUser.email == RECRUITER)) is None:
        create_account(db, email=RECRUITER, password=RECRUITER_PASSWORD, role="recruiter", display_name="Riley Recruiter")
        db.commit()
    client = _client()
    assert client.post("/admin/login", json={"email": RECRUITER, "password": RECRUITER_PASSWORD}).status_code == 200
    return client


def _person(db, name: str = "Alex Rivera", sha: str = "alex") -> Candidate:
    person = Candidate(
        file_sha256=sha,
        full_name=name,
        email=f"{sha}@example.com",
        phone="703-555-0100",
        location="Reston, VA",
        titles=["Software Engineer"],
        clearance="ts_sci",
        status="confirmed",
        skills=[],
    )
    db.add(person)
    db.commit()
    return person


def test_catalogue_syncs_a_resume_and_pages(db):
    _person(db)
    _person(db, "Blair Chen", "blair")
    client = _admin()
    first = client.get("/admin/catalogue", params={"page": 1, "page_size": 1})
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["total"] == 2
    assert len(body["rows"]) == 1
    assert {column["key"] for column in body["columns"]} >= {"name", "address", "email", "labor_category", "clearance", "comments"}
    names = [row["values"]["name"] for row in client.get("/admin/catalogue").json()["rows"]]
    assert names == ["Alex Rivera", "Blair Chen"]
    alex = next(row for row in client.get("/admin/catalogue", params={"q": "Alex"}).json()["rows"])
    assert alex["values"]["labor_category"] == "Software Engineer"
    assert alex["values"]["clearance"] == "TS/SCI"
    assert alex["values"]["address"] == "Reston, VA"


def test_admin_can_add_edit_and_delete_a_row(db):
    client = _admin()
    created = client.post(
        "/admin/catalogue/rows",
        json={"values": {"name": "Casey Ng", "current_employer": "Northwind", "desired_salary": "145000", "comments": "Prefers hybrid"}},
    )
    assert created.status_code == 200, created.text
    row = created.json()
    assert row["values"]["desired_salary"] == "145000"
    updated = client.patch(f"/admin/catalogue/rows/{row['id']}", json={"values": {"current_salary": "$130,000", "comments": "Available in June"}})
    assert updated.status_code == 200, updated.text
    assert updated.json()["values"]["current_salary"] == "130000"
    assert updated.json()["values"]["comments"] == "Available in June"
    assert client.delete(f"/admin/catalogue/rows/{row['id']}").status_code == 200
    names = [item["values"]["name"] for item in client.get("/admin/catalogue").json()["rows"]]
    assert "Casey Ng" not in names


def test_deleted_resume_row_does_not_come_back(db):
    person = _person(db)
    client = _admin()
    row = client.get("/admin/catalogue").json()["rows"][0]
    assert row["candidate_id"] == str(person.id)
    assert client.delete(f"/admin/catalogue/rows/{row['id']}").status_code == 200
    again = client.get("/admin/catalogue").json()
    assert again["total"] == 0


def test_admin_can_add_a_column_with_a_default(db):
    _person(db)
    client = _admin()
    client.get("/admin/catalogue")
    created = client.post("/admin/catalogue/columns", json={"label": "Visa status", "kind": "text", "default_value": "US citizen"})
    assert created.status_code == 200, created.text
    assert created.json()["key"] == "visa_status"
    row = client.get("/admin/catalogue").json()["rows"][0]
    assert row["values"]["visa_status"] == "US citizen"
    builtin = next(column for column in client.get("/admin/catalogue").json()["columns"] if column["key"] == "name")
    assert client.delete(f"/admin/catalogue/columns/{builtin['id']}").status_code == 400
    assert client.delete(f"/admin/catalogue/columns/{created.json()['id']}").status_code == 200
    after = client.get("/admin/catalogue").json()["rows"][0]
    assert "visa_status" not in after["values"]


def test_catalogue_exports_excel(db):
    _person(db)
    client = _admin()
    exported = client.get("/admin/catalogue/export")
    assert exported.status_code == 200
    assert exported.content[:2] == b"PK"
    assert "spreadsheetml" in exported.headers["content-type"]


def test_recruiter_cannot_open_the_catalogue(db):
    recruiter = _recruiter(db)
    for method, path in (
        ("get", "/admin/catalogue"),
        ("get", "/admin/catalogue/export"),
        ("post", "/admin/catalogue/rows"),
        ("post", "/admin/catalogue/columns"),
    ):
        kwargs = {"json": {"values": {"name": "Nope"}}} if path.endswith("/rows") else {}
        if path.endswith("/columns"):
            kwargs = {"json": {"label": "Nope"}}
        response = getattr(recruiter, method)(path, **kwargs)
        assert response.status_code == 403, response.text
        assert response.json()["detail"]["capability"] == "catalogue"


def test_catalogue_role_search_finds_plural_and_spaced_cyber_queries(db):
    person = Candidate(
        file_sha256="janice",
        full_name="Janice Bailey",
        email="janice@example.com",
        titles=["CyberSecurity Engineer"],
        status="confirmed",
        skills=[],
    )
    other = Candidate(
        file_sha256="alex-soft",
        full_name="Alex Rivera",
        email="alex@example.com",
        titles=["Software Engineer"],
        status="confirmed",
        skills=[],
    )
    db.add_all([person, other])
    db.commit()
    client = _admin()
    for query in ("cybersecurity engineers", "cyber security engineer", "CyberSecurity Engineer", "security engineers"):
        body = client.get("/admin/catalogue", params={"q": query}).json()
        names = [row["values"]["name"] for row in body["rows"]]
        assert names == ["Janice Bailey"], query
    resumes = client.get("/admin/resumes", params={"q": "cybersecurity engineers"}).json()
    assert [row["full_name"] for row in resumes["candidates"]] == ["Janice Bailey"]


def test_assistant_reads_the_catalogue_for_an_admin(db):
    _person(db)
    client = _admin()
    client.get("/admin/catalogue")
    result = candidate_catalogue(ToolContext(session=db), {"query": "Alex"})
    assert result.data["total"] == 1
    assert result.data["rows"][0]["name"] == "Alex Rivera"
    db.info["role"] = "recruiter"
    try:
        candidate_catalogue(ToolContext(session=db), {"query": "Alex"})
        raise AssertionError("recruiter should not read the catalogue")
    except ToolError as exc:
        assert "admin" in str(exc).lower()
