"""Admin candidate catalogue: a spreadsheet of people, custom columns, and Excel export."""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.admin.access import actor_of, admin_only
from app.admin.reports import CLEARANCE_LABELS, POLY_LABELS
from app.admin.search_text import blob_matches, labor_matches, leftover_tokens, role_labels
from app.admin.xlsx import workbook
from app.models import AuditLog, Candidate, CatalogueColumn, CatalogueRow, CatalogueSkip

router = APIRouter(prefix="/admin/catalogue", tags=["catalogue"])

KINDS = {"text", "number", "money", "date"}
BUILTIN = (
    ("name", "Name", "text"),
    ("address", "Address", "text"),
    ("email", "Email", "text"),
    ("phone", "Phone", "text"),
    ("labor_category", "Labor category", "text"),
    ("clearance", "Clearance", "text"),
    ("polygraph", "Polygraph", "text"),
    ("citizenship", "Citizenship", "text"),
    ("current_employer", "Currently working", "text"),
    ("current_title", "Current title", "text"),
    ("current_salary", "Current salary", "money"),
    ("desired_salary", "Desired salary", "money"),
    ("availability", "Availability", "text"),
    ("years_experience", "Years of experience", "number"),
    ("comments", "Comments", "text"),
)
_KEY = re.compile(r"[^a-z0-9]+")


class RowIn(BaseModel):
    values: dict[str, str | int | float | None] = Field(default_factory=dict)


class ColumnIn(BaseModel):
    label: str = Field(min_length=1, max_length=40)
    kind: str = "text"
    default_value: str = Field(default="", max_length=200)


class ColumnEdit(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=40)
    default_value: str | None = Field(default=None, max_length=200)
    apply_default: bool = False


def _audit(session: Session, action: str, subject_id: uuid.UUID | None = None, outcome: str | None = None) -> None:
    session.add(AuditLog(actor=actor_of(session), action=action, subject_id=subject_id, outcome=outcome))


def _slug(label: str) -> str:
    key = _KEY.sub("_", label.strip().lower()).strip("_")
    return key[:40] or "column"


def ensure_columns(session: Session) -> list[CatalogueColumn]:
    existing = {row.key: row for row in session.scalars(select(CatalogueColumn)).all()}
    changed = False
    for index, (key, label, kind) in enumerate(BUILTIN):
        if key not in existing:
            session.add(CatalogueColumn(key=key, label=label, kind=kind, builtin=True, position=index))
            changed = True
    if changed:
        session.commit()
    return list(session.scalars(select(CatalogueColumn).order_by(CatalogueColumn.position, CatalogueColumn.label)).all())


def _defaults(columns: list[CatalogueColumn]) -> dict[str, str]:
    return {column.key: column.default_value for column in columns if column.default_value}


def _clean_value(column: CatalogueColumn, value) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    if not text:
        return ""
    if column.kind in {"number", "money"}:
        digits = text.replace("$", "").replace(",", "").strip()
        try:
            number = float(digits)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"{column.label} needs a number.") from exc
        if column.kind == "money":
            return str(int(round(number)))
        return str(int(number)) if number.is_integer() else str(number)
    return text[:500]


def _from_candidate(candidate: Candidate) -> dict[str, str]:
    titles = [title for title in (candidate.titles or []) if title]
    return {
        "name": candidate.full_name or "",
        "address": candidate.location or "",
        "email": candidate.email or "",
        "phone": candidate.phone or "",
        "labor_category": ", ".join(titles),
        "clearance": CLEARANCE_LABELS.get(candidate.clearance, candidate.clearance or "") if candidate.clearance else "",
        "polygraph": POLY_LABELS.get(candidate.polygraph, candidate.polygraph or "") if candidate.polygraph else "",
        "citizenship": candidate.citizenship or "",
        "current_title": titles[0] if titles else "",
    }


def sync_candidates(session: Session) -> int:
    """Add catalogue rows for résumés that are not already on the sheet."""
    columns = ensure_columns(session)
    defaults = _defaults(columns)
    present = set(session.scalars(select(CatalogueRow.candidate_id).where(CatalogueRow.candidate_id.is_not(None))).all())
    skipped = set(session.scalars(select(CatalogueSkip.candidate_id)).all())
    added = 0
    for candidate in session.scalars(select(Candidate)).all():
        if candidate.id in present or candidate.id in skipped:
            continue
        values = {**defaults, **{key: value for key, value in _from_candidate(candidate).items() if value}}
        session.add(CatalogueRow(candidate_id=candidate.id, values=values))
        added += 1
    if added:
        session.commit()
    return added


