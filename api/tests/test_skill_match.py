"""Desk matching counts technical skills and ignores the other mandatory lines."""

import json
import uuid

from app.admin.match_judge import JobMatch, judge, load_judgments, match_pair, resume_for, run_once
from app.admin.resume_match import build_resume, coverage, requirements, title_missing
from app.admin.skill_match import skill_index, technical_skills
from app.db import admin_session
from app.models import Candidate, Job


def technical_coverage(names: set[str], lines: list[str], text: str = "") -> dict:
    return coverage(requirements(lines), build_resume(names, text))


A1003 = [
    "Core Languages & Paradigms: Advanced proficiency in Python, with proven experience in asynchronous and concurrent programming.",
    "Messaging & Distributed Systems: Hands-on experience designing and deploying scalable, event-driven architectures using Apache Kafka and JSON data interchange protocols.",
    "Observability & Infrastructure Monitoring: Demonstrated expertise with enterprise telemetry and logging tools, specifically Grafana and the ELK stack.",
    "System Design & Resiliency: Strong foundation in building fault-tolerant, high-concurrency systems and modular data processing pipelines.",
]


def test_prose_lines_do_not_lower_a_technical_match():
    result = technical_coverage(
        {"Python", "Kafka", "Grafana"},
        [
            "Languages: Advanced proficiency in Python.",
            "Messaging: Hands-on experience with Apache Kafka.",
            "Observability: Enterprise telemetry with Grafana.",
            "Education: Bachelor's degree and 5 years of experience.",
            "Communication: Excellent written communication.",
            "Agile Delivery: Demonstrated experience building software within an Agile development environment.",
        ],
    )
    assert result["total"] == 3
    assert result["pct"] == 1
    assert result["missing"] == []


def test_a_stack_line_gives_partial_credit():
    result = technical_coverage(
        {"React", "TypeScript", "JavaScript"},
        ["Hands-on experience with React, Next.js, JavaScript, and TypeScript."],
    )
    assert result["total"] == 1
    assert result["pct"] == 0.5
    assert result["matched"] == []
    assert len(result["partial"]) == 1


def test_an_alternative_line_needs_one_tool():
    result = technical_coverage(
        {"MISP"},
        ["Threat intelligence platforms such as ThreatConnect, OpenCTI, or MISP."],
    )
    assert result["pct"] == 1


def test_skill_named_only_in_the_resume_text_counts():
    result = technical_coverage(
        set(),
        ["Linux administration and Python scripting."],
        "Built services in Python and administered Linux servers.",
    )
    assert result["pct"] == 1


def test_react_satisfies_javascript_and_javascript_does_not_satisfy_react():
    react = technical_coverage({"React"}, ["Core web languages: JavaScript."])
    javascript = technical_coverage({"JavaScript"}, ["Front-end work in React."])
    assert react["pct"] == 1
    assert javascript["pct"] == 0


def test_eks_satisfies_kubernetes_and_the_title_tool_is_required():
    resume = build_resume({"EKS", "Terraform"}, "Ran EKS clusters with Terraform.")
    assert "kubernetes" in resume.index
    assert title_missing("Kubernetes Platform Engineer", resume) == []
    assert title_missing("Kubernetes Platform Engineer", build_resume({"Terraform"}, "Terraform only.")) == ["Kubernetes"]


def test_or_does_not_excuse_the_other_skills_on_the_line():
    line = ["Strong proficiency in Bash or PowerShell across Linux and Windows environments."]
    assert technical_coverage({"Bash"}, line)["pct"] == 0.5
    assert technical_coverage({"Bash", "Linux", "Windows"}, line)["pct"] == 1


def test_palantir_foundry_is_one_skill_and_split_lines_stay_together():
    assert technical_coverage({"Palantir", "Python"}, ["Expert proficiency in Palantir Foundry."])["pct"] == 1
    lines = [
        "File Systems: understanding of file systems (e.g., NTFS, ext4).",
        "RAID arrays and disk management.",
        "Encrypted volumes, specifically LUKS.",
    ]
    storage = technical_coverage({"Linux", "RAID"}, lines)
    full_storage = technical_coverage({"NTFS", "RAID", "LUKS"}, lines)
    assert storage["total"] == 1
    assert storage["pct"] < 1
    assert full_storage["pct"] == 1
    assert full_storage["matched"] == lines


