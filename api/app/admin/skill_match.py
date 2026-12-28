"""Technical-skill match for the jobs admin list.

Only tools and languages named on the posting count. A degree, a year count,
or a communication line does not raise or lower the percent. A skill counts
when the résumé skill list or the résumé text names it, including a narrower
tool that implies the required one: React satisfies JavaScript, and EKS
satisfies Kubernetes. The reverse does not hold.

Each mandatory technical line counts equally. A long tool list on one line
does not outweigh a missed requirement on another line.
"""

from __future__ import annotations

import re
from functools import lru_cache

from app.core.skills import TOOL_CATALOG, tools_and_languages

# Narrower tool -> the broader skill it also demonstrates.
_PARENTS = {
    "react": "javascript",
    "typescript": "javascript",
    "node.js": "javascript",
    "next.js": "javascript",
    "angular": "javascript",
    "angularjs": "javascript",
    "jquery": "javascript",
    "pyspark": "python",
    "spring": "java",
    "spring boot": "java",
    "hibernate": "java",
    "maven": "java",
    "ec2": "aws",
    "s3": "aws",
    "eks": "aws",
    "lambda": "aws",
    "iam": "aws",
    "kms": "aws",
    "cloudformation": "aws",
    "foundry": "palantir",
    "oracle linux": "linux",
    "rhel": "linux",
    "rocky linux": "linux",
    "splunk": "siem",
    "elasticsearch": "siem",
    "github": "git",
    "gitlab": "git",
    "kibana": "elasticsearch",
    "logstash": "elasticsearch",
}

_EKS_ALSO = "kubernetes"

_ALIAS_TO_DISPLAY = {alias.lower(): display for alias, display in TOOL_CATALOG}
_ALIAS_TO_DISPLAY.update({display.lower(): display for _, display in TOOL_CATALOG})

# Technical practices named on postings. These are skills, not degrees or communication.
_PRACTICES: list[tuple[str, tuple[str, ...]]] = [
    ("User Research", (r"user research", r"ux research", r"usability study")),
    ("Wireframing", (r"wirefram(?:e|es|ing)?", r"mock-?ups?")),
    ("UI Components", (r"ui components?", r"functional ui", r"custom components", r"reusable components")),
    ("Color Theory", (r"color theory",)),
    ("Grid Systems", (r"grid systems?", r"css grid")),
    ("Layout Design", (r"layout design", r"visually appealing layouts", r"responsive(?:/|\s+)?(?:mobile-first\s+)?design", r"\blayouts\b", r"user interfaces?")),
    ("Usability Testing", (r"usability testing",)),
    ("Design Systems", (r"design systems?",)),
    ("Datacenter Operations", (r"datacenter", r"data center")),
    ("Cabling", (r"\bcabling\b", r"fiber(?:\s+optic)?", r"copper and fiber")),
    ("Hardware Configuration", (r"hardware configuration",)),
    ("Digital Forensics", (r"digital forensics", r"\bforensics\b")),
    ("Storage Recovery", (r"storage recovery",)),
    ("Disk Partitioning", (r"disk partitioning", r"partitioning schemes")),
    ("Threat Hunting", (r"threat hunting",)),
    ("Incident Response", (r"incident response",)),
    ("Kill Chain", (r"kill chain",)),
    ("Diamond Model", (r"diamond model",)),
    ("IOC", (r"indicators of compromise", r"\biocs?\b")),
    ("Technical Writing", (r"technical writing",)),
    ("Web Design", (r"web design", r"website design", r"design.{0,40}websites?", r"develop.{0,40}websites?")),
    ("Security Hardening", (r"security hardening", r"website vulnerabilities", r"hardening", r"\bowasp\b", r"vulnerability scanning", r"secure coding")),
    ("Cryptography", (r"cryptography", r"encryption algorithms")),
    ("Data Modeling", (r"data modell?ing",)),
    ("Ontology", (r"ontolog(?:y|ies)",)),
    ("SPL", (r"\bspl\b",)),
    ("CI/CD", (r"ci\s*/\s*cd", r"\bcicd\b", r"continuous integration", r"continuous delivery", r"continuous deployment")),
    ("API Integration", (r"\bapis?\b", r"api integration")),
    ("Systems Engineering", (r"systems engineering",)),
    ("Software Testing", (r"software testing", r"unit tests?", r"integration testing", r"(?<!usability )\btesting\b")),
    ("DevOps", (r"\bdevops\b", r"devsecops")),
    ("Automated Testing", (r"automated testing", r"testing tools", r"test automation", r"\bselenium\b", r"\btestng\b", r"\bjunit\b", r"\bpytest\b", r"\bcypress\b")),
    ("Application Security", (r"application security", r"security compliance", r"appsec", r"\bstig\b", r"\brmf\b", r"fedramp", r"security accreditation")),
    ("Data Governance", (r"data governance", r"validation frameworks")),
    ("Monitoring", (r"\bmonitoring\b", r"pipeline visibility")),
    ("System Design", (r"system design", r"fault-tolerant", r"high-concurrency")),
    ("SOA", (r"service-oriented", r"\bsoa\b")),
    ("Technical Support", (r"technical support", r"tier\s*[12]", r"systems administration")),
    ("Vulnerability Remediation", (r"vulnerability remediation", r"vulnerability scans?", r"security remediations?")),
    ("SOC", (r"security operations center", r"\bsoc\b")),
    ("Data Engineering", (r"data engineering",)),
    ("Threat Analysis", (r"threat landscape", r"threat actors", r"attack vectors")),
    ("Data Lineage", (r"data lineage", r"data management tools")),
    ("Cloud Engineering", (r"cloud-based solutions", r"secure enclave")),
    ("Regular Expressions", (r"regular expressions?", r"\bregex\b", r"\bregexp\b")),
    ("ServiceNow Scripting", (r"business rules", r"client scripts?", r"script includes?", r"ui actions?")),
    ("ServiceNow Administration", (r"\bacl\b", r"update sets?", r"acl permissions")),
]
_PRACTICE_NAMES = {name.lower(): name for name, _ in _PRACTICES}
_ALIAS_TO_DISPLAY.update(_PRACTICE_NAMES)
_PRACTICE_RES = tuple(
    (name, tuple(re.compile(pattern, re.I) for pattern in patterns))
    for name, patterns in _PRACTICES
)


