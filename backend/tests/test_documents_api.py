"""Document uploads (documents:manage): checks on the file, where it
goes, who may read it, replacing, removing, and the audit trail.

Indexing is replaced by a fake (no embedding model needed); everything
else, files, the uploads table and the audit log, is real.
"""

from contextlib import asynccontextmanager

import pymupdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.api.deps import get_current_user
from app.database.connection import SessionLocal
from app.database.models import AuditLog, DocumentUpload
from app.main import create_app
from app.rag.ingestion import loader, pipeline
from app.services import document_service
from tests.conftest import TEST_USER_PREFIX, make_user

pytestmark = pytest.mark.db

ADMIN = make_user("admin")


@asynccontextmanager
async def no_runtime(app):
    yield


def pdf(text: str = "Travel policy. Economy class for trips under 6 hours.") -> bytes:
    with pymupdf.open() as document:
        document.new_page().insert_text((72, 72), text)
        return document.tobytes()


class FakeIndex:
    def __init__(self):
        self.documents: dict[str, dict] = {}
        self.fail_with: Exception | None = None

    def ingest(self, path):
        if self.fail_with:
            raise self.fail_with
        source = loader.relative_source_path(path)
        self.documents[source] = {
            "source_path": source,
            "document_name": path.name,
            "category": source.split("/")[1],
            "access_level": "internal",
            "required_permission": "knowledge:read",
            "chunks": 3,
            "pages": 1,
        }
        return {"chunks": 3, "pages": 1}

    def remove(self, source_path):
        self.documents.pop(source_path, None)

    def rows(self):
        return list(self.documents.values())


@pytest.fixture
def index(tmp_path, monkeypatch):
    fake = FakeIndex()
    # A library document provisioned in raw/, not uploaded.
    fake.documents["nexora_internal/hr/Leave_Policy.pdf"] = {
        "source_path": "nexora_internal/hr/Leave_Policy.pdf",
        "document_name": "Leave_Policy.pdf",
        "category": "hr",
        "access_level": "internal",
        "required_permission": "knowledge:read",
        "chunks": 9,
        "pages": 4,
    }
    monkeypatch.setattr(loader, "UPLOADS_PATH", tmp_path / "uploads")
    monkeypatch.setattr(pipeline, "ingest_document", fake.ingest)
    monkeypatch.setattr(pipeline, "remove_document", fake.remove)
    monkeypatch.setattr(document_service, "_indexed_documents", fake.rows)
    yield fake
    with SessionLocal() as db:
        db.execute(
            delete(DocumentUpload).where(DocumentUpload.uploaded_by.like(f"{TEST_USER_PREFIX}%"))
        )
        db.commit()


def client_as(user):
    app = create_app(no_runtime)
    app.dependency_overrides[get_current_user] = lambda: user
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def admin():
    with client_as(ADMIN) as client:
        yield client


def upload(client, name="Travel Policy 2017.pdf", data=None, folder="company", replace=False):
    return client.post(
        "/api/v1/admin/documents",
        files={"file": (name, data if data is not None else pdf(), "application/pdf")},
        data={"folder": folder, "replace": str(replace).lower()},
    )


def last_audit(action):
    with SessionLocal() as db:
        return db.scalars(
            select(AuditLog)
            .where(AuditLog.action == action, AuditLog.user_id == ADMIN.user_id)
            .order_by(AuditLog.id.desc())
            .limit(1)
        ).first()


def test_an_upload_is_stored_indexed_listed_and_audited(admin, index, cleanup_test_rows):
    response = upload(admin)

    assert response.status_code == 201
    body = response.json()
    assert body["source_path"] == "uploads/company/Travel Policy 2017.pdf"
    assert body["origin"] == "upload"
    assert body["uploaded_by"] == ADMIN.username
    assert (
        (loader.UPLOADS_PATH / "company" / "Travel Policy 2017.pdf")
        .read_bytes()
        .startswith(b"%PDF")
    )

    library = admin.get("/api/v1/admin/documents").json()
    origins = {d["source_path"]: d["origin"] for d in library["documents"]}
    assert origins == {
        "nexora_internal/hr/Leave_Policy.pdf": "library",
        "uploads/company/Travel Policy 2017.pdf": "upload",
    }
    assert {f["folder"] for f in library["folders"]} >= {"company", "hr", "finance"}
    assert library["max_upload_mb"] == 20

    event = last_audit("document_upload")
    assert event.status == "success"
    assert event.resource == body["source_path"]
    assert event.detail["replaced"] is False


