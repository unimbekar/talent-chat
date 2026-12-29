"""Recruiter routes."""

from datetime import date, datetime, timezone
from pathlib import Path
import hashlib
import logging
import shutil
import uuid
from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, Body, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.sql.expression import nullslast
from sqlalchemy.orm import Session

from app.admin.access import actor_of, admin_only, capabilities, require_desk, role_of
from app.admin.auth import (
    active_hash,
    clear_failures,
    cookie_name,
    find_user,
    hash_password,
    issue_session,
    lock_status,
    record_failure,
    save_password,
    session_claims,
    verify_password,
    verify_user,
)
from app.admin.google_auth import (
    GoogleSignInError,
    access_token,
    authorization_url,
    exchange_code,
    google_configured,
    sign_state,
)
from app.admin.remote_ingest import RemoteIngestError, materialize_drive, materialize_s3
from app.admin.candidate_repository import by_hash, delete_candidate, get_candidate
from app.admin.find import canonical_skill, describe, describe_skill_search, find_candidates, search_by_skills
from app.admin.folder_ingest import ingest_status, library_folder, preferred_name, scan_resumes, start_ingest
from app.admin.rank import _posting_lines, embed_candidate, rank_jobs
from app.core.score import MANDATORY_BAR
from app.config import get_settings
from app.core.client_ip import client_ip
from app.core.crawler import HttpFetcher, _embed_job, description_hash, run_crawl
from app.core.llm import parse_json_content
from app.core.post_draft import DESK_SOURCE, candidate_posting, clean_code, draft_posting, valid_code
from app.core.clearance import map_phrase
from app.core.detail_parser import DetailParse
from app.core.extract import ExtractError, extract_text
from app.admin.search_text import fold, role_labels, stem, tokens
from app.core.labor import categories_for_question, labor_categories
from app.core.llm import LLMError
from app.core.files import read_stored, store_original
from app.core.redact import redact_ssn
from app.core.skills import normalize_skill_list
from app.core.structure import skills_from_quotes
from app.core.structure import parse_resume_profile, structure_job
from app.core.tokens import chunk_text, job_vector_text
from app.db import get_admin_db
from app.core.posting import linkedin_links, linkedin_profile_url, posting_paragraphs
from app.models import AdminSession, AuditLog, CrawlState, DeskUser, Job, JobChunk, LinkedInLead, Match, RemovedJob, SkillSynonym

router = APIRouter(prefix="/admin", tags=["admin"])
logger = logging.getLogger(__name__)


class LoginIn(BaseModel):
    password: str
    email: str = ""
    role: str = ""


class JobEdit(BaseModel):
    title: str | None = None
    location: str | None = None
    must_have_skills: list[str] | None = None
    nice_to_have_skills: list[str] | None = None
    clearance_required: str | None = None
    polygraph_required: str | None = None
    description_text: str | None = None
    needs_review: bool | None = None
    must_have_quotes: list[str] | None = None
    nice_to_have_quotes: list[str] | None = None
    proposal_deadline: date | None = None


class AskIn(BaseModel):
    message: str = ""
    tag: str = ""


class SkillNeedIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    min_years: float | None = Field(default=None, ge=0, le=40)


class SkillSearchIn(BaseModel):
    skills: list[SkillNeedIn] = Field(min_length=1, max_length=12)
    tag: str = ""


class ConfirmIn(BaseModel):
    full_name: str | None = None
    email: str | None = None
    phone: str | None = None
    location: str | None = None
    skills: list[dict] = Field(default_factory=list)
    titles: list[str] = Field(default_factory=list)
    clearance: str | None = None
    polygraph: str | None = None
    citizenship: str | None = None
    summary: str | None = None
    required_skills: list[str] = Field(default_factory=list)


class SynonymIn(BaseModel):
    alias: str
    canonical: str


def _audit(session: Session, action: str, subject_id: uuid.UUID | None = None, outcome: str | None = None) -> None:
    session.add(AuditLog(actor=actor_of(session), action=action, subject_id=subject_id, outcome=outcome))


def _set_session_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        cookie_name(),
        token,
        httponly=True,
        samesite="lax",
        max_age=12 * 3600,
        secure=settings.session_secure,
        path="/",
    )


def local_admin_email() -> str:
    value = get_settings().local_admin_email.strip().lower()
    return value or "admin@janus-soft.com"


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, session: Session = Depends(get_admin_db)):
    ip = client_ip(request, get_settings())
    if lock_status(session, ip):
        raise HTTPException(status_code=429, detail="Too many sign-in attempts. Try again in 15 minutes.")
    email = body.email.strip().lower() or local_admin_email()
    role = "admin"
    user = None
    if email == local_admin_email():
        ok = verify_password(body.password, session)
    else:
        user = verify_user(session, email, body.password)
        ok = user is not None
        role = user.role if user else role
    if not ok:
        record_failure(session, ip)
        _audit(session, "login", outcome=f"denied:{email}"[:200])
        session.commit()
        raise HTTPException(status_code=401, detail="Incorrect email or password.")
    asked = body.role.strip().lower()
    if asked in {"admin", "recruiter"} and role != asked:
        door = "Admin sign in" if role == "admin" else "Recruiter sign in"
        raise HTTPException(status_code=403, detail=f"This account uses {door}.")
    clear_failures(session, ip)
    token = issue_session(session, email=email, role=role, user_id=user.id if user else None)
    if user is not None:
        user.last_login_at = datetime.now(timezone.utc)
    session.info["actor"] = email
    _audit(session, "login", outcome=f"ok:{role}")
    session.commit()
    _set_session_cookie(response, token)
    return {"ok": True, "email": email, "role": role}


class PasswordChangeIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=12, max_length=200)


@router.post("/password")
def change_password(body: PasswordChangeIn, session: Session = Depends(require_desk)):
    user_id = session.info.get("user_id")
    user = session.get(DeskUser, user_id) if user_id else None
    if user is not None:
        current_ok = verify_user(session, user.email, body.current_password) is not None
    else:
        current_ok = verify_password(body.current_password, session)
    if not current_ok:
        raise HTTPException(status_code=400, detail="The current password is wrong.")
    if body.new_password == body.current_password:
        raise HTTPException(status_code=400, detail="Choose a password that is different from the current one.")
    if user is not None:
        user.password_hash = hash_password(body.new_password)
        user.updated_at = datetime.now(timezone.utc)
    else:
        save_password(session, body.new_password)
    _audit(session, "password", outcome="changed")
    session.commit()
    return {"ok": True}


@router.get("/login/options")
def login_options(session: Session = Depends(get_admin_db)):
    settings = get_settings()
    return {
        "google": google_configured(),
        "password": bool(active_hash(session)),
        "hosted_domain": settings.company_email_domain,
    }


@router.get("/login/google")
def login_google(role: str = ""):
    if not google_configured():
        raise HTTPException(status_code=404, detail="Google sign-in is not configured.")
    asked = role.strip().lower()
    if asked not in {"admin", "recruiter"}:
        asked = ""
    return RedirectResponse(authorization_url(sign_state(asked)), status_code=302)


@router.get("/login/google/callback")
def login_google_callback(
    request: Request,
    session: Session = Depends(get_admin_db),
    code: str = "",
    state: str = "",
    error: str = "",
):
    base = get_settings().public_base_url.rstrip("/")
    if error or not code:
        return RedirectResponse(f"{base}/admin/login?error=denied", status_code=302)
    ip = client_ip(request, get_settings())
    if lock_status(session, ip):
        return RedirectResponse(f"{base}/admin/login?error=locked", status_code=302)
    try:
        email, refresh, asked = exchange_code(code, state)
    except GoogleSignInError as exc:
        record_failure(session, ip)
        _audit(session, "login", outcome=exc.code)
        session.commit()
        return RedirectResponse(f"{base}/admin/login?error={exc.code}", status_code=302)
    account = find_user(session, email)
    if account is not None and not account.active:
        _audit(session, "login", outcome=f"google_inactive:{email}"[:200])
        session.commit()
        return RedirectResponse(f"{base}/admin/login?error=inactive", status_code=302)
    clear_failures(session, ip)
    role = account.role if account else "admin"
    if asked and role != asked:
        return RedirectResponse(f"{base}/admin/login?as={asked}&error=role", status_code=302)
    token = issue_session(
        session, email=email, google_refresh=refresh, role=role, user_id=account.id if account else None
    )
    if account is not None:
        account.last_login_at = datetime.now(timezone.utc)
    session.info["actor"] = email
    _audit(session, "login", outcome=f"google:{role}:{email}"[:200])
    session.commit()
    response = RedirectResponse(f"{base}/admin/dashboard", status_code=302)
    _set_session_cookie(response, token)
    return response