def display_name(skill: str) -> str:
    return _ALIAS_TO_DISPLAY.get((skill or "").strip().lower(), (skill or "").strip())


def find_practices(text: str) -> list[str]:
    return list(_find_practices(text or ""))


@lru_cache(maxsize=4096)
def _find_practices(text: str) -> tuple[str, ...]:
    found: list[str] = []
    for name, patterns in _PRACTICE_RES:
        if any(pattern.search(text) for pattern in patterns):
            found.append(name)
    return tuple(found)


def technical_skills(line: str) -> list[str]:
    """Tools, languages, and technical practices named on one posting line."""
    found: list[str] = []
    seen: set[str] = set()
    for skill in tools_and_languages(line or ""):
        name = display_name(skill)
        key = name.lower()
        if not key or key in seen:
            continue
        seen.add(key)
        found.append(name)
    for skill in find_practices(line or ""):
        key = skill.lower()
        if key not in seen:
            seen.add(key)
            found.append(skill)
    if re.search(r"(?i)\bllms?\b|large language models?", line or "") and "llm" not in seen:
        found.append("LLM")
    if re.search(r"(?i)\bsplunk\b", line or "") and re.search(r"(?i)\belastic\b", line or "") and "elasticsearch" not in seen:
        found.append("Elasticsearch")
    if re.search(r"\bNexus\b", line or "") and "nexus" not in seen:
        found.append("Nexus")
        seen.add("nexus")
    if "foundry" in seen and "palantir" in seen:
        found = [skill for skill in found if skill.lower() != "foundry"]
    if "automated testing" in seen and "software testing" in seen:
        found = [skill for skill in found if skill.lower() != "software testing"]
        seen.discard("software testing")
    if "luks" in seen and re.search(r"(?i)linux unified key setup", line or ""):
        remainder = re.sub(r"(?i)linux unified key setup", " ", line or "")
        if not re.search(r"(?i)(?<!\w)linux(?!\w)", remainder):
            found = [skill for skill in found if skill.lower() != "linux"]
    return found


def _add(index: set[str], skill: str) -> None:
    name = display_name(skill)
    key = name.lower()
    if not key or key in index:
        return
    index.add(key)
    parent = _PARENTS.get(key)
    if parent:
        _add(index, parent)
    if key == "eks":
        _add(index, _EKS_ALSO)


def skill_index(names: set[str], text: str) -> set[str]:
    """Skills the résumé demonstrates, including broader skills a tool implies."""
    return set(_skill_index(frozenset(names), text or ""))


