"""Candidate persistence. Public code must not import this module."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.files import delete_stored
from app.models import Candidate, CandidateChunk, CandidateComment, Match, ResumeUpdate, Submission


def by_hash(session: Session, digest: str) -> Candidate | None:
    return session.scalar(select(Candidate).where(Candidate.file_sha256 == digest))


def get_candidate(session: Session, candidate_id: uuid.UUID) -> Candidate | None:
    return session.get(Candidate, candidate_id)


def delete_candidate(session: Session, candidate: Candidate) -> None:
    """Remove the person, the résumé file, and every note, match, and submission tied to them."""
    delete_stored(candidate.original_path)
    candidate_id = candidate.id
    for submission in list(session.scalars(select(Submission).where(Submission.candidate_id == candidate_id))):
        session.delete(submission)
    session.flush()
    session.query(CandidateComment).filter(CandidateComment.candidate_id == candidate_id).delete(synchronize_session=False)
    session.query(ResumeUpdate).filter(ResumeUpdate.candidate_id == candidate_id).delete(synchronize_session=False)
    session.query(Match).filter(Match.candidate_id == candidate_id).delete(synchronize_session=False)
    session.query(CandidateChunk).filter(CandidateChunk.candidate_id == candidate_id).delete(synchronize_session=False)
    session.delete(candidate)