def _column_out(row: CatalogueColumn) -> dict:
    return {
        "id": str(row.id),
        "key": row.key,
        "label": row.label,
        "kind": row.kind,
        "default_value": row.default_value,
        "builtin": row.builtin,
        "position": row.position,
    }


def _row_out(row: CatalogueRow, columns: list[CatalogueColumn]) -> dict:
    stored = row.values or {}
    values = {column.key: stored.get(column.key, column.default_value or "") for column in columns}
    return {
        "id": str(row.id),
        "candidate_id": str(row.candidate_id) if row.candidate_id else None,
        "values": values,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def _matches(row: CatalogueRow, needle: str) -> bool:
    if not needle:
        return True
    values = row.values or {}
    blob = " ".join(str(value) for value in values.values())
    if role_labels(needle) and labor_matches(str(values.get("labor_category") or ""), str(values.get("current_title") or ""), needle):
        extra = leftover_tokens(needle)
        return all(blob_matches(blob, token) for token in extra)
    return blob_matches(blob, needle)


def _filtered(session: Session, q: str) -> list[CatalogueRow]:
    rows = list(session.scalars(select(CatalogueRow).order_by(CatalogueRow.updated_at.desc())).all())
    needle = q.strip()
    rows = [row for row in rows if _matches(row, needle)]
    rows.sort(key=lambda row: (not str((row.values or {}).get("name") or "").strip(), str((row.values or {}).get("name") or "").lower()))
    return rows


@router.get("")
def list_catalogue(
    q: str = "",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    session: Session = Depends(admin_only("catalogue")),
):
    sync_candidates(session)
    columns = ensure_columns(session)
    rows = _filtered(session, q)
    start = (page - 1) * page_size
    return {
        "columns": [_column_out(column) for column in columns],
        "rows": [_row_out(row, columns) for row in rows[start : start + page_size]],
        "total": len(rows),
        "page": page,
        "page_size": page_size,
    }


@router.post("/sync")
def sync_catalogue(session: Session = Depends(admin_only("catalogue"))):
    added = sync_candidates(session)
    return {"added": added}


@router.post("/rows")
def create_row(body: RowIn, session: Session = Depends(admin_only("catalogue"))):
    columns = ensure_columns(session)
    by_key = {column.key: column for column in columns}
    values = _defaults(columns)
    for key, value in body.values.items():
        if key not in by_key:
            raise HTTPException(status_code=400, detail="That column is not on the catalogue.")
        values[key] = _clean_value(by_key[key], value)
    if not str(values.get("name") or "").strip():
        raise HTTPException(status_code=400, detail="Enter a name.")
    row = CatalogueRow(values=values)
    session.add(row)
    session.flush()
    _audit(session, "catalogue_add", row.id, values.get("name"))
    session.commit()
    return _row_out(row, columns)


@router.patch("/rows/{row_id}")
def update_row(row_id: uuid.UUID, body: RowIn, session: Session = Depends(admin_only("catalogue"))):
    columns = ensure_columns(session)
    by_key = {column.key: column for column in columns}
    row = session.get(CatalogueRow, row_id)
    if row is None:
        raise HTTPException(status_code=404, detail="That catalogue row is gone.")
    values = dict(row.values or {})
    for key, value in body.values.items():
        if key not in by_key:
            raise HTTPException(status_code=400, detail="That column is not on the catalogue.")
        values[key] = _clean_value(by_key[key], value)
    if "name" in body.values and not str(values.get("name") or "").strip():
        raise HTTPException(status_code=400, detail="Enter a name.")
    row.values = values
    flag_modified(row, "values")
    row.updated_at = datetime.now(timezone.utc)
    _audit(session, "catalogue_edit", row.id, values.get("name"))
    session.commit()
    return _row_out(row, columns)


@router.delete("/rows/{row_id}")
def delete_row(row_id: uuid.UUID, session: Session = Depends(admin_only("catalogue"))):
    row = session.get(CatalogueRow, row_id)
    if row is None:
        raise HTTPException(status_code=404, detail="That catalogue row is gone.")
    if row.candidate_id and session.get(CatalogueSkip, row.candidate_id) is None:
        session.add(CatalogueSkip(candidate_id=row.candidate_id))
    name = (row.values or {}).get("name")
    session.delete(row)
    _audit(session, "catalogue_delete", row_id, name)
    session.commit()
    return {"ok": True}


@router.post("/columns")
def create_column(body: ColumnIn, session: Session = Depends(admin_only("catalogue"))):
    columns = ensure_columns(session)
    kind = body.kind if body.kind in KINDS else ""
    if not kind:
        raise HTTPException(status_code=400, detail="Choose text, number, money, or date.")
    label = " ".join(body.label.split())
    key = _slug(label)
    taken = {column.key for column in columns}
    base = key
    suffix = 2
    while key in taken:
        key = f"{base}_{suffix}"
        suffix += 1
    column = CatalogueColumn(
        key=key,
        label=label,
        kind=kind,
        default_value=body.default_value.strip(),
        builtin=False,
        position=(max((item.position for item in columns), default=0) + 1),
    )
    session.add(column)
    session.flush()
    if column.default_value:
        for row in session.scalars(select(CatalogueRow)).all():
            values = dict(row.values or {})
            if not str(values.get(key) or "").strip():
                values[key] = column.default_value
                row.values = values
                flag_modified(row, "values")
    _audit(session, "catalogue_column", column.id, label)
    session.commit()
    return _column_out(column)


@router.patch("/columns/{column_id}")
def update_column(column_id: uuid.UUID, body: ColumnEdit, session: Session = Depends(admin_only("catalogue"))):
    column = session.get(CatalogueColumn, column_id)
    if column is None:
        raise HTTPException(status_code=404, detail="That column is gone.")
    if body.label is not None:
        if column.builtin:
            raise HTTPException(status_code=400, detail="A built-in column keeps its name.")
        column.label = " ".join(body.label.split())
    if body.default_value is not None:
        column.default_value = body.default_value.strip()
        if body.apply_default:
            for row in session.scalars(select(CatalogueRow)).all():
                values = dict(row.values or {})
                if not str(values.get(column.key) or "").strip():
                    values[column.key] = column.default_value
                    row.values = values
                    flag_modified(row, "values")
    _audit(session, "catalogue_column_edit", column.id, column.label)
    session.commit()
    return _column_out(column)


@router.delete("/columns/{column_id}")
def delete_column(column_id: uuid.UUID, session: Session = Depends(admin_only("catalogue"))):
    column = session.get(CatalogueColumn, column_id)
    if column is None:
        raise HTTPException(status_code=404, detail="That column is gone.")
    if column.builtin:
        raise HTTPException(status_code=400, detail="A built-in column stays on the catalogue.")
    for row in session.scalars(select(CatalogueRow)).all():
        values = dict(row.values or {})
        values.pop(column.key, None)
        row.values = values
        flag_modified(row, "values")
    session.delete(column)
    _audit(session, "catalogue_column_delete", column_id, column.label)
    session.commit()
    return {"ok": True}


@router.get("/export")
def export_catalogue(q: str = "", session: Session = Depends(admin_only("catalogue"))):
    sync_candidates(session)
    columns = ensure_columns(session)
    rows = _filtered(session, q)
    headers = [column.label for column in columns]
    data = []
    for row in rows:
        item = _row_out(row, columns)["values"]
        line = []
        for column in columns:
            value = item.get(column.key, "")
            if column.kind in {"number", "money"} and str(value).isdigit():
                line.append(int(value))
            else:
                line.append(value)
        data.append(line)
    payload = workbook([("Catalogue", headers, data)])
    return Response(
        payload,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="candidate-catalogue.xlsx"'},
    )


def query_catalogue(
    session: Session,
    q: str = "",
    labor_category: str = "",
    clearance: str = "",
    min_salary: int | None = None,
    max_salary: int | None = None,
    limit: int = 25,
) -> dict:
    """Rows the assistant can read. Admin only; the caller checks the role."""
    sync_candidates(session)
    columns = ensure_columns(session)
    rows = _filtered(session, q)
    labor = labor_category.strip()
    level = clearance.strip().lower()
    kept = []
    for row in rows:
        values = row.values or {}
        labor_value = str(values.get("labor_category") or "")
        title_value = str(values.get("current_title") or "")
        if labor and not (
            labor_matches(labor_value, title_value, labor)
            or blob_matches(f"{labor_value} {title_value}", labor)
        ):
            continue
        if level and level not in str(values.get("clearance") or "").lower():
            continue
        salaries = []
        for key in ("current_salary", "desired_salary"):
            text = str(values.get(key) or "").strip()
            if text.isdigit():
                salaries.append(int(text))
        if min_salary is not None and (not salaries or max(salaries) < min_salary):
            continue
        if max_salary is not None and (not salaries or min(salaries) > max_salary):
            continue
        kept.append(row)
    shown = kept[:limit]
    return {
        "total": len(kept),
        "columns": [{"key": column.key, "label": column.label, "kind": column.kind} for column in columns],
        "rows": [_row_out(row, columns) for row in shown],
    }
