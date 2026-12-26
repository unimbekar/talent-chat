"""Private labels on jobs and candidates.

An admin tags a job with a prime name, or a candidate with a bench note, then
filters lists and asks the assistant. Recruiter responses omit the tags.
"""

from __future__ import annotations

import re
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.admin.access import actor_of, admin_only, is_admin
from app.models import AuditLog, Candidate, CandidateTag, DeskTag, Job, JobTag

router = APIRouter(prefix="/admin", tags=["tags"])

MAX_TAGS = 8
MAX_LEN = 40
_SPACE = re.compile(r"\s+")


class TagsIn(BaseModel):
    tags: list[str] = Field(default_factory=list, max_length=MAX_TAGS)


def clean_tag(raw: str) -> str:
    text = _SPACE.sub(" ", (raw or "").strip())
    if not text or len(text) > MAX_LEN:
        raise ValueError(f"A tag needs 1 to {MAX_LEN} characters.")
    if not re.search(r"[A-Za-z0-9]", text):
        raise ValueError("A tag needs a letter or number.")
    return text


def guard_tag(session: Session, raw: str) -> str | None:
    """A tag filter. Empty means no filter. A recruiter who sends one is refused."""
    text = (raw or "").strip()
    if not text:
        return None
    if not is_admin(session):
        raise HTTPException(
            status_code=403,
            detail={"message": "Recruiter accounts cannot see tags. Ask an admin.", "capability": "tags"},
        )
    try:
        return clean_tag(text)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


_PRIME_BY_PREFIX = {
    "A": "Accenture",
    "G": "GDIT",
    "L": "Leidos",
    "N": "Nightwing",
}


def prime_for_code(code: str) -> str | None:
    """Prime for a careers requisition. A Accenture, G GDIT, L Leidos, N Nightwing."""
    letter = (code or "").strip()[:1].upper()
    return _PRIME_BY_PREFIX.get(letter)


def ensure_job_prime(session: Session, job: Job) -> None:
    """Give a crawled job its prime when the admin has not tagged it yet."""
    prime = prime_for_code(job.requisition_code)
    if prime is None or job.id is None:
        return
    existing = session.scalar(select(JobTag.tag_id).where(JobTag.job_id == job.id).limit(1))
    if existing is not None:
        return
    set_tags(session, "job", job.id, [prime])


def _key(name: str) -> str:
    return name.casefold()


def _get_or_create(session: Session, name: str) -> DeskTag:
    key = _key(name)
    row = session.scalar(select(DeskTag).where(DeskTag.name_key == key))
    if row is not None:
        return row
    row = DeskTag(name=name, name_key=key)
    try:
        with session.begin_nested():
            session.add(row)
            session.flush()
    except IntegrityError:
        row = session.scalar(select(DeskTag).where(DeskTag.name_key == key))
        if row is None:
            raise
    return row


def _clean_list(names: list[str]) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in names:
        text = clean_tag(str(raw))
        key = _key(text)
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(text)
    if len(cleaned) > MAX_TAGS:
        raise ValueError(f"Keep it to {MAX_TAGS} tags.")
    return cleaned


def _link_model(kind: str):
    if kind == "job":
        return JobTag, JobTag.job_id, JobTag.tag_id
    if kind == "candidate":
        return CandidateTag, CandidateTag.candidate_id, CandidateTag.tag_id
    raise ValueError(kind)


def set_tags(session: Session, kind: str, entity_id: uuid.UUID, names: list[str]) -> list[str]:
    cleaned = _clean_list(names)
    link, owner_col, tag_col = _link_model(kind)
    session.query(link).filter(owner_col == entity_id).delete(synchronize_session=False)
    saved: list[str] = []
    for name in cleaned:
        tag = _get_or_create(session, name)
        session.add(link(**{owner_col.key: entity_id, tag_col.key: tag.id}))
        saved.append(tag.name)
    return saved


