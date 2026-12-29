"""Background reading of résumés against open jobs by the local model.

Pages only read saved ratings. A worker thread fills in the missing ones,
strongest candidates first, so opening a page never waits on the model.
"""

from __future__ import annotations

import logging
import re
import threading
import time
import uuid
from hashlib import sha256

import httpx
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.admin.resume_match import (
    Requirement,
    Resume,
    blocked,
    build_resume,
    ceiling,
    coverage,
    model_text,
    posting_digest,
    requirements,
    title_missing,
)
from app.config import get_settings
from app.core.llm import LLMError, OpenAICompatClient, parse_json_content
from app.models import Candidate, Job, MatchJudgment

logger = logging.getLogger("talent")

VERSION = "1"
# Pairs the skill check puts below this are not worth a model reading.
JUDGE_FLOOR = 0.5

_SYSTEM = """You are a strict technical recruiter. Rate how well the résumé covers each job requirement's technical skills.
2 = the résumé clearly shows the core technical skills of the requirement in real work.
1 = the résumé shows the main skill but lacks another core part, or the evidence is thin.
0 = the main technical skill is absent.
Rules:
- Rate only technical skills. Ignore degrees, years of experience, communication, teamwork, Agile, on-call, clearance, and soft skills.
- A supporting item alone does not count. JSON without Kafka is 0 for a Kafka requirement.
- A generic phrase does not prove a specific capability. "System design" does not prove fault-tolerant, high-concurrency systems.
- When a requirement names several tools joined by "and", each core tool is needed for a 2.
- Accept equivalent wording. After "e.g." or "such as", any one comparable tool is enough.
- Do not guess. If the résumé does not show it, it is absent."""

_RESUMES: dict[str, tuple[str, Resume]] = {}
_LOCK = threading.Lock()
_STATE = {"failed": False}
_WAKE = threading.Event()
_URGENT: list[tuple[str, str]] = []
_SKIPPED: set[tuple[str, str]] = set()


def posting_lines(job: Job, kind: str) -> list[str]:
    quotes = list((job.skill_quotes or {}).get(kind) or [])
    lines = [line.strip() for line in quotes if isinstance(line, str) and line.strip()]
    if lines:
        return lines
    names = job.must_have_skills if kind == "must" else job.nice_to_have_skills
    return [name for name in (names or []) if name]


def resume_for(candidate: Candidate) -> Resume:
    from app.core.structure import resume_facts

    text = candidate.redacted_text or ""
    stored = [skill["name"] if isinstance(skill, dict) else str(skill) for skill in (candidate.skills or []) if skill]
    key = str(candidate.id)
    stamp = sha256((text + "\0" + "\0".join(stored)).encode()).hexdigest()
    with _LOCK:
        cached = _RESUMES.get(key)
    if cached and cached[0] == stamp:
        return cached[1]
    facts = resume_facts(text)
    names = [item["name"] for item in facts["skills"] if item.get("name")] + stored
    resume = build_resume(names, text)
    with _LOCK:
        _RESUMES[key] = (stamp, resume)
    return resume


def _stamp(resume: Resume, digest: str) -> str:
    return sha256(f"{VERSION}:{resume.digest}:{digest}".encode()).hexdigest()


def _fresh(row: tuple, resume: Resume, prepared: "JobMatch") -> bool:
    stamp, ratings = row
    if stamp != _stamp(resume, prepared.digest) or not isinstance(ratings, list) or len(ratings) != len(prepared.must):
        return False
    # A requirement skipped earlier has to be read once the résumé can cover it.
    for item, req in zip(ratings, prepared.must):
        if item.get("skipped") and ceiling(req, resume) > 0:
            return False
        if not item.get("read") and not item.get("skipped") and item.get("score") == 0 and _may_have_been_skipped(req, resume):
            return False
    return True


_NEWER_ALIASES = {
    "rhel": r"red ?hat|centos|alma ?linux",
    "linux": r"\bubuntu\b|\bdebian\b|\bsuse\b|red ?hat|centos",
    "cloudformation": r"cloud formation|\bcfn\b",
    "kafka": r"\bmsk\b|confluent",
    "sharepoint": r"share point",
    "servicenow": r"service now",
    "cisco": r"\bccna\b|\bccnp\b",
    "gcp": r"google cloud",
    "oracle": r"\bpl/?sql\b",
    "hibernate": r"\bjpa\b",
    "jenkins": r"\bhudson\b",
    "kubernetes": r"\bk8s\b|\baks\b|\bgke\b",
    "mitre att&ck": r"mitre attack",
    "bash": r"shell programs?",
}


