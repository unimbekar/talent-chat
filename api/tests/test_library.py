"""Desk document library: folders, files, the benefits example, and who can delete."""

import io
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.admin.team_routes import create_account
from app.main import create_app
from app.models import DeskUser, LibraryDocument, LibrarySeed

RECRUITER = "recruiter@janus-soft.com"
RECRUITER_PASSWORD = "recruit-test-pass-1"
ADMIN_PASSWORD = "correct-horse"


def _client() -> TestClient:
    app = create_app()
    client = TestClient(app)
    client.__enter__()
    return client


def _admin() -> TestClient:
    client = _client()
    assert client.post("/admin/login", json={"password": ADMIN_PASSWORD}).status_code == 200
    return client


def _recruiter(db) -> TestClient:
    if db.scalar(select(DeskUser).where(DeskUser.email == RECRUITER)) is None:
        create_account(db, email=RECRUITER, password=RECRUITER_PASSWORD, role="recruiter", display_name="Riley Recruiter")
        db.commit()
    client = _client()
    assert client.post("/admin/login", json={"email": RECRUITER, "password": RECRUITER_PASSWORD}).status_code == 200
    return client


def test_library_seeds_the_benefits_guide_once(db):
    client = _admin()
    first = client.get("/admin/library")
    assert first.status_code == 200, first.text
    body = first.json()
    benefits = next(folder for folder in body["folders"] if folder["name"] == "Benefits")
    inside = client.get("/admin/library", params={"folder_id": benefits["id"]}).json()
    assert len(inside["documents"]) == 1
    document = inside["documents"][0]
    assert document["filename"] == "Janus-Soft-Benefits-2026-27.docx"
    assert "benefits" in document["title"].lower()
    download = client.get(f"/admin/library/documents/{document['id']}/file")
    assert download.status_code == 200
    assert download.content[:2] == b"PK"
    again = client.get("/admin/library", params={"folder_id": benefits["id"]}).json()
    assert len(again["documents"]) == 1
    assert db.scalar(select(LibrarySeed).where(LibrarySeed.key == "benefits-guide")) is not None


def test_admin_can_organize_and_delete_library_files(db):
    client = _admin()
    client.get("/admin/library")
    folder = client.post("/admin/library/folders", json={"name": "Offers"}).json()
    nested = client.post("/admin/library/folders", json={"name": "2026", "parent_id": folder["id"]}).json()
    upload = client.post(
        "/admin/library/documents",
        data={"folder_id": nested["id"], "title": "Offer letter"},
        files={"file": ("offer.txt", io.BytesIO(b"Welcome aboard."), "text/plain")},
    )
    assert upload.status_code == 200, upload.text
    document = upload.json()
    renamed = client.patch(f"/admin/library/documents/{document['id']}", json={"title": "Signed offer"})
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "Signed offer"
    moved = client.patch(f"/admin/library/documents/{document['id']}", json={"folder_id": folder["id"]})
    assert moved.status_code == 200
    assert moved.json()["folder_id"] == folder["id"]
    replaced = client.put(
        f"/admin/library/documents/{document['id']}/file",
        files={"file": ("offer-v2.txt", io.BytesIO(b"Updated offer."), "text/plain")},
    )
    assert replaced.status_code == 200
    assert replaced.json()["filename"] == "offer-v2.txt"
    preview = client.get(f"/admin/library/documents/{document['id']}/file", params={"inline": True})
    assert preview.status_code == 200
    assert preview.content == b"Updated offer."
    blocked = client.delete(f"/admin/library/folders/{folder['id']}")
    assert blocked.status_code == 400
    assert client.delete(f"/admin/library/documents/{document['id']}").status_code == 200
    assert client.delete(f"/admin/library/folders/{nested['id']}").status_code == 200
    assert client.delete(f"/admin/library/folders/{folder['id']}").status_code == 200
    assert db.get(LibraryDocument, uuid.UUID(document["id"])) is None


def test_recruiter_can_open_and_add_but_cannot_delete(db):
    admin = _admin()
    listing = admin.get("/admin/library").json()
    benefits = next(folder for folder in listing["folders"] if folder["name"] == "Benefits")
    document = admin.get("/admin/library", params={"folder_id": benefits["id"]}).json()["documents"][0]

    recruiter = _recruiter(db)
    opened = recruiter.get("/admin/library")
    assert opened.status_code == 200
    assert opened.json()["can_delete"] is False
    assert opened.json()["can_organize"] is False
    download = recruiter.get(f"/admin/library/documents/{document['id']}/file")
    assert download.status_code == 200
    created = recruiter.post("/admin/library/folders", json={"name": "Follow-ups"})
    assert created.status_code == 200, created.text
    uploaded = recruiter.post(
        "/admin/library/documents",
        data={"folder_id": created.json()["id"], "title": "Checklist"},
        files={"file": ("checklist.txt", io.BytesIO(b"Call the candidate."), "text/plain")},
    )
    assert uploaded.status_code == 200, uploaded.text
    renamed = recruiter.patch(f"/admin/library/documents/{uploaded.json()['id']}", json={"title": "Call checklist"})
    assert renamed.status_code == 200
    moved = recruiter.patch(f"/admin/library/documents/{uploaded.json()['id']}", json={"folder_id": None})
    assert moved.status_code == 403
    assert recruiter.delete(f"/admin/library/documents/{uploaded.json()['id']}").status_code == 403
    assert recruiter.delete(f"/admin/library/folders/{created.json()['id']}").status_code == 403
    assert recruiter.put(
        f"/admin/library/documents/{uploaded.json()['id']}/file",
        files={"file": ("checklist.txt", io.BytesIO(b"Nope."), "text/plain")},
    ).status_code == 403


def test_deleted_benefits_example_does_not_return(db):
    client = _admin()
    listing = client.get("/admin/library").json()
    benefits = next(folder for folder in listing["folders"] if folder["name"] == "Benefits")
    document = client.get("/admin/library", params={"folder_id": benefits["id"]}).json()["documents"][0]
    assert client.delete(f"/admin/library/documents/{document['id']}").status_code == 200
    again = client.get("/admin/library", params={"folder_id": benefits["id"]}).json()
    assert again["documents"] == []
