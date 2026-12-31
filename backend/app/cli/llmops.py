"""LLMOps commands: versions, the eval release gate, feedback to eval cases.

Run from the backend folder:

    python -m app.cli.llmops versions
    python -m app.cli.llmops evals [--push] [--judge]
    python -m app.cli.llmops gate --routing r.json --retrieval t.json --rag a.json
    python -m app.cli.llmops export-feedback [--since 2026-12-01] [--push]

versions         the prompt hashes and serving models (with Ollama digests)
                 the API records on every answer; paste "pin" into
                 OLLAMA_MODEL_DIGESTS to pin the models.
evals            runs the routing, retrieval and RAG evals, writes their
                 reports to evaluation/reports/ (git-ignored: they quote
                 the documents), then runs the gate on them.
gate             checks eval reports against evaluation/release_gate.json.
                 Exits 1 when a metric misses its threshold, or when a
                 report measured other prompts or models than the ones
                 about to ship. --push records the result in Langfuse.
export-feedback  writes thumbs-down answers as eval-case candidates
                 (evaluation/candidates/, git-ignored: they hold real
                 questions). A person writes the expected answer before a
                 case joins a dataset. --push also adds them to the
                 Langfuse dataset "nexora-feedback".
"""

import argparse
import json
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from app.core.tracing import mask_contact_details

BACKEND_DIR = Path(__file__).resolve().parents[2]
GATE_FILE = BACKEND_DIR / "evaluation" / "release_gate.json"
CANDIDATES_DIR = BACKEND_DIR / "evaluation" / "candidates"
# Full eval reports quote the company documents: git-ignored.
REPORTS_DIR = BACKEND_DIR / "evaluation" / "reports"
FEEDBACK_DATASET = "nexora-feedback"


# --- versions ---------------------------------------------------------------


def cmd_versions(_: argparse.Namespace) -> int:
    from app.llm.versions import current_versions, prompt_versions, serving_models

    record = current_versions()
    pin = {
        model: version.split("@", 1)[1]
        for model, version in zip(serving_models().values(), record["models"].values(), strict=True)
        if "@" in version
    }
    print(
        json.dumps(
            {"prompts": prompt_versions(), "models": record["models"], "pin": pin},
            indent=2,
        )
    )
    return 0


# --- gate -------------------------------------------------------------------


def metric_value(summary: dict[str, Any], name: str) -> float | None:
    """A summary metric as a number; "9/10" counts become 0.9."""

    value = summary.get(name)
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str) and "/" in value:
        done, total = value.split("/", 1)
        try:
            return int(done) / int(total) if int(total) else 1.0
        except ValueError:
            return None
    return None


def check_report(
    suite: str,
    report: dict[str, Any],
    thresholds: dict[str, dict[str, float]],
    expected_versions: dict[str, Any] | None,
) -> tuple[list[str], list[str]]:
    """One report against its thresholds: (passed lines, failures)."""

    passed: list[str] = []
    failures: list[str] = []
    summary = report.get("summary") or {}

    for name, limits in thresholds.items():
        value = metric_value(summary, name)
        if value is None:
            failures.append(f"{suite}: {name} is missing from the report")
            continue
        if "min" in limits and value < limits["min"]:
            failures.append(f"{suite}: {name} {value:.3f} is below {limits['min']}")
        elif "max" in limits and value > limits["max"]:
            failures.append(f"{suite}: {name} {value:g} is above {limits['max']}")
        else:
            passed.append(f"{suite}: {name} {value:g}")

    if expected_versions is not None:
        failures.extend(version_mismatches(suite, report.get("versions"), expected_versions))
    return passed, failures


def version_mismatches(
    suite: str, measured: dict[str, Any] | None, expected: dict[str, Any]
) -> list[str]:
    """Why a report does not speak for the versions about to ship."""

    if not measured:
        return [f"{suite}: the report records no versions; re-run the evaluator"]

    problems = []
    if measured.get("prompts") != expected["prompts"]:
        problems.append(
            f"{suite}: measured prompt set {measured.get('prompts')}, "
            f"current is {expected['prompts']}; re-run the evaluator"
        )
    measured_models = measured.get("models") or {}
    for role, model in expected["models"].items():
        if measured_models.get(role) != model:
            problems.append(
                f"{suite}: measured {role} model {measured_models.get(role)}, "
                f"current is {model}; re-run the evaluator"
            )
    for part in ("search", "settings"):
        if part in expected and measured.get(part) != expected[part]:
            problems.append(
                f"{suite}: measured {part} {measured.get(part)}, "
                f"current is {expected[part]}; re-run the evaluator"
            )
    return problems


SUITES = ("routing", "retrieval", "rag")