@router.get("/session")
def admin_session(request: Request, session: Session = Depends(require_desk)):
    claims = session_claims(request.cookies.get(cookie_name()))
    settings = get_settings()
    role = role_of(session)
    user_id = session.info.get("user_id")
    user = session.get(DeskUser, user_id) if user_id else None
    return {
        "role": role,
        "can": capabilities(role),
        "name": (user.display_name if user else None) or "",
        "email": claims.get("email") or "",
        "drive": bool(claims.get("gr")),
        "google": google_configured(),
        "s3": bool(settings.s3_bucket.strip()),
        "s3_prefix": settings.s3_ingest_prefix.strip().strip("/") or "inbox",
    }


@router.post("/logout")
def logout(response: Response, session: Session = Depends(require_desk)):
    _audit(session, "logout", outcome="ok")
    row = session.get(AdminSession, session.info.get("session_id"))
    if row is not None:
        session.delete(row)
    session.commit()
    response.delete_cookie(cookie_name(), path="/")
    return {"ok": True}


@router.get("/overview")
def overview(session: Session = Depends(require_desk)):
    """Counts and recent activity for the dashboard."""
    from collections import Counter
    from datetime import timedelta

    from app.models import Candidate

    def count(stmt) -> int:
        return session.scalar(select(func.count()).select_from(stmt.subquery())) or 0

    week_ago = datetime.now(timezone.utc) - timedelta(days=7)
    open_jobs = select(Job).where(Job.status != "closed")
    skills: Counter[str] = Counter()
    for row in session.scalars(select(Candidate.skills)).all():
        for item in row or []:
            name = item.get("name") if isinstance(item, dict) else str(item)
            if name:
                skills[name] += 1
    states = session.execute(
        select(Candidate.state, func.count()).where(Candidate.state.is_not(None)).group_by(Candidate.state).order_by(func.count().desc()).limit(8)
    ).all()
    recent = session.scalars(select(Candidate).order_by(Candidate.created_at.desc()).limit(6)).all()
    state = session.get(CrawlState, 1)
    return {
        "jobs": {
            "open": count(open_jobs),
            "closed": count(select(Job).where(Job.status == "closed", Job.archived_at.is_(None))),
            "needs_review": count(open_jobs.where(Job.needs_review.is_(True))),
            "no_description": count(open_jobs.where(func.coalesce(Job.description_text, "") == "")),
        },
        "candidates": {
            "total": count(select(Candidate)),
            "ranked": count(select(Candidate).where(Candidate.status == "confirmed")),
            "added_this_week": count(select(Candidate).where(Candidate.created_at >= week_ago)),
            "no_location": count(select(Candidate).where(Candidate.state.is_(None))),
        },
        "crawl": {
            "last_ok": None if state is None else state.last_ok,
            "last_finished_at": None if state is None or state.last_finished_at is None else state.last_finished_at.isoformat(),
            "last_rows": None if state is None else state.last_rows,
            "last_error": None if state is None else state.last_error,
        },
        "top_skills": [{"name": name, "count": total} for name, total in skills.most_common(12)],
        "top_states": [{"state": code, "count": total} for code, total in states],
        "pipeline": _pipeline_counts(session),
        "recent_candidates": [
            {
                "id": str(row.id),
                "full_name": row.full_name or row.original_filename,
                "location": row.location,
                "title": (row.titles or [None])[0],
                "created_at": row.created_at.isoformat() if row.created_at else None,
            }
            for row in recent
        ],
        "library_host": get_settings().resume_library_host,
    }


@router.get("/jobs")
def list_jobs(session: Session = Depends(require_desk)):
    jobs = session.scalars(select(Job).order_by(Job.requisition_code)).all()
    state = session.get(CrawlState, 1)
    return {
        "crawl": {
            "last_ok": None if state is None else state.last_ok,
            "last_error": None if state is None else state.last_error,
            "last_finished_at": None if state is None or state.last_finished_at is None else state.last_finished_at.isoformat(),
            "last_rows": None if state is None else state.last_rows,
        },
        "jobs": [_job_with_submissions(session, job) for job in jobs],
    }


class JobHighlightsIn(BaseModel):
    skills: dict[str, str] = Field(default_factory=dict)


@router.post("/jobs/highlights")
def job_highlights(body: JobHighlightsIn, session: Session = Depends(require_desk)):
    from app.admin.find import canonical_skill
    from app.admin.highlights import highlight_open_jobs
    from app.desk_settings import read_job_match_min_pct, read_job_match_top

    if len(body.skills) > 200:
        raise HTTPException(status_code=400, detail="Too many must-have skills.")
    cleaned: dict[str, str] = {}
    for code, raw in body.skills.items():
        text = (raw or "").strip()
        if not text:
            continue
        try:
            cleaned[code.strip()] = canonical_skill(text)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    from app.admin.tags import attach_candidate_tags

    top = read_job_match_top(session)
    minimum = read_job_match_min_pct(session)
    jobs = highlight_open_jobs(session, min_pct=minimum / 100, skills=cleaned)
    for job in jobs:
        attach_candidate_tags(session, job["matches"])
    return {
        "top": top,
        "min_pct": minimum,
        "jobs": jobs,
        "reading": sum(job.get("waiting", 0) for job in jobs),
    }


class JobDraftIn(BaseModel):
    text: str = Field(min_length=1, max_length=50_000)


class JobPostIn(BaseModel):
    requisition_code: str
    title: str
    location: str = ""
    description: str
    mandatory: list[str]
    desired: list[str] = Field(default_factory=list)
    clearance_required: str | None = None
    polygraph_required: str | None = None
    funding: str = "funded"


_DRAFT_SYSTEM = """You split a job note into a posting. Return JSON only with keys
requisition_code, title, location, description, mandatory, desired.
mandatory and desired are arrays of requirement lines copied from the note, one requirement per item.
description is the role narrative and does not repeat those lines.
Do not invent skills, a city, a clearance, or a job code. Use an empty list or null when the note does not say.
"""


@router.post("/jobs/draft")
def draft_job(body: JobDraftIn, request: Request, session: Session = Depends(admin_only("edit_jobs"))):
    """Read a pasted note. Nothing is saved."""
    try:
        draft = draft_posting(body.text)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not draft["mandatory"]:
        filled = _draft_from_model(body.text, request.app.state.llm)
        if filled is not None:
            for key in ("requisition_code", "title", "location", "description"):
                if not draft.get(key) and filled.get(key):
                    draft[key] = filled[key]
            draft["mandatory"] = filled["mandatory"]
            draft["desired"] = filled["desired"] or draft["desired"]
            draft["notes"] = list(draft["notes"]) + ["The skill lines were read from the note. Change any line before posting."]
    return draft


