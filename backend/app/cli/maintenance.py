"""Backups, restore drills and the retention cleanup.

Run from the backend folder (or in the maintenance container):

    python -m app.cli.maintenance serve            # the scheduler (compose runs it)
    python -m app.cli.maintenance backup
    python -m app.cli.maintenance restore-drill [--backup NAME]
    python -m app.cli.maintenance cleanup [--dry-run]
    python -m app.cli.maintenance status
    python -m app.cli.maintenance restore --backup NAME --yes

`serve` takes a backup every BACKUP_INTERVAL_HOURS, runs the cleanup on
the same schedule, tests a restore every RESTORE_DRILL_INTERVAL_DAYS,
and serves the outcomes on MAINTENANCE_METRICS_PORT for Prometheus.
"""

from __future__ import annotations

import argparse
import json
import logging
import signal
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.maintenance import status as job_status
from app.maintenance.backup import BackupError, backups, restore, restore_drill, run_backup
from app.maintenance.retention import CleanupError, run_cleanup

logger = logging.getLogger("nexora.maintenance")

# A failed job is tried again after this long, not on every tick.
RETRY_SECONDS = 3600
TICK_SECONDS = 60


def _backup_job() -> dict[str, Any]:
    manifest = run_backup()
    return {
        "name": manifest["database"]["file"].removesuffix(".dump"),
        "database_bytes": manifest["database"]["bytes"],
        "uploads_bytes": manifest["uploads"]["bytes"],
        "kept": manifest["kept"],
    }


def _cleanup_job() -> dict[str, Any]:
    try:
        result = run_cleanup()
    except CleanupError as exc:
        _count_deleted(exc.result.deleted)
        raise
    _count_deleted(result.deleted)
    return {"deleted": result.deleted}


def _count_deleted(deleted: dict[str, int]) -> None:
    for kind, count in deleted.items():
        job_status.RETENTION_DELETED.labels(kind).inc(count)


def _drill_job() -> dict[str, Any]:
    return {"result": restore_drill()}


JOBS: dict[str, tuple[Callable[[], dict[str, Any]], Callable[[], float]]] = {
    "backup": (_backup_job, lambda: settings.BACKUP_INTERVAL_HOURS * 3600),
    "cleanup": (_cleanup_job, lambda: settings.BACKUP_INTERVAL_HOURS * 3600),
    "restore_drill": (_drill_job, lambda: settings.RESTORE_DRILL_INTERVAL_DAYS * 86400),
}


def run_job(job: str) -> bool:
    """Run one job and record its outcome. True when it succeeded."""

    action, _ = JOBS[job]
    started = time.time()
    try:
        details = action()
    except Exception as exc:
        logger.exception("Maintenance job %s failed", job)
        job_status.record(job, ok=False, started=started, last_error=str(exc)[:500])
        return False
    logger.info("Maintenance job %s done: %s", job, json.dumps(details, default=str))
    job_status.record(job, ok=True, started=started, **details)
    return True


def due(job: str, entry: dict[str, Any], now: float) -> bool:
    _, interval = JOBS[job]
    if now - entry.get("last_success", 0) < interval():
        return False
    # Failed recently: wait before trying again.
    return now - entry.get("last_failure", 0) >= min(RETRY_SECONDS, interval())


def tick(now: float | None = None) -> list[str]:
    """Run whatever is due, in order. Returns the jobs that ran."""

    now = now or time.time()
    ran = []
    for job in ("backup", "cleanup", "restore_drill"):
        entry = job_status.read_status()[job]
        if job == "restore_drill" and not backups():
            continue
        if due(job, entry, now):
            run_job(job)
            ran.append(job)
    return ran


def cmd_serve(_: argparse.Namespace) -> int:
    from prometheus_client import start_http_server

    job_status.publish()
    start_http_server(settings.MAINTENANCE_METRICS_PORT, registry=job_status.registry)
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    logger.info(
        "Maintenance scheduler: backups every %sh, restore drill every %sd, metrics on :%d",
        settings.BACKUP_INTERVAL_HOURS,
        settings.RESTORE_DRILL_INTERVAL_DAYS,
        settings.MAINTENANCE_METRICS_PORT,
    )
    while not stop.is_set():
        tick()
        # Also what was run by hand (`docker compose exec maintenance
        # python -m app.cli.maintenance ...`): it writes the same file.
        job_status.publish()
        stop.wait(TICK_SECONDS)
    return 0


