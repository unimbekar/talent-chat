"""A pasted note becomes a job the recruiter reviews, then posts. A crawl leaves that job open."""

from fastapi.testclient import TestClient

from app.core.crawler import MapFetcher, run_crawl
from app.core.post_draft import DESK_SOURCE, draft_posting
from app.main import create_app
from app.models import Job
from tests.fakes import RecordingEmbedder, RecordingLLM
from tests.test_phase1_flows import CAREERS, _fixture_fetcher

MOON = """
MOON 234-01, Software Engineer/SME, Dulles

Requires strong Java development (Java17 or later), Confluence, JAVA EE development experience or Jakarta; PKI SSL/TLS. No cloud experience required.

• Education: Bachelor’s degree in computer science, Engineering, or a related technical discipline, or the equivalent combination of education, technical certifications or training, or work experience.
• Skills: Core JAVA Dynamic Web Development (NOT SPRING BOOT), Java 17 (Jakarta Servlet), JavaServer Pages (JSP), AJAX (using jQuery & JSON response), Apache HTTP server (mod_jk) and Tomcat Connector-AJP JK 1.2, Eclipse v2026, PKI (SSL/TLS) NPE Server/Application certificates, MariaDB v10.11, Amazon Linux 2023, SDLC
• Experience: 10+ years
• Required skills:
• Expert-level knowledge of Core Java (NOT Spring Boot), Eclipse IDE v2026, Java 17 or later, JVM, JRE, and JDK concepts, JavaScript, AJAX, jQuery, JSP, Apache Tomcat 11 or later, Tomcat connector, MariaDB (MySQL) v10 or latest, HTML5, CSS, JSON/XML HTTP, HTTPS, REST API, SSH, PKI, OpenSSL, Putty, Linux and LDAP.
• Extensive experience with LDAP authentication and authorization, and custom LDAP-based solutions
• Experience w/Quartz Job Scheduling Library using Core Java development.
• Location: Chantilly, VA (On Customer Site)
• Desired skills:
• Some experience integrating Python into web applications;
• Some experience Writing Confluence plugins
• Familiar w/ Windows Active Directory Certificate Services (AD CS) – for issuing and managing key infrastructure (PKI) certificates
• US Citizenship Required
"""


def _client() -> TestClient:
    client = TestClient(create_app())
    client.__enter__()
    assert client.post("/admin/login", json={"password": "correct-horse"}).status_code == 200
    return client


def test_a_labeled_note_splits_into_description_and_skill_lists():
    draft = draft_posting(MOON)
    assert draft["requisition_code"] == "MOON 234-01"
    assert draft["title"] == "Software Engineer/SME"
    assert draft["location"] == "Chantilly, VA"
    assert "Requires strong Java development" in draft["description"]
    assert "Bachelor" in draft["description"]
    assert "10+ years" in draft["description"]
    assert "US citizenship is required." in draft["description"]
    assert "customer site" in draft["description"].lower()
    assert any(line.startswith("Expert-level knowledge of Core Java") for line in draft["mandatory"])
    assert any("Quartz" in line for line in draft["mandatory"])
    assert not any("citizenship" in line.lower() for line in draft["mandatory"] + draft["desired"])
    assert not any(line.lower().startswith("education") for line in draft["mandatory"])
    assert [line.split()[0] for line in draft["desired"]] == ["Some", "Some", "Familiar"]
    assert any("Dulles" in note for note in draft["notes"])
    assert draft["clearance_required"] is None


def test_posting_a_reviewed_note_opens_the_job_and_a_crawl_leaves_it_open(db):
    client = _client()
    draft = client.post("/admin/jobs/draft", json={"text": MOON})
    assert draft.status_code == 200, draft.text
    body = draft.json()
    body["mandatory"] = [line for line in body["mandatory"] if "Quartz" not in line]
    body["description"] = body["description"].replace("10+ years", "12+ years")
    created = client.post(
        "/admin/jobs",
        json={
            "requisition_code": body["requisition_code"],
            "title": body["title"],
            "location": body["location"],
            "description": body["description"],
            "mandatory": body["mandatory"],
            "desired": body["desired"],
            "clearance_required": body["clearance_required"],
            "polygraph_required": body["polygraph_required"],
            "funding": "proposed",
        },
    )
    assert created.status_code == 200, created.text
    posted = created.json()
    assert posted["requisition_code"] == "MOON 234-01"
    assert posted["funding"] == "proposed"
    assert posted["description_source"] == "admin"
    assert "12+ years" in posted["description_text"]
    assert "Quartz" not in " ".join(posted["must_have_quotes"])
    assert any("Python" in line for line in posted["nice_to_have_quotes"])
    assert any(line.startswith("Mandatory") or "Expert-level" in line for line in posted["posting_paragraphs"])
    again = client.post("/admin/jobs", json={
        "requisition_code": "MOON 234-01",
        "title": "Software Engineer/SME",
        "location": "Chantilly, VA",
        "description": body["description"],
        "mandatory": body["mandatory"],
        "desired": [],
    })
    assert again.status_code == 409

    run_crawl(db, _fixture_fetcher(), CAREERS, RecordingLLM(), RecordingEmbedder())
    db.expire_all()
    kept = db.query(Job).filter(Job.requisition_code == "MOON 234-01").one()
    assert kept.status == "open"
    assert kept.source_line == DESK_SOURCE
    assert kept.close_note in (None, "")
    listed = db.query(Job).filter(Job.requisition_code == "A1001").one()
    assert listed.status == "open"


def test_a_short_paste_is_refused():
    client = _client()
    response = client.post("/admin/jobs/draft", json={"text": "Java role in Dulles"})
    assert response.status_code == 400
