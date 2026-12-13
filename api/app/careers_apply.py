"""A visitor applies for one open job. The résumé is stored and the pipeline shows Submitted.

The public database role cannot write candidates or submissions. This module uses the
recruiter role on the server. The visitor never receives a recruiter session.
"""

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
import json
import re
import threading
import uuid

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.admin.pipeline import SALARY_MAX
from app.admin.resume_docx import clean_justification, justification_error
from app.admin.routes import _store_resume
from app.models import AuditLog, Job, JobApplication, ResumeUpdate, Submission, SubmissionComment, SubmissionEvent
from app.public.resume_check import CheckError, check_resume
from app.notify import ApplicationNotice

_LOCK = threading.Lock()
_HITS: dict[str, list[datetime]] = defaultdict(list)
_LIMIT = 8
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_STATES = {
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "DC", "FL", "GA", "HI", "ID", "IL", "IN", "IA",
    "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ", "NM",
    "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA",
    "WV", "WI", "WY",
}
_SITES = (
    "Chantilly, VA",
    "Herndon, VA",
    "Tysons, VA",
    "McLean, VA",
    "Dulles, VA",
    "Ashburn, VA",
    "Reston, VA",
    "Bethesda, MD",
)
_HEARD = {
    "recruiter": "A recruiter reached out",
    "colleague": "Someone I work with",
    "linkedin": "LinkedIn",
    "clearancejobs": "ClearanceJobs",
    "careers": "This careers page",
    "board": "Another job board",
    "other": "Somewhere else",
}
_LEVELS = {
    "associate": "Associate",
    "bachelors": "Bachelor's",
    "masters": "Master's",
    "doctorate": "Doctorate",
}


def reset_apply_limit() -> None:
    with _LOCK:
        _HITS.clear()


def limited(ip: str) -> bool:
    now = datetime.now(timezone.utc)
    window = now - timedelta(hours=1)
    with _LOCK:
        recent = [stamp for stamp in _HITS[ip] if stamp > window]
        if len(recent) >= _LIMIT:
            _HITS[ip] = recent
            return True
        recent.append(now)
        _HITS[ip] = recent
        return False


def _fail(status: int, message: str) -> None:
    raise HTTPException(status_code=status, detail={"message": message})


def _day(value: str, *, required: bool, label: str) -> date | None:
    text = (value or "").strip()
    if not text:
        if required:
            _fail(400, f"{label} is required.")
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        _fail(400, f"{label} must be a calendar date.")
        return None