def run_gate(
    reports: dict[str, dict[str, Any] | None],
    thresholds: dict[str, dict[str, dict[str, float]]],
    expected: dict[str, Any] | None,
    summary_out: Path | None = None,
    push: bool = False,
) -> int:
    """Check the reports, print the result, optionally record it. Returns
    the exit code: 0 passed, 1 failed."""

    passed: list[str] = []
    failures: list[str] = []
    summaries: dict[str, Any] = {}
    for suite in SUITES:
        report = reports.get(suite)
        if report is None:
            # Every suite with thresholds must have been run.
            if suite in thresholds:
                failures.append(f"{suite}: no report given")
            continue
        summaries[suite] = {"summary": report.get("summary"), "versions": report.get("versions")}
        ok, failed = check_report(suite, report, thresholds.get(suite, {}), expected)
        passed += ok
        failures += failed

    for line in passed:
        print(f"PASS {line}")
    for line in failures:
        print(f"FAIL {line}")
    print("Release gate: " + ("FAILED" if failures else "passed"))

    if summary_out:
        # Metrics and versions only: the full reports quote documents.
        summary_out.write_text(
            json.dumps({"passed": not failures, "failures": failures, **summaries}, indent=2),
            encoding="utf-8",
        )

    if push:
        _push_gate_result(summaries, not failures, expected)
    return 1 if failures else 0


def _read_report(path: Path | None) -> dict[str, Any] | None:
    return json.loads(path.read_text(encoding="utf-8")) if path else None


def _expected_versions(skip: bool) -> dict[str, Any] | None:
    if skip:
        return None
    from app.llm.versions import current_versions

    return current_versions()


def cmd_gate(args: argparse.Namespace) -> int:
    reports = {
        "routing": _read_report(args.routing),
        "retrieval": _read_report(args.retrieval),
        "rag": _read_report(args.rag),
    }
    if not any(reports.values()):
        print("Give the eval reports: --routing, --retrieval and --rag", file=sys.stderr)
        return 2

    return run_gate(
        reports,
        json.loads(args.thresholds.read_text(encoding="utf-8")),
        _expected_versions(args.skip_version_check),
        args.summary_out,
        args.push,
    )


def run_suites(judge: bool) -> dict[str, dict[str, Any]]:
    """Run the routing, retrieval and RAG evals, in that order."""

    import asyncio

    from app.agents import routing_evaluator
    from app.rag.evaluation import rag_evaluator, retrieval_evaluator

    print("Routing eval ...", flush=True)
    routing = asyncio.run(routing_evaluator.evaluate(routing_evaluator.DEFAULT_DATASET))
    print("Retrieval eval ...", flush=True)
    retrieval = retrieval_evaluator.evaluate()
    print("Document answers eval ...", flush=True)
    rag = rag_evaluator.evaluate(rag_evaluator.DEFAULT_DATASET, False, 5, judge=judge)
    return {"routing": routing, "retrieval": retrieval, "rag": rag}


def cmd_evals(args: argparse.Namespace) -> int:
    """Every eval, its report, and the release gate, in one command."""

    from app.llm.versions import current_versions

    results = run_suites(args.judge)
    versions = current_versions()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    for suite, report in results.items():
        report["versions"] = versions
        path = args.out_dir / f"{suite}.json"
        path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"{suite}: {json.dumps(report['summary'])}")
    print(f"Reports in {args.out_dir}")

    reports: dict[str, dict[str, Any] | None] = dict(results)
    return run_gate(
        reports,
        json.loads(args.thresholds.read_text(encoding="utf-8")),
        versions,
        args.out_dir / "summary.json",
        args.push,
    )


def _push_gate_result(
    summaries: dict[str, Any], passed: bool, versions: dict[str, Any] | None
) -> None:
    """Record the gate run in Langfuse: one trace with a score per metric,
    so runs can be compared across prompt and model versions."""

    from app.core.tracing import configure_tracing, flush_tracing, get_langfuse

    if not configure_tracing() or (client := get_langfuse()) is None:
        print("Langfuse is not configured (LANGFUSE_ENABLED and keys); not pushed")
        return

    trace_id = client.create_trace_id()
    with client.start_as_current_observation(
        trace_context={"trace_id": trace_id},
        name="release_gate",
        as_type="evaluator",
        metadata={
            "prompt_set": (versions or {}).get("prompts"),
            "models": ",".join(sorted(set(((versions or {}).get("models") or {}).values()))),
            "passed": str(passed).lower(),
        },
    ):
        pass
    client.create_score(name="release_gate", value=1.0 if passed else 0.0, trace_id=trace_id)
    for suite, entry in summaries.items():
        for name in entry.get("summary") or {}:
            value = metric_value(entry["summary"], name)
            if value is not None:
                client.create_score(name=f"{suite}.{name}", value=value, trace_id=trace_id)
    flush_tracing()
    print(f"Pushed to Langfuse: {client.get_trace_url(trace_id=trace_id)}")


# --- export-feedback --------------------------------------------------------


