"""Jobs-list matching counts technical skills and ignores the other mandatory lines."""

from app.admin.skill_match import covers_title_skills, skill_index, technical_coverage


def test_prose_lines_do_not_lower_a_technical_match():
    coverage = technical_coverage(
        {"Python", "Kafka", "Grafana"},
        [
                "Languages: Advanced proficiency in Python.",
                "Messaging: Hands-on experience with Apache Kafka.",
                "Observability: Enterprise telemetry with Grafana.",
                "Design: Strong foundation in building reliable systems.",
                "Education: Bachelor's degree and 5 years of experience.",
                "Communication: Excellent written communication.",
        ],
    )
    assert coverage["total"] == 3
    assert coverage["pct"] == 1
    assert coverage["missing"] == []


def test_a_stack_line_gives_partial_credit():
    coverage = technical_coverage(
        {"React", "TypeScript", "JavaScript"},
        ["Hands-on experience with React, Next.js, JavaScript, and TypeScript."],
    )
    assert coverage["total"] == 1
    assert coverage["pct"] == 0.75
    assert coverage["matched"] == []


def test_an_alternative_line_needs_one_tool():
    coverage = technical_coverage(
        {"MISP"},
        ["Threat intelligence platforms such as ThreatConnect, OpenCTI, or MISP."],
    )
    assert coverage["pct"] == 1


def test_skill_named_only_in_the_resume_text_counts():
    coverage = technical_coverage(
        set(),
        ["Linux administration and Python scripting."],
        "Built services in Python and administered Linux servers.",
    )
    assert coverage["pct"] == 1


def test_react_satisfies_javascript_and_javascript_does_not_satisfy_react():
    react = technical_coverage({"React"}, ["Core web languages: JavaScript."])
    javascript = technical_coverage({"JavaScript"}, ["Front-end work in React."])
    assert react["pct"] == 1
    assert javascript["pct"] == 0


def test_eks_satisfies_kubernetes_and_the_title_tool_is_required():
    index = skill_index({"EKS", "Terraform"}, "Ran EKS clusters with Terraform.")
    assert "kubernetes" in index
    assert covers_title_skills(index, "Kubernetes Platform Engineer")
    assert not covers_title_skills(skill_index({"Terraform"}, "Terraform only."), "Kubernetes Platform Engineer")


def test_or_does_not_excuse_the_other_skills_on_the_line():
    only_bash = technical_coverage(
        {"Bash"},
        ["Strong proficiency in Bash or PowerShell across Linux and Windows environments."],
    )
    both_sides = technical_coverage(
        {"Bash", "Linux", "Windows"},
        ["Strong proficiency in Bash or PowerShell across Linux and Windows environments."],
    )
    assert only_bash["pct"] == 1 / 3
    assert both_sides["pct"] == 1


def test_palantir_foundry_is_one_skill_and_split_lines_stay_together():
    palantir = technical_coverage({"Palantir", "Python"}, ["Expert proficiency in Palantir Foundry."])
    assert palantir["pct"] == 1
    storage = technical_coverage(
        {"Linux", "RAID"},
        [
            "File Systems: understanding of file systems (e.g., NTFS, ext4).",
            "RAID arrays and disk management.",
            "Encrypted volumes, specifically LUKS.",
        ],
    )
    full_storage = technical_coverage(
        {"NTFS", "RAID", "LUKS"},
        [
            "File Systems: understanding of file systems (e.g., NTFS, ext4).",
            "RAID arrays and disk management.",
            "Encrypted volumes, specifically LUKS.",
        ],
    )
    assert storage["total"] == 1
    assert storage["pct"] is not None and storage["pct"] < 1
    assert full_storage["pct"] == 1


def test_a_skill_named_on_two_lines_counts_once():
    coverage = technical_coverage(
        {"Cisco", "Dell", "NAS"},
        [
            "Network: Cisco switches.",
            "Hardware: HPE and Dell servers.",
            "Storage: Pure Storage, Dell, HPE, and NAS.",
        ],
    )
    assert coverage["pct"] == 2 / 3


def test_splunk_counts_as_a_siem():
    coverage = technical_coverage({"Splunk"}, ["Hands-on experience with Splunk or Elastic, a SIEM platform."])
    assert coverage["pct"] == 1


def test_a_posting_with_no_technical_skill_has_no_percent():
    coverage = technical_coverage({"Python"}, ["Excellent communication and teamwork."])
    assert coverage["pct"] is None
    assert coverage["total"] == 0


def test_bare_skill_lines_stay_separate():
    coverage = technical_coverage({"Java", "Kubernetes"}, ["Java", "Kubernetes", "Terraform", "AWS"])
    assert coverage["pct"] == 0.5
    assert coverage["total"] == 4


def test_github_satisfies_git_and_elk_counts_as_elasticsearch():
    git = technical_coverage({"GitHub"}, ["Version control with Git."])
    elk = technical_coverage({"Elasticsearch"}, ["Logging with the ELK stack."])
    assert git["pct"] == 1
    assert elk["pct"] == 1