def submit_application(
    session: Session,
    *,
    llm,
    requisition_code: str,
    full_name: str,
    email: str,
    phone: str,
    location: str,
    salary_usd: int,
    start_on: str,
    years_experience: int,
    fsp: str,
    last_fsp_on: str,
    last_tssci_on: str,
    note: str,
    filename: str,
    data: bytes,
    justifications: str = "",
    profile: str = "",
) -> dict:
    code = requisition_code.strip()
    name = " ".join(full_name.split())
    mail = email.strip().lower()
    phone_text = " ".join(phone.split())
    place = " ".join(location.split())
    remark = " ".join(note.split())
    if not code:
        _fail(400, "Choose a job.")
    if len(name) < 2 or len(name) > 120:
        _fail(400, "Enter your name.")
    if not _EMAIL.match(mail) or len(mail) > 200:
        _fail(400, "Enter an email address.")
    if len(phone_text) < 7 or len(phone_text) > 40:
        _fail(400, "Enter a phone number.")
    if len(place) < 2 or len(place) > 120:
        _fail(400, "Enter the city where you live.")
    if salary_usd < 1 or salary_usd > SALARY_MAX:
        _fail(400, "Desired salary must be between 1 and 5,000,000 dollars a year.")
    if years_experience < 0 or years_experience > 60:
        _fail(400, "Years of experience must be between 0 and 60.")
    if len(remark) > 1000:
        _fail(400, "Keep the note under 1,000 characters.")
    holds_fsp = fsp.strip().lower() in {"yes", "y", "true"}
    if not holds_fsp:
        _fail(
            400,
            "This firm can submit only candidates who currently hold TS/SCI with a Full Scope Polygraph (FSP).",
        )
    answers = _read_profile(profile)
    if answers:
        place = f"{answers['city']}, {answers['state']}"
    start = _day(start_on, required=True, label="The date you can start")
    assert start is not None
    today = datetime.now(timezone.utc).date()
    if start < today - timedelta(days=7) or start > today + timedelta(days=540):
        _fail(400, "Choose a start date from this week through the next 18 months.")
    fsp_on = _day(last_fsp_on, required=False, label="Last FSP date")
    ts_on = _day(last_tssci_on, required=False, label="Last TS/SCI date")
    for label, found in (("Last FSP date", fsp_on), ("Last TS/SCI date", ts_on)):
        if found is not None and (found > today or found.year < 1980):
            _fail(400, f"{label} has to be a past date.")
    if not data:
        _fail(400, "Upload a PDF, DOC, DOCX, or TXT résumé.")
    notes = _candidate_notes(justifications)

    job = session.scalar(select(Job).where(Job.requisition_code == code))
    if job is None:
        _fail(404, "That job is not on file.")
    if job.status != "open":
        _fail(400, "That job is no longer open.")
    accepted = _accepted_notes(job, filename or "resume.txt", data, notes)

    try:
        stored = _store_resume(session, filename or "resume.txt", data, llm, email_hint=mail)
    except HTTPException as exc:
        detail = exc.detail
        message = detail.get("message") if isinstance(detail, dict) else str(detail)
        _fail(exc.status_code, message or "The résumé could not be read.")
    raw_id = stored.get("candidate_id") or (stored.get("candidate") or {}).get("id")
    from app.models import Candidate

    try:
        candidate_id = uuid.UUID(str(raw_id))
    except (TypeError, ValueError):
        candidate_id = None
    candidate = None if candidate_id is None else session.get(Candidate, candidate_id)
    if candidate is None:
        _fail(500, "The résumé was not saved.")
    candidate.full_name = name
    candidate.email = mail
    candidate.phone = phone_text
    candidate.location = place
    candidate.clearance = "ts_sci"
    candidate.polygraph = "full_scope"

    salary_note = f"Careers site. Can start {start.isoformat()}. {years_experience} years."
    now = datetime.now(timezone.utc)
    _keep_notes(session, candidate, job, accepted, mail, now)
    row = session.scalar(select(Submission).where(Submission.candidate_id == candidate.id, Submission.job_id == job.id))
    created = row is None
    if row is None:
        row = Submission(
            candidate_id=candidate.id,
            job_id=job.id,
            stage="submitted",
            salary_usd=salary_usd,
            salary_note=salary_note,
            created_at=now,
            updated_at=now,
        )
        session.add(row)
        session.flush()
        session.add(
            SubmissionEvent(
                submission_id=row.id,
                kind="created",
                to_stage="submitted",
                body="Applied on the careers site.",
                salary_usd=salary_usd,
                at=now,
            )
        )
    else:
        previous = row.stage
        row.salary_usd = salary_usd
        row.salary_note = salary_note
        row.updated_at = now
        if previous in {"rejected", "withdrawn"}:
            row.stage = "submitted"
            session.add(
                SubmissionEvent(
                    submission_id=row.id,
                    kind="stage",
                    from_stage=previous,
                    to_stage="submitted",
                    body="Reapplied on the careers site.",
                    salary_usd=salary_usd,
                    at=now,
                )
            )
        else:
            session.add(
                SubmissionEvent(
                    submission_id=row.id,
                    kind="salary",
                    from_stage=previous,
                    to_stage=previous,
                    body="Updated from a careers-site application.",
                    salary_usd=salary_usd,
                    at=now,
                )
            )

    application = session.scalar(select(JobApplication).where(JobApplication.submission_id == row.id))
    if application is None:
        application = JobApplication(submission_id=row.id, candidate_id=candidate.id, job_id=job.id, fsp=True)
        session.add(application)
    application.full_name = name
    application.email = mail
    application.phone = phone_text
    application.location = place
    application.salary_usd = salary_usd
    application.start_on = start
    application.years_experience = years_experience
    application.fsp = True
    application.last_fsp_on = fsp_on
    application.last_tssci_on = ts_on
    application.note = remark or None
    if (profile or "").strip():
        application.profile = answers
    dates = []
    if ts_on:
        dates.append(f"Last TS/SCI {ts_on.isoformat()}")
    if fsp_on:
        dates.append(f"Last FSP {fsp_on.isoformat()}")
    comment = (
        f"Applied on the careers site. {name}, {mail}, {phone_text}, {place}. "
        f"Desired salary ${salary_usd:,}. Can start {start.isoformat()}. {_years_text(years_experience, answers)} "
        f"Attested TS/SCI with Full Scope Polygraph."
        + (f" {' · '.join(dates)}." if dates else "")
        + _profile_comment(answers)
        + (f" Note: {remark}" if remark else "")
        + (f" Wrote {len(accepted)} requirement justification{'s' if len(accepted) != 1 else ''}." if accepted else "")
    )
    session.add(SubmissionComment(submission_id=row.id, body=comment[:4000], created_at=now, updated_at=now))
    session.add(AuditLog(actor="careers", action="job_application", subject_id=row.id, outcome="submitted"))
    session.commit()
    notice = ApplicationNotice(
        submission_id=str(row.id),
        created=created,
        requisition_code=job.requisition_code,
        title=job.title,
        job_location=job.location,
        full_name=name,
        email=mail,
        phone=phone_text,
        location=place,
        salary_usd=salary_usd,
        start_on=start.isoformat(),
        years_experience=years_experience,
        last_tssci_on=ts_on.isoformat() if ts_on else None,
        last_fsp_on=fsp_on.isoformat() if fsp_on else None,
        note=remark or None,
        months_experience=answers.get("months_experience") if answers else None,
        profile_line=_profile_line(answers),
    )
    return {
        "notice": notice,
        "ok": True,
        "created": created,
        "requisition_code": job.requisition_code,
        "title": job.title,
        "message": (
            f"You are submitted for {job.requisition_code}. A recruiter can see this in the pipeline."
            if created
            else f"Your application for {job.requisition_code} is updated. It stays in the pipeline."
        ),
    }


