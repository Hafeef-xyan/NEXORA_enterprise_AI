"""Where uploaded documents live, and how their folder is read."""

import pytest

from app.core.config import settings
from app.rag.ingestion import loader
from app.services.document_service import DocumentError, safe_file_name


def test_uploads_get_their_own_collection_and_keep_their_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DOCUMENTS_LIBRARY_DIR", str(tmp_path / "raw"))
    monkeypatch.setattr(loader, "UPLOADS_PATH", tmp_path / "uploads")
    library = tmp_path / "raw" / "nexora_internal" / "hr" / "Leave.pdf"
    uploaded = tmp_path / "uploads" / "finance" / "Claims.pdf"
    for path in (library, uploaded):
        path.parent.mkdir(parents=True)
        path.write_bytes(b"%PDF-1.7")

    assert loader.discover_pdf_files() == sorted([library, uploaded])
    assert loader.relative_source_path(library) == "nexora_internal/hr/Leave.pdf"
    assert loader.relative_source_path(uploaded) == "uploads/finance/Claims.pdf"
    assert loader.category_for(uploaded) == "finance"


def test_uploads_alone_are_a_knowledge_base(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DOCUMENTS_LIBRARY_DIR", str(tmp_path / "raw"))
    monkeypatch.setattr(loader, "UPLOADS_PATH", tmp_path / "uploads")
    (tmp_path / "uploads" / "it").mkdir(parents=True)
    (tmp_path / "uploads" / "it" / "VPN.pdf").write_bytes(b"%PDF-1.7")

    assert [p.name for p in loader.discover_pdf_files()] == ["VPN.pdf"]


@pytest.mark.parametrize(
    ("name", "safe"),
    [
        ("Travel Policy 2017.pdf", "Travel Policy 2017.pdf"),
        ("..\\..\\evil.PDF", "evil.pdf"),
        ("a/b/c:d*e?.pdf", "c_d_e.pdf"),
        ("  spaced    out  .pdf", "spaced out.pdf"),
    ],
)
def test_file_names_are_made_safe(name, safe):
    assert safe_file_name(name) == safe


@pytest.mark.parametrize("name", ["notes.txt", "pdf", ".pdf", "???.pdf"])
def test_names_that_arent_pdfs_or_are_empty_are_refused(name):
    with pytest.raises(DocumentError):
        safe_file_name(name)