@router.post("/jobs")
def post_job(body: JobPostIn, request: Request, session: Session = Depends(admin_only("edit_jobs"))):
    """Save a job the recruiter has already reviewed."""
    code = clean_code(body.requisition_code)
    title = " ".join((body.title or "").split())
    location = " ".join((body.location or "").split())
    description = redact_ssn((body.description or "").strip())
    mandatory = _posting_lines_in(body.mandatory, 60)
    desired = _posting_lines_in(body.desired, 40)
    if not valid_code(code):
        raise HTTPException(status_code=400, detail="Enter a job code that contains a letter and a number, such as MOON 234-01.")
    if len(title) < 2:
        raise HTTPException(status_code=400, detail="Enter the job title.")
    if len(description) < 20:
        raise HTTPException(status_code=400, detail="The job description needs a sentence about the role.")
    if not mandatory:
        raise HTTPException(status_code=400, detail="Add at least one mandatory skill.")
    if body.funding not in {"funded", "proposed"}:
        raise HTTPException(status_code=400, detail="Funding is funded or proposed.")
    existing = session.scalar(select(Job).where(Job.requisition_code == code))
    if existing is not None:
        raise HTTPException(status_code=409, detail=f"{code} is already on the desk. Open that job to change it.")
    forgotten = session.get(RemovedJob, code)
    if forgotten is not None:
        session.delete(forgotten)
    public = candidate_posting(description, mandatory, desired)
    job = Job(
        requisition_code=code,
        title=title,
        location=location or None,
        funding=body.funding,
        status="open",
        source_line=DESK_SOURCE,
        description_text=description,
        description_source="admin",
        description_hash=description_hash(description),
        careers_description_text=public,
        careers_description_hash=description_hash(public),
        must_have_skills=skills_from_quotes(mandatory),
        nice_to_have_skills=skills_from_quotes(desired),
        skill_quotes={"must": mandatory, "nice": desired},
        clearance_required=_level(body.clearance_required, "clearance"),
        polygraph_required=_level(body.polygraph_required, "polygraph"),
        summary=" ".join(description.split()[:80]),
        needs_review=False,
    )
    session.add(job)
    session.flush()
    try:
        _embed_job(session, job, request.app.state.embedder)
    except Exception:
        logger.exception("embedding a posted job failed for %s", code)
    _audit(session, "job_post", job.id, "ok")
    session.commit()
    return _job_body(session, job)


def _posting_lines_in(lines: list[str], limit: int) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in lines:
        text = redact_ssn(" ".join(str(raw).split()))
        key = text.lower()
        if len(text) < 3 or key in seen:
            continue
        if len(text) > 500:
            raise HTTPException(status_code=400, detail="A skill line is too long. Keep each requirement on its own line.")
        seen.add(key)
        cleaned.append(text)
        if len(cleaned) > limit:
            raise HTTPException(status_code=400, detail="Too many skill lines.")
    return cleaned


def _level(value: str | None, kind: str) -> str | None:
    text = (value or "").strip()
    if not text:
        return None
    if text in {"none", "public_trust", "secret", "ts", "ts_sci", "ci", "full_scope"}:
        return text
    return map_phrase(text, kind)


def _draft_from_model(text: str, llm) -> dict | None:
    try:
        raw = llm.complete(system=_DRAFT_SYSTEM, user=text[:12_000], temperature=0.0, json_mode=True)
        data = parse_json_content(raw)
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    mandatory = [line for line in _model_lines(data.get("mandatory")) if _copied(line, text)]
    desired = [line for line in _model_lines(data.get("desired")) if _copied(line, text)]
    if not mandatory:
        return None
    return {
        "requisition_code": clean_code(str(data.get("requisition_code") or "")) if valid_code(str(data.get("requisition_code") or "")) else "",
        "title": " ".join(str(data.get("title") or "").split())[:160],
        "location": " ".join(str(data.get("location") or "").split())[:120],
        "description": " ".join(str(data.get("description") or "").split()),
        "mandatory": mandatory[:60],
        "desired": desired[:40],
    }


def _model_lines(value) -> list[str]:
    if not isinstance(value, list):
        return []
    return [" ".join(str(item).split()) for item in value if str(item).strip()]


def _copied(line: str, source: str) -> bool:
    phrase = " ".join(line.split()).lower()
    haystack = " ".join(source.split()).lower()
    return len(phrase) >= 8 and phrase in haystack


@router.get("/jobs/{code}")
def get_job(code: str, session: Session = Depends(require_desk)):
    job = session.scalar(select(Job).where(Job.requisition_code == code))
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    return _job_body(session, job)


class LinkedInLeadIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    profile_url: str = Field(min_length=12, max_length=500)
    headline: str = Field(default="", max_length=200)
    note: str = Field(default="", max_length=2000)


def _lead_out(lead: LinkedInLead) -> dict:
    return {
        "id": str(lead.id),
        "full_name": lead.full_name,
        "profile_url": lead.profile_url,
        "headline": lead.headline,
        "note": lead.note,
        "created_by": lead.created_by,
        "created_at": lead.created_at.isoformat() if lead.created_at else None,
    }


def _job_for_code(session: Session, code: str) -> Job:
    job = session.scalar(select(Job).where(Job.requisition_code == code))
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    return job


@router.get("/jobs/{code}/linkedin")
def list_linkedin_leads(code: str, session: Session = Depends(require_desk)):
    job = _job_for_code(session, code)
    leads = session.scalars(
        select(LinkedInLead).where(LinkedInLead.job_id == job.id).order_by(LinkedInLead.created_at.desc())
    ).all()
    return {**linkedin_links(job), "leads": [_lead_out(lead) for lead in leads]}