def _clip(value, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _years_text(years: int, answers: dict) -> str:
    text = f"{years} years."
    if answers and answers.get("months_experience"):
        text = f"{years} years, {answers['months_experience']} months."
    return text


def _profile_comment(answers: dict) -> str:
    if not answers:
        return ""
    parts = [f" Sites: {', '.join(answers['sites'])}."]
    if answers.get("hybrid"):
        parts.append(" Open to a hybrid week.")
    if answers.get("similar_roles"):
        parts.append(" Open to similar roles.")
    if answers.get("cleared_recently") == "yes":
        parts.append(" Worked under this clearance in the last two years.")
    elif answers.get("cleared_recently") == "no":
        parts.append(" Has not worked under this clearance in the last two years.")
    heard = answers.get("heard_label")
    if heard:
        referrer = answers.get("referrer")
        parts.append(f" Heard from: {heard}" + (f" ({referrer})." if referrer else "."))
    if answers.get("interview_window"):
        parts.append(f" Interview window: {answers['interview_window']}.")
    if answers.get("programs"):
        parts.append(f" Programs: {answers['programs']}.")
    degrees = answers.get("degrees") or []
    if degrees:
        listed = "; ".join(f"{item['label']} in {item['name']}, {item['school']}, {item['year']}" for item in degrees)
        parts.append(f" Degrees: {listed}.")
    return "".join(parts)


def _profile_line(answers: dict) -> str | None:
    if not answers:
        return None
    bits = [", ".join(answers["sites"])]
    if answers.get("hybrid"):
        bits.append("hybrid week")
    if answers.get("heard_label"):
        bits.append(answers["heard_label"])
    if answers.get("interview_window"):
        bits.append(answers["interview_window"])
    return " · ".join(bits)[:500]


def _degrees(raw) -> list[dict]:
    if raw in (None, "", []):
        return []
    if not isinstance(raw, list):
        _fail(400, "Finish each degree, or remove it.")
    if len(raw) > 6:
        _fail(400, "List at most six degrees.")
    year_max = date.today().year + 1
    cleaned = []
    for item in raw:
        if not isinstance(item, dict):
            _fail(400, "Finish each degree, or remove it.")
        level = _clip(item.get("level"), 20)
        name = _clip(item.get("name"), 120)
        school = _clip(item.get("school"), 120)
        year_text = str(item.get("year") or "").strip()
        if not level and not name and not school and not year_text:
            continue
        if level not in _LEVELS or len(name) < 2 or len(school) < 2:
            _fail(400, "Finish each degree, or remove it.")
        try:
            year = int(year_text)
        except ValueError:
            year = 0
        if year < 1950 or year > year_max:
            _fail(400, "Check the year on each degree.")
        cleaned.append({"level": level, "label": _LEVELS[level], "name": name, "school": school, "year": year})
    return cleaned


def _read_profile(raw: str) -> dict:
    text = (raw or "").strip()
    if not text:
        return {}
    try:
        body = json.loads(text)
    except json.JSONDecodeError:
        _fail(400, "The application could not be read. Please try again.")
    if not isinstance(body, dict) or not body:
        return {}
    city = _clip(body.get("city"), 80)
    state = _clip(body.get("state"), 2).upper()
    if len(city) < 2 or state not in _STATES:
        _fail(400, "Enter the city and state where you live.")
    try:
        months = int(body.get("months_experience"))
    except (TypeError, ValueError):
        months = -1
    if months < 0 or months > 11:
        _fail(400, "Months of experience must be from 0 to 11.")
    recent = _clip(body.get("cleared_recently"), 3).lower()
    if recent not in {"yes", "no"}:
        recent = ""
    clearance = _clip(body.get("clearance"), 20)
    if clearance and clearance != "ts_sci_fsp":
        _fail(400, "This firm can submit only candidates who currently hold TS/SCI with a Full Scope Polygraph (FSP).")
    sites: list[str] = []
    incoming = body.get("sites")
    if isinstance(incoming, list):
        for item in incoming:
            name = _clip(item, 40)
            if name in _SITES and name not in sites:
                sites.append(name)
    if not sites:
        _fail(400, "Choose at least one city where you can work on site.")
    heard = _clip(body.get("heard_from"), 40)
    if heard not in _HEARD:
        _fail(400, "Tell us how this role reached you.")
    referrer = _clip(body.get("referrer"), 80)
    if heard in {"recruiter", "colleague"} and len(referrer) < 2:
        _fail(400, "Add the name of the person who pointed you here.")
    if heard not in {"recruiter", "colleague"}:
        referrer = ""
    window = _clip(body.get("interview_window"), 180)
    if len(window) < 3:
        _fail(400, "Add a short note about when you can interview.")
    return {
        "first_name": _clip(body.get("first_name"), 60),
        "last_name": _clip(body.get("last_name"), 60),
        "city": city,
        "state": state,
        "clearance": "ts_sci_fsp",
        "cleared_recently": recent,
        "months_experience": months,
        "degrees": _degrees(body.get("degrees")),
        "programs": _clip(body.get("programs"), 400),
        "sites": sites,
        "hybrid": bool(body.get("hybrid")),
        "similar_roles": bool(body.get("similar_roles")),
        "heard_from": heard,
        "heard_label": _HEARD[heard],
        "referrer": referrer,
        "interview_window": window,
    }


def _candidate_notes(raw: str) -> list[dict]:
    text = (raw or "").strip()
    if not text:
        return []
    if len(text) > 80_000:
        _fail(400, "The requirement notes are too long.")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        _fail(400, "The requirement notes could not be read. Try again.")
        return []
    if not isinstance(data, list) or len(data) > 40:
        _fail(400, "Send one note for each missing requirement.")
    notes = []
    for item in data:
        if not isinstance(item, dict):
            continue
        line = " ".join(str(item.get("line") or "").split())
        justification = clean_justification(str(item.get("justification") or ""))
        if line and justification:
            notes.append({"line": line, "justification": justification})
    return notes


def _accepted_notes(job: Job, filename: str, data: bytes, notes: list[dict]) -> list[dict]:
    """Keep a sentence only when that requirement is actually missing on this résumé."""
    if not notes:
        return []
    try:
        checked = check_resume(job, filename, data)
    except CheckError:
        _fail(400, "The résumé could not be checked, so those requirement notes were not saved. Leave them blank or upload a text-based file.")
        return []
    missing: dict[str, str] = {}
    for kind, key in (("Mandatory", "required"), ("Desired", "desired")):
        for item in checked[key]["items"]:
            if not item["met"] and item.get("line"):
                missing[item["line"]] = kind
    accepted = []
    for note in notes:
        line = note["line"]
        if line not in missing:
            continue
        problem = justification_error(note["justification"])
        if problem:
            _fail(400, f"{problem} Leave a missing requirement blank if you have nothing to add.")
        accepted.append({"line": line, "kind": missing[line], "justification": note["justification"]})
    return accepted


def _keep_notes(session: Session, candidate, job: Job, accepted: list[dict], author: str, now: datetime) -> None:
    if not accepted:
        return
    row = session.scalar(select(ResumeUpdate).where(ResumeUpdate.candidate_id == candidate.id, ResumeUpdate.job_id == job.id))
    if row is None:
        row = ResumeUpdate(candidate_id=candidate.id, job_id=job.id, items=[])
        session.add(row)
    kept = {item["line"]: item for item in (row.items or []) if isinstance(item, dict) and item.get("line")}
    for item in accepted:
        kept[item["line"]] = item
    row.items = list(kept.values())
    row.updated_by = author
    row.updated_at = now