def test_splunk_counts_as_a_siem():
    result = technical_coverage({"Splunk"}, ["Hands-on experience with Splunk or Elastic, a SIEM platform."])
    assert result["pct"] == 1


def test_a_posting_with_no_technical_skill_has_no_percent():
    result = technical_coverage({"Python"}, ["Excellent communication and teamwork."])
    assert result["pct"] is None
    assert result["total"] == 0


def test_bare_skill_lines_stay_separate():
    result = technical_coverage({"Java", "Kubernetes"}, ["Java", "Kubernetes", "Terraform", "AWS"])
    assert result["pct"] == 0.5
    assert result["total"] == 4


def test_github_satisfies_git_and_elk_counts_as_elasticsearch():
    assert technical_coverage({"GitHub"}, ["Version control with Git."])["pct"] == 1
    assert technical_coverage({"Elasticsearch"}, ["Logging with the ELK stack."])["pct"] == 1


def test_luks_expansion_does_not_add_linux():
    assert technical_skills("Encrypted volumes, specifically Linux Unified Key Setup (LUKS) file systems.") == ["LUKS"]


def test_hp_git_kibana_and_arcgis_count_as_the_named_skill():
    assert technical_coverage(set(), ["Enterprise hardware: HPE servers."], "Maintained HP ProLiant servers.")["pct"] == 1
    assert technical_coverage({"Git"}, ["Version control with GitHub."])["pct"] == 1
    assert technical_coverage({"Kibana"}, ["Logging with the ELK stack."])["pct"] == 1
    assert technical_coverage(set(), ["Geospatial technologies and GIS."], "Built maps in ArcGIS Pro.")["pct"] == 1
    assert "s3" in skill_index(set(), "Stored files in Amazon S3 buckets.")


def test_lowercase_nexus_is_not_the_repository_tool():
    assert technical_skills("Operating at the nexus of cybersecurity operations.") == []
    assert technical_skills("CI tools such as Jenkins, Nexus, and GitHub.") == ["Jenkins", "GitHub", "Nexus"]


def test_or_similar_keeps_scripting_languages_together():
    line = ["Linux/Unix environments, version control (Git), and scripting languages (Python, Bash, or similar)."]
    assert technical_coverage({"Git", "Python"}, line)["pct"] == 0.5
    assert technical_coverage({"Linux", "Git", "Bash"}, line)["pct"] == 1


def test_uiux_job_requires_react_and_design_skills():
    lines = [
        "Front-End Development: Hands-on experience with modern front-end technologies (React, Next.js) and core web languages (JavaScript, TypeScript, HTML, CSS).",
        "UX/UI Design & Research: Proven track record in user research, translating requirements into functional UI components, and wireframing.",
        "Visual & Structural Design: Strong command of color theory, grid systems, and crafting scalable, visually appealing layouts.",
        "Engineering Collaboration: Demonstrated ability to bridge design concepts with technical implementation alongside agile development teams.",
    ]
    naveen = technical_coverage(
        {"JavaScript", "TypeScript", "HTML", "CSS", "Angular"},
        lines,
        "Web development with HTML, CSS, JavaScript, TypeScript, and Angular. No React or Next.js.",
    )
    designer = technical_coverage(
        {"React", "Next.js", "JavaScript", "TypeScript", "HTML", "CSS"},
        lines,
        "Led user research and wireframing, built UI components, and applied color theory and grid systems to page layouts.",
    )
    assert naveen["pct"] is not None and naveen["pct"] < 0.5
    assert designer["pct"] == 1