def tags_for(session: Session, kind: str, entity_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[str]]:
    if not is_admin(session) or not entity_ids:
        return {}
    link, owner_col, tag_col = _link_model(kind)
    rows = session.execute(
        select(owner_col, DeskTag.name)
        .join(DeskTag, DeskTag.id == tag_col)
        .where(owner_col.in_(entity_ids))
        .order_by(func.lower(DeskTag.name))
    ).all()
    grouped: dict[uuid.UUID, list[str]] = {entity_id: [] for entity_id in entity_ids}
    for entity_id, name in rows:
        grouped.setdefault(entity_id, []).append(name)
    return grouped


def with_job_tags(session: Session, payload: dict, job_id: uuid.UUID) -> dict:
    if is_admin(session):
        payload["tags"] = tags_for(session, "job", [job_id]).get(job_id, [])
    return payload


def with_candidate_tags(session: Session, payload: dict, candidate_id: uuid.UUID) -> dict:
    if is_admin(session):
        payload["tags"] = tags_for(session, "candidate", [candidate_id]).get(candidate_id, [])
    return payload


def attach_candidate_tags(session: Session, rows: list[dict]) -> None:
    if not is_admin(session) or not rows:
        return
    ids: list[uuid.UUID] = []
    for row in rows:
        try:
            ids.append(uuid.UUID(str(row.get("id"))))
        except (TypeError, ValueError):
            continue
    grouped = tags_for(session, "candidate", ids)
    for row in rows:
        try:
            row["tags"] = grouped.get(uuid.UUID(str(row.get("id"))), [])
        except (TypeError, ValueError):
            continue


def attach_job_tags(session: Session, payloads: list[dict], jobs: list[Job]) -> None:
    if not is_admin(session):
        return
    grouped = tags_for(session, "job", [job.id for job in jobs])
    for payload, job in zip(payloads, jobs):
        payload["tags"] = grouped.get(job.id, [])


def ids_with_tags(session: Session, kind: str, names: list[str]) -> set[uuid.UUID]:
    keys: list[str] = []
    seen: set[str] = set()
    for raw in names:
        try:
            key = _key(clean_tag(raw))
        except ValueError:
            continue
        if key not in seen:
            seen.add(key)
            keys.append(key)
    if not keys:
        return set()
    link, owner_col, tag_col = _link_model(kind)
    found: set[uuid.UUID] | None = None
    for key in keys:
        rows = set(
            session.scalars(
                select(owner_col).join(DeskTag, DeskTag.id == tag_col).where(DeskTag.name_key == key)
            ).all()
        )
        found = rows if found is None else found & rows
    return found or set()


def candidate_name_match(pattern: str):
    """True when one of the candidate's tags matches a LIKE pattern. Admin search only."""
    return (
        select(CandidateTag.candidate_id)
        .join(DeskTag, DeskTag.id == CandidateTag.tag_id)
        .where(CandidateTag.candidate_id == Candidate.id, DeskTag.name.ilike(pattern, escape="\\"))
        .exists()
    )


def job_name_match(pattern: str):
    return (
        select(JobTag.job_id)
        .join(DeskTag, DeskTag.id == JobTag.tag_id)
        .where(JobTag.job_id == Job.id, DeskTag.name.ilike(pattern, escape="\\"))
        .exists()
    )


def tag_filter(session: Session, kind: str, names: list[str]):
    """A SQL clause that keeps rows carrying every named tag. None when there is no tag."""
    if not names:
        return None
    ids = ids_with_tags(session, kind, names)
    column = Job.id if kind == "job" else Candidate.id
    if not ids:
        return column.in_([uuid.UUID(int=0)])
    return column.in_(list(ids))


def submission_tag_clause(session: Session, names: list[str]):
    """A submission matches when its job or its candidate carries every named tag."""
    from app.models import Submission

    if not names:
        return None
    job_ids = ids_with_tags(session, "job", names)
    candidate_ids = ids_with_tags(session, "candidate", names)
    clauses = []
    if job_ids:
        clauses.append(Submission.job_id.in_(list(job_ids)))
    if candidate_ids:
        clauses.append(Submission.candidate_id.in_(list(candidate_ids)))
    if not clauses:
        return Submission.id.in_([uuid.UUID(int=0)])
    return or_(*clauses)