@lru_cache(maxsize=4096)
def _skill_index(names: frozenset[str], text: str) -> frozenset[str]:
    index: set[str] = set()
    for name in names:
        _add(index, name)
        for skill in tools_and_languages(name):
            _add(index, skill)
    for skill in tools_and_languages(text):
        _add(index, skill)
    for skill in find_practices(text):
        _add(index, skill)
    for name in names:
        for skill in find_practices(name):
            _add(index, skill)
    if re.search(r"(?i)\bllms?\b|large language models?", text):
        _add(index, "LLM")
    if re.search(r"(?i)hewlett[ -]?packard|\bproliant\b|(?<!\w)HP(?!\w)", text):
        _add(index, "HPE")
    if "git" in index:
        _add(index, "GitHub")
    if re.search(r"\bNexus\b", text):
        _add(index, "Nexus")
    if _cicd_evidence(text):
        _add(index, "CI/CD")
    return frozenset(index)


def _cicd_evidence(text: str) -> bool:
    """CI/CD counts when the résumé shows pipeline work, not only a tool name."""
    if re.search(r"(?i)ci\s*/\s*cd|\bcicd\b|continuous integration|continuous delivery|continuous deployment", text or ""):
        return True
    tool = re.search(r"(?i)\bjenkins\b|gitlab ci|github actions|circleci|\bbamboo\b|azure devops", text or "")
    work = re.search(r"(?i)pipeline|build and deploy|deployment pipeline", text or "")
    return bool(tool and work)


_EXAMPLE = re.compile(r"(?i)\bsuch as\b|\bfor example\b|\be\.g\.|\betc\b")


def _alternatives(line: str) -> bool:
    """A one-sentence example list matches when any named tool is present."""
    if not _EXAMPLE.search(line or ""):
        return False
    cleaned = re.sub(r"(?i)\be\.g\.|\bi\.e\.", "eg", line or "")
    return cleaned.count(".") <= 1


def _skill_groups(line: str, tools: list[str]) -> list[list[str]]:
    """Skills joined by 'or' are one requirement. Skills joined by 'and' stay separate."""
    spans: list[tuple[int, str]] = []
    for tool in tools:
        aliases = [alias for alias, display in TOOL_CATALOG if display == tool]
        aliases.append(tool)
        if tool == "Elasticsearch":
            aliases.append("Elastic")
        if tool == "LLM":
            aliases.extend(["LLMs", "Large Language Model", "Large Language Models"])
        starts = []
        for alias in aliases:
            match = re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", line or "", re.I)
            if match:
                starts.append(match.start())
        for name, patterns in _PRACTICE_RES:
            if name == tool:
                for pattern in patterns:
                    match = pattern.search(line or "")
                    if match:
                        starts.append(match.start())
        start = min(starts) if starts else 10**9
        end = start + len(tool)
        for alias in aliases:
            match = re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", line or "", re.I)
            if match and match.start() == start:
                end = max(end, match.end())
        for name, patterns in _PRACTICE_RES:
            if name == tool:
                for pattern in patterns:
                    match = pattern.search(line or "")
                    if match and match.start() == start:
                        end = max(end, match.end())
        spans.append((start, tool, end if starts else 10**9))
    spans.sort()
    groups: list[list[str]] = []
    previous_end = 0
    for index, (start, tool, end) in enumerate(spans):
        if index == 0:
            groups.append([tool])
            previous_end = end
            continue
        gap = (line or "")[previous_end:start]
        if re.search(r"(?i)\bor\b", gap) and "." not in gap:
            groups[-1].append(tool)
        else:
            groups.append([tool])
        previous_end = max(previous_end, end)
    groups = _join_named_or(line, groups)
    if re.search(r"(?i)\bor similar\b|\bor equivalent\b", line or ""):
        groups = _join_or_similar(line, groups, spans)
    elif (
        re.search(r",\s*or\s+", line or "")
        and "including" not in (line or "").lower()
        and 1 < len(tools) <= 4
    ):
        # "systems engineering, testing, or DevOps" is one alternative requirement.
        groups = [list(tools)]
    return groups


def _aliases_for(tool: str) -> list[str]:
    aliases = [alias for alias, display in TOOL_CATALOG if display == tool]
    aliases.append(tool)
    if tool == "Elasticsearch":
        aliases.append("Elastic")
    return aliases