@router.post("/jobs/{code}/linkedin")
def save_linkedin_lead(code: str, body: LinkedInLeadIn, session: Session = Depends(require_desk)):
    job = _job_for_code(session, code)
    try:
        profile_url = linkedin_profile_url(body.profile_url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    lead = session.scalar(
        select(LinkedInLead).where(LinkedInLead.job_id == job.id, LinkedInLead.profile_url == profile_url)
    )
    if lead is None:
        lead = LinkedInLead(job_id=job.id, profile_url=profile_url, created_by=actor_of(session))
        session.add(lead)
    lead.full_name = body.full_name.strip()
    lead.headline = body.headline.strip()
    lead.note = body.note.strip()
    session.commit()
    session.refresh(lead)
    return _lead_out(lead)


@router.delete("/jobs/{code}/linkedin/{lead_id}")
def delete_linkedin_lead(code: str, lead_id: uuid.UUID, session: Session = Depends(require_desk)):
    job = _job_for_code(session, code)
    lead = session.scalar(select(LinkedInLead).where(LinkedInLead.id == lead_id, LinkedInLead.job_id == job.id))
    if lead is None:
        raise HTTPException(status_code=404, detail="That LinkedIn profile is not saved on this job.")
    session.delete(lead)
    session.commit()
    return {"ok": True}


@router.get("/jobs/{code}/candidates")
def job_candidates(code: str, session: Session = Depends(require_desk)):
    from app.core.structure import resume_facts
    from app.models import Candidate

    job = session.scalar(select(Job).where(Job.requisition_code == code))
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    from app.admin.match_judge import JobMatch, holding, hurry, load_judgments, resume_for, waiting_for

    prepared = JobMatch(job)
    saved = load_judgments(session, job.id)
    hold = holding()
    waiting: list[tuple[float, str]] = []
    ranked: list[dict] = []
    for candidate in session.scalars(select(Candidate).order_by(Candidate.created_at.desc())).all():
        facts = resume_facts(candidate.redacted_text or "")
        display_name = _person_name(candidate, facts)
        resume = resume_for(candidate)
        mandatory, desired, _missing = prepared.score(str(candidate.id), resume, saved)
        if hold and waiting_for(prepared, str(candidate.id), resume, mandatory):
            waiting.append((mandatory["pct"], str(candidate.id)))
            continue
        mandatory_pct = mandatory["pct"]
        ranked.append(
            {
                "id": str(candidate.id),
                "full_name": display_name or candidate.full_name,
                "original_filename": candidate.original_filename,
                "has_file": bool(candidate.original_path),
                "email": candidate.email,
                "location": candidate.location,
                "mandatory_pct": mandatory_pct,
                "mandatory_hit": mandatory["hit"],
                "mandatory_total": mandatory["total"],
                "mandatory_partly": mandatory["partly"],
                "desired_partly": desired["partly"],
                "desired_pct": desired["pct"],
                "desired_hit": desired["hit"],
                "desired_total": desired["total"],
                "desired_any": desired["hit"] > 0,
                "meets_bar": mandatory_pct is not None and mandatory_pct >= MANDATORY_BAR,
                "matched_lines": list(mandatory["matched"] or [])[:6],
            }
        )
    ranked.sort(
        key=lambda item: (
            1 if item["meets_bar"] else 0,
            item["mandatory_pct"] if item["mandatory_pct"] is not None else -1,
            1 if item["desired_any"] else 0,
            item["desired_pct"] if item["desired_pct"] is not None else -1,
        ),
        reverse=True,
    )
    ranked = [item for item in ranked if item["mandatory_pct"] is not None and item["mandatory_pct"] > 0]
    from app.admin.tags import attach_candidate_tags

    attach_candidate_tags(session, ranked)
    hurry([(cid, prepared.id) for _pct, cid in sorted(waiting, reverse=True)])
    return {"candidates": ranked, "reading": len(waiting)}


class CloseJobIn(BaseModel):
    note: str


@router.post("/jobs/{code}/close")
def close_job(code: str, body: CloseJobIn, session: Session = Depends(admin_only("edit_jobs"))):
    job = session.scalar(select(Job).where(Job.requisition_code == code))
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    note = body.note.strip()
    if not note:
        raise HTTPException(status_code=400, detail="Add a short note about why this job is closed.")
    job.status = "closed"
    job.close_note = note
    job.closed_manually = True
    session.commit()
    return _job_body(session, job)


@router.post("/jobs/{code}/reopen")
def reopen_job(code: str, session: Session = Depends(admin_only("edit_jobs"))):
    job = session.scalar(select(Job).where(Job.requisition_code == code))
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    job.status = "open"
    job.closed_manually = False
    job.close_note = None
    job.archived_at = None
    session.commit()
    return _job_body(session, job)


@router.post("/jobs/{code}/archive")
def archive_job(code: str, session: Session = Depends(admin_only("edit_jobs"))):
    job = session.scalar(select(Job).where(Job.requisition_code == code))
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    if job.status != "closed":
        raise HTTPException(status_code=400, detail="Close the job before archiving it.")
    if job.archived_at is None:
        job.archived_at = datetime.now(timezone.utc)
        job.closed_manually = True
    session.commit()
    return _job_body(session, job)


@router.post("/jobs/{code}/unarchive")
def unarchive_job(code: str, session: Session = Depends(admin_only("edit_jobs"))):
    job = session.scalar(select(Job).where(Job.requisition_code == code))
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    job.archived_at = None
    if job.status != "closed":
        job.status = "closed"
    session.commit()
    return _job_body(session, job)


@router.delete("/jobs/{code}")
def delete_job(code: str, session: Session = Depends(admin_only("delete"))):
    """Remove a posting from the desk. Submissions go with it. A later crawl brings it back when the careers page still lists that code."""
    job = session.scalar(select(Job).where(Job.requisition_code == code))
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    code_text = job.requisition_code
    job_id = job.id
    if session.get(RemovedJob, code_text) is None:
        session.add(RemovedJob(requisition_code=code_text))
    _audit(session, "job_delete", job_id, code_text[:200])
    session.delete(job)
    session.commit()
    return {"requisition_code": code_text}


def _review_one(job, candidate) -> dict:
    from sqlalchemy.orm import object_session

    from app.admin.match_judge import JobMatch, holding, match_pair, resume_for, waiting_for
    from app.core.experience import annotate
    from app.core.labor import candidate_roles
    from app.core.structure import resume_facts

    facts = resume_facts(candidate.redacted_text or "")
    text = candidate.redacted_text or ""
    bound = object_session(job)
    if bound is not None:
        mandatory, desired, title_missing = match_pair(bound, job, candidate)
    else:
        mandatory, desired, title_missing = JobMatch(job).score(str(candidate.id), resume_for(candidate), {})
    role_missing: list[str] = []
    by_line = {item["line"]: item for item in annotate(text, list(mandatory["matched"]) + list(desired["matched"]))}
    mandatory_pct = mandatory["pct"]
    payload = {
        "job": {"requisition_code": job.requisition_code, "title": job.title, "location": job.location},
        "candidate": {
            "id": str(candidate.id),
            "full_name": _person_name(candidate, facts),
            "original_filename": candidate.original_filename,
            "email": candidate.email,
            "location": candidate.location,
            "has_file": bool(candidate.original_path),
        },
        "mandatory_pct": mandatory_pct,
        "mandatory_hit": mandatory["hit"],
        "mandatory_total": mandatory["total"],
        "desired_pct": desired["pct"],
        "desired_hit": desired["hit"],
        "desired_total": desired["total"],
        "meets_bar": mandatory_pct is not None and mandatory_pct >= MANDATORY_BAR and not title_missing and not role_missing,
        "title_missing": title_missing,
        "role_missing": role_missing,
        "candidate_roles": candidate_roles(candidate.original_filename or "", text, list(candidate.titles or [])),
        "mandatory_matched": mandatory["matched"],
        "mandatory_missing": mandatory["missing"],
        "mandatory_partial": mandatory["partial"],
        "mandatory_partly": mandatory["partly"],
        "mandatory_evidence": mandatory["evidence"],
        "desired_partial": desired["partial"],
        "desired_partly": desired["partly"],
        "desired_evidence": desired["evidence"],
        "reading": bound is not None
        and holding()
        and waiting_for(JobMatch(job), str(candidate.id), resume_for(candidate), mandatory),
        "desired_matched": desired["matched"],
        "desired_missing": desired["missing"],
        "mandatory_experience": [by_line[line] for line in mandatory["matched"] if line in by_line],
        "desired_experience": [by_line[line] for line in desired["matched"] if line in by_line],
    }
    if bound is not None:
        from app.admin.tags import with_candidate_tags, with_job_tags

        with_job_tags(bound, payload["job"], job.id)
        with_candidate_tags(bound, payload["candidate"], candidate.id)
    return payload


def _review_rank(row: dict) -> tuple:
    return (
        1 if row["meets_bar"] else 0,
        row["mandatory_pct"] if row["mandatory_pct"] is not None else -1,
        row["desired_pct"] if row["desired_pct"] is not None else -1,
    )


@router.get("/review")
def review_pair(code: str, candidate_id: uuid.UUID, session: Session = Depends(require_desk)):
    from app.models import Candidate

    job = session.scalar(select(Job).where(Job.requisition_code == code))
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    candidate = session.get(Candidate, candidate_id)
    if candidate is None:
        raise HTTPException(status_code=404, detail="Candidate not found.")
    return _review_one(job, candidate)


@router.get("/review/sheet")
def review_sheet(code: str, candidates: str = "", session: Session = Depends(require_desk)):
    """Submission workbook: years of experience on every requirement the résumé meets."""
    from app.admin.submission_sheet import submission_workbook
    from app.models import Candidate

    ids: list[uuid.UUID] = []
    for part in candidates.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            ids.append(uuid.UUID(part))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="One of the résumé ids is not valid.") from exc
    ids = list(dict.fromkeys(ids))
    if not ids:
        raise HTTPException(status_code=400, detail="Choose at least one résumé.")
    if len(ids) > 25:
        raise HTTPException(status_code=400, detail="Review up to 25 résumés at a time.")
    job = session.scalar(select(Job).where(Job.requisition_code == code))
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    reviews = []
    for candidate_id in ids:
        candidate = session.get(Candidate, candidate_id)
        if candidate is not None:
            reviews.append(_review_one(job, candidate))
    if not reviews:
        raise HTTPException(status_code=404, detail="Candidate not found.")
    reviews.sort(key=_review_rank, reverse=True)
    payload = submission_workbook(
        reviews,
        _posting_lines(job, "must", list(job.must_have_skills or [])),
        _posting_lines(job, "nice", list(job.nice_to_have_skills or [])),
    )
    filename = f"submission-{job.requisition_code}.xlsx"
    return Response(
        content=payload,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/jobs/recrawl")
def recrawl(request: Request, session: Session = Depends(admin_only("edit_jobs"))):
    settings = get_settings()
    open_before = set(session.scalars(select(Job.requisition_code).where(Job.status != "closed")).all())
    fetcher = HttpFetcher(timeout=20, delay_seconds=settings.crawl_request_delay_seconds)
    state = run_crawl(session, fetcher, settings.careers_url, request.app.state.llm, request.app.state.embedder)
    session.expire_all()
    open_after = set(session.scalars(select(Job.requisition_code).where(Job.status != "closed")).all())
    closed_codes = sorted(open_before - open_after)
    _audit(session, "recrawl", outcome="ok" if state.last_ok else "error")
    session.commit()
    return {
        "last_ok": state.last_ok,
        "last_error": state.last_error,
        "last_rows": state.last_rows,
        "closed_codes": closed_codes,
    }


@router.put("/jobs/{code}")
def edit_job(
    code: str,
    body: JobEdit,
    request: Request,
    background: BackgroundTasks,
    session: Session = Depends(admin_only("edit_jobs")),
):
    job = session.scalar(select(Job).where(Job.requisition_code == code))
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    if body.title is not None:
        job.title = body.title
    if body.location is not None:
        job.location = body.location
    if body.must_have_skills is not None:
        job.must_have_skills = normalize_skill_list(body.must_have_skills)
    if body.nice_to_have_skills is not None:
        job.nice_to_have_skills = normalize_skill_list(body.nice_to_have_skills)
    if body.clearance_required is not None:
        job.clearance_required = body.clearance_required or None
    if body.polygraph_required is not None:
        job.polygraph_required = body.polygraph_required or None
    if body.needs_review is not None:
        job.needs_review = body.needs_review
    if "proposal_deadline" in body.model_fields_set:
        if body.proposal_deadline is not None and job.funding != "proposed":
            raise HTTPException(status_code=400, detail="Only a proposal job has a deadline.")
        job.proposal_deadline = body.proposal_deadline
    digest = None
    if body.description_text is not None:
        digest = _store_admin_description(job, redact_ssn(body.description_text))
    if body.must_have_quotes is not None or body.nice_to_have_quotes is not None:
        quotes = dict(job.skill_quotes or {})
        if body.must_have_quotes is not None:
            quotes["must"] = [line.strip() for line in body.must_have_quotes if line.strip()]
            job.must_have_skills = skills_from_quotes(quotes["must"])
        if body.nice_to_have_quotes is not None:
            quotes["nice"] = [line.strip() for line in body.nice_to_have_quotes if line.strip()]
            job.nice_to_have_skills = skills_from_quotes(quotes["nice"])
        job.skill_quotes = quotes
    _audit(session, "job_edit", job.id, "ok")
    session.commit()
    if digest is not None:
        keep_skills = body.must_have_quotes is not None or body.nice_to_have_quotes is not None
        background.add_task(
            _enrich_admin_description,
            job.id,
            digest,
            keep_skills,
            request.app.state.llm,
            request.app.state.embedder,
        )
    return _job_body(session, job)


@router.post("/jobs/{code}/description")
async def upload_description(
    code: str,
    request: Request,
    background: BackgroundTasks,
    session: Session = Depends(admin_only("edit_jobs")),
    file: UploadFile | None = File(default=None),
    text: str | None = Form(default=None),
):
    job = session.scalar(select(Job).where(Job.requisition_code == code))
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    if file is not None and file.filename:
        data = await file.read()
        try:
            extracted = extract_text(file.filename, data)
        except ExtractError as exc:
            raise HTTPException(status_code=400, detail=exc.message) from exc
        body = extracted
    elif text is not None:
        body = text
    else:
        raise HTTPException(status_code=400, detail="Paste a description or upload a file.")
    digest = _store_admin_description(job, redact_ssn(body))
    _audit(session, "job_description", job.id, "admin")
    session.commit()
    background.add_task(
        _enrich_admin_description,
        job.id,
        digest,
        False,
        request.app.state.llm,
        request.app.state.embedder,
    )
    return _job_body(session, job)


@router.post("/synonyms")
def add_synonym(body: SynonymIn, session: Session = Depends(admin_only("edit_jobs"))):
    alias = body.alias.strip()
    canonical = body.canonical.strip()
    if not alias or not canonical:
        raise HTTPException(status_code=400, detail="Alias and canonical name are required.")
    existing = session.get(SkillSynonym, {"alias": alias, "canonical": canonical})
    if existing is None:
        session.add(SkillSynonym(alias=alias, canonical=canonical))
    _audit(session, "synonym_add", outcome=canonical)
    session.commit()
    return {"alias": alias, "canonical": canonical}


class _TextOnlyLLM:
    """Folder import fills the profile from the file text and does not call the model."""

    def complete(self, *, system: str, user: str, temperature: float, json_mode: bool) -> str:
        raise LLMError("folder import reads the résumé text")


def _store_resume(
    session: Session,
    filename: str,
    data: bytes,
    llm,
    *,
    refresh: bool = False,
    extra_categories: list[str] | None = None,
    email_hint: str | None = None,
) -> dict:
    digest = hashlib.sha256(data).hexdigest()
    existing = by_hash(session, digest)
    if existing is not None and not refresh:
        _audit(session, "resume_upload", existing.id, "already_ingested")
        session.commit()
        return {"already_ingested": True, "candidate_id": str(existing.id), "message": "already ingested"}
    try:
        text = extract_text(filename or "resume.txt", data)
    except ExtractError as exc:
        _audit(session, "resume_upload", outcome="rejected")
        session.commit()
        raise HTTPException(status_code=400, detail=exc.message) from exc
    redacted = redact_ssn(text)
    path = store_original(data, digest)
    profile = parse_resume_profile(redacted, llm)
    if email_hint and _company_email(profile.get("email")):
        profile["email"] = email_hint
    categories = labor_categories(filename or "", redacted)
    for label in extra_categories or []:
        if label not in categories:
            categories.append(label)
    if categories:
        profile["titles"] = categories[:4]
    if existing is not None:
        _fill_candidate(existing, digest, filename or "resume", str(path), redacted, profile, keep_status=True)
        _audit(session, "resume_upload", existing.id, "refreshed")
        session.commit()
        return {"already_ingested": True, "refreshed": True, "candidate_id": str(existing.id)}
    name = preferred_name(profile.get("full_name"), filename)
    twin = _by_name(session, name) if refresh and name else None
    if twin is not None:
        _fill_candidate(twin, digest, filename or "resume", str(path), redacted, profile, keep_status=True)
        _audit(session, "resume_upload", twin.id, "refreshed")
        session.commit()
        return {"already_ingested": True, "refreshed": True, "candidate_id": str(twin.id)}
    candidate = _new_candidate(digest, filename or "resume", str(path), redacted, profile)
    session.add(candidate)
    session.flush()
    _audit(session, "resume_upload", candidate.id, "accepted")
    session.commit()
    return {"already_ingested": False, "candidate": _candidate_body(session, candidate)}


@router.post("/resumes")
async def upload_resume(
    request: Request,
    session: Session = Depends(require_desk),
    file: UploadFile = File(...),
):
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="That file is empty. Choose a PDF, DOC, DOCX, or TXT résumé.")
    return _store_resume(session, file.filename or "resume.txt", data, request.app.state.llm)