def test_an_including_list_still_counts_each_required_skill():
    result = technical_coverage(
        {"JavaScript", "Java", "SQL"},
        ["Hands-on proficiency including JavaScript, Java, Maven, Spring, Hibernate, HTML, CSS, SQL, and Python."],
    )
    assert result["pct"] == 0.5
    assert technical_coverage(set(), ["Core web languages: HTML and CSS."], "Built pages with HTML5 and CSS3.")["pct"] == 1
    assert technical_coverage(set(), ["Web Design: modern web design principles."], "Design, develop and test small-scale websites.")["pct"] == 1


def test_a1004_scores_the_technical_requirements_not_a_short_tool_list():
    lines = [
        "Education & Experience: Bachelor’s degree in a STEM field (Science, Technology, Engineering, or Math) alongside 2+ years of systems engineering, testing, or DevOps experience.",
        "Core Technical Stack: Strong working knowledge of Linux/Unix environments, version control (Git), and scripting languages (Python, Bash, or similar).",
        "CI/CD & Automation: Proven experience configuring CI/CD pipelines (e.g., Jenkins) and integrating automated testing tools to improve system efficiency.",
        "Operations & Compliance: Familiarity with Agile methodologies, application security compliance standards, and willingness to participate in a 24/7 on-call operational rotation.",
    ]
    reqs = requirements(lines)
    assert "degree" not in reqs[0].prompt.lower()
    assert "on-call" not in reqs[3].prompt and "Agile" not in reqs[3].prompt
    umesh = technical_coverage(
        {"Python", "Linux", "Git", "Jenkins", "Selenium"},
        lines,
        "Software testing on Linux and Unix. Working daily with Git, Jenkins, Maven. Built web tests with Selenium.",
    )
    strong = technical_coverage(
        {"Python", "Linux", "Git", "Jenkins", "Selenium"},
        lines,
        "DevOps engineer. Linux, Git, Python, and Bash. Configured CI/CD pipelines in Jenkins and automated testing with Selenium. Applied application security compliance checks.",
    )
    assert umesh["pct"] is not None and umesh["pct"] < 0.7
    assert strong["pct"] == 1


def test_a1003_does_not_credit_supporting_formats_or_headings():
    reqs = requirements(A1003)
    assert [req.groups for req in reqs] == [
        (("Python",), ("Concurrent Programming",)),
        (("Kafka",),),
        (("Grafana",), ("Elasticsearch",)),
        (("System Design",),),
    ]
    eugene = technical_coverage(
        {"Python", "JSON", "Kibana"},
        A1003,
        "Python scripting with JSON. Maintained a monitoring system. Used Kibana. Developed System Requirements and System Design.",
    )
    assert eugene["pct"] <= 0.25
    assert eugene["hit"] == 0


def test_a_long_tool_list_does_not_hide_missed_requirement_lines():
    result = technical_coverage(
        {"JavaScript", "Java", "Maven", "Spring", "HTML", "CSS", "SQL", "Python", "REST", "Jenkins"},
        [
            "Low-code platforms: ServiceNow, Salesforce, and SharePoint.",
            "Full-stack languages: JavaScript, Java, Maven, Spring, HTML, CSS, SQL, and Python.",
            "Web services: REST APIs.",
            "Cloud automation: AWS and CloudFormation.",
            "Delivery tooling: Jenkins.",
        ],
    )
    assert result["pct"] is not None and result["pct"] < 0.8
    assert len(result["missing"]) >= 2


def test_a_repeated_skill_line_keeps_its_own_requirement():
    lines = [
        "Splunk administration across the enterprise.",
        "Custom Splunk applications and Regular Expressions (RegEx).",
    ]
    missing_regex = technical_coverage({"Splunk"}, lines, "Administered Splunk for five years.")
    assert missing_regex["pct"] == 0.75
    assert any("RegEx" in line for line in missing_regex["partial"])


def test_splunk_or_elastic_is_one_alternative():
    result = technical_coverage({"Splunk"}, ["SIEM platforms (Splunk / Elastic): specifically Splunk or Elastic."])
    assert result["pct"] == 1