def feedback_candidates(since: datetime | None) -> list[dict[str, Any]]:
    """Thumbs-down answers, with how each was produced, as eval-case drafts."""

    from sqlalchemy import select

    from app.database.connection import SessionLocal
    from app.database.models import AnswerDetails, ChatFeedback

    query = (
        select(ChatFeedback, AnswerDetails)
        .outerjoin(AnswerDetails, AnswerDetails.message_id == ChatFeedback.message_id)
        .where(ChatFeedback.rating < 0)
        .order_by(ChatFeedback.updated_at)
    )
    if since is not None:
        query = query.where(ChatFeedback.updated_at >= since)

    with SessionLocal() as db:
        rows = db.execute(query).all()

    return [
        {
            "id": f"FB-{feedback.id}",
            "question": mask_contact_details(feedback.question),
            "answer_given": mask_contact_details(feedback.answer),
            "user_comment": mask_contact_details(feedback.comment) if feedback.comment else None,
            "rated_at": feedback.updated_at.isoformat(),
            "agents": details.agents if details else None,
            "strategy": details.strategy if details else None,
            "sources": [source.get("source") for source in details.sources] if details else None,
            "grounding": details.grounding if details else None,
            "versions": details.versions if details else None,
            "trace_id": details.trace_id if details else None,
            # Filled in by a person before the case joins a dataset:
            # rag_eval.json (expected_sources, must_include) or
            # routing_eval.json (expected agents and strategy).
            "expected": None,
        }
        for feedback, details in rows
    ]


def cmd_export_feedback(args: argparse.Namespace) -> int:
    since = datetime.combine(args.since, datetime.min.time(), UTC) if args.since else None
    candidates = feedback_candidates(since)
    if not candidates:
        print("No thumbs-down feedback" + (f" since {args.since}" if args.since else ""))
        return 0

    out = args.out or CANDIDATES_DIR / f"feedback-{datetime.now(UTC):%Y%m%d}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(candidates, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {len(candidates)} candidate(s) to {out}")

    if args.push:
        _push_feedback_dataset(candidates)
    return 0


def _push_feedback_dataset(candidates: list[dict[str, Any]]) -> None:
    from app.core.tracing import configure_tracing, flush_tracing, get_langfuse

    if not configure_tracing() or (client := get_langfuse()) is None:
        print("Langfuse is not configured (LANGFUSE_ENABLED and keys); not pushed")
        return

    client.create_dataset(
        name=FEEDBACK_DATASET,
        description="Answers users rated not helpful: candidates for the eval datasets.",
    )
    for case in candidates:
        client.create_dataset_item(
            dataset_name=FEEDBACK_DATASET,
            # The case id as item id: pushing again updates, not duplicates.
            id=case["id"].lower(),
            input={"question": case["question"]},
            metadata={key: case[key] for key in ("answer_given", "user_comment", "versions")},
            source_trace_id=case["trace_id"],
        )
    flush_tracing()
    print(f"Added {len(candidates)} item(s) to the Langfuse dataset {FEEDBACK_DATASET}")


# --- main -------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli.llmops", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    versions = commands.add_parser("versions", help="prompt hashes and model digests")
    versions.set_defaults(run=cmd_versions)

    gate = commands.add_parser("gate", help="check eval reports against the thresholds")
    gate.add_argument("--routing", type=Path, help="routing_evaluator --out report")
    gate.add_argument("--retrieval", type=Path, help="retrieval_evaluator --out report")
    gate.add_argument("--rag", type=Path, help="rag_evaluator --out report")
    gate.add_argument("--thresholds", type=Path, default=GATE_FILE)
    gate.add_argument(
        "--skip-version-check",
        action="store_true",
        help="accept reports from other prompt or model versions",
    )
    gate.add_argument("--push", action="store_true", help="record the result in Langfuse")
    gate.add_argument(
        "--summary-out", type=Path, help="write the metrics and versions (no answers) here"
    )
    gate.set_defaults(run=cmd_gate)

    evals = commands.add_parser("evals", help="run every eval, then the release gate")
    evals.add_argument("--out-dir", type=Path, default=REPORTS_DIR)
    evals.add_argument("--thresholds", type=Path, default=GATE_FILE)
    evals.add_argument("--judge", action="store_true", help="also grade answers with an LLM judge")
    evals.add_argument("--push", action="store_true", help="record the result in Langfuse")
    evals.set_defaults(run=cmd_evals)

    export = commands.add_parser("export-feedback", help="thumbs-down answers as eval drafts")
    export.add_argument("--since", type=date.fromisoformat, help="YYYY-MM-DD")
    export.add_argument("--out", type=Path)
    export.add_argument("--push", action="store_true", help="also add to the Langfuse dataset")
    export.set_defaults(run=cmd_export_feedback)

    args = parser.parse_args(argv)
    return int(args.run(args))


if __name__ == "__main__":
    raise SystemExit(main())
