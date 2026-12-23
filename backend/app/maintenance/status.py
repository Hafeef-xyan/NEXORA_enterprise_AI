"""What the maintenance jobs last did, kept in BACKUP_DIR/status.json so
it survives a restart, and served to Prometheus from its own registry
(the maintenance process is not the API).
"""

from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any

from prometheus_client import CollectorRegistry, Counter, Gauge

from app.core.config import settings

JOBS = ("backup", "cleanup", "restore_drill")

registry = CollectorRegistry()

LAST_SUCCESS = Gauge(
    "nexora_maintenance_last_success_timestamp_seconds",
    "When each maintenance job last succeeded (0: never).",
    ["task"],
    registry=registry,
)
LAST_FAILURE = Gauge(
    "nexora_maintenance_last_failure_timestamp_seconds",
    "When each maintenance job last failed (0: never).",
    ["task"],
    registry=registry,
)
LAST_DURATION = Gauge(
    "nexora_maintenance_last_duration_seconds",
    "How long each maintenance job's last run took.",
    ["task"],
    registry=registry,
)
BACKUP_SIZE = Gauge(
    "nexora_backup_size_bytes",
    "Size of the newest backup, by part.",
    ["part"],
    registry=registry,
)
BACKUPS_KEPT = Gauge(
    "nexora_backups_kept",
    "Backups in BACKUP_DIR.",
    registry=registry,
)
RETENTION_DELETED = Counter(
    "nexora_retention_deleted",
    "Records deleted by the retention cleanup, by kind.",
    ["kind"],
    registry=registry,
)


def status_path() -> Path:
    return Path(settings.BACKUP_DIR) / "status.json"


def read_status() -> dict[str, dict[str, Any]]:
    try:
        data = json.loads(status_path().read_text(encoding="utf-8"))
    except FileNotFoundError, json.JSONDecodeError:
        data = {}
    return {job: dict(data.get(job) or {}) for job in JOBS}


def _write_status(status: dict[str, dict[str, Any]]) -> None:
    path = status_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    # Atomic: a crash mid-write never leaves half a file.
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".status-")
    with os.fdopen(handle, "w", encoding="utf-8") as file:
        json.dump(status, file, indent=2)
    os.replace(temporary, path)


def record(job: str, ok: bool, started: float, **details: Any) -> None:
    """Save and publish the outcome of one run of a job."""

    now = time.time()
    status = read_status()
    entry = status[job]
    entry["last_attempt"] = now
    entry["last_duration"] = round(now - started, 3)
    entry[("last_success" if ok else "last_failure")] = now
    if ok:
        entry.pop("last_error", None)
    entry.update(details)
    _write_status(status)
    publish(status)


def publish(status: dict[str, dict[str, Any]] | None = None) -> None:
    """Set the gauges from the saved status (also at start-up)."""

    status = status or read_status()
    for job in JOBS:
        entry = status[job]
        LAST_SUCCESS.labels(job).set(entry.get("last_success", 0))
        LAST_FAILURE.labels(job).set(entry.get("last_failure", 0))
        LAST_DURATION.labels(job).set(entry.get("last_duration", 0))
    backup = status["backup"]
    for part in ("database", "uploads"):
        BACKUP_SIZE.labels(part).set(backup.get(f"{part}_bytes", 0))
    BACKUPS_KEPT.set(backup.get("kept", 0))
    for kind in (
        "audit_events",
        "auth_sessions",
        "auth_links",
        "feedback",
        "document_index_runs",
        "conversations",
        "langfuse_traces",
    ):
        RETENTION_DELETED.labels(kind)