def _resume_root(path: str = "") -> Path:
    folder = get_settings().resume_folder.strip()
    default = Path(folder) if folder else Path("/resumes")
    try:
        return library_folder(path, default=default)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _scan_out(root: Path) -> dict:
    scan = scan_resumes(root)
    preview = [
        {"label": item.label, "file": item.path.name, "older": len(item.older)}
        for item in scan.chosen[:12]
    ]
    return {
        "folder": str(root),
        "people": len(scan.chosen),
        "older": scan.older,
        "ignored": scan.ignored,
        "preview": preview,
    }


@router.get("/ingest/scan")
def ingest_scan(
    request: Request,
    path: str = "",
    source: str = "folder",
    session: Session = Depends(admin_only("bulk_ingest")),
):
    if source == "folder":
        del session
        return _scan_out(_resume_root(path))
    root = _remote_root(request, source, path, download=False)
    try:
        found = _scan_out(root)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    found["folder"] = path.strip() or source
    return found


class IngestStartIn(BaseModel):
    path: str = ""
    source: str = "folder"


@router.post("/ingest/start")
def ingest_start(
    request: Request,
    body: IngestStartIn | None = Body(default=None),
    session: Session = Depends(admin_only("bulk_ingest")),
):
    del session
    source = body.source if body else "folder"
    if source == "folder":
        root = _resume_root(body.path if body else "")
        cleanup = None
    else:
        root = _remote_root(request, source, body.path if body else "", download=True)
        cleanup = lambda: shutil.rmtree(root, ignore_errors=True)

    def save(path):
        from app.db import admin_session

        db = admin_session()
        try:
            try:
                result = _store_resume(db, path.name, path.read_bytes(), _TextOnlyLLM(), refresh=True)
            except HTTPException as exc:
                raise RuntimeError(str(exc.detail)) from exc
        finally:
            db.close()
        return "already" if result["already_ingested"] and not result.get("refreshed") else "imported"

    if not start_ingest(root, save, on_finished=cleanup):
        if cleanup is not None:
            cleanup()
        raise HTTPException(status_code=409, detail="An import is already running.")
    return {"ok": True}


