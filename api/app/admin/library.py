"""Desk document library: folders, files, and the benefits example."""

from __future__ import annotations

import logging
import re
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.admin.access import actor_of, admin_only, is_admin, require_desk
from app.admin.benefits_routes import benefits_dir, load_guide
from app.config import get_settings
from app.models import AuditLog, LibraryDocument, LibraryFolder, LibrarySeed

logger = logging.getLogger("talent")

router = APIRouter(prefix="/admin/library", tags=["library"])

MAX_BYTES = 25 * 1024 * 1024
_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".doc": "application/msword",
    ".txt": "text/plain",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}
_NAME = re.compile(r"^[^\\/:*?\"<>|\x00-\x1f]{1,80}$")
BENEFITS_KEY = "benefits-guide"


class FolderIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    parent_id: uuid.UUID | None = None


class FolderEdit(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    parent_id: uuid.UUID | None = None


class DocumentEdit(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=160)
    folder_id: uuid.UUID | None = None


def library_dir() -> Path:
    path = Path(get_settings().file_dir) / "library"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _clean_name(name: str) -> str:
    cleaned = " ".join((name or "").split())
    if not _NAME.fullmatch(cleaned):
        raise HTTPException(status_code=400, detail="Use a short name without slashes or punctuation marks reserved for files.")
    return cleaned


def _folder(session: Session, folder_id: uuid.UUID | None) -> LibraryFolder | None:
    if folder_id is None:
        return None
    row = session.get(LibraryFolder, folder_id)
    if row is None:
        raise HTTPException(status_code=404, detail="That folder is not in the library.")
    return row


def _document(session: Session, document_id: uuid.UUID) -> LibraryDocument:
    row = session.get(LibraryDocument, document_id)
    if row is None:
        raise HTTPException(status_code=404, detail="That document is not in the library.")
    return row


def _path_of(session: Session, folder: LibraryFolder | None) -> list[dict]:
    trail: list[dict] = []
    seen: set[uuid.UUID] = set()
    while folder is not None and folder.id not in seen:
        seen.add(folder.id)
        trail.append({"id": str(folder.id), "name": folder.name})
        folder = session.get(LibraryFolder, folder.parent_id) if folder.parent_id else None
    trail.reverse()
    return trail


def _folder_out(row: LibraryFolder) -> dict:
    return {"id": str(row.id), "name": row.name, "parent_id": str(row.parent_id) if row.parent_id else None}


def _document_out(session: Session, row: LibraryDocument) -> dict:
    folder = session.get(LibraryFolder, row.folder_id) if row.folder_id else None
    return {
        "id": str(row.id),
        "title": row.title,
        "filename": row.filename,
        "content_type": row.content_type,
        "size_bytes": row.size_bytes,
        "folder_id": str(row.folder_id) if row.folder_id else None,
        "folder": " / ".join(item["name"] for item in _path_of(session, folder)) or "Library",
        "uploaded_by": row.uploaded_by,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        "preview": row.content_type.startswith("image/") or row.content_type in {"application/pdf", "text/plain"},
    }


def _audit(session: Session, action: str, subject_id: uuid.UUID | None = None, outcome: str | None = None) -> None:
    session.add(AuditLog(actor=actor_of(session), action=action, subject_id=subject_id, outcome=outcome))


def _descendant(session: Session, folder_id: uuid.UUID, maybe_child: uuid.UUID) -> bool:
    current = session.get(LibraryFolder, maybe_child)
    seen: set[uuid.UUID] = set()
    while current is not None and current.id not in seen:
        if current.id == folder_id:
            return True
        seen.add(current.id)
        current = session.get(LibraryFolder, current.parent_id) if current.parent_id else None
    return False


def seed_examples(session: Session) -> None:
    """Place the benefits guide in the library once."""
    if session.get(LibrarySeed, BENEFITS_KEY) is not None:
        return
    try:
        guide = load_guide()
        source = benefits_dir() / guide["filename"]
        data = source.read_bytes()
    except Exception:
        logger.exception("benefits example was not added to the library")
        return
    try:
        folder = session.scalar(select(LibraryFolder).where(LibraryFolder.parent_id.is_(None), func.lower(LibraryFolder.name) == "benefits"))
        if folder is None:
            folder = LibraryFolder(name="Benefits", created_by="library")
            session.add(folder)
            session.flush()
        document_id = uuid.uuid4()
        stored = f"{document_id}.docx"
        (library_dir() / stored).write_bytes(data)
        session.add(
            LibraryDocument(
                id=document_id,
                folder_id=folder.id,
                title=f"{guide['company']} benefits {guide['season']}",
                filename=guide["filename"],
                content_type=_TYPES[".docx"],
                size_bytes=len(data),
                stored_name=stored,
                uploaded_by="library",
                example_key=BENEFITS_KEY,
            )
        )
        session.add(LibrarySeed(key=BENEFITS_KEY))
        session.commit()
    except Exception:
        session.rollback()
        logger.exception("benefits example was not added to the library")


@router.get("")
def list_library(folder_id: uuid.UUID | None = None, q: str = "", session: Session = Depends(require_desk)):
    seed_examples(session)
    needle = q.strip().lower()
    folders = session.scalars(select(LibraryFolder).order_by(func.lower(LibraryFolder.name))).all()
    if needle:
        documents = [
            row
            for row in session.scalars(select(LibraryDocument).order_by(func.lower(LibraryDocument.title))).all()
            if needle in row.title.lower() or needle in row.filename.lower()
        ]
        shown_folders = [row for row in folders if needle in row.name.lower()]
    else:
        _folder(session, folder_id)
        documents = session.scalars(
            select(LibraryDocument)
            .where(LibraryDocument.folder_id == folder_id if folder_id else LibraryDocument.folder_id.is_(None))
            .order_by(func.lower(LibraryDocument.title))
        ).all()
        shown_folders = [row for row in folders if row.parent_id == folder_id]
    current = _folder(session, folder_id) if folder_id and not needle else None
    return {
        "folder_id": str(folder_id) if folder_id and not needle else None,
        "path": _path_of(session, current),
        "folders": [_folder_out(row) for row in shown_folders],
        "documents": [_document_out(session, row) for row in documents],
        "all_folders": [_folder_out(row) | {"path": " / ".join(item["name"] for item in _path_of(session, row))} for row in folders],
        "can_upload": True,
        "can_edit": True,
        "can_organize": is_admin(session),
        "can_delete": is_admin(session),
    }


@router.post("/folders")
def create_folder(body: FolderIn, session: Session = Depends(require_desk)):
    name = _clean_name(body.name)
    _folder(session, body.parent_id)
    taken = session.scalar(
        select(LibraryFolder).where(
            LibraryFolder.parent_id == body.parent_id if body.parent_id else LibraryFolder.parent_id.is_(None),
            func.lower(LibraryFolder.name) == name.lower(),
        )
    )
    if taken is not None:
        raise HTTPException(status_code=400, detail="A folder with that name is already here.")
    row = LibraryFolder(name=name, parent_id=body.parent_id, created_by=actor_of(session))
    session.add(row)
    session.flush()
    _audit(session, "library_folder", row.id, name)
    session.commit()
    return _folder_out(row)


@router.patch("/folders/{folder_id}")
def edit_folder(folder_id: uuid.UUID, body: FolderEdit, session: Session = Depends(require_desk)):
    if "parent_id" in body.model_fields_set and not is_admin(session):
        raise HTTPException(
            status_code=403,
            detail={"message": "Recruiter accounts cannot move or replace library files. Ask an admin.", "capability": "library_edit"},
        )
    row = _folder(session, folder_id)
    if row is None:
        raise HTTPException(status_code=404, detail="That folder is not in the library.")
    if body.name is not None:
        row.name = _clean_name(body.name)
    if "parent_id" in body.model_fields_set:
        if body.parent_id == row.id or (body.parent_id and _descendant(session, row.id, body.parent_id)):
            raise HTTPException(status_code=400, detail="A folder cannot move inside itself.")
        _folder(session, body.parent_id)
        row.parent_id = body.parent_id
    clash = session.scalar(
        select(LibraryFolder).where(
            LibraryFolder.id != row.id,
            LibraryFolder.parent_id == row.parent_id if row.parent_id else LibraryFolder.parent_id.is_(None),
            func.lower(LibraryFolder.name) == row.name.lower(),
        )
    )
    if clash is not None:
        raise HTTPException(status_code=400, detail="A folder with that name is already here.")
    _audit(session, "library_folder_edit", row.id, row.name)
    session.commit()
    return _folder_out(row)


@router.delete("/folders/{folder_id}")
def delete_folder(folder_id: uuid.UUID, session: Session = Depends(admin_only("delete"))):
    row = _folder(session, folder_id)
    if row is None:
        raise HTTPException(status_code=404, detail="That folder is not in the library.")
    child = session.scalar(select(LibraryFolder.id).where(LibraryFolder.parent_id == row.id))
    document = session.scalar(select(LibraryDocument.id).where(LibraryDocument.folder_id == row.id))
    if child or document:
        raise HTTPException(status_code=400, detail="Move or delete what is inside this folder first.")
    session.delete(row)
    _audit(session, "library_folder_delete", folder_id, row.name)
    session.commit()
    return {"ok": True}


@router.post("/documents")
async def upload_document(
    folder_id: str = Form(default=""),
    title: str = Form(default=""),
    file: UploadFile = File(...),
    session: Session = Depends(require_desk),
):
    try:
        folder_uuid = uuid.UUID(folder_id) if folder_id.strip() else None
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="That folder is not in the library.") from exc
    _folder(session, folder_uuid)
    filename = Path(file.filename or "").name
    suffix = Path(filename).suffix.lower()
    if suffix not in _TYPES:
        raise HTTPException(status_code=400, detail="Upload a PDF, Word, Excel, text, or image file.")
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="That file is empty.")
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=400, detail="That file is larger than 25 MB.")
    document_id = uuid.uuid4()
    stored = f"{document_id}{suffix}"
    (library_dir() / stored).write_bytes(data)
    label = " ".join(title.split()) or Path(filename).stem
    row = LibraryDocument(
        id=document_id,
        folder_id=folder_uuid,
        title=label[:160],
        filename=filename[:180],
        content_type=_TYPES[suffix],
        size_bytes=len(data),
        stored_name=stored,
        uploaded_by=actor_of(session),
    )
    session.add(row)
    _audit(session, "library_upload", document_id, filename)
    session.commit()
    return _document_out(session, row)


