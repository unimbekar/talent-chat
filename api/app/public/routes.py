"""Public HTTP routes. No candidate reads."""

from collections import defaultdict
from datetime import datetime, timedelta, timezone
import logging
import re
import threading

from fastapi import APIRouter, BackgroundTasks, File, Form, Query, Request, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.config import get_settings
from app.knowledge.graph import answer_public, public_excerpts, visitor_answer
from app.knowledge.intent import job_part, names_job, wants_knowledge, wants_policy
from app.knowledge.store import is_follow_up, topic_terms
from app.core.llm import LLMError, parse_json_content
from app.db import admin_session, public_session
from app.core.posting import posting_paragraphs as _posting_paragraphs
from app.models import Job
from app.notify import send_application_notice
from app.push import send_application_push
from app.careers_apply import limited as apply_limited
from app.careers_apply import submit_application
from app.public.refusal import REFUSAL_TEXT, is_refusal
from app.public.resume_check import MAX_BYTES as MAX_RESUME_BYTES
from app.public.resume_check import CheckError, check_resume
from app.public.resume_check import limited as check_limited
from app.public.pay import PayIn, estimate as estimate_pay
from app.public.search import drop_unknown_codes, search_jobs

router = APIRouter(prefix="/public", tags=["public"])
logger = logging.getLogger("talent")

_LOCK = threading.Lock()
_HITS: dict[str, list[datetime]] = defaultdict(list)
_LIMIT = 30