def _remote_root(request: Request, source: str, path: str, *, download: bool) -> Path:
    try:
        if source == "s3":
            return materialize_s3(path, download=download)
        if source == "drive":
            refresh = session_claims(request.cookies.get(cookie_name())).get("gr") or ""
            if not refresh:
                raise RemoteIngestError("Sign in with your janus-soft.com Google account to read Drive.")
            return materialize_drive(path, access_token(refresh), download=download)
    except RemoteIngestError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except GoogleSignInError as exc:
        raise HTTPException(status_code=400, detail="Google Drive access expired. Sign in with Google again.") from exc
    raise HTTPException(status_code=400, detail="Choose a folder, an S3 inbox, or a Google Drive folder.")


@router.get("/ingest/status")
def ingest_progress(session: Session = Depends(require_desk)):
    del session
    return ingest_status()


@router.post("/resumes/{candidate_id}/confirm")
def confirm_resume(
    candidate_id: uuid.UUID,
    body: ConfirmIn,
    request: Request,
    session: Session = Depends(require_desk),
):
    candidate = get_candidate(session, candidate_id)
    if candidate is None:
        raise HTTPException(status_code=404, detail="Candidate not found.")
    candidate.full_name = body.full_name
    candidate.email = body.email
    candidate.phone = body.phone
    candidate.location = body.location
    from app.core.skills import tools_and_languages

    phrases = [item.get("name", "") if isinstance(item, dict) else str(item) for item in body.skills]
    names = tools_and_languages("\n".join(phrases), allow_unknown=True)
    years = {}
    for item in body.skills:
        if isinstance(item, dict) and item.get("name"):
            years[str(item["name"]).lower()] = item.get("years")
    candidate.skills = [{"name": name, "years": years.get(name.lower())} for name in names]
    submitted_titles = [title for title in body.titles if title and title.strip()]
    if submitted_titles:
        candidate.titles = submitted_titles
    elif not candidate.titles:
        candidate.titles = labor_categories(candidate.original_filename or "", candidate.redacted_text or "")
    candidate.clearance = body.clearance or None
    candidate.polygraph = body.polygraph or None
    candidate.citizenship = body.citizenship
    candidate.summary = body.summary
    candidate.status = "confirmed"
    embed_candidate(session, candidate, request.app.state.embedder)
    session.flush()
    matches = rank_jobs(
        session,
        candidate,
        request.app.state.embedder,
        request.app.state.llm,
        required_skills=body.required_skills,
    )
    _audit(session, "resume_confirm", candidate.id, "ok")
    session.commit()
    return {
        "candidate": _candidate_body(session, candidate),
        "matches": [_match_out(session, row, body.required_skills) for row in matches],
    }


@router.delete("/resumes/{candidate_id}")
def remove_resume(candidate_id: uuid.UUID, session: Session = Depends(admin_only("delete"))):
    candidate = get_candidate(session, candidate_id)
    if candidate is None:
        raise HTTPException(status_code=404, detail="Candidate not found.")
    _audit(session, "resume_delete", candidate.id, "ok")
    delete_candidate(session, candidate)
    session.commit()
    return {"ok": True}