@router.patch("/documents/{document_id}")
def edit_document(document_id: uuid.UUID, body: DocumentEdit, session: Session = Depends(require_desk)):
    if "folder_id" in body.model_fields_set and not is_admin(session):
        raise HTTPException(
            status_code=403,
            detail={"message": "Recruiter accounts cannot move or replace library files. Ask an admin.", "capability": "library_edit"},
        )
    row = _document(session, document_id)
    if body.title is not None:
        row.title = " ".join(body.title.split())
    if "folder_id" in body.model_fields_set:
        _folder(session, body.folder_id)
        row.folder_id = body.folder_id
    _audit(session, "library_edit", row.id, row.title)
    session.commit()
    return _document_out(session, row)


@router.put("/documents/{document_id}/file")
async def replace_document(
    document_id: uuid.UUID,
    file: UploadFile = File(...),
    session: Session = Depends(admin_only("library_edit")),
):
    row = _document(session, document_id)
    filename = Path(file.filename or "").name
    suffix = Path(filename).suffix.lower()
    if suffix not in _TYPES:
        raise HTTPException(status_code=400, detail="Upload a PDF, Word, Excel, text, or image file.")
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="That file is empty.")
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=400, detail="That file is larger than 25 MB.")
    stored = f"{row.id}{suffix}"
    previous = library_dir() / row.stored_name
    (library_dir() / stored).write_bytes(data)
    row.filename = filename[:180]
    row.content_type = _TYPES[suffix]
    row.size_bytes = len(data)
    row.stored_name = stored
    _audit(session, "library_replace", row.id, filename)
    session.commit()
    if previous.is_file() and previous.name != stored:
        previous.unlink()
    return _document_out(session, row)


@router.get("/documents/{document_id}/file")
def download_document(document_id: uuid.UUID, inline: bool = False, session: Session = Depends(require_desk)):
    row = _document(session, document_id)
    path = library_dir() / row.stored_name
    if not path.is_file():
        raise HTTPException(status_code=404, detail="That file is missing from the library.")
    if inline and (row.content_type.startswith("image/") or row.content_type in {"application/pdf", "text/plain"}):
        return Response(
            path.read_bytes(),
            media_type=row.content_type,
            headers={"Content-Disposition": f'inline; filename="{row.filename}"'},
        )
    return FileResponse(path, media_type=row.content_type, filename=row.filename)


@router.delete("/documents/{document_id}")
def delete_document(document_id: uuid.UUID, session: Session = Depends(admin_only("delete"))):
    row = _document(session, document_id)
    path = library_dir() / row.stored_name
    session.delete(row)
    _audit(session, "library_delete", document_id, row.filename)
    session.commit()
    if path.is_file():
        path.unlink()
    return {"ok": True}