@pytest.mark.parametrize(
    ("name", "data", "status", "message"),
    [
        ("notes.txt", b"hello", 422, "Only PDF files"),
        ("fake.pdf", b"<html>not a pdf</html>", 422, "isn't a PDF"),
        ("empty.pdf", b"", 422, "empty"),
        ("broken.pdf", b"%PDF-1.7 garbage", 422, "can't be opened"),
    ],
)
def test_files_that_arent_readable_pdfs_are_refused(
    admin, index, cleanup_test_rows, name, data, status, message
):
    response = upload(admin, name=name, data=data)

    assert response.status_code == status
    assert message in response.json()["error"]["message"]
    assert not loader.UPLOADS_PATH.exists() or not any(loader.UPLOADS_PATH.rglob("*.pdf"))
    assert last_audit("document_upload").status == "failure"


def test_a_file_over_the_size_limit_is_refused(admin, index, monkeypatch, cleanup_test_rows):
    monkeypatch.setattr(document_service, "max_upload_bytes", lambda: 100)
    response = upload(admin)
    assert response.status_code == 413


def test_an_unknown_folder_is_refused(admin, index, cleanup_test_rows):
    response = upload(admin, folder="../../etc")
    assert response.status_code == 422
    assert "listed folders" in response.json()["error"]["message"]


def test_a_file_name_cant_leave_its_folder(admin, index, cleanup_test_rows):
    response = upload(admin, name="../../../raw/evil.pdf")

    assert response.status_code == 201
    assert response.json()["source_path"] == "uploads/company/evil.pdf"
    assert (loader.UPLOADS_PATH / "company" / "evil.pdf").exists()


def test_a_second_upload_of_the_same_name_needs_replace(admin, index, cleanup_test_rows):
    assert upload(admin).status_code == 201

    again = upload(admin, data=pdf("A newer travel policy."))
    assert again.status_code == 409
    assert "Replace it" in again.json()["error"]["message"]

    replaced = upload(admin, data=pdf("A newer travel policy."), replace=True)
    assert replaced.status_code == 201
    assert last_audit("document_upload").detail["replaced"] is True


def test_a_pdf_with_no_text_is_refused_and_not_kept(admin, index, cleanup_test_rows):
    index.fail_with = ValueError("no text extracted")
    response = upload(admin)

    assert response.status_code == 422
    assert "No text could be read" in response.json()["error"]["message"]
    assert not (loader.UPLOADS_PATH / "company" / "Travel Policy 2017.pdf").exists()


def test_a_failed_replace_keeps_the_previous_version(admin, index, cleanup_test_rows):
    first = pdf("The original policy.")
    assert upload(admin, data=first).status_code == 201

    index.fail_with = ValueError("no text extracted")
    assert upload(admin, data=pdf("Scanned"), replace=True).status_code == 422

    assert (loader.UPLOADS_PATH / "company" / "Travel Policy 2017.pdf").read_bytes() == first


def test_an_upload_can_be_removed(admin, index, cleanup_test_rows):
    path = upload(admin).json()["source_path"]

    response = admin.delete("/api/v1/admin/documents", params={"path": path})

    assert response.status_code == 204
    assert path not in index.documents
    assert not (loader.UPLOADS_PATH / "company" / "Travel Policy 2017.pdf").exists()
    assert last_audit("document_delete").resource == path


def test_library_documents_cant_be_removed_here(admin, index, cleanup_test_rows):
    response = admin.delete(
        "/api/v1/admin/documents", params={"path": "nexora_internal/hr/Leave_Policy.pdf"}
    )
    assert response.status_code == 409
    assert "secure documents folder" in response.json()["error"]["message"]
    assert (
        admin.delete("/api/v1/admin/documents", params={"path": "uploads/x/none.pdf"}).status_code
        == 404
    )


def test_only_document_managers_can_use_the_library(index, cleanup_test_rows):
    with client_as(make_user("hr")) as client:
        assert client.get("/api/v1/admin/documents").status_code == 403
        assert upload(client).status_code == 403
