"""Top résumé matches beside each open job.

The percent is the same mandatory-line coverage the job page uses. An extra
must-have skill keeps only people whose résumé has that skill. It does not
change the posting.
"""

from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.admin.find import canonical_skill
from app.admin.folder_ingest import preferred_name
from app.admin.rank import _posting_lines
from app.core.score import gate_mandatory, item_matches, section_coverage
from app.core.skills import aliases_for
from app.core.structure import resume_facts
from app.models import Candidate, Job


def resume_has_skill(skill: str, names: set[str], text: str) -> bool:
    if item_matches(skill, names):
        return True
    wanted = {skill.lower(), *(alias.lower() for alias in aliases_for(skill))}
    if any(name.lower() in wanted for name in names):
        return True
    blob = text or ""
    for name in wanted:
        if len(name) < 2:
            continue
        if re.search(rf"(?<!\w){re.escape(name)}(?!\w)", blob, re.I):
            return True
    return False


def _people(session: Session) -> list[dict]:
    people: list[dict] = []
    for candidate in session.scalars(select(Candidate)).all():
        text = candidate.redacted_text or ""
        facts = resume_facts(text)
        names = {item["name"] for item in facts["skills"] if item.get("name")}
        if not names:
            names = {skill["name"] if isinstance(skill, dict) else str(skill) for skill in (candidate.skills or [])}
        parsed = (facts.get("full_name") or "").strip()
        stored = parsed or (candidate.full_name or "")
        people.append(
            {
                "id": str(candidate.id),
                "full_name": preferred_name(stored, candidate.original_filename) or candidate.full_name,
                "email": candidate.email,
                "names": names,
                "text": text,
                "filename": candidate.original_filename or "",
                "titles": list(candidate.titles or []),
            }
        )
    return people


def highlight_open_jobs(
    session: Session,
    *,
    top: int,
    min_pct: float,
    skills: dict[str, str],
) -> list[dict]:
    """Open jobs, each with up to `top` people at or above `min_pct`."""
    people = _people(session)
    jobs = session.scalars(select(Job).where(Job.status == "open", Job.archived_at.is_(None)).order_by(Job.requisition_code)).all()
    rows: list[dict] = []
    for job in jobs:
        raw = (skills.get(job.requisition_code) or "").strip()
        required = canonical_skill(raw) if raw else ""
        must_lines = _posting_lines(job, "must", list(job.must_have_skills or []))
        nice_lines = _posting_lines(job, "nice", list(job.nice_to_have_skills or []))
        ranked: list[dict] = []
        for person in people:
            if required and not resume_has_skill(required, person["names"], person["text"]):
                continue
            mandatory = section_coverage(person["names"], must_lines, person["text"])
            desired = section_coverage(person["names"], nice_lines, person["text"])
            mandatory = gate_mandatory(
                mandatory,
                skills=person["names"],
                job_title=job.title,
                filename=person["filename"],
                text=person["text"],
                titles=person["titles"],
            )
            percent = mandatory["pct"]
            if percent is None or percent < min_pct:
                continue
            ranked.append(
                {
                    "id": person["id"],
                    "full_name": person["full_name"],
                    "email": person["email"],
                    "mandatory_pct": percent,
                    "desired_pct": desired["pct"] if desired["pct"] is not None else -1,
                }
            )
        ranked.sort(key=lambda item: (-item["mandatory_pct"], -item["desired_pct"], (item["full_name"] or "").lower()))
        matches = [
            {"id": item["id"], "full_name": item["full_name"], "email": item["email"], "mandatory_pct": item["mandatory_pct"]}
            for item in ranked[:top]
        ]
        rows.append(
            {
                "requisition_code": job.requisition_code,
                "must_have": required,
                "eligible": len(ranked),
                "matches": matches,
            }
        )
    return rows