def test_submission_forms_do_not_lend_their_quoted_requirements():
    form = (
        "CSR Number: 2018-1\nMandatory Skills Candidate’s Skills/Experience\n"
        "Demonstrated experience in Python and Linux.\nEDUCATION\nMS Computer Science\n"
        "WORK EXPERIENCE\nBuilt Java services with Spring."
    )
    resume = build_resume({"Python", "Linux", "Java"}, form)
    assert "java" in resume.index
    assert "python" not in resume.index and "linux" not in resume.index


def test_model_ratings_stay_under_the_named_tool_ceiling():
    reqs = requirements(A1003)
    resume = build_resume({"Python", "JSON"}, "Python scripting with JSON.")
    result = coverage(reqs, resume, [{"score": 2}] * 4)
    assert result["pct"] == 0.25
    assert result["judged"] is True
    assert result["partly"] == 2


def test_sample_sources_after_including_are_not_required():
    line = (
        "Multi-Source Data Ingestion: Proven experience onboarding and parsing disparate data sources into Splunk, "
        "including syslog, flat files, relational databases, REST APIs, cloud platform logs, and HEC endpoints."
    )
    assert requirements([line])[0].groups == (("Splunk",),)


def test_practices_are_found_in_common_resume_wording():
    index = skill_index(set(), "Data Engineer building data pipelines on AWS. System Administrator for Linux servers.")
    assert {"data engineering", "cloud engineering", "technical support"} <= index
    assert {"rhel", "linux", "cloudformation"} <= skill_index(set(), "Administered RedHat servers with Cloud Formation.")


class _Reader:
    def __init__(self, score: int) -> None:
        self.score = score
        self.calls = 0

    def complete(self, *, system, user, temperature, json_mode):
        self.calls += 1
        keys = [line.split(":", 1)[0] for line in user.splitlines() if line[:1] == "r" and line[1:2].isdigit()]
        return json.dumps({key: self.score for key in keys})


def test_saved_model_readings_drive_every_desk_score(db):
    person = Candidate(
        file_sha256=uuid.uuid4().hex,
        full_name="Nia Shah",
        status="confirmed",
        skills=[{"name": "Python"}, {"name": "Kafka"}],
        titles=[],
        redacted_text="Python services and Kafka pipelines.",
    )
    job = Job(
        requisition_code="H3001",
        title="Software Developer",
        location="Reston, VA",
        status="open",
        description_text="Build services.",
        must_have_skills=["Python", "Kafka"],
        nice_to_have_skills=[],
        skill_quotes={"must": ["Advanced proficiency in Python.", "Hands-on experience with Kafka."], "nice": []},
    )
    db.add_all([person, job])
    db.commit()
    reader = _Reader(1)
    prepared = JobMatch(job)
    assert judge(reader, resume_for(person), prepared.title, prepared.must) == [{"score": 1, "read": True}, {"score": 1, "read": True}]
    assert run_once(reader, admin_session) == 1
    assert run_once(reader, admin_session) == 0
    assert len(load_judgments(db)) == 1
    mandatory, _desired, _missing = match_pair(db, job, person)
    assert mandatory["pct"] == 0.5 and mandatory["judged"]

    from app.admin.highlights import highlight_open_jobs
    from app.admin.routes import _review_one, job_candidates

    rows = highlight_open_jobs(db, min_pct=0.5, skills={})
    assert rows[0]["matches"][0]["mandatory_pct"] == 0.5
    assert _review_one(job, person)["mandatory_pct"] == 0.5
    assert job_candidates("H3001", db)["candidates"][0]["mandatory_pct"] == 0.5

    person.redacted_text = "Python services and Kafka pipelines at scale."
    db.commit()
    assert match_pair(db, job, person)[0]["judged"] is False

    from app.admin.match_judge import save_judgment, waiting_for

    save_judgment(db, str(person.id), prepared, resume_for(person), [{"score": 0, "skipped": True}, {"score": 1}])
    mandatory = match_pair(db, job, person)[0]
    assert mandatory["judged"] is False
    assert waiting_for(prepared, str(person.id), resume_for(person), mandatory)
    job.status = "closed"
    assert not waiting_for(JobMatch(job), str(person.id), resume_for(person), mandatory)