@router.get("/resumes")
def list_resumes(
    session: Session = Depends(require_desk),
    q: str = "",
    category: str = "",
    tag: str = "",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
):
    from app.admin.access import is_admin
    from app.admin.tags import guard_tag, tag_filter
    from app.models import Candidate

    chosen = guard_tag(session, tag)
    stmt = select(Candidate)
    term = q.strip()
    if term:
        pattern = f"%{term.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')}%"
        clauses = [
            Candidate.full_name.ilike(pattern, escape="\\"),
            Candidate.email.ilike(pattern, escape="\\"),
            Candidate.original_filename.ilike(pattern, escape="\\"),
            Candidate.location.ilike(pattern, escape="\\"),
            cast(Candidate.skills, String).ilike(pattern, escape="\\"),
            cast(Candidate.titles, String).ilike(pattern, escape="\\"),
            Candidate.redacted_text.ilike(pattern, escape="\\"),
        ]
        if is_admin(session):
            from app.admin.tags import candidate_name_match

            clauses.append(candidate_name_match(pattern))
        for label in role_labels(term):
            clauses.append(cast(Candidate.titles, String).ilike(f"%{label}%"))
        folded = fold(term)
        if folded and folded != term.lower():
            folded_pattern = f"%{folded.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')}%"
            clauses.append(Candidate.full_name.ilike(folded_pattern, escape="\\"))
            clauses.append(cast(Candidate.titles, String).ilike(folded_pattern, escape="\\"))
            clauses.append(Candidate.redacted_text.ilike(folded_pattern, escape="\\"))
        stemmed = " ".join(stem(word) for word in tokens(term))
        if stemmed and stemmed not in {term.lower(), folded}:
            stem_pattern = f"%{stemmed.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')}%"
            clauses.append(cast(Candidate.titles, String).ilike(stem_pattern, escape="\\"))
        stmt = stmt.where(or_(*clauses))
    if chosen:
        stmt = stmt.where(tag_filter(session, "candidate", [chosen]))
    labels = categories_for_question(category) if category.strip() else []
    if labels:
        stmt = stmt.where(or_(*(cast(Candidate.titles, String).ilike(f"%{label}%") for label in labels)))
    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = session.scalars(
        stmt.order_by(nullslast(func.lower(Candidate.full_name)), Candidate.original_filename)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    from app.admin.tags import attach_candidate_tags

    candidates = [
        {
            "id": str(row.id),
            "full_name": _person_name(row),
            "email": row.email,
            "location": row.location,
            "original_filename": row.original_filename,
            "has_file": bool(row.original_path),
            "status": row.status,
            "titles": list(row.titles or []),
            "skills": [
                item.get("name")
                for item in (row.skills or [])
                if isinstance(item, dict) and item.get("name")
            ][:6],
        }
        for row in rows
    ]
    attach_candidate_tags(session, candidates)
    return {
        "candidates": candidates,
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/candidates/emails")
def all_candidate_emails(session: Session = Depends(require_desk)):
    """Every distinct candidate email, ignoring the Candidates page size."""
    from app.models import Candidate

    rows = session.scalars(select(Candidate.email)).all()
    unique: dict[str, str] = {}
    for raw in rows:
        text = (raw or "").strip()
        if "@" not in text:
            continue
        unique.setdefault(text.lower(), text.lower())
    emails = [unique[key] for key in sorted(unique)]
    return {"count": len(emails), "emails": ", ".join(emails)}


@router.post("/candidates/ask")
def ask_candidates(body: AskIn, request: Request, session: Session = Depends(require_desk)):
    """Answer a recruiter question such as 'ServiceNow people who live in Maryland.'"""
    from app.admin.find import Filters, read_filters, run_filters
    from app.admin.tags import guard_tag, tag_filter

    message = body.message.strip()
    chosen = guard_tag(session, body.tag)
    if not message and not chosen:
        return {
            "answer": "Ask for a skill, a role, or a state, such as ServiceNow in Maryland or Software Testers.",
            "categories": [],
            "filters": None,
            "unknown_location": 0,
            "candidates": [],
        }
    extra = [tag_filter(session, "candidate", [chosen])] if chosen else None
    filters = read_filters(message, request.app.state.llm) if message else Filters()
    result = run_filters(session, filters, message, extra)
    wanted = {name.lower() for name in result.filters.skills}

    def skill_names(row) -> list[str]:
        names = [item.get("name") for item in (row.skills or []) if isinstance(item, dict) and item.get("name")]
        return sorted(names, key=lambda name: name.lower() not in wanted)[:6]

    from app.admin.tags import attach_candidate_tags

    answer = describe(result)
    if chosen and not message:
        count = len(result.rows)
        people = "person" if count == 1 else "people"
        answer = f"{count} {people} tagged {chosen}."
    elif chosen:
        answer = answer.rstrip(".") + f", tagged {chosen}."
    candidates = [
        {
            "id": str(row.id),
            "full_name": _person_name(row),
            "email": row.email,
            "location": row.location,
            "titles": list(row.titles or []),
            "skills": skill_names(row),
        }
        for row in result.rows
    ]
    attach_candidate_tags(session, candidates)
    return {
        "answer": answer,
        "categories": result.filters.categories,
        "filters": None if result.fallback else result.filters.as_dict(),
        "unknown_location": result.unknown_location,
        "candidates": candidates,
    }


@router.post("/candidates/skills")
def search_candidates_by_skills(body: SkillSearchIn, session: Session = Depends(require_desk)):
    """Every listed skill is required. A minimum year count drops people below it or with no number on file."""
    needs: list[tuple[str, float | None]] = []
    seen: set[str] = set()
    try:
        for item in body.skills:
            name = canonical_skill(item.name)
            key = name.lower()
            if key in seen:
                raise ValueError(f"{name} is already in the list.")
            seen.add(key)
            needs.append((name, item.min_years))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    from app.admin.tags import guard_tag, ids_with_tags

    people, measured = search_by_skills(session, needs)
    chosen = guard_tag(session, body.tag)
    if chosen:
        allowed = ids_with_tags(session, "candidate", [chosen])
        paired = [(person, years) for person, years in zip(people, measured, strict=True) if person.id in allowed]
        people = [person for person, _years in paired]
        measured = [years for _person, years in paired]
    from app.admin.tags import attach_candidate_tags

    answer = describe_skill_search(needs, len(people))
    if chosen:
        answer = answer.rstrip(".") + f", tagged {chosen}."
    candidates = [
        {
            "id": str(row.id),
            "full_name": _person_name(row),
            "email": row.email,
            "location": row.location,
            "titles": list(row.titles or []),
            "skill_years": years,
        }
        for row, years in zip(people, measured, strict=True)
    ]
    attach_candidate_tags(session, candidates)
    return {
        "answer": answer,
        "skills": [{"name": name, "min_years": minimum} for name, minimum in needs],
        "candidates": candidates,
    }


@router.get("/resumes/{candidate_id}")
def get_resume(candidate_id: uuid.UUID, session: Session = Depends(require_desk)):
    candidate = get_candidate(session, candidate_id)
    if candidate is None:
        raise HTTPException(status_code=404, detail="Candidate not found.")
    matches = session.scalars(select(Match).where(Match.candidate_id == candidate.id)).all()
    payload = [_match_out(session, row) for row in matches]
    payload.sort(key=_coverage_sort, reverse=True)
    return {"candidate": _candidate_body(session, candidate), "matches": payload}


_RESUME_TYPES = {
    ".pdf": "application/pdf",
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain; charset=utf-8",
}


@router.get("/resumes/{candidate_id}/file")
def get_resume_file(candidate_id: uuid.UUID, download: bool = False, session: Session = Depends(require_desk)):
    candidate = get_candidate(session, candidate_id)
    if candidate is None:
        raise HTTPException(status_code=404, detail="Candidate not found.")
    data = read_stored(candidate.original_path)
    if data is None:
        raise HTTPException(status_code=404, detail="The original résumé file is not on file.")
    _audit(session, "resume_download" if download else "resume_file", subject_id=candidate.id, outcome="ok")
    session.commit()
    name = Path(candidate.original_filename or "resume.pdf").name
    media = _RESUME_TYPES.get(Path(name).suffix.lower(), "application/octet-stream")
    # PDFs and text open in the browser tab unless a download is asked for; Word files always download.
    disposition = "inline" if not download and media.startswith(("application/pdf", "text/")) else "attachment"
    ascii_name = name.encode("ascii", "ignore").decode() or "resume"
    return Response(
        content=data,
        media_type=media,
        headers={
            "Content-Disposition": f"{disposition}; filename=\"{ascii_name.replace(chr(34), '')}\"; filename*=UTF-8''{quote(name)}",
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


def _company_email(email: str | None) -> bool:
    text = (email or "").strip().lower()
    domain = get_settings().company_email_domain.strip().lower().lstrip("@")
    return not text or bool(domain and text.endswith(f"@{domain}"))


def _by_name(session: Session, name: str):
    from app.models import Candidate

    return session.scalar(select(Candidate).where(func.lower(Candidate.full_name) == name.lower()))


def _fill_candidate(candidate, digest: str, filename: str, path: str, redacted: str, profile: dict, *, keep_status: bool) -> None:
    candidate.file_sha256 = digest
    candidate.original_filename = filename
    candidate.original_path = path
    candidate.full_name = preferred_name(profile.get("full_name"), filename)
    candidate.email = profile.get("email") or candidate.email
    candidate.phone = profile.get("phone") or candidate.phone
    candidate.location = profile.get("location") or candidate.location
    candidate.skills = profile.get("skills") or candidate.skills or []
    candidate.titles = profile.get("titles") or []
    candidate.clearance = profile.get("clearance") or candidate.clearance
    candidate.polygraph = profile.get("polygraph") or candidate.polygraph
    candidate.citizenship = profile.get("citizenship") or candidate.citizenship
    candidate.summary = profile.get("summary") or candidate.summary
    candidate.redacted_text = redacted
    if not keep_status:
        candidate.status = "pending_review"


def _new_candidate(digest: str, filename: str, path: str, redacted: str, profile: dict):
    from app.models import Candidate

    return Candidate(
        file_sha256=digest,
        original_filename=filename,
        original_path=path,
        status="pending_review",
        full_name=preferred_name(profile.get("full_name"), filename),
        email=profile.get("email"),
        phone=profile.get("phone"),
        location=profile.get("location"),
        skills=profile.get("skills") or [],
        titles=profile.get("titles") or [],
        clearance=profile.get("clearance"),
        polygraph=profile.get("polygraph"),
        citizenship=profile.get("citizenship"),
        summary=profile.get("summary"),
        redacted_text=redacted,
        outreach_opt_in=False,
    )


def _store_admin_description(job: Job, text: str) -> str:
    job.description_text = text
    job.description_source = "admin"
    job.description_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return job.description_hash


def _enrich_admin_description(job_id, digest: str, keep_skills: bool, llm, embedder) -> None:
    """Read a saved description with the model and re-embed it, after the save has returned.

    Skipped when a newer save replaced the text. keep_skills leaves the recruiter's
    must/nice lists alone when they were sent with the same save.
    """
    from app.db import admin_session as open_session

    session = open_session()
    try:
        job = session.get(Job, job_id)
        if job is None or job.description_hash != digest:
            return
        parsed = DetailParse(
            description_text=job.description_text or "",
            must_have_quotes=[],
            nice_to_have_quotes=[],
            needs_review=False,
        )
        structured = structure_job(parsed, llm)
        session.refresh(job)
        if job.description_hash != digest:
            return
        if not keep_skills:
            job.must_have_skills = structured["must_have_skills"] or job.must_have_skills
            job.nice_to_have_skills = structured["nice_to_have_skills"] or job.nice_to_have_skills
            job.skill_quotes = structured["skill_quotes"]
        if structured["clearance_required"]:
            job.clearance_required = structured["clearance_required"]
        if structured["polygraph_required"]:
            job.polygraph_required = structured["polygraph_required"]
        if structured["summary"]:
            job.summary = structured["summary"]
        try:
            session.query(JobChunk).filter(JobChunk.job_id == job.id).delete()
            chunks = chunk_text(job.description_text or "")
            vectors = embedder.embed_documents(chunks) if chunks else []
            for index, (chunk, vector) in enumerate(zip(chunks, vectors)):
                session.add(JobChunk(job_id=job.id, ord=index, text=chunk, embedding=vector))
            whole = job_vector_text(job.title or "", job.location or "", job.summary or "", job.description_text or "")
            embedded = embedder.embed_documents([whole])
            job.embedding = embedded[0] if embedded else None
        except Exception:
            job.embedding = job.embedding
        session.commit()
    except Exception:
        session.rollback()
        logger.exception("Background read of job description failed for %s", job_id)
    finally:
        session.close()


def _pipeline_counts(session: Session) -> dict:
    from app.admin.pipeline import CLOSED_STAGES, counts_by_stage

    counts = counts_by_stage(session)
    return {
        "active": sum(total for key, total in counts.items() if key not in CLOSED_STAGES),
        "selected": counts.get("selected", 0),
        "rejected": counts.get("rejected", 0),
        "withdrawn": counts.get("withdrawn", 0),
    }


def _job_body(session: Session, job: Job) -> dict:
    from app.admin.tags import with_job_tags

    return with_job_tags(session, _job_out(job), job.id)


def _candidate_body(session: Session, candidate) -> dict:
    from app.admin.tags import with_candidate_tags

    return with_candidate_tags(session, _candidate_out(candidate), candidate.id)


def _job_with_submissions(session: Session, job: Job) -> dict:
    from app.models import Submission

    payload = _job_body(session, job)
    payload["submission_count"] = session.scalar(
        select(func.count()).select_from(Submission).where(Submission.job_id == job.id)
    ) or 0
    return payload


def _job_out(job: Job) -> dict:
    return {
        "requisition_code": job.requisition_code,
        "site_job_id": job.site_job_id,
        "title": job.title,
        "location": job.location,
        "status": job.status,
        "close_note": job.close_note,
        "closed_manually": bool(job.closed_manually),
        "archived_at": job.archived_at.isoformat() if job.archived_at else None,
        "program_tag": job.program_tag,
        "external_req": job.external_req,
        "funding": job.funding if job.funding in {"proposed", "funded"} else "funded",
        "proposal_deadline": job.proposal_deadline.isoformat() if job.proposal_deadline else None,
        "needs_review": job.needs_review,
        "description_source": job.description_source,
        "description_text": job.description_text,
        "posting_paragraphs": posting_paragraphs(job),
        "linkedin": linkedin_links(job),
        "description_note": None if (job.description_text or "").strip() else "Full description not on file.",
        "must_have_skills": job.must_have_skills or [],
        "nice_to_have_skills": job.nice_to_have_skills or [],
        "must_have_quotes": list((job.skill_quotes or {}).get("must") or []),
        "nice_to_have_quotes": list((job.skill_quotes or {}).get("nice") or []),
        "clearance_required": job.clearance_required,
        "polygraph_required": job.polygraph_required,
        "summary": job.summary,
        "source_line": job.source_line,
        "source_url": job.source_url,
        "detail_error": job.detail_error,
        "last_seen_at": job.last_seen_at.isoformat() if job.last_seen_at else None,
        "confidence": "low" if not (job.description_text or "").strip() else "standard",
    }


def _tool_skills(candidate) -> list[dict]:
    from app.core.structure import resume_facts

    stored = candidate.skills or []
    years = {}
    for item in stored:
        if isinstance(item, dict) and item.get("name"):
            years[str(item["name"]).lower()] = item.get("years")
    names = [item["name"] for item in resume_facts(candidate.redacted_text or "")["skills"]]
    return [{"name": name, "years": years.get(name.lower())} for name in names]


def _person_name(candidate, facts: dict | None = None) -> str | None:
    stored = (candidate.full_name or "").strip()
    if (not stored or "clearance" in stored.lower()) and facts is None:
        from app.core.structure import resume_facts

        facts = resume_facts(candidate.redacted_text or "")
    if facts is not None:
        parsed = (facts.get("full_name") or "").strip()
        if parsed and "clearance" not in parsed.lower():
            stored = parsed
    return preferred_name(stored, candidate.original_filename)


def _candidate_out(candidate) -> dict:
    return {
        "id": str(candidate.id),
        "status": candidate.status,
        "full_name": _person_name(candidate),
        "email": candidate.email,
        "phone": candidate.phone,
        "location": candidate.location,
        "skills": _tool_skills(candidate),
        "titles": candidate.titles or [],
        "clearance": candidate.clearance,
        "polygraph": candidate.polygraph,
        "citizenship": candidate.citizenship,
        "summary": candidate.summary,
        "original_filename": candidate.original_filename,
        "has_file": bool(candidate.original_path),
    }


def _coverage_sort(item: dict) -> tuple:
    return (
        1 if item["meets_bar"] else 0,
        item["mandatory_pct"] if item["mandatory_pct"] is not None else -1,
        1 if item["desired_any"] else 0,
        item["desired_pct"] if item["desired_pct"] is not None else -1,
        item["final"] or 0,
    )


def _stored_coverage(session: Session, row: Match, job: Job | None, required_skills: list[str]) -> dict:
    from app.core.score import required_coverage
    from app.models import Candidate

    from app.core.structure import resume_facts

    names: set[str] = set()
    text = ""
    candidate = session.get(Candidate, row.candidate_id)
    if candidate is not None:
        text = candidate.redacted_text or ""
        names = {item["name"] for item in resume_facts(text)["skills"]}
        if not names:
            names = {skill["name"] if isinstance(skill, dict) else str(skill) for skill in (candidate.skills or [])}
    from app.admin.match_judge import JobMatch, holding, hurry, load_judgments, resume_for, waiting_for

    must_lines = [] if job is None else _posting_lines(job, "must", list(job.must_have_skills or []))
    empty = {"pct": None, "hit": 0, "total": 0, "matched": [], "missing": []}
    mandatory, desired = empty, empty
    if job is not None and candidate is not None:
        prepared = JobMatch(job)
        resume = resume_for(candidate)
        mandatory, desired, _missing = prepared.score(str(candidate.id), resume, load_judgments(session, job.id, candidate.id))
        if holding() and waiting_for(prepared, str(candidate.id), resume, mandatory):
            hurry([(str(candidate.id), prepared.id)])
    required = required_coverage(names, must_lines, required_skills)
    mandatory_pct = mandatory["pct"]
    return {
        "mandatory_pct": mandatory_pct,
        "mandatory_hit": mandatory["hit"],
        "mandatory_total": mandatory["total"],
        "mandatory_partly": mandatory.get("partly", 0),
        "desired_partly": desired.get("partly", 0),
        "desired_pct": desired["pct"],
        "desired_hit": desired["hit"],
        "desired_total": desired["total"],
        "desired_any": desired["hit"] > 0,
        "required_pct": required["pct"],
        "required_matched": required["matched"],
        "required_missing": required["missing"],
        "meets_bar": mandatory_pct is not None and mandatory_pct >= MANDATORY_BAR and not required["missing"],
    }


def _match_out(session: Session, row: Match, required_skills: list[str] | None = None) -> dict:
    from app.admin.tags import with_job_tags

    job = session.get(Job, row.job_id)
    coverage = _stored_coverage(session, row, job, required_skills or [])
    payload = {
        "requisition_code": None if job is None else job.requisition_code,
        "title": None if job is None else job.title,
        "location": None if job is None else job.location,
        "final": row.final,
        "skill_score": row.skill_score,
        "semantic": row.semantic,
        "overlap_skills": row.overlap_skills or [],
        "clearance_flag": row.clearance_flag,
        "confidence": row.confidence,
        "job_quotes": row.job_quotes or [],
        "resume_quotes": row.resume_quotes or [],
        "explanation": row.explanation,
        **coverage,
        "description_note": None
        if job is not None and (job.description_text or "").strip()
        else "Full description not on file.",
    }
    if job is not None:
        with_job_tags(session, payload, job.id)
    return payload