def test_luks_expansion_does_not_add_linux():
    from app.admin.skill_match import technical_skills

    assert technical_skills("Encrypted volumes, specifically Linux Unified Key Setup (LUKS) file systems.") == ["LUKS"]


def test_hp_git_kibana_and_arcgis_count_as_the_named_skill():
    hpe = technical_coverage(set(), ["Enterprise hardware: HPE servers."], "Maintained HP ProLiant servers.")
    github = technical_coverage({"Git"}, ["Version control with GitHub."])
    elk = technical_coverage({"Kibana"}, ["Logging with the ELK stack."])
    gis = technical_coverage(set(), ["Geospatial technologies and GIS."], "Built maps in ArcGIS Pro.")
    assert hpe["pct"] == 1
    assert github["pct"] == 1
    assert elk["pct"] == 1
    assert gis["pct"] == 1


def test_lowercase_nexus_is_not_the_repository_tool():
    from app.admin.skill_match import technical_skills

    assert technical_skills("Operating at the nexus of cybersecurity operations.") == []
    assert technical_skills("CI tools such as Jenkins, Nexus, and GitHub.") == ["Jenkins", "GitHub", "Nexus"]


def test_or_similar_keeps_scripting_languages_together():
    coverage = technical_coverage(
        {"Git", "Python"},
        ["Linux/Unix environments, version control (Git), and scripting languages (Python, Bash, or similar)."],
    )
    assert coverage["pct"] == 2 / 3
    both = technical_coverage(
        {"Linux", "Git", "Bash"},
        ["Linux/Unix environments, version control (Git), and scripting languages (Python, Bash, or similar)."],
    )
    assert both["pct"] == 1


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
    assert naveen["pct"] is not None and naveen["pct"] < 0.6
    assert designer["pct"] == 1
    assert "React" in naveen["missing"][0] or naveen["pct"] < 0.6


def test_an_including_list_still_counts_each_required_skill():
    coverage = technical_coverage(
        {"JavaScript", "Java", "SQL"},
        ["Hands-on proficiency including JavaScript, Java, Maven, Spring, Hibernate, HTML, CSS, SQL, and Python."],
    )
    assert coverage["pct"] == 3 / 9
    html5 = technical_coverage(set(), ["Core web languages: HTML and CSS."], "Built pages with HTML5 and CSS3.")
    assert html5["pct"] == 1
    websites = technical_coverage(set(), ["Web Design: modern web design principles."], "Design, develop and test small-scale websites.")
    assert websites["pct"] == 1


def test_a1004_scores_the_technical_requirements_not_a_short_tool_list():
    lines = [
        "Education & Experience: Bachelor’s degree in a STEM field (Science, Technology, Engineering, or Math) alongside 2+ years of systems engineering, testing, or DevOps experience.",
        "Core Technical Stack: Strong working knowledge of Linux/Unix environments, version control (Git), and scripting languages (Python, Bash, or similar).",
        "CI/CD & Automation: Proven experience configuring CI/CD pipelines (e.g., Jenkins) and integrating automated testing tools to improve system efficiency.",
        "Operations & Compliance: Familiarity with Agile methodologies, application security compliance standards, and willingness to participate in a 24/7 on-call operational rotation.",
    ]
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
    assert umesh["pct"] is not None and umesh["pct"] < 0.8
    assert strong["pct"] == 1
    assert any("CI/CD" in line or "automated testing" in line.lower() for line in umesh["missing"])


def test_a_long_tool_list_does_not_hide_missed_requirement_lines():
    coverage = technical_coverage(
        {"JavaScript", "Java", "Maven", "Spring", "HTML", "CSS", "SQL", "Python", "REST", "Jenkins"},
        [
            "Low-code platforms: ServiceNow, Salesforce, and SharePoint.",
            "Full-stack languages: JavaScript, Java, Maven, Spring, HTML, CSS, SQL, and Python.",
            "Web services: REST APIs.",
            "Cloud automation: AWS and CloudFormation.",
            "Delivery tooling: Jenkins.",
        ],
    )
    assert coverage["pct"] is not None and coverage["pct"] < 0.8
    assert len(coverage["missing"]) >= 2


def test_a_repeated_skill_line_is_not_an_automatic_match():
    from app.admin.skill_match import prepare_posting

    lines = [
        "Splunk administration across the enterprise.",
        "Custom Splunk applications and Regular Expressions (RegEx).",
    ]
    prepared = prepare_posting(lines)
    assert prepared[1][1] == [["Regular Expressions"]]
    missing_regex = technical_coverage({"Splunk"}, lines, "Administered Splunk for five years.")
    assert missing_regex["pct"] == 0.5
    assert any("RegEx" in line for line in missing_regex["missing"])


def test_splunk_or_elastic_is_one_alternative():
    coverage = technical_coverage(
        {"Splunk"},
        ["SIEM platforms (Splunk / Elastic): specifically Splunk or Elastic."],
    )
    assert coverage["pct"] == 1
