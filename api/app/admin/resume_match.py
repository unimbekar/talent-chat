"""One technical-skill score for a résumé and a job, shared by every desk page.

Each mandatory technical requirement is rated 0 (missing), 1 (partly covered)
or 2 (covered). The percent is the average rating. Named tools found on the
résumé set the ceiling for a requirement, and the local model's reading of the
résumé decides the rating under that ceiling.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256

from app.admin.skill_match import (
    _PARENTS,
    _PRACTICE_NAMES,
    _line_groups,
    _requirement_verbs,
    _skill_only,
    skill_index,
    technical_skills,
)
from app.core.clearance import is_clearance_only
from app.core.score import _prose_matches, _stems
from app.core.skills import tools_and_languages

# Formats that ride along with a real tool. JSON alone does not show Kafka.
_SUPPORTING = {"json", "xml", "yaml"}
_PROVIDERS = {"aws", "linux", "siem", "git", "elasticsearch", "palantir"}
# Broad labels that a named tool on the same line already describes.
_BROAD = {
    "monitoring",
    "api integration",
    "devops",
    "data engineering",
    "systems engineering",
    "technical support",
    "system design",
    "software testing",
    "web design",
    "layout design",
    "cloud engineering",
    "threat intelligence",
    "accessibility",
}
# Practices whose wording on a résumé varies too much to cap the model.
_LOOSE = _BROAD | {
    "user research",
    "wireframing",
    "ui components",
    "color theory",
    "grid systems",
    "usability testing",
    "design systems",
    "datacenter operations",
    "cabling",
    "hardware configuration",
    "digital forensics",
    "storage recovery",
    "disk partitioning",
    "threat hunting",
    "incident response",
    "ioc",
    "technical writing",
    "security hardening",
    "cryptography",
    "data modeling",
    "ontology",
    "spl",
    "automated testing",
    "application security",
    "data governance",
    "soa",
    "vulnerability remediation",
    "soc",
    "threat analysis",
    "data lineage",
    "regular expressions",
    "servicenow scripting",
    "servicenow administration",
    "concurrent programming",
    "etl",
    "firewall",
    "nas",
    "dns",
    "siem",
    "llm",
    "machine learning",
    "ntfs",
    "nvme",
}
# Practices that need some trace on the résumé before a requirement is fully covered.
_TRACED = {
    "application security",
    "concurrent programming",
    "system design",
    "automated testing",
    "user research",
    "wireframing",
    "color theory",
    "cryptography",
    "regular expressions",
    "vulnerability remediation",
    "threat hunting",
    "digital forensics",
    "servicenow scripting",
    "servicenow administration",
    "data governance",
    "llm",
}

_SOFT_HEADING = re.compile(
    r"(?i)communication|teamwork|collaboration|collaborative|copywriting|content creation|"
    r"prioritization|time management|interpersonal|soft skills|agile delivery|efficiency|"
    r"customer triage|strategic operations"
)
_SOFT_BODY = re.compile(
    r"(?i)communication|teamwork|collaborat|interpersonal|organizational skills|time management|"
    r"mindset|passion|copywriting|non-technical|attention to detail|eye for detail|"
    r"self-starter|customer service|briefings"
)
_AGILE_ONLY = re.compile(r"(?i)\bagile\b|\bscrum\b")
_DEGREE = re.compile(r"(?i)\b(?:bachelor|master|degree|b\.s\.|m\.s\.|ph\.?d|diploma)\b")


@dataclass(frozen=True)
class Requirement:
    line: str
    parts: tuple[str, ...]
    groups: tuple[tuple[str, ...], ...]
    anchors: tuple[tuple[str, ...], ...]
    prompt: str


@dataclass
class Resume:
    text: str
    index: frozenset[str]
    names: frozenset[str]
    digest: str


def evidence_text(text: str) -> str:
    """Résumé text without the job requirements that submission forms quote."""
    raw = text or ""
    if re.search(r"(?i)CSR\s*Number", raw):
        start = re.search(r"(?i)Mandatory\s+Skills", raw)
        if start:
            end = re.search(r"(?i)\bEDUCATION\b|\bWORK\s+EXPERIENCE\b", raw[start.end():])
            stop = start.end() + end.start() if end else len(raw)
            raw = raw[: start.start()] + "\n" + raw[stop:]
    if re.search(r"(?i)skills\W*(?:quali\w*\W*)?matrix|matrix", raw[:400]) and re.search(r"(?i)required\s+skills", raw):
        pieces = re.split(r"(?=•)", raw)
        kept = []
        for piece in pieces:
            body = re.sub(r"(?i)UNCLASSIFIED|(?:desired|required)\s+(?:technologies/tools|skills)|\bFTE\s*\d+", " ", piece)
            if piece.startswith("•") and re.search(r"\s0\s*$", body.strip() + " "):
                continue
            kept.append(piece)
        raw = "".join(kept)
    return raw


def model_text(text: str, limit: int = 80000) -> str:
    """Compact résumé text for the model."""
    flat = re.sub(r"[|·•\u00a0]", " ", text or "")
    lines = []
    for line in flat.splitlines():
        line = re.sub(r"\s+", " ", line).strip()
        if len(line) < 3 or re.fullmatch(r"(?:\S\s+)+\S", line):
            continue
        lines.append(line)
    joined = "\n".join(lines)
    joined = re.sub(r"(?:\s\S){3,}(?=\s|$)", " ", joined)
    return joined[:limit]


def build_resume(stored_skills: list | set | tuple, text: str) -> Resume:
    original = text or ""
    raw = unicodedata.normalize("NFKC", original).replace("\u200b", "").replace("\xad", "")
    cleaned = evidence_text(raw)
    names = {skill["name"] if isinstance(skill, dict) else str(skill) for skill in (stored_skills or []) if skill}
    names.discard("")
    if cleaned != raw:
        # Skills read from a quoted requirement block are not the candidate's.
        kept = skill_index(set(), cleaned)
        names = {name for name in names if name.lower() in kept}
    index = frozenset(skill_index(names, cleaned))
    digest = sha256((original + "\0" + "\0".join(sorted(names))).encode()).hexdigest()
    return Resume(text=cleaned, index=index, names=frozenset(names), digest=digest)


def _split_heading(line: str) -> tuple[str, str]:
    head, sep, body = line.partition(":")
    if sep and len(head) <= 70 and body.strip():
        return head.strip(), body.strip()
    return "", line


def is_technical(line: str) -> bool:
    if not line or is_clearance_only(line):
        return False
    head, body = _split_heading(line)
    skills = technical_skills(body) or technical_skills(line)
    tools = [skill for skill in skills if skill.lower() not in _PRACTICE_NAMES]
    if tools:
        return True
    if head and _SOFT_HEADING.search(head):
        return False
    if skills:
        return True
    if _SOFT_BODY.search(line) or _AGILE_ONLY.search(line):
        return False
    if _DEGREE.search(line) or re.search(r"(?i)^education\b", head or line):
        return False
    if re.search(r"(?i)\b(?:mission-critical|defense or intelligence|intelligence community|dod)\b", line) and not re.search(
        r"(?i)develop|engineer|design|build|deploy|administ|configur|implement", line
    ):
        return False
    return len(_stems(body)) >= 3


def _prompt_text(line: str) -> str:
    """The technical part of a requirement, as the model should read it."""
    head, body = _split_heading(line)
    text = body
    text = re.sub(r"(?i)^.*?\b(?:degree|diploma)\b.*?\b(?:alongside|along with|and|with|plus)\s+", "", text)
    text = re.sub(r"(?i)\b\d+\s*(?:[–-]\s*\d+)?\+?\s*years?(?:\s+of)?\s*", "", text)
    text = re.sub(r"(?i),?\s*(?:and\s+)?willingness to [^,.]*", "", text)
    text = re.sub(r"(?i)\bagile(?:/scrum)?\s+(?:development\s+)?(?:methodolog\w*|environments?|practices?)\s*,?\s*(?:and\s+)?", "", text)
    text = text.strip(" ,;")
    if head and not _DEGREE.search(head) and not re.search(r"(?i)education|experience$", head):
        return f"{head}: {text}"
    return text


def _core_groups(line: str) -> list[list[str]]:
    head, body = _split_heading(line)
    source = body if head and technical_skills(body) else line
    groups = [list(group) for group in _line_groups(source)]
    if not groups:
        return []
    # A heading tool the body leaves out still counts.
    if source is body and head:
        present = {tool.lower() for group in groups for tool in group}
        for skill in technical_skills(head):
            key = skill.lower()
            if key in present or key in _PRACTICE_NAMES or key in _LOOSE:
                continue
            if any(_PARENTS.get(other) == key for other in present):
                continue
            if re.search(r"/|\bor\b", head):
                continue
            groups.append([skill])
            present.add(key)

    def key_of(group: list[str]) -> str:
        return group[0].lower() if len(group) == 1 else ""

    named = {tool.lower() for group in groups for tool in group}
    pruned = []
    for group in groups:
        key = key_of(group)
        # AWS beside EC2 and S3 is the same requirement as those services.
        if key in _PROVIDERS and any(_PARENTS.get(other) == key for other in named):
            continue
        if key == "kubernetes" and "eks" in named:
            continue
        pruned.append(group)
    groups = pruned or groups

    solid = [group for group in groups if not all(tool.lower() in _SUPPORTING for tool in group)]
    if solid:
        groups = solid
    specific = [group for group in groups if not all(tool.lower() in _BROAD for tool in group)]
    if specific:
        # Beside other practices, threat intelligence and accessibility are
        # skills of their own.
        if all(tool.lower() in _LOOSE for group in specific for tool in group):
            specific = [
                group
                for group in groups
                if group in specific or key_of(group) in {"threat intelligence", "accessibility"}
            ]
        groups = specific
    # "REST APIs" is one skill.
    if any("rest" in (tool.lower() for tool in group) or "soap" in (tool.lower() for tool in group) for group in groups):
        groups = [group for group in groups if key_of(group) != "api integration"]
    # "including syslog, flat files, relational databases, REST APIs" lists
    # sample sources for the platform named before it.
    lead, sep, tail = source.partition("including")
    if sep and len(groups) > 1:
        before = {skill.lower() for skill in technical_skills(lead)}
        after = [group for group in groups if not any(tool.lower() in before for tool in group)]
        if before and len(after) == 1 and tail.count(",") >= 3:
            groups = [group for group in groups if group not in after] or groups
    return groups


def _anchors(groups: list[list[str]]) -> tuple[tuple[str, ...], ...]:
    out = []
    for group in groups:
        firm = [tool for tool in group if tool.lower() not in _LOOSE]
        # An alternative group with a loose option cannot cap the rating.
        if firm and len(firm) == len(group):
            out.append(tuple(group))
    return tuple(out)


@lru_cache(maxsize=512)
def _requirements(lines: tuple[str, ...]) -> tuple[Requirement, ...]:
    merged: list[list[str]] = []
    for line in lines:
        clean = (line or "").strip()
        if not clean:
            continue
        continuation = ":" not in clean and not _requirement_verbs(clean) and not _skill_only(clean)
        if merged and continuation and (":" in merged[-1][0]):
            merged[-1].append(clean)
        else:
            merged.append([clean])
    out: list[Requirement] = []
    for parts in merged:
        line = " ".join(parts)
        if not is_technical(line):
            continue
        if len(parts) > 1:
            groups: list[list[str]] = []
            seen: set[tuple[str, ...]] = set()
            for part in parts:
                for group in _core_groups(part):
                    key = tuple(sorted(tool.lower() for tool in group))
                    if key not in seen:
                        seen.add(key)
                        groups.append(group)
        else:
            groups = _core_groups(line)
        out.append(
            Requirement(
                line=line,
                parts=tuple(parts),
                groups=tuple(tuple(group) for group in groups),
                anchors=_anchors(groups),
                prompt=_prompt_text(line),
            )
        )
    return tuple(out)


def requirements(lines: list[str]) -> tuple[Requirement, ...]:
    return _requirements(tuple(lines or ()))


def posting_digest(title: str | None, reqs: tuple[Requirement, ...]) -> str:
    return sha256(((title or "") + "\0" + "\0".join(req.line for req in reqs)).encode()).hexdigest()


def _has(index: frozenset[str], group: tuple[str, ...]) -> bool:
    return any(tool.lower() in index for tool in group)


def ceiling(req: Requirement, resume: Resume) -> int:
    """Highest rating the named tools on this résumé allow."""
    limit = 2
    if req.anchors:
        hits = sum(1 for group in req.anchors if _has(resume.index, group))
        total = len(req.anchors)
        if hits == 0:
            # A requirement split over several bullets can be partly covered
            # by one of its other bullets.
            if len(req.parts) > 1 and any(_has(resume.index, group) for group in req.groups):
                return 1
            return 0
        full = hits == total or (total >= 6 and hits / total >= 0.75) or (len(req.parts) > 1 and hits / total >= 0.5)
        if not full:
            limit = 1
    for group in req.groups:
        if all(tool.lower() in _TRACED for tool in group) and not _has(resume.index, group):
            limit = min(limit, 1)
    return limit


def floor(req: Requirement, resume: Resume) -> int:
    """Lowest rating when the résumé names every tool the requirement asks for."""
    if req.anchors and len(req.anchors) == len(req.groups) and all(_has(resume.index, group) for group in req.anchors):
        return 1
    return 0


def estimate(req: Requirement, resume: Resume) -> int:
    """Rating from the skills named on the résumé, used until the model has read it."""
    if not req.groups:
        _head, body = _split_heading(req.line)
        return 2 if _prose_matches(body, resume.text) else 0
    hits = sum(1 for group in req.groups if _has(resume.index, group))
    total = len(req.groups)
    if hits == 0:
        return 0
    rating = 2 if hits == total or (total >= 6 and hits / total >= 0.75) else 1
    return min(rating, ceiling(req, resume))


def coverage(reqs: tuple[Requirement, ...], resume: Resume, judged: list[dict] | None = None) -> dict:
    if not reqs:
        return {"pct": None, "hit": 0, "total": 0, "matched": [], "missing": [], "partial": [], "partly": 0, "evidence": {}, "judged": False}
    use_model = judged is not None and len(judged) == len(reqs)
    matched: list[str] = []
    missing: list[str] = []
    partial: list[str] = []
    evidence: dict[str, str] = {}
    score = 0
    hit = 0
    partly = 0
    for position, req in enumerate(reqs):
        if use_model:
            item = judged[position]
            rating = max(0, min(2, int(item.get("score", 0))))
            rating = min(max(rating, floor(req, resume)), ceiling(req, resume))
            quote = str(item.get("evidence") or "").strip()
        else:
            rating = estimate(req, resume)
            quote = ""
        if not quote and rating:
            found = [tool for group in req.groups for tool in group if tool.lower() in resume.index]
            quote = ", ".join(dict.fromkeys(found))
        if quote and rating:
            for part in req.parts:
                evidence[part] = quote
        score += rating
        if rating == 2:
            hit += 1
            matched.extend(req.parts)
        else:
            missing.extend(req.parts)
            if rating == 1:
                partly += 1
                partial.extend(req.parts)
    return {
        "pct": score / (2 * len(reqs)),
        "hit": hit,
        "total": len(reqs),
        "matched": matched,
        "missing": missing,
        "partial": partial,
        "partly": partly,
        "evidence": evidence,
        "judged": use_model,
    }


def title_missing(title: str | None, resume: Resume) -> list[str]:
    return [tool for tool in tools_and_languages(title or "") if tool.lower() not in resume.index]


def blocked(result: dict) -> dict:
    if result["pct"] is None:
        return result
    return {
        **result,
        "pct": 0.0,
        "hit": 0,
        "matched": [],
        "missing": list(result["matched"]) + list(result["missing"]),
        "partial": [],
        "partly": 0,
        "evidence": {},
    }
