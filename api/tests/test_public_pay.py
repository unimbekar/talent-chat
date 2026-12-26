"""Candidates can search a posting and estimate take-home pay."""

from fastapi.testclient import TestClient

from app.main import create_app
from app.models import Job
from tests.fakes import RecordingEmbedder, RecordingLLM


def _client() -> TestClient:
    app = create_app()
    client = TestClient(app)
    client.__enter__()
    app.state.llm = RecordingLLM()
    app.state.embedder = RecordingEmbedder()
    return client


def test_job_search_matches_a_word_in_the_posting(db):
    db.add(
        Job(
            requisition_code="A1001",
            title="UI/UX Developer",
            location="Chantilly, VA",
            status="open",
            description_text="Build interfaces with JavaScript.",
            description_source="careers_page",
            must_have_skills=["JavaScript"],
            nice_to_have_skills=[],
        )
    )
    db.add(
        Job(
            requisition_code="G2002",
            title="SharePoint Developer",
            location="McLean, VA",
            status="open",
            description_text="Administer SharePoint and PowerShell. STAR 4719-01-03.",
            careers_description_text="Administer SharePoint and PowerShell. STAR 4719-01-03.",
            description_source="careers_page",
            must_have_skills=["SharePoint"],
            nice_to_have_skills=[],
        )
    )
    db.commit()
    client = _client()
    try:
        found = client.get("/public/jobs", params={"q": "powershell mclean"})
        assert found.status_code == 200, found.text
        assert [job["requisition_code"] for job in found.json()["jobs"]] == ["G2002"]
        missed = client.get("/public/jobs", params={"q": "kubernetes"})
        assert missed.json()["jobs"] == []
        hidden = client.get("/public/jobs", params={"q": "STAR"})
        assert hidden.json()["jobs"] == []
        listed = client.get("/public/jobs")
        assert all("STAR" not in (job.get("blurb") or "") for job in listed.json()["jobs"])
        detail = client.get("/public/jobs/G2002")
        assert detail.status_code == 200, detail.text
        assert "STAR" not in detail.text
        assert "PowerShell" in detail.text
    finally:
        client.__exit__(None, None, None)


def test_take_home_changes_when_a_paid_benefit_is_turned_off(db):
    del db
    client = _client()
    try:
        base = {
            "salary": 165000,
            "filing_status": "single",
            "state": "VA",
            "tier": "employee",
            "medical": True,
            "dental": True,
            "vision": True,
            "retirement": True,
            "employee_deferral_pct": 10,
        }
        full = client.post("/public/pay", json=base)
        assert full.status_code == 200, full.text
        body = full.json()
        assert "take_home" in body and "bill_rate" not in body and "cost" not in body and "margin_pct" not in body
        assert body["take_home"] < body["gross"]
        assert body["employee_cost"] > 0
        assert "approximate" in body["note"]
        assert "age" in body["note"] and "insurance plan" in body["note"]
        medical_off = client.post("/public/pay", json={**base, "medical": False}).json()
        dental_off = client.post("/public/pay", json={**base, "dental": False}).json()
        vision_off = client.post("/public/pay", json={**base, "vision": False}).json()
        retirement_off = client.post("/public/pay", json={**base, "retirement": False}).json()
        assert medical_off["take_home"] == body["take_home"] + 8000
        assert dental_off["take_home"] == body["take_home"] + 1000
        assert vision_off["take_home"] == body["take_home"] + 1000
        assert medical_off["credits_total"] == 8000
        assert body["credits"] == []
        assert retirement_off["take_home"] > body["take_home"]
        assert any(row["key"] == "retirement" and row["amount"] == 16500 for row in body["deductions"])
        assert not any(row["key"] in {"medical", "dental", "vision"} for row in body["deductions"])
        assert body["employee_cost"] == round(body["taxes_total"] + body["deductions_total"], 2)
        assert body["take_home"] == round(body["gross"] - body["employee_cost"] + body["credits_total"], 2)
        for key in ("life_disability", "time_off", "training", "wellness", "referral"):
            unchanged = client.post("/public/pay", json={**base, key: False}).json()
            assert unchanged["take_home"] == body["take_home"]
        paid = {item["id"]: item for item in body["benefits"]}
        assert paid["medical"]["employee_annual"] == 0
        assert paid["dental"]["employee_annual"] == 0
        assert paid["vision"]["employee_annual"] == 0
        assert medical_off["benefits"][0]["opt_out_annual"] == 8000
        assert paid["time_off"]["employee_annual"] == 0
        assert paid["retirement"]["changes_take_home"] is True
        assert paid["retirement"]["employee_annual"] == 16500
        assert paid["retirement"]["company_annual"] > 0
    finally:
        client.__exit__(None, None, None)