def _report(job: str) -> int:
    ok = run_job(job)
    entry = job_status.read_status()[job]
    details = {k: v for k, v in entry.items() if not k.startswith("last_") or k == "last_error"}
    print(json.dumps({"job": job, "ok": ok, **details}, indent=2, default=str))
    return 0 if ok else 1


def cmd_backup(_: argparse.Namespace) -> int:
    return _report("backup")


def _manifest(name: str | None) -> Path | None:
    if not name:
        return None
    path = Path(settings.BACKUP_DIR) / f"{name.removesuffix('.json')}.json"
    if not path.exists():
        raise SystemExit(f"No backup named {name} in {settings.BACKUP_DIR}")
    return path


def cmd_restore_drill(args: argparse.Namespace) -> int:
    if args.backup:
        started = time.time()
        try:
            result = restore_drill(_manifest(args.backup))
        except BackupError as exc:
            job_status.record("restore_drill", ok=False, started=started, last_error=str(exc))
            print(f"FAILED: {exc}")
            return 1
        job_status.record("restore_drill", ok=True, started=started, result=result)
        print(json.dumps(result, indent=2))
        return 0
    return _report("restore_drill")


def cmd_cleanup(args: argparse.Namespace) -> int:
    if not args.dry_run:
        return _report("cleanup")
    result = run_cleanup(dry_run=True)
    print("Would delete:")
    for kind, count in result.deleted.items():
        print(f"  {kind}: {count}")
    return 0


def cmd_status(_: argparse.Namespace) -> int:
    status = job_status.read_status()
    now = time.time()
    for job, entry in status.items():
        success = entry.get("last_success")
        age = f"{(now - success) / 3600:.1f} h ago" if success else "never"
        failed = " (last attempt FAILED)" if entry.get("last_failure", 0) > (success or 0) else ""
        print(f"{job:14} last success {age}{failed}")
    found = backups()
    print(
        f"\n{len(found)} backups in {settings.BACKUP_DIR}"
        + (f", newest {found[0].stem}" if found else "")
    )
    return 0


def cmd_restore(args: argparse.Namespace) -> int:
    manifest = _manifest(args.backup)
    if manifest is None:
        raise SystemExit("Name the backup to restore: --backup nexora-YYYYMMDDTHHMMSSZ")
    if not args.yes:
        print(
            "This replaces the live database and uploaded documents with the backup "
            f"{manifest.stem}. Stop the API first, then run again with --yes."
        )
        return 2
    restore(manifest)
    print(f"Restored {manifest.stem}. Run `alembic upgrade head`, then start the API.")
    return 0


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    parser = argparse.ArgumentParser(
        prog="python -m app.cli.maintenance", description=__doc__.split("\n\n")[0]
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("serve", help="run the scheduler and serve metrics").set_defaults(func=cmd_serve)
    sub.add_parser("backup", help="take a backup now").set_defaults(func=cmd_backup)
    drill = sub.add_parser("restore-drill", help="test-restore a backup into a scratch database")
    drill.add_argument("--backup", help="backup name (default: the newest)")
    drill.set_defaults(func=cmd_restore_drill)
    cleanup = sub.add_parser("cleanup", help="delete records past their retention")
    cleanup.add_argument("--dry-run", action="store_true", help="count, delete nothing")
    cleanup.set_defaults(func=cmd_cleanup)
    sub.add_parser("status", help="when each job last ran").set_defaults(func=cmd_status)
    restore_parser = sub.add_parser("restore", help="restore a backup over the live data")
    restore_parser.add_argument("--backup", required=True)
    restore_parser.add_argument("--yes", action="store_true")
    restore_parser.set_defaults(func=cmd_restore)
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