def _join_named_or(line: str, groups: list[list[str]]) -> list[list[str]]:
    """'Splunk / Elastic' still joins when the same line later says 'Splunk or Elastic'."""
    text = line or ""
    tools = [tool for group in groups for tool in group]
    parent = {tool: tool for tool in tools}

    def find(tool: str) -> str:
        while parent[tool] != tool:
            parent[tool] = parent[parent[tool]]
            tool = parent[tool]
        return tool

    for index, left in enumerate(tools):
        for right in tools[index + 1 :]:
            paired = False
            for left_alias in _aliases_for(left):
                for right_alias in _aliases_for(right):
                    if re.search(
                        rf"(?i)(?<!\w){re.escape(left_alias)}(?!\w)\s+or\s+(?:the\s+)?(?<!\w){re.escape(right_alias)}(?!\w)",
                        text,
                    ) or re.search(
                        rf"(?i)(?<!\w){re.escape(right_alias)}(?!\w)\s+or\s+(?:the\s+)?(?<!\w){re.escape(left_alias)}(?!\w)",
                        text,
                    ):
                        paired = True
                        break
                if paired:
                    break
            if paired:
                parent[find(right)] = find(left)
    buckets: dict[str, list[str]] = {}
    seen_roots: list[str] = []
    for group in groups:
        root = find(group[0])
        if root not in buckets:
            buckets[root] = []
            seen_roots.append(root)
        for tool in group:
            if tool not in buckets[root]:
                buckets[root].append(tool)
    return [buckets[root] for root in seen_roots]


def _join_or_similar(line: str, groups: list[list[str]], spans: list[tuple[int, str]]) -> list[list[str]]:
    """'Python, Bash, or similar' is one scripting requirement."""
    match = re.search(r"(?i)\bor similar\b|\bor equivalent\b", line or "")
    if not match:
        return groups
    before = [tool for start, tool, _end in spans if start < match.start()]
    if len(before) < 2:
        return groups
    # Keep tools named before the list, such as Linux and Git on the same line.
    clause = (line or "")[: match.start()]
    cut = max(clause.rfind("("), clause.rfind(":"), clause.rfind(";"))
    listed = [tool for start, tool, _end in spans if start < match.start() and start > cut]
    if len(listed) < 2:
        listed = before[-2:]
    listed_keys = {tool.lower() for tool in listed}
    kept = [group for group in groups if not any(tool.lower() in listed_keys for tool in group)]
    kept.append(listed)
    return kept


def _required_tools(line: str, tools: list[str]) -> list[str]:
    match = re.search(r"(?i)\b(?:excluding|except|other than|not including)\b(.*)$", line or "")
    if not match or not tools:
        return tools
    banned = {skill.lower() for skill in technical_skills(match.group(1))}
    return [tool for tool in tools if tool.lower() not in banned]


def line_score(line: str, index: set[str]) -> float | None:
    """Share of this line's technical skills the résumé has. None when the line names none."""
    tools = _required_tools(line, technical_skills(line))
    if not tools:
        return None
    if _alternatives(line):
        return 1.0 if any(tool.lower() in index for tool in tools) else 0.0
    groups = _skill_groups(line, tools)
    hits = sum(1 for group in groups if any(tool.lower() in index for tool in group))
    return hits / len(groups)


def _tool_starts(line: str, tools: list[str]) -> list[tuple[int, str]]:
    spans: list[tuple[int, str]] = []
    for tool in tools:
        aliases = [alias for alias, display in TOOL_CATALOG if display == tool]
        aliases.append(tool)
        if tool == "Elasticsearch":
            aliases.append("Elastic")
        starts = []
        for alias in aliases:
            match = re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", line or "", re.I)
            if match:
                starts.append(match.start())
        for name, patterns in _PRACTICE_RES:
            if name == tool:
                for pattern in patterns:
                    match = pattern.search(line or "")
                    if match:
                        starts.append(match.start())
        spans.append((min(starts) if starts else 10**9, tool))
    spans.sort()
    return spans


def _example_region(line: str, example: re.Match[str]) -> tuple[int, int]:
    """Example tools sit after e.g./such as, and stop before the next requirement."""
    start = example.start()
    tail = (line or "")[example.end():]
    if "(" in (line or "")[max(0, example.start() - 1): example.start() + 1] or (line or "")[max(0, example.start() - 1)] == "(":
        close = tail.find(")")
        end = example.end() + close if close >= 0 else len(line or "")
        return start, end
    clause = re.search(r"(?i)\band\s+(integrating|implementing|configuring|providing)\b", tail)
    end = example.end() + clause.start() if clause else len(line or "")
    return start, end


