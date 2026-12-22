"""Provision company documents and keep the search index in step.

Run from the backend folder:

    python -m app.cli.documents manifest <folder>      # on the trusted side
    python -m app.cli.documents verify <folder>
    python -m app.cli.documents sync --from <folder>   # copy, then index
    python -m app.cli.documents sync --samples         # the fictional samples
    python -m app.cli.documents status

`sync` copies only files that match the manifest, removes documents the
manifest dropped, and re-indexes only what changed (see
app/rag/ingestion/pipeline.py). Company documents stay outside the
repository; only the samples in knowledge_base/samples are committed.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from app.rag.ingestion.library import (
    MANIFEST_NAME,
    LibraryError,
    read_state,
    sync,
    verify,
    write_manifest,
)
from app.rag.ingestion.loader import PROJECT_ROOT, library_dir

SAMPLES = PROJECT_ROOT / "knowledge_base" / "samples"


def _list(title: str, names: list[str], limit: int = 10) -> None:
    if not names:
        return
    print(f"{title} ({len(names)}):")
    for name in names[:limit]:
        print(f"  {name}")
    if len(names) > limit:
        print(f"  ... and {len(names) - limit} more")


def cmd_manifest(args: argparse.Namespace) -> int:
    manifest = write_manifest(Path(args.folder))
    print(f"Wrote {Path(args.folder) / MANIFEST_NAME}: {len(manifest['documents'])} documents.")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    check = verify(Path(args.folder))
    _list("Missing", check.missing)
    _list("Don't match their fingerprint", check.mismatched)
    _list("Not in the manifest (never copied)", check.unlisted)
    if check.passed:
        print(f"OK: {len(check.ok)} documents match the manifest.")
        return 0
    print("FAILED: fix the files or rebuild the manifest on the trusted side.")
    return 1


def cmd_sync(args: argparse.Namespace) -> int:
    source = SAMPLES if args.samples else Path(args.source)
    library = library_dir()
    result = sync(source, library, replace=args.replace)
    print(f"Library: {library}")
    print(
        f"Copied {len(result.copied)}, unchanged {len(result.unchanged)}, "
        f"removed {len(result.removed)}."
    )
    _list("Copied", result.copied)
    _list("Removed", result.removed)
    _list("Ignored: not in the manifest", result.ignored)

    if args.no_index:
        print("Index not updated (--no-index). Run without it, or the ingestion pipeline.")
        return 0

    # Imported here: indexing loads the embedding model, which manifest
    # and verify never need.
    # The run and a retrieval check after it are recorded (runs.py).
    from app.rag.ingestion.runs import index_and_record

    indexed = index_and_record()
    print(
        f"Index: added {len(indexed.added)}, updated {len(indexed.updated)}, "
        f"unchanged {len(indexed.unchanged)}, removed {len(indexed.removed)}, "
        f"failed {len(indexed.failed)}."
    )
    _list("Failed to index", indexed.failed)
    return 1 if indexed.failed else 0


def cmd_status(args: argparse.Namespace) -> int:
    library = library_dir()
    print(f"Library: {library}")
    if not library.exists():
        print("It doesn't exist yet. Run: python -m app.cli.documents sync --from <folder>")
        return 1
    state = read_state(library)
    present = sorted(
        path.relative_to(library).as_posix()
        for path in library.rglob("*")
        if path.is_file() and path.suffix.lower() == ".pdf"
    )
    print(f"Documents: {len(present)}")
    if state.get("source"):
        print(f"Last synced from {state['source']} at {state.get('synced_at', '?')}")
    else:
        print("Never synced: these files were put here by hand.")

    try:
        from app.rag.ingestion.pipeline import _stored_fingerprints

        indexed = set(_stored_fingerprints())
    except Exception as error:  # database down, or no index yet
        print(f"Index: can't read it ({type(error).__name__}).")
        return 0
    print(f"Indexed: {len(indexed)}")
    _list("In the library, not indexed", sorted(set(present) - indexed))
    _list("Indexed, no longer in the library", sorted(indexed - set(present)))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="documents", description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)

    manifest = commands.add_parser("manifest", help="Write manifest.json for a folder of PDFs.")
    manifest.add_argument("folder")
    manifest.set_defaults(run=cmd_manifest)

    check = commands.add_parser("verify", help="Check a folder against its manifest.")
    check.add_argument("folder")
    check.set_defaults(run=cmd_verify)

    copy = commands.add_parser("sync", help="Copy verified documents in, then update the index.")
    source = copy.add_mutually_exclusive_group(required=True)
    source.add_argument("--from", dest="source", help="Folder with the PDFs and manifest.json.")
    source.add_argument("--samples", action="store_true", help="Use knowledge_base/samples.")
    copy.add_argument(
        "--replace",
        action="store_true",
        help="Also remove library PDFs that no sync put there.",
    )
    copy.add_argument("--no-index", action="store_true", help="Copy only; don't update the index.")
    copy.set_defaults(run=cmd_sync)

    status = commands.add_parser("status", help="What the library and the index hold.")
    status.set_defaults(run=cmd_status)

    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except LibraryError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
