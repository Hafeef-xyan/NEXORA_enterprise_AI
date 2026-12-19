"""Document provisioning: manifests, verification and library sync.

No database: indexing is covered by the ingestion pipeline's own runs;
here sync is called with the index step left out.
"""

import json
from pathlib import Path

import pytest

from app.cli import documents as cli
from app.core.config import settings
from app.rag.ingestion import library
from app.rag.ingestion.library import STATE_NAME, LibraryError
from app.rag.ingestion.loader import PROJECT_ROOT, discover_pdf_files, relative_source_path

SAMPLES = PROJECT_ROOT / "knowledge_base" / "samples"


def pdf(folder: Path, name: str, body: bytes = b"%PDF-1.4 sample") -> Path:
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    return path


@pytest.fixture
def source(tmp_path):
    folder = tmp_path / "secure"
    pdf(folder, "nexora_internal/hr/Leave.pdf", b"%PDF leave v1")
    pdf(folder, "nexora_internal/sales/Returns.pdf", b"%PDF returns v1")
    library.write_manifest(folder)
    return folder


@pytest.fixture
def lib(tmp_path, monkeypatch):
    folder = tmp_path / "library"
    monkeypatch.setattr(settings, "DOCUMENTS_LIBRARY_DIR", str(folder))
    return folder


def test_manifest_lists_every_pdf_with_its_fingerprint(source):
    manifest = json.loads((source / "manifest.json").read_text())
    assert manifest["version"] == 1
    assert set(manifest["documents"]) == {
        "nexora_internal/hr/Leave.pdf",
        "nexora_internal/sales/Returns.pdf",
    }
    assert manifest["documents"]["nexora_internal/hr/Leave.pdf"] == library.sha256_of(
        source / "nexora_internal/hr/Leave.pdf"
    )


def test_verify_reports_missing_changed_and_unlisted_files(source):
    (source / "nexora_internal/hr/Leave.pdf").write_bytes(b"%PDF tampered")
    (source / "nexora_internal/sales/Returns.pdf").unlink()
    pdf(source, "extra/New.pdf")

    check = library.verify(source)
    assert not check.passed
    assert check.mismatched == ["nexora_internal/hr/Leave.pdf"]
    assert check.missing == ["nexora_internal/sales/Returns.pdf"]
    assert check.unlisted == ["extra/New.pdf"]


def test_sync_copies_verified_documents_and_records_them(source, lib):
    result = library.sync(source, lib)

    assert result.copied == ["nexora_internal/hr/Leave.pdf", "nexora_internal/sales/Returns.pdf"]
    assert (lib / "nexora_internal/hr/Leave.pdf").read_bytes() == b"%PDF leave v1"
    state = json.loads((lib / STATE_NAME).read_text())
    assert set(state["documents"]) == set(result.copied)
    # The indexer sees exactly these, by the same relative paths.
    assert [relative_source_path(p) for p in discover_pdf_files()] == result.copied


def test_sync_copies_only_what_changed_and_removes_what_was_dropped(source, lib):
    library.sync(source, lib)
    (source / "nexora_internal/hr/Leave.pdf").write_bytes(b"%PDF leave v2")
    (source / "nexora_internal/sales/Returns.pdf").unlink()
    library.write_manifest(source)

    result = library.sync(source, lib)
    assert result.copied == ["nexora_internal/hr/Leave.pdf"]
    assert result.removed == ["nexora_internal/sales/Returns.pdf"]
    assert not (lib / "nexora_internal/sales").exists()  # empty folders go too

    again = library.sync(source, lib)
    assert again.copied == []
    assert again.removed == []
    assert again.unchanged == ["nexora_internal/hr/Leave.pdf"]


def test_a_failed_check_changes_nothing(source, lib):
    library.sync(source, lib)
    (source / "nexora_internal/hr/Leave.pdf").write_bytes(b"%PDF tampered")

    with pytest.raises(LibraryError, match="doesn't match its fingerprint"):
        library.sync(source, lib)
    assert (lib / "nexora_internal/hr/Leave.pdf").read_bytes() == b"%PDF leave v1"


def test_unlisted_files_are_never_copied(source, lib):
    pdf(source, "nexora_internal/hr/Secret_Draft.pdf")
    result = library.sync(source, lib)
    assert result.ignored == ["nexora_internal/hr/Secret_Draft.pdf"]
    assert not (lib / "nexora_internal/hr/Secret_Draft.pdf").exists()


def test_files_put_there_by_hand_are_kept_unless_replacing(source, lib):
    pdf(lib, "nexora_internal/finance/By_Hand.pdf")

    with pytest.raises(LibraryError, match="no sync put there"):
        library.sync(source, lib)
    assert (lib / "nexora_internal/finance/By_Hand.pdf").exists()
    assert not (lib / "nexora_internal/hr/Leave.pdf").exists()

    result = library.sync(source, lib, replace=True)
    assert result.removed == ["nexora_internal/finance/By_Hand.pdf"]
    assert not (lib / "nexora_internal/finance/By_Hand.pdf").exists()


@pytest.mark.parametrize(
    "name",
    ["../outside.pdf", "/abs/x.pdf", "a/./b.pdf", "a\\b.pdf", "notes.txt", ""],
)
def test_manifest_entries_cannot_escape_the_library(source, lib, name):
    manifest = json.loads((source / "manifest.json").read_text())
    manifest["documents"][name] = "0" * 64
    (source / "manifest.json").write_text(json.dumps(manifest))

    with pytest.raises(LibraryError, match=r"relative path to a \.pdf"):
        library.sync(source, lib)
    assert not lib.exists()


def test_a_bad_digest_is_refused(source, lib):
    manifest = json.loads((source / "manifest.json").read_text())
    manifest["documents"]["nexora_internal/hr/Leave.pdf"] = "ABC"
    (source / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(LibraryError, match="SHA-256"):
        library.sync(source, lib)


def test_source_and_library_must_be_separate(source):
    with pytest.raises(LibraryError, match="separate folders"):
        library.sync(source, source / "nexora_internal")


def test_a_source_without_manifest_says_how_to_make_one(tmp_path, lib):
    folder = tmp_path / "plain"
    pdf(folder, "a/b.pdf")
    with pytest.raises(LibraryError, match=r"app\.cli\.documents manifest"):
        library.sync(folder, lib)


def test_the_committed_samples_match_their_manifest():
    """The samples a fresh clone indexes are intact, one per access folder."""

    check = library.verify(SAMPLES)
    assert check.passed, check
    assert check.unlisted == []
    folders = {name.split("/")[1] for name in check.ok}
    assert folders == {
        "company",
        "employee_handbook",
        "hr",
        "it",
        "finance",
        "sales",
        "inventory",
        "procurement",
    }


def test_cli_sync_and_verify(source, lib, capsys):
    assert cli.main(["verify", str(source)]) == 0
    assert cli.main(["sync", "--from", str(source), "--no-index"]) == 0
    out = capsys.readouterr().out
    assert "Copied 2, unchanged 0, removed 0." in out

    (source / "nexora_internal/hr/Leave.pdf").write_bytes(b"%PDF tampered")
    assert cli.main(["verify", str(source)]) == 1
    assert cli.main(["sync", "--from", str(source), "--no-index"]) == 2
    assert "nothing was copied" in capsys.readouterr().err


def test_cli_syncs_the_samples(lib, capsys):
    assert cli.main(["sync", "--samples", "--no-index"]) == 0
    assert "Copied 8" in capsys.readouterr().out
    assert len(discover_pdf_files()) == 8
