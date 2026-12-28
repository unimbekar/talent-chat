"""Résumé matches beside each open job.

The percent is technical-skill coverage: each mandatory technical line counts
equally. Degree, years, and communication lines are left out. An extra
must-have skill keeps only people whose résumé has that skill. It does not
change the posting.
"""

from __future__ import annotations

import copy
import re
import threading
from hashlib import sha256

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.admin.find import canonical_skill
from app.admin.folder_ingest import preferred_name
from app.admin.rank import _posting_lines
from app.admin.skill_match import (
    coverage_prepared,
    covers_title_skills,
    prepare_posting,
    skill_index,
    technical_skills,
)
from app.core.score import item_matches
from app.core.skills import aliases_for
from app.core.structure import resume_facts
from app.models import Candidate, Job

_PEOPLE: dict[str, object] = {"stamp": None, "people": None}
_RESULTS: dict[tuple, list[dict]] = {}
_RESULT_LIMIT = 32
_LOCK = threading.Lock()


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


def _candidate_stamp(session: Session) -> str:
    rows = session.execute(
        select(
            Candidate.id,
            Candidate.file_sha256,
            Candidate.full_name,
            Candidate.email,
            Candidate.original_filename,
            Candidate.skills,
            Candidate.titles,
            func.md5(func.coalesce(Candidate.redacted_text, "")),
        ).order_by(Candidate.id)
    ).all()
    return sha256(repr(rows).encode()).hexdigest()


def _job_stamp(session: Session) -> str:
    rows = session.execute(
        select(
            Job.requisition_code,
            Job.updated_at,
            Job.title,
            Job.status,
            Job.archived_at,
            Job.must_have_skills,
            Job.nice_to_have_skills,
            Job.skill_quotes,
        )
        .where(Job.status == "open", Job.archived_at.is_(None))
        .order_by(Job.requisition_code)
    ).all()
    return sha256(repr(rows).encode()).hexdigest()


def _people(session: Session) -> list[dict]:
    stamp = _candidate_stamp(session)
    with _LOCK:
        cached = _PEOPLE.get("people")
        if _PEOPLE.get("stamp") == stamp and isinstance(cached, list):
            return cached
    people = _load_people(session)
    with _LOCK:
        _PEOPLE["stamp"] = stamp
        _PEOPLE["people"] = people
    return people


def _load_people(session: Session) -> list[dict]:
    people: list[dict] = []
    for candidate in session.scalars(select(Candidate)).all():
        text = candidate.redacted_text or ""
        facts = resume_facts(text)
        names = {item["name"] for item in facts["skills"] if item.get("name")}
        names.update(skill["name"] if isinstance(skill, dict) else str(skill) for skill in (candidate.skills or []))
        names.discard("")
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
                "index": skill_index(names, text),
            }
        )
    return people


def highlight_open_jobs(
    session: Session,
    *,
    min_pct: float,
    skills: dict[str, str],
) -> list[dict]:
    """Open jobs, each with every person at or above `min_pct`."""
    skill_key = tuple(sorted((code, skill) for code, skill in skills.items() if skill))
    cache_key = (_candidate_stamp(session), _job_stamp(session), float(min_pct), skill_key)
    with _LOCK:
        cached = _RESULTS.get(cache_key)
        if cached is not None:
            return copy.deepcopy(cached)

    people = _people(session)
    jobs = session.scalars(select(Job).where(Job.status == "open", Job.archived_at.is_(None)).order_by(Job.requisition_code)).all()
    rows: list[dict] = []
    for job in jobs:
        raw = (skills.get(job.requisition_code) or "").strip()
        required = canonical_skill(raw) if raw else ""
        must_prepared = prepare_posting(_posting_lines(job, "must", list(job.must_have_skills or [])))
        nice_prepared = prepare_posting(_posting_lines(job, "nice", list(job.nice_to_have_skills or [])))
        title_skills = technical_skills(job.title or "")
        ranked: list[dict] = []
        for person in people:
            if required and not resume_has_skill(required, person["names"], person["text"]):
                continue
            index = person["index"]
            if title_skills and not covers_title_skills(index, job.title):
                continue
            mandatory = coverage_prepared(index, must_prepared)
            desired = coverage_prepared(index, nice_prepared)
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
            for item in ranked
        ]
        rows.append(
            {
                "requisition_code": job.requisition_code,
                "must_have": required,
                "eligible": len(ranked),
                "matches": matches,
            }
        )
    with _LOCK:
        if len(_RESULTS) >= _RESULT_LIMIT:
            _RESULTS.clear()
        _RESULTS[cache_key] = rows
    return copy.deepcopy(rows)