def stamp_submission_cards(session: Session, cards: list[dict], rows) -> None:
    if not is_admin(session) or not cards:
        return
    job_tags = tags_for(session, "job", [row.job_id for row in rows])
    candidate_tags = tags_for(session, "candidate", [row.candidate_id for row in rows])
    for card, row in zip(cards, rows):
        card["job"]["tags"] = job_tags.get(row.job_id, [])
        card["candidate"]["tags"] = candidate_tags.get(row.candidate_id, [])


def stamp_report(session: Session, report: dict) -> None:
    if not is_admin(session):
        return
    people: list[dict] = []
    jobs: list[dict] = []
    people.extend(report.get("ingested", {}).get("candidates") or [])
    people.extend(report.get("clearance", {}).get("candidates") or [])
    for key in ("submitted", "salary"):
        for row in report.get(key, {}).get("rows") or []:
            if isinstance(row.get("candidate"), dict):
                people.append(row["candidate"])
            if isinstance(row.get("job"), dict):
                jobs.append(row["job"])
    for row in report.get("outcomes", {}).get("rows") or []:
        if isinstance(row.get("candidate"), dict):
            people.append(row["candidate"])
        if isinstance(row.get("job"), dict):
            jobs.append(row["job"])
    attach_candidate_tags(session, people)
    codes = {job.get("requisition_code") for job in jobs if job.get("requisition_code")}
    if not codes:
        return
    stored = session.scalars(select(Job).where(Job.requisition_code.in_(codes))).all()
    grouped = tags_for(session, "job", [job.id for job in stored])
    by_code = {job.requisition_code: grouped.get(job.id, []) for job in stored}
    for job in jobs:
        job["tags"] = by_code.get(job.get("requisition_code"), [])


def accepted_tags(grounding: str, names: list[str]) -> tuple[list[str], list[str]]:
    """Keep tag names the admin actually said. The rest are ignored."""
    text = (grounding or "").casefold()
    kept: list[str] = []
    dropped: list[str] = []
    seen: set[str] = set()
    for raw in names:
        try:
            name = clean_tag(str(raw))
        except ValueError:
            dropped.append(str(raw))
            continue
        if name.casefold() in seen:
            continue
        seen.add(name.casefold())
        if name.casefold() in text:
            kept.append(name)
        else:
            dropped.append(name)
    return kept, dropped


def _audit(session: Session, action: str, subject_id: uuid.UUID, outcome: str) -> None:
    session.add(AuditLog(actor=actor_of(session), action=action, subject_id=subject_id, outcome=outcome[:200]))


@router.get("/tags")
def list_tags(session: Session = Depends(admin_only("tags"))):
    job_counts = dict(
        session.execute(select(JobTag.tag_id, func.count()).group_by(JobTag.tag_id)).all()
    )
    candidate_counts = dict(
        session.execute(select(CandidateTag.tag_id, func.count()).group_by(CandidateTag.tag_id)).all()
    )
    rows = session.scalars(select(DeskTag).order_by(func.lower(DeskTag.name))).all()
    return {
        "tags": [
            {
                "name": row.name,
                "jobs": int(job_counts.get(row.id, 0)),
                "candidates": int(candidate_counts.get(row.id, 0)),
            }
            for row in rows
        ]
    }


@router.put("/jobs/{code}/tags")
def put_job_tags(code: str, body: TagsIn, session: Session = Depends(admin_only("tags"))):
    job = session.scalar(select(Job).where(Job.requisition_code == code.strip()))
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    try:
        saved = set_tags(session, "job", job.id, body.tags)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    _audit(session, "job_tags", job.id, ", ".join(saved) or "cleared")
    session.commit()
    return {"requisition_code": job.requisition_code, "tags": saved}


@router.put("/resumes/{candidate_id}/tags")
def put_candidate_tags(candidate_id: uuid.UUID, body: TagsIn, session: Session = Depends(admin_only("tags"))):
    candidate = session.get(Candidate, candidate_id)
    if candidate is None:
        raise HTTPException(status_code=404, detail="Candidate not found.")
    try:
        saved = set_tags(session, "candidate", candidate.id, body.tags)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    _audit(session, "candidate_tags", candidate.id, ", ".join(saved) or "cleared")
    session.commit()
    return {"id": str(candidate.id), "tags": saved}
