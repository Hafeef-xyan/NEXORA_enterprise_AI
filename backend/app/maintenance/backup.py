"""Backups of the database and the uploaded documents, and a restore drill
that proves they can be restored.

A backup is three files in BACKUP_DIR, named by when it was taken:

    nexora-20261223T020000Z.dump     the database (pg_dump, custom format)
    nexora-20261223T020000Z.tar.gz   the uploaded documents
    nexora-20261223T020000Z.json     the manifest: checksums, row counts

The row counts are taken in the same database snapshot pg_dump copies
(an exported snapshot), so the restore drill can check every table came
back whole. Company documents in the library are not copied: they come
from their own folder (NEXORA_DOCUMENTS_DIR), which you keep.

Backups stay on this machine until you copy them elsewhere: see
"Backups" in monitoring/RUNBOOK.md.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import subprocess
import tarfile
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psycopg
from psycopg import sql
from sqlalchemy.engine import make_url

from app.core.config import settings

logger = logging.getLogger(__name__)

UPLOADS_PATH = Path(__file__).resolve().parents[3] / "knowledge_base" / "uploads"
DRILL_DATABASE = "nexora_restore_drill"
PREFIX = "nexora-"


class BackupError(RuntimeError):
    pass


@dataclass(frozen=True)
class Database:
    host: str
    port: int
    user: str
    password: str
    name: str

    @classmethod
    def from_settings(cls) -> Database:
        url = make_url(settings.DATABASE_URL)
        return cls(
            host=url.host or "localhost",
            port=url.port or 5432,
            user=url.username or "",
            password=url.password or "",
            name=url.database or "",
        )

    def env(self) -> dict[str, str]:
        """libpq settings for pg_dump and pg_restore. The password goes in
        the environment, never on the command line (visible to `ps`)."""

        return {
            **os.environ,
            "PGHOST": self.host,
            "PGPORT": str(self.port),
            "PGUSER": self.user,
            "PGPASSWORD": self.password,
        }

    def connect(self, name: str | None = None, autocommit: bool = False) -> psycopg.Connection[Any]:
        return psycopg.connect(
            host=self.host,
            port=self.port,
            user=self.user,
            password=self.password,
            dbname=name or self.name,
            autocommit=autocommit,
            application_name="nexora-maintenance",
        )


def _run(command: list[str], env: dict[str, str]) -> None:
    done = subprocess.run(command, env=env, capture_output=True, text=True, check=False)  # noqa: S603
    if done.returncode != 0:
        # pg_dump/pg_restore name the object that failed; never the password.
        raise BackupError(f"{command[0]} failed: {done.stderr.strip()[-2000:]}")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _scalar(connection: psycopg.Connection[Any], query: Any) -> Any:
    """The first column of a query that always returns one row."""
    row = connection.execute(query).fetchone()
    if row is None:
        raise BackupError(f"The database returned no row for: {query}")
    return row[0]


def _tables(connection: psycopg.Connection[Any]) -> list[str]:
    rows = connection.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename"
    ).fetchall()
    return [row[0] for row in rows]


def _row_counts(connection: psycopg.Connection[Any]) -> dict[str, int]:
    counts = {}
    for table in _tables(connection):
        query = sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(table))
        counts[table] = int(_scalar(connection, query))
    return counts


def _alembic_version(connection: psycopg.Connection[Any]) -> str | None:
    try:
        row = connection.execute("SELECT version_num FROM alembic_version").fetchone()
    except psycopg.errors.UndefinedTable:
        return None
    return row[0] if row else None


def _archive_uploads(target: Path) -> dict[str, int]:
    files = [p for p in UPLOADS_PATH.rglob("*") if p.is_file()] if UPLOADS_PATH.exists() else []
    with tarfile.open(target, "w:gz") as archive:
        for path in files:
            archive.add(path, arcname=str(path.relative_to(UPLOADS_PATH)))
    return {"files": len(files), "bytes": sum(p.stat().st_size for p in files)}


def backups(directory: Path | None = None) -> list[Path]:
    """Manifests of the complete backups, newest first."""

    directory = directory or Path(settings.BACKUP_DIR)
    return sorted(directory.glob(f"{PREFIX}*.json"), reverse=True)


def prune(keep: int, directory: Path | None = None) -> int:
    """Remove all but the newest `keep` backups. Returns how many are left."""

    manifests = backups(directory)
    for manifest in manifests[keep:]:
        stem = manifest.name.removesuffix(".json")
        for suffix in (".dump", ".tar.gz", ".json"):
            (manifest.parent / f"{stem}{suffix}").unlink(missing_ok=True)
    return min(len(manifests), keep)


def run_backup(now: datetime | None = None) -> dict[str, Any]:
    """Take one backup. Returns its manifest."""

    now = now or datetime.now(UTC)
    directory = Path(settings.BACKUP_DIR)
    directory.mkdir(parents=True, exist_ok=True)
    stem = f"{PREFIX}{now.strftime('%Y%m%dT%H%M%SZ')}"
    dump = directory / f"{stem}.dump"
    uploads = directory / f"{stem}.tar.gz"
    # Written under temporary names, renamed when complete: a backup that
    # failed halfway is never mistaken for a good one.
    partial_dump = directory / f".{stem}.dump.partial"
    partial_uploads = directory / f".{stem}.tar.gz.partial"
    database = Database.from_settings()

    try:
        with database.connect() as connection:
            # One snapshot for the counts and for pg_dump.
            connection.execute("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
            snapshot = _scalar(connection, "SELECT pg_export_snapshot()")
            counts = _row_counts(connection)
            revision = _alembic_version(connection)
            _run(
                [
                    "pg_dump",
                    "--format=custom",
                    "--no-owner",
                    "--no-privileges",
                    f"--snapshot={snapshot}",
                    f"--file={partial_dump}",
                    database.name,
                ],
                database.env(),
            )
            connection.rollback()
        uploaded = _archive_uploads(partial_uploads)
        partial_dump.replace(dump)
        partial_uploads.replace(uploads)
    except BaseException:
        partial_dump.unlink(missing_ok=True)
        partial_uploads.unlink(missing_ok=True)
        raise

    manifest: dict[str, Any] = {
        "created_at": now.isoformat(),
        "app_version": settings.APP_VERSION,
        "alembic_version": revision,
        "database": {"file": dump.name, "bytes": dump.stat().st_size, "sha256": sha256(dump)},
        "uploads": {
            "file": uploads.name,
            "bytes": uploads.stat().st_size,
            "sha256": sha256(uploads),
            **{f"source_{key}": value for key, value in uploaded.items()},
        },
        "row_counts": counts,
    }
    (directory / f"{stem}.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    manifest["kept"] = prune(settings.BACKUP_KEEP, directory)
    logger.info("Backup %s: %d tables, %d bytes", stem, len(counts), manifest["database"]["bytes"])
    return manifest


def _verify_files(manifest_path: Path, manifest: dict[str, Any]) -> tuple[Path, Path]:
    dump = manifest_path.parent / manifest["database"]["file"]
    uploads = manifest_path.parent / manifest["uploads"]["file"]
    for path, part in ((dump, "database"), (uploads, "uploads")):
        if not path.exists():
            raise BackupError(f"{path.name} is missing")
        if sha256(path) != manifest[part]["sha256"]:
            raise BackupError(f"{path.name} does not match its checksum: the file is damaged")
    return dump, uploads


def restore_drill(manifest_path: Path | None = None) -> dict[str, Any]:
    """Restore a backup (the newest by default) into a scratch database
    and a scratch folder, and check it came back whole: every table with
    the row count it had, the same migration, every uploaded file. The
    scratch copies are removed afterwards; the live data is not touched."""

    if manifest_path is None:
        found = backups()
        if not found:
            raise BackupError("No backup to restore")
        manifest_path = found[0]
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    dump, uploads = _verify_files(manifest_path, manifest)
    database = Database.from_settings()
    drill = sql.Identifier(DRILL_DATABASE)

    with database.connect(autocommit=True) as admin:
        admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(drill))
        admin.execute(sql.SQL("CREATE DATABASE {}").format(drill))
    try:
        _run(
            [
                "pg_restore",
                "--no-owner",
                "--no-privileges",
                "--exit-on-error",
                f"--dbname={DRILL_DATABASE}",
                str(dump),
            ],
            database.env(),
        )
        with database.connect(DRILL_DATABASE) as restored:
            counts = _row_counts(restored)
            revision = _alembic_version(restored)
    finally:
        with database.connect(autocommit=True) as admin:
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(drill))

    problems = []
    if revision != manifest["alembic_version"]:
        problems.append(f"migration {revision} instead of {manifest['alembic_version']}")
    for table, expected in manifest["row_counts"].items():
        if counts.get(table) != expected:
            problems.append(f"{table}: {counts.get(table)} rows instead of {expected}")

    with tempfile.TemporaryDirectory() as scratch, tarfile.open(uploads) as archive:
        archive.extractall(scratch, filter="data")
        restored_files = [p for p in Path(scratch).rglob("*") if p.is_file()]
        restored_bytes = sum(p.stat().st_size for p in restored_files)
    if len(restored_files) != manifest["uploads"]["source_files"]:
        problems.append(
            f"{len(restored_files)} uploaded files instead of {manifest['uploads']['source_files']}"
        )
    if restored_bytes != manifest["uploads"]["source_bytes"]:
        problems.append("uploaded files differ in size from the originals")

    if problems:
        raise BackupError("Restore drill failed: " + "; ".join(problems[:10]))
    return {
        "backup": manifest_path.name.removesuffix(".json"),
        "tables": len(counts),
        "rows": sum(counts.values()),
        "uploaded_files": len(restored_files),
    }


def restore(manifest_path: Path) -> None:
    """Restore a backup over the live database and uploads folder. Stop
    the API first (monitoring/RUNBOOK.md, "Restore from a backup")."""

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    dump, uploads = _verify_files(manifest_path, manifest)
    database = Database.from_settings()
    _run(
        [
            "pg_restore",
            "--clean",
            "--if-exists",
            "--no-owner",
            "--no-privileges",
            "--exit-on-error",
            "--single-transaction",
            f"--dbname={database.name}",
            str(dump),
        ],
        database.env(),
    )
    UPLOADS_PATH.mkdir(parents=True, exist_ok=True)
    for child in UPLOADS_PATH.iterdir():
        if child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()
    with tarfile.open(uploads) as archive:
        archive.extractall(UPLOADS_PATH, filter="data")