def _may_have_been_skipped(req: Requirement, resume: Resume) -> bool:
    """Older saved readings did not record which requirements were left out."""
    if ceiling(req, resume) == 0:
        return False
    if len(req.parts) > 1 and not any(tool.lower() in resume.index for group in req.anchors for tool in group):
        return True
    found = [tool.lower() for group in req.anchors for tool in group if tool.lower() in resume.index]
    if not found or not all(tool in _NEWER_ALIASES for tool in found):
        return False
    return all(not re.search(rf"(?i)(?<!\w){re.escape(tool)}(?!\w)", resume.text) and re.search(_NEWER_ALIASES[tool], resume.text, re.I) for tool in found)


def judge_enabled() -> bool:
    return bool(get_settings().match_judge)


def load_judgments(session: Session, job_id: uuid.UUID | None = None, candidate_id: uuid.UUID | None = None) -> dict:
    query = select(MatchJudgment.candidate_id, MatchJudgment.job_id, MatchJudgment.stamp, MatchJudgment.ratings)
    if job_id is not None:
        query = query.where(MatchJudgment.job_id == job_id)
    if candidate_id is not None:
        query = query.where(MatchJudgment.candidate_id == candidate_id)
    return {(str(c), str(j)): (stamp, ratings) for c, j, stamp, ratings in session.execute(query).all()}


def judgments_stamp(session: Session) -> str:
    count, latest = session.execute(select(func.count(), func.max(MatchJudgment.created_at))).one()
    return f"{count}:{latest}"


class JobMatch:
    """Prepared requirements for one job."""

    def __init__(self, job: Job) -> None:
        self.id = str(job.id)
        self.title = job.title or ""
        self.open = job.status == "open" and job.archived_at is None
        self.must = requirements(posting_lines(job, "must"))
        self.nice = requirements(posting_lines(job, "nice"))
        self.digest = posting_digest(self.title, self.must)

    def score(self, candidate_id: str, resume: Resume, saved: dict) -> tuple[dict, dict, list[str]]:
        missing = title_missing(self.title, resume)
        row = saved.get((candidate_id, self.id))
        judged = row[1] if row and _fresh(row, resume, self) else None
        mandatory = coverage(self.must, resume, judged)
        desired = coverage(self.nice, resume)
        if missing:
            mandatory = blocked(mandatory)
        return mandatory, desired, missing

    def wants_judgment(self, resume: Resume) -> float | None:
        if not self.must or title_missing(self.title, resume) or not resume.text.strip():
            return None
        guess = coverage(self.must, resume)["pct"] or 0.0
        return guess if guess >= JUDGE_FLOOR else None


def match_pair(session: Session, job: Job, candidate: Candidate) -> tuple[dict, dict, list[str]]:
    prepared = JobMatch(job)
    saved = load_judgments(session, job.id, candidate.id)
    resume = resume_for(candidate)
    mandatory, desired, missing = prepared.score(str(candidate.id), resume, saved)
    if judge_enabled() and prepared.open and not mandatory["judged"] and prepared.wants_judgment(resume) is not None:
        with _LOCK:
            pair = (str(candidate.id), str(job.id))
            if pair in _URGENT:
                _URGENT.remove(pair)
            _URGENT.insert(0, pair)
        _WAKE.set()
    return mandatory, desired, missing


def hurry(pairs: list[tuple[str, str]]) -> None:
    """Move pairs someone is looking at to the front of the queue."""
    if not pairs:
        return
    with _LOCK:
        for pair in pairs:
            if pair not in _URGENT:
                _URGENT.append(pair)
    _WAKE.set()


def judge(llm, resume: Resume, title: str, reqs: tuple[Requirement, ...]) -> list[dict]:
    """Ask the model to rate each requirement the résumé could still cover."""
    asked = [position for position, req in enumerate(reqs) if ceiling(req, resume) > 0]
    ratings = [{"score": 0, "skipped": True} for _ in reqs]
    if not asked:
        return ratings
    keys = [f"r{n + 1}" for n in range(len(asked))]
    body = "\n".join(f"{key}: {reqs[position].prompt}" for key, position in zip(keys, asked))
    user = f"<resume>\n{model_text(resume.text)}\n</resume>\n\nJob: {title}\nRequirements:\n{body}\n\nReturn JSON with one rating for each of {', '.join(keys)}."
    schema = {
        "type": "object",
        "properties": {key: {"type": "integer", "enum": [0, 1, 2]} for key in keys},
        "required": keys,
        "additionalProperties": False,
    }
    data = _complete(llm, user, schema)
    for key, position in zip(keys, asked):
        value = data.get(key)
        if not isinstance(value, int) or value not in (0, 1, 2):
            raise LLMError("model returned an incomplete rating")
        ratings[position] = {"score": value, "read": True}
    return ratings


