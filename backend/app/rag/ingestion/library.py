"""The document library: provisioning the PDFs the indexer reads.

Company documents are never committed. They live in a folder outside
the repository (secure storage), next to a manifest of their SHA-256
fingerprints. `sync` copies them into the library only when every file
matches its fingerprint, so a damaged or tampered copy never reaches
the index, and removes documents the manifest no longer lists.

    <source>/manifest.json   {"version": 1, "documents": {"hr/x.pdf": "<sha256>"}}
    <library>/.nexora-library.json   what the last sync put there

The library remembers which files it copied. Files someone put there by
hand are never deleted unless the sync is told to replace the library
(`replace=True`), so a mistaken sync can't wipe documents it doesn't
own.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

MANIFEST_NAME = "manifest.json"
STATE_NAME = ".nexora-library.json"
MANIFEST_VERSION = 1


class LibraryError(ValueError):
    """The source or the library can't be used as asked. Nothing changed."""


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _pdfs(folder: Path) -> dict[str, Path]:
    """Relative POSIX path -> file, for every PDF under a folder."""

    return {
        path.relative_to(folder).as_posix(): path
        for path in sorted(folder.rglob("*"))
        if path.is_file() and path.suffix.lower() == ".pdf"
    }


def _check_entry(name: str, digest: object) -> None:
    """Refuse anything that could escape the library or isn't a PDF."""

    pure = PurePosixPath(name)
    if (
        not name
        or "\\" in name
        or pure.is_absolute()
        or any(part in ("", ".", "..") for part in name.split("/"))
        or pure.suffix.lower() != ".pdf"
    ):
        raise LibraryError(f"Manifest entry {name!r} must be a relative path to a .pdf file.")
    if (
        not isinstance(digest, str)
        or len(digest) != 64
        or not all(char in "0123456789abcdef" for char in digest)
    ):
        raise LibraryError(f"Manifest entry {name!r} needs a lowercase SHA-256 hex digest.")


# --- Manifest ---------------------------------------------------------------


def build_manifest(folder: Path) -> dict:
    """The manifest for every PDF under a folder, as it is now."""

    folder = folder.resolve()
    if not folder.is_dir():
        raise LibraryError(f"Not a folder: {folder}")
    documents = {name: sha256_of(path) for name, path in _pdfs(folder).items()}
    if not documents:
        raise LibraryError(f"No PDF files in {folder}")
    return {"version": MANIFEST_VERSION, "documents": documents}


def write_manifest(folder: Path) -> dict:
    manifest = build_manifest(folder)
    (folder / MANIFEST_NAME).write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
    )
    return manifest


def read_manifest(folder: Path) -> dict[str, str]:
    """The documents a source folder's manifest lists, validated."""

    path = folder / MANIFEST_NAME
    if not path.is_file():
        raise LibraryError(
            f"{path} is missing. Create it on the trusted side with "
            "`python -m app.cli.documents manifest <folder>`."
        )
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise LibraryError(f"{path} isn't valid JSON: {error}") from error
    if not isinstance(data, dict) or data.get("version") != MANIFEST_VERSION:
        raise LibraryError(f'{path} must have "version": {MANIFEST_VERSION}.')
    documents = data.get("documents")
    if not isinstance(documents, dict) or not documents:
        raise LibraryError(f"{path} lists no documents.")
    for name, digest in documents.items():
        _check_entry(name, digest)
    return dict(documents)


# --- Verify -----------------------------------------------------------------


@dataclass
class Verification:
    ok: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    mismatched: list[str] = field(default_factory=list)
    # PDFs in the folder that the manifest doesn't list: never copied.
    unlisted: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.missing and not self.mismatched


def verify(source: Path) -> Verification:
    source = source.resolve()
    expected = read_manifest(source)
    present = _pdfs(source)
    result = Verification()
    for name, digest in sorted(expected.items()):
        path = present.get(name)
        if path is None:
            result.missing.append(name)
        elif sha256_of(path) != digest:
            result.mismatched.append(name)
        else:
            result.ok.append(name)
    result.unlisted = sorted(set(present) - set(expected))
    return result


# --- Sync -------------------------------------------------------------------


@dataclass
class SyncResult:
    copied: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    ignored: list[str] = field(default_factory=list)


def read_state(library: Path) -> dict:
    path = library / STATE_NAME
    if not path.is_file():
        return {"source": None, "documents": {}}
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise LibraryError(
            f"{path} is damaged ({error}). Sync with replace to rebuild it."
        ) from error
    state.setdefault("documents", {})
    return state


def sync(source: Path, library: Path, *, replace: bool = False) -> SyncResult:
    """Make the library hold exactly the source's verified documents.

    All-or-nothing on the checks: any missing or mismatched file, or
    unmanaged files in the way (without `replace`), and nothing is
    copied or removed.
    """

    source = source.resolve()
    library = library.resolve()
    if source == library or library in source.parents or source in library.parents:
        raise LibraryError("The source folder and the library must be separate folders.")

    check = verify(source)
    if not check.passed:
        problems = [f"missing: {name}" for name in check.missing] + [
            f"doesn't match its fingerprint: {name}" for name in check.mismatched
        ]
        raise LibraryError(
            "The source failed its manifest check, so nothing was copied:\n  "
            + "\n  ".join(problems)
        )

    expected = read_manifest(source)
    library.mkdir(parents=True, exist_ok=True)
    state = read_state(library)
    tracked: dict[str, str] = state["documents"]
    present = _pdfs(library)

    unmanaged = sorted(name for name in present if name not in tracked and name not in expected)
    if unmanaged and not replace:
        raise LibraryError(
            f"The library holds {len(unmanaged)} PDF(s) that no sync put there "
            f"(for example {unmanaged[0]}). Move them to your secure folder, or sync "
            "with replace to make this source the library's only content."
        )

    result = SyncResult(ignored=check.unlisted)

    for name, digest in sorted(expected.items()):
        target = library / name
        if target.is_file() and sha256_of(target) == digest:
            result.unchanged.append(name)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_name(target.name + ".partial")
        shutil.copyfile(source / name, partial)
        if sha256_of(partial) != digest:
            partial.unlink(missing_ok=True)
            raise LibraryError(f"{name} changed while it was being copied. Run the sync again.")
        os.replace(partial, target)
        result.copied.append(name)

    stale = set(tracked) | (set(unmanaged) if replace else set())
    for name in sorted(stale - set(expected)):
        path = library / name
        if path.is_file():
            path.unlink()
            result.removed.append(name)
    _remove_empty_folders(library)

    (library / STATE_NAME).write_text(
        json.dumps(
            {
                "source": str(source),
                "synced_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "documents": expected,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return result


def _remove_empty_folders(library: Path) -> None:
    for folder in sorted((p for p in library.rglob("*") if p.is_dir()), reverse=True):
        if not any(folder.iterdir()):
            folder.rmdir()