class HistoryTurn(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(max_length=800)


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    prior_codes: list[str] = Field(default_factory=list)
    history: list[HistoryTurn] = Field(default_factory=list, max_length=8)
    # False returns the job cards at once and leaves the paragraph to POST /public/explain.
    explain: bool = True


class ExplainIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    prior_codes: list[str] = Field(default_factory=list, max_length=48)
    codes: list[str] = Field(min_length=1, max_length=24)
    history: list[HistoryTurn] = Field(default_factory=list, max_length=8)


def _client_ip(request: Request) -> str:
    from app.core.client_ip import client_ip

    return client_ip(request, get_settings())


def _limited(ip: str) -> bool:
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


def reset_rate_limit() -> None:
    with _LOCK:
        _HITS.clear()


_HIDDEN_ID = re.compile(r"(?i)\b(?:STAR|MOON|RV)\b(?:[\s#:./-]*[A-Z0-9][A-Z0-9./-]*)?")


def _hide_ids(text: str | None) -> str:
    cleaned = _HIDDEN_ID.sub(" ", text or "")
    return re.sub(r"[ \t]{2,}", " ", cleaned).strip()


def _public_blurb(text: str | None) -> str:
    parts = re.split(r"(?<=[.!?])\s+|\n+", _hide_ids(text))
    kept = [
        part.strip()
        for part in parts
        if part.strip() and not re.search(r"(?i)clearance|polygraph|top secret|ts/sci", part)
    ]
    return " ".join(kept)[:240]


def _public_posting(job: Job) -> str:
    """Careers-page text only. An admin's internal description stays off the public list."""
    if job.careers_description_text:
        return job.careers_description_text
    if (job.description_source or "") == "careers_page":
        return job.description_text or ""
    return ""


def _public_search_text(job: Job) -> str:
    return _hide_ids(_public_posting(job))


def _public_role(job: Job) -> dict:
    """Whether the role is funded or for a proposal, and the proposal deadline when one is set."""
    proposed = job.funding == "proposed"
    return {
        "funding": "proposed" if proposed else "funded",
        "proposal_deadline": job.proposal_deadline.isoformat() if proposed and job.proposal_deadline else None,
    }


def _job_matches(job: Job, terms: list[str]) -> bool:
    if not terms:
        return True
    hay = " ".join(
        part
        for part in (
            job.requisition_code,
            job.title or "",
            job.location or "",
            _public_search_text(job),
        )
        if part
    ).lower()
    return all(term in hay for term in terms)


@router.get("/jobs")
def list_jobs(q: str = Query("", max_length=200)):
    """Open postings a visitor can read and apply for. No candidate data."""
    terms = [term for term in q.lower().split() if term]
    db = public_session()
    try:
        rows = db.scalars(select(Job).where(Job.status == "open").order_by(Job.title, Job.requisition_code)).all()
        return {
            "jobs": [
                {
                    "requisition_code": job.requisition_code,
                    "title": job.title,
                    "location": job.location,
                    **_public_role(job),
                    "blurb": _public_blurb(
                        "\n".join(part for part in _posting_paragraphs(job) if len(part) > 60) or _public_posting(job)
                    ),
                }
                for job in rows
                if _job_matches(job, terms)
            ]
        }
    except SQLAlchemyError:
        return JSONResponse({"message": "The job list is unavailable right now.", "jobs": []}, status_code=503)
    finally:
        db.close()


@router.get("/jobs/{requisition_code}")
def job_detail(requisition_code: str):
    """One open posting as published on the careers page. The recruiter's internal description is never sent."""
    db = public_session()
    try:
        job = db.scalars(
            select(Job).where(Job.requisition_code == requisition_code.strip(), Job.status == "open")
        ).first()
        if job is None:
            return JSONResponse({"message": "That role is not open."}, status_code=404)
        paragraphs = [text for text in (_hide_ids(part) for part in _posting_paragraphs(job)) if text]
        return {
            "requisition_code": job.requisition_code,
            "title": job.title,
            "location": job.location,
            **_public_role(job),
            "paragraphs": paragraphs,
            "description_note": None if paragraphs else "Full description not on file.",
            "source_url": job.source_url,
        }
    except SQLAlchemyError:
        return JSONResponse({"message": "The job list is unavailable right now."}, status_code=503)
    finally:
        db.close()


@router.post("/apply/check")
async def apply_check(request: Request, requisition_code: str = Form(""), file: UploadFile | None = File(default=None)):
    """Which of the job's requirements the résumé shows. The file is read in memory and not kept."""
    if check_limited(_client_ip(request)):
        return JSONResponse({"message": "Too many résumé checks from this network. Please try again later."}, status_code=429)
    payload = await file.read(MAX_RESUME_BYTES + 1) if file is not None else b""
    db = public_session()
    try:
        job = db.scalars(
            select(Job).where(Job.requisition_code == requisition_code.strip(), Job.status == "open")
        ).first()
        if job is None:
            return JSONResponse({"message": "That role is not open."}, status_code=404)
        try:
            return check_resume(job, file.filename if file is not None else "", payload)
        except CheckError as exc:
            return JSONResponse({"message": exc.message}, status_code=exc.status)
    except SQLAlchemyError:
        return JSONResponse({"message": "The résumé check is unavailable right now."}, status_code=503)
    finally:
        db.close()


@router.post("/apply")
async def apply(
    request: Request,
    background: BackgroundTasks,
    requisition_code: str = Form(""),
    full_name: str = Form(""),
    email: str = Form(""),
    phone: str = Form(""),
    location: str = Form(""),
    salary_usd: int = Form(0),
    start_on: str = Form(""),
    years_experience: int = Form(-1),
    fsp: str = Form(""),
    last_fsp_on: str = Form(""),
    last_tssci_on: str = Form(""),
    note: str = Form(""),
    justifications: str = Form(""),
    profile: str = Form(""),
    file: UploadFile | None = File(default=None),
):
    if apply_limited(_client_ip(request)):
        return JSONResponse(
            {"message": "Too many applications from this network. Please try again later."},
            status_code=429,
        )
    payload = await file.read(MAX_RESUME_BYTES + 1) if file is not None else b""
    if len(payload) > MAX_RESUME_BYTES:
        return JSONResponse({"message": "That file is larger than 8 MB."}, status_code=400)
    db = admin_session()
    try:
        result = submit_application(
            db,
            llm=request.app.state.llm,
            requisition_code=requisition_code,
            full_name=full_name,
            email=email,
            phone=phone,
            location=location,
            salary_usd=salary_usd,
            start_on=start_on,
            years_experience=years_experience,
            fsp=fsp,
            last_fsp_on=last_fsp_on,
            last_tssci_on=last_tssci_on,
            note=note,
            justifications=justifications,
            profile=profile,
            filename=file.filename if file is not None else "resume.txt",
            data=payload,
        )
    finally:
        db.close()
    notice = result.pop("notice")
    background.add_task(send_application_notice, notice)
    background.add_task(send_application_push, notice)
    return result


def _public_theme() -> str:
    session = public_session()
    try:
        from app.desk_settings import read_theme

        return read_theme(session)
    except SQLAlchemyError:
        logger.exception("theme setting unavailable")
        return "dark"
    finally:
        session.close()


def _public_backdrop() -> str:
    session = public_session()
    try:
        from app.desk_settings import read_backdrop

        return read_backdrop(session)
    except SQLAlchemyError:
        logger.exception("backdrop setting unavailable")
        return "operations"
    finally:
        session.close()


def _public_banner() -> dict:
    session = public_session()
    try:
        from app.desk_settings import read_banner_enabled, read_banner_speed, read_banner_text

        return {
            "banner_text": read_banner_text(session),
            "banner_speed": read_banner_speed(session),
            "banner_enabled": read_banner_enabled(session),
        }
    except SQLAlchemyError:
        logger.exception("banner setting unavailable")
        from app.desk_settings import BANNER_SPEED_DEFAULT, BANNER_TEXT_DEFAULT

        return {
            "banner_text": BANNER_TEXT_DEFAULT,
            "banner_speed": BANNER_SPEED_DEFAULT,
            "banner_enabled": True,
        }
    finally:
        session.close()


def _careers_pay_enabled() -> bool:
    session = public_session()
    try:
        from app.desk_settings import read_careers_pay

        return read_careers_pay(session)
    except SQLAlchemyError:
        logger.exception("take-home setting unavailable")
        return True
    finally:
        session.close()


@router.post("/pay")
def pay(body: PayIn):
    """Employee take-home for a salary. No employer cost and no candidate record."""
    if not _careers_pay_enabled():
        return JSONResponse({"message": "Take-home pay is not available right now."}, status_code=404)
    return estimate_pay(body)


@router.get("/config")
def public_config() -> dict:
    settings = get_settings()
    return {
        "company_name": settings.company_name,
        "careers_url": settings.careers_url,
        "tagline": settings.brand_tagline,
        "accent": settings.brand_accent,
        "logo_url": settings.brand_logo_url,
        "hero_url": settings.brand_hero_url,
        "footer": settings.brand_footer,
        "examples": [item.strip() for item in settings.chat_examples.split("|") if item.strip()],
        "theme": _public_theme(),
        "backdrop": _public_backdrop(),
        "careers_pay": _careers_pay_enabled(),
        **_public_banner(),
    }


@router.post("/chat")
def chat(body: ChatIn, request: Request):
    # Refusal is decided before any database call.
    if is_refusal(body.message):
        return {"refusal": True, "answer": REFUSAL_TEXT, "jobs": [], "prior_codes": []}
    if _limited(_client_ip(request)):
        return JSONResponse(
            {"message": "Too many questions from this network. Please try again later.", "limited": True, "jobs": []},
            status_code=429,
        )
    context = _knowledge_context(body.history)
    knowledge = wants_knowledge(body.message) or bool(
        context and is_follow_up(body.message) and not names_job(body.message) and _continues_topic(request, body.message)
    )
    if knowledge and not names_job(body.message):
        return _knowledge_reply(request, body, context)
    if knowledge:
        return _mixed_reply(request, body, context)
    db = public_session()
    try:
        try:
            result = search_jobs(db, body.message, body.prior_codes, embedder=request.app.state.embedder)
        except SQLAlchemyError:
            return JSONResponse(
                {
                    "error": "database",
                    "message": "The job database is unavailable right now.",
                    "jobs": [],
                },
                status_code=503,
            )
        if result.no_jobs_loaded:
            return {
                "refusal": False,
                "notice": "Job list has not been loaded yet.",
                "answer": "",
                "jobs": [],
                "prior_codes": [],
            }
        cards = [_card(hit) for hit in result.hits]
        closed = [_card(hit, closed=True) for hit in result.closed_hits]
        codes = [card["requisition_code"] for card in cards]
        notice = None
        answer = ""
        explain_pending = False
        if not cards and closed:
            answer = "No open role requires that. Closed postings that name it are listed below."
        elif not cards:
            answer = "No open jobs matched that search."
        elif result.parsed and (result.parsed.ask_clearance or result.parsed.ask_posting_fact):
            answer = _quote_only(result)
        elif not body.explain:
            answer = _plain_answer(result)
            explain_pending = True
        else:
            try:
                answer = _explain(request, result, body.message, _history_text(body.history))
                answer = drop_unknown_codes(answer, set(codes))
            except LLMError as exc:
                logger.warning("public chat explanation failed: %s", exc)
                notice = "Explanations are unavailable right now."
                answer = ""
        return {
            "refusal": False,
            "notice": notice,
            "answer": answer,
            "explain_pending": explain_pending,
            "jobs": cards,
            "closed_jobs": closed,
            "prior_codes": codes[:24],
        }
    finally:
        db.close()


def _knowledge_context(history: list[HistoryTurn]) -> str:
    """The visitor's last document question, so "what about my spouse?" keeps the topic."""
    for turn in reversed(history):
        if turn.role == "user" and wants_knowledge(turn.content):
            return turn.content.strip()[:500]
    return ""


def _continues_topic(request: Request, message: str) -> bool:
    """A short follow-up stays on the document topic unless its own words name something no section has.

    "And when does it start?" continues. "What about Python?" is a new job search.
    """
    if not topic_terms(message):
        return True
    return bool(public_excerpts(request.app.state.embedder, message))


def _knowledge_payload(rag: dict, *, pending: bool) -> dict:
    return {
        "refusal": False,
        "notice": None,
        "answer": rag["answer"],
        "explain_pending": pending,
        "knowledge_pending": pending,
        "overview": rag["overview"],
        "jobs": [],
        "closed_jobs": [],
        "prior_codes": [],
        "sources": rag["sources"],
    }


def _knowledge_reply(request: Request, body: ChatIn, context: str) -> dict:
    rag = answer_public(
        request.app.state.embedder,
        request.app.state.llm,
        body.message,
        context=context,
        history=_history_text(body.history),
        use_model=body.explain,
    )
    return _knowledge_payload(rag, pending=not body.explain and bool(rag["sources"]))


def _mixed_reply(request: Request, body: ChatIn, context: str):
    """A role and a benefit in one question: job cards for the role, sections for the benefit."""
    query = job_part(body.message)
    rag = answer_public(
        request.app.state.embedder,
        request.app.state.llm,
        body.message,
        context=context,
        history=_history_text(body.history),
        roles=query or "a role",
        use_model=body.explain,
    )
    payload = _knowledge_payload(rag, pending=not body.explain and bool(rag["sources"]))
    if not query:
        return payload
    db = public_session()
    try:
        result = search_jobs(db, query, body.prior_codes, embedder=request.app.state.embedder)
    except SQLAlchemyError:
        payload["notice"] = "The job list is unavailable right now."
        return payload
    finally:
        db.close()
    cards = [_card(hit) for hit in result.hits]
    payload["jobs"] = cards
    payload["prior_codes"] = [card["requisition_code"] for card in cards][:24]
    if not cards:
        payload["jobs_note"] = f"No open role matched “{query}”."
    return payload


class KnowledgeIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    history: list[HistoryTurn] = Field(default_factory=list, max_length=8)


@router.post("/knowledge/answer")
def knowledge_answer(body: KnowledgeIn, request: Request):
    """The written answer for sections already shown. The quoted answer stays if the model fails a check."""
    if is_refusal(body.message):
        return {"answer": REFUSAL_TEXT, "notice": None}
    if _limited(f"knowledge:{_client_ip(request)}"):
        return JSONResponse({"answer": "", "notice": "Written answers are paused for this network. Please try again later."}, status_code=429)
    query = job_part(body.message) if names_job(body.message) else ""
    rag = answer_public(
        request.app.state.embedder,
        request.app.state.llm,
        body.message,
        context=_knowledge_context(body.history),
        history=_history_text(body.history),
        roles=query,
        use_model=True,
    )
    return {"answer": rag["answer"], "notice": None}


@router.post("/explain")
def explain(body: ExplainIn, request: Request):
    """The paragraph for cards already shown. Re-runs the same search so only those jobs are described."""
    if is_refusal(body.message):
        return {"answer": REFUSAL_TEXT, "notice": None}
    if _limited(f"explain:{_client_ip(request)}"):
        return JSONResponse({"answer": "", "notice": "Explanations are paused for this network. Please try again later."}, status_code=429)
    db = public_session()
    try:
        try:
            result = search_jobs(db, body.message, body.prior_codes, embedder=request.app.state.embedder)
        except SQLAlchemyError:
            return JSONResponse({"answer": "", "notice": "Explanations are unavailable right now."}, status_code=503)
        wanted = set(body.codes)
        result.hits = [hit for hit in result.hits if hit.job.requisition_code in wanted]
        if not result.hits:
            return {"answer": "", "notice": None}
        try:
            answer = drop_unknown_codes(_explain(request, result, body.message, _history_text(body.history)), wanted)
        except LLMError as exc:
            logger.warning("public explanation failed: %s", exc)
            return {"answer": "", "notice": "Explanations are unavailable right now."}
        return {"answer": answer, "notice": None}
    finally:
        db.close()


def _card(hit, closed: bool = False) -> dict:
    job = hit.job
    on_file = bool((job.description_text or "").strip() or (hit.evidence or "").strip())
    quote = (hit.evidence or "").strip()
    if not quote and on_file:
        paragraphs = [part.strip() for part in (job.description_text or "").split("\n\n") if part.strip()]
        quote = (paragraphs[0] if paragraphs else job.description_text)[:500]
    else:
        quote = quote[:500]
    return {
        "requisition_code": job.requisition_code,
        "title": job.title,
        "location": job.location,
        **_public_role(job),
        "matched_skills": hit.matched_skills,
        "confidence": "low" if not on_file else "standard",
        "description_on_file": on_file,
        "description_note": None if on_file else "Full description not on file.",
        "quote": quote,
        "source_url": job.source_url,
        "distance_miles": None if hit.distance_miles is None else round(hit.distance_miles, 1),
        "near_place": hit.near_place,
        "closed": closed,
    }


def _plain_answer(result) -> str:
    hits = result.hits
    closed = result.closed_hits
    if not hits and closed:
        return "No open role requires that. Closed postings that name it are listed below."
    if not hits:
        return "No open jobs matched that search."
    parsed = result.parsed
    if parsed and parsed.near_place:
        if parsed.near_miles is not None:
            miles = int(parsed.near_miles) if parsed.near_miles == int(parsed.near_miles) else parsed.near_miles
            where = f"within {miles} miles of {parsed.near_place}"
        else:
            where = f"closest to {parsed.near_place}"
        if len(hits) == 1:
            job = hits[0].job
            city = f" in {job.location}" if job.location else ""
            return f"{job.requisition_code}, {job.title}{city}, is the open role {where}."
        names = ", ".join(hit.job.requisition_code for hit in hits)
        return f"{len(hits)} open roles are {where}: {names}."
    if len(hits) == 1:
        job = hits[0].job
        where = f" in {job.location}" if job.location else ""
        return f"{job.requisition_code}, {job.title}{where}, is the open role. The matching line from the posting is on the card."
    names = ", ".join(hit.job.requisition_code for hit in hits)
    return f"{len(hits)} open roles match: {names}. Each card quotes the line from the posting."


def _quote_only(result) -> str:
    parsed = result.parsed
    snippets = []
    pattern = r"(?i)[^.]*\b(clearance|polygraph|ts/sci|salary|benefit|citizen|visa|sponsor)\b[^.]*\.?"
    for hit in result.hits:
        text = hit.job.description_text or ""
        found = re.search(pattern, text)
        if found:
            snippets.append(f"{hit.job.requisition_code}: {found.group(0).strip()}")
    if snippets and parsed and parsed.ask_clearance:
        return " ".join(snippets[:4])
    if snippets and parsed and parsed.ask_posting_fact and not parsed.ask_clearance:
        return " ".join(snippets[:4])
    return "That is not in the posting we have on file."


def _history_text(history: list[HistoryTurn]) -> str:
    lines = []
    for turn in history[-6:]:
        who = "Visitor" if turn.role == "user" else "Assistant"
        lines.append(f"{who}: {turn.content.strip()[:500]}")
    return "\n".join(lines)


def _explain(request, result, message: str, history: str = "") -> str:
    payload = []
    for hit in result.hits:
        job = hit.job
        payload.append(
            {
                "requisition_code": job.requisition_code,
                "title": job.title,
                "location": job.location,
                "distance_miles": None if hit.distance_miles is None else round(hit.distance_miles, 1),
                "skills": hit.matched_skills,
                "quote": (hit.evidence or "").strip()
                or _public_quote(
                    job.description_text or "",
                    allow_clearance=bool(result.parsed and result.parsed.ask_clearance),
                    limit=2500,
                ),
            }
        )
    system = (
        "You answer a visitor's question about open job postings already retrieved. "
        "Write 2 to 4 sentences. Use only the requisition codes and quotes provided. "
        "The quote is the posting line that matched. If it names a related tool, such as Spring Framework for a Spring Boot question, say the words the posting uses. "
        "If the quotes do not state what was asked, say that it is not in these postings. "
        "If the question excludes a city, name every city in the retrieved jobs and do not name the excluded city. "
        "If distance_miles is present, use that number and do not invent a different distance. "
        "Do not invent job ids, skills, salary, sponsorship, or candidate information. "
        "Do not mention clearance unless the visitor asked about it. "
        "Do not mention a language model, an AI, or your own name."
    )
    cities = sorted({hit.job.location for hit in result.hits if hit.job.location})
    earlier = f"Earlier conversation:\n{history}\n" if history else ""
    knowledge = ""
    if wants_policy(message):
        excerpts = public_excerpts(request.app.state.embedder, message)
        if excerpts:
            knowledge = "Knowledge base excerpts:\n" + "\n".join(
                f"{item['title']}: {item['excerpt']}" for item in excerpts
            )
            system += (
                " Knowledge base excerpts are included for the part of the question that is not about a posting. "
                "Use them only for that part, and do not invent rules that are not written there."
            )
    user = f"{earlier}Question: {message}\nCities in these jobs: {cities}\nRetrieved jobs:\n{payload}"
    if knowledge:
        user = f"{user}\n\n{knowledge}"
    raw = request.app.state.llm.complete(system=system, user=user, temperature=0.2, json_mode=False)
    text = visitor_answer(raw or "")
    if text.startswith("{"):
        try:
            text = parse_json_content(text).get("answer", text)
        except (LLMError, ValueError, TypeError):
            pass
    return text


def _public_quote(description: str, allow_clearance: bool, limit: int = 1200) -> str:
    if allow_clearance:
        return _hide_ids(description)[:limit]
    kept = []
    for line in description.splitlines():
        if re.search(r"(?i)clearance|polygraph|top secret|ts/sci", line):
            continue
        kept.append(_hide_ids(line))
    return "\n".join(part for part in kept if part)[:limit]