def _line_groups(line: str) -> list[list[str]]:
    tools = _required_tools(line, technical_skills(line))
    if not tools:
        return []
    example = _EXAMPLE.search(line or "")
    if example and _alternatives(line):
        region_start, region_end = _example_region(line, example)
        before = [tool for start, tool in _tool_starts(line, tools) if start < region_start or start >= region_end]
        after = [tool for start, tool in _tool_starts(line, tools) if region_start <= start < region_end]
        if before and after:
            # "CI/CD pipelines (e.g., Jenkins)" requires CI/CD. Jenkins is only an example.
            return _skill_groups(line, before)
        if after and not before:
            return [after]
    if _alternatives(line):
        return [tools]
    return _skill_groups(line, tools)


def _skill_only(line: str) -> bool:
    """A bare skill name is its own requirement, not a split sentence."""
    tools = technical_skills(line)
    if not tools:
        return False
    leftover = line or ""
    for tool in tools:
        leftover = re.sub(rf"(?i)(?<!\w){re.escape(tool)}(?!\w)", " ", leftover)
        for alias, display in TOOL_CATALOG:
            if display == tool:
                leftover = re.sub(rf"(?i)(?<!\w){re.escape(alias)}(?!\w)", " ", leftover)
    leftover = re.sub(r"(?i)\b(and|or)\b", " ", leftover)
    leftover = re.sub(r"[^A-Za-z0-9]+", "", leftover)
    return leftover == ""


def _requirement_verbs(line: str) -> bool:
    return bool(re.search(r"(?i)\b(experience|proficiency|ability|knowledge|familiarity|proficient)\b", line or ""))


def prepare_posting(lines: list[str]) -> list[tuple[str, list[list[str]] | None]]:
    """Turn posting lines into the technical skill groups scored for every résumé."""
    merged: list[str] = []
    joined: list[bool] = []
    for line in lines:
        clean = (line or "").strip()
        if not clean:
            continue
        continuation = (
            ":" not in clean
            and not _requirement_verbs(clean)
            and not _skill_only(clean)
        )
        if merged and continuation and (":" in merged[-1] or joined[-1]):
            merged[-1] = merged[-1] + " " + clean
            joined[-1] = True
        else:
            merged.append(clean)
            joined.append(False)
    prepared: list[tuple[str, list[list[str]] | None]] = []
    seen_groups: set[tuple[str, ...]] = set()
    for clean, was_joined in zip(merged, joined):
        groups = _line_groups(clean)
        if not groups:
            continue
        fresh = []
        for group in groups:
            key = tuple(sorted(tool.lower() for tool in group))
            if key in seen_groups:
                continue
            seen_groups.add(key)
            fresh.append(group)
        # A later line that only repeats an earlier skill adds no new requirement.
        if fresh:
            prepared.append((clean, fresh))
    return prepared


def coverage_prepared(index: set[str], prepared: list[tuple[str, list[list[str]] | None]]) -> dict:
    """Score one résumé against posting groups prepared once."""
    scored: list[tuple[str, float]] = []
    for clean, fresh in prepared:
        if not fresh:
            continue
        hits = sum(1 for group in fresh if any(tool.lower() in index for tool in group))
        scored.append((clean, hits / len(fresh)))
    if not scored:
        return {"pct": None, "hit": 0, "total": 0, "matched": [], "missing": [], "skills": sorted(index)}
    matched = [line for line, score in scored if score >= 1]
    missing = [line for line, score in scored if score < 1]
    return {
        "pct": sum(score for _line, score in scored) / len(scored),
        "hit": len(matched),
        "total": len(scored),
        "matched": matched,
        "missing": missing,
        "skills": sorted(index),
    }


def technical_coverage(
    names: set[str],
    lines: list[str],
    text: str = "",
    *,
    index: set[str] | None = None,
) -> dict:
    """Average coverage of the posting's technical requirement lines."""
    found = index if index is not None else skill_index(names, text)
    return coverage_prepared(found, prepare_posting(lines))


def covers_title_skills(index: set[str], title: str | None) -> bool:
    needed = technical_skills(title or "")
    return all(skill.lower() in index for skill in needed)