def _complete(llm, user: str, schema: dict) -> dict:
    if isinstance(llm, OpenAICompatClient):
        payload = llm._base_payload(0)
        payload["messages"] = [{"role": "system", "content": _SYSTEM}, {"role": "user", "content": user}]
        payload["response_format"] = {"type": "json_schema", "json_schema": {"name": "ratings", "schema": schema}}
        payload["max_tokens"] = 400
        try:
            response = httpx.post(f"{llm.base_url}/chat/completions", json=payload, headers=llm._headers(), timeout=180)
            response.raise_for_status()
            text = response.json()["choices"][0]["message"]["content"] or ""
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
            raise LLMError(f"match reading failed: {exc}") from exc
    else:
        text = llm.complete(system=_SYSTEM, user=user, temperature=0, json_mode=True)
    try:
        return parse_json_content(text)
    except ValueError as exc:
        raise LLMError("model returned no ratings") from exc


def save_judgment(session: Session, candidate_id: str, prepared: JobMatch, resume: Resume, ratings: list[dict]) -> None:
    values = {
        "candidate_id": uuid.UUID(candidate_id),
        "job_id": uuid.UUID(prepared.id),
        "stamp": _stamp(resume, prepared.digest),
        "ratings": ratings,
    }
    statement = insert(MatchJudgment).values(**values)
    statement = statement.on_conflict_do_update(
        index_elements=["candidate_id", "job_id"],
        set_={"stamp": values["stamp"], "ratings": ratings, "created_at": func.now()},
    )
    session.execute(statement)
    session.commit()


def pending_work(session: Session) -> list[tuple[float, str, JobMatch, Resume]]:
    jobs = [JobMatch(job) for job in session.scalars(select(Job).where(Job.status == "open", Job.archived_at.is_(None))).all()]
    saved = load_judgments(session)
    work = []
    for candidate in session.scalars(select(Candidate)).all():
        resume = resume_for(candidate)
        cid = str(candidate.id)
        for prepared in jobs:
            row = saved.get((cid, prepared.id))
            if row and _fresh(row, resume, prepared):
                continue
            if (cid, prepared.id) in _SKIPPED:
                continue
            guess = prepared.wants_judgment(resume)
            if guess is not None:
                work.append((guess, cid, prepared, resume))
    work.sort(key=lambda item: -item[0])
    return work


def run_once(llm, session_factory, limit: int | None = None) -> int:
    session = session_factory()
    try:
        work = pending_work(session)
    finally:
        session.close()
    if not work:
        with _LOCK:
            _STATE["failed"] = False
    # Strongest band first. Inside a band, one résumé's jobs go together so the
    # model reuses the résumé it just read.
    bands: dict[int, dict[str, list]] = {}
    for item in work:
        bands.setdefault(int(item[0] * 10), {}).setdefault(item[1], []).append(item)
    queue = [item for band in sorted(bands, reverse=True) for items in bands[band].values() for item in items]
    done = 0
    failures = 0
    while queue:
        with _LOCK:
            urgent = _URGENT.pop(0) if _URGENT else None
        if urgent:
            for position, item in enumerate(queue):
                if (item[1], item[2].id) == urgent:
                    queue.insert(0, queue.pop(position))
                    break
        _guess, cid, prepared, resume = queue.pop(0)
        try:
            client = llm() if callable(llm) and not hasattr(llm, "complete") else llm
            ratings = judge(client, resume, prepared.title, prepared.must)
        except LLMError as exc:
            failures += 1
            logger.warning("match reading skipped: %s", exc)
            if "incomplete" in str(exc) or "no ratings" in str(exc):
                with _LOCK:
                    _SKIPPED.add((cid, prepared.id))
                continue
            if failures >= 3:
                with _LOCK:
                    _STATE["failed"] = True
                break
            continue
        failures = 0
        session = session_factory()
        try:
            save_judgment(session, cid, prepared, resume, ratings)
        except Exception:
            session.rollback()
            logger.exception("match reading was not saved")
        finally:
            session.close()
        done += 1
        with _LOCK:
            _STATE["failed"] = False
        if limit is not None and done >= limit:
            break
    return done


def start(get_llm, session_factory) -> None:
    def loop() -> None:
        while True:
            try:
                run_once(get_llm, session_factory)
            except Exception:
                logger.exception("match reading stopped")
                with _LOCK:
                    _STATE["failed"] = True
            _WAKE.wait(120)
            _WAKE.clear()
            time.sleep(1)

    threading.Thread(target=loop, name="match-judge", daemon=True).start()


def waiting_for(prepared: JobMatch, candidate_id: str, resume: Resume, mandatory: dict) -> bool:
    """True when this pair is queued for a model reading."""
    if not prepared.open or mandatory["judged"] or mandatory["pct"] is None or (candidate_id, prepared.id) in _SKIPPED:
        return False
    return mandatory["pct"] >= JUDGE_FLOOR and bool(resume.text.strip())


def holding() -> bool:
    """True while unread pairs should stay off the jobs list."""
    with _LOCK:
        return judge_enabled() and not _STATE["failed"]
