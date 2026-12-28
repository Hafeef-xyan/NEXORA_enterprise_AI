"""Routing evaluation: does the supervisor pick the right agents?

Runs the real supervisor model (Ollama) over evaluation/datasets/
routing_eval.json. Each item expects either a set of agents (plus,
for multi-agent items, a strategy and order) or an outcome:
"clarify" (a period or detail is missing) or "unsupported".

Reported:
  outcome accuracy   right agents / clarify / unsupported
  strategy accuracy  parallel vs sequential, on multi-agent items
  per-category       SA, FI, OP, IN, KN, MU, SQ, CL, UN, FU

Access control is not part of this: every item runs with all
permissions, so only the model's routing is measured.

    python -m app.agents.routing_evaluator [--out report.json]
"""

import argparse
import asyncio
import json
import logging
import time
from collections import defaultdict
from pathlib import Path

from langchain_core.messages import AIMessage, HumanMessage

from app.auth.rbac import ALL_PERMISSIONS
from app.llm.versions import current_versions

BACKEND_DIR = Path(__file__).resolve().parents[2]
DEFAULT_DATASET = BACKEND_DIR / "evaluation" / "datasets" / "routing_eval.json"


def _messages(item: dict) -> list:
    messages = []
    for role, content in item.get("history", []):
        messages.append(HumanMessage(content) if role == "user" else AIMessage(content))
    messages.append(HumanMessage(item["query"]))
    return messages


def _outcome(result: dict, failure_texts: tuple[str, ...]) -> tuple[str, list[str], str, list[str]]:
    """(outcome, agents, strategy, order) of one routing result."""

    plan = result.get("execution_plan") or {}
    agents = list(result.get("active_agents") or [])

    if result.get("pending_clarification"):
        return "clarify", [], "none", []
    if agents:
        return "agents", agents, plan.get("strategy", ""), list(plan.get("execution_order") or [])
    if result.get("final_response") in failure_texts:
        return "error", [], "none", []
    return "unsupported", [], "none", []


async def evaluate(dataset: Path) -> dict:
    from app.agents.supervisor import MODEL_DOWN_RESPONSE, ROUTING_FAILURE_RESPONSE, route_request

    items = json.loads(await asyncio.to_thread(dataset.read_text, encoding="utf-8"))
    results = []

    for item in items:
        started = time.perf_counter()
        routed = await route_request(
            {
                "messages": _messages(item),
                "user_id": "routing-eval",
                "role": "admin",
                "permissions": sorted(ALL_PERMISSIONS),
            }
        )
        outcome, agents, strategy, order = _outcome(
            routed, (ROUTING_FAILURE_RESPONSE, MODEL_DOWN_RESPONSE)
        )

        expected_outcome = item.get("outcome", "agents")
        correct = outcome == expected_outcome and (
            expected_outcome != "agents" or set(agents) == set(item["agents"])
        )

        result = {
            "id": item["id"],
            "query": item["query"],
            "expected": item.get("agents") or expected_outcome,
            "got": agents or outcome,
            "correct": correct,
            "seconds": round(time.perf_counter() - started, 1),
        }

        if expected_outcome == "agents" and len(item["agents"]) > 1:
            expected_strategy = item.get("strategy")
            result["strategy_correct"] = strategy == expected_strategy and (
                expected_strategy != "sequential" or order == item.get("order")
            )
            result["strategy"] = strategy

        results.append(result)
        flag = "ok  " if correct else "MISS"
        extra = "" if result.get("strategy_correct", True) else f" (strategy {strategy})"
        print(
            f"{flag} {item['id']:5} expected {result['expected']} got {result['got']}{extra}",
            flush=True,
        )

    return {"summary": _summarize(results), "results": results}


def _summarize(results: list[dict]) -> dict:
    by_category: dict[str, list[bool]] = defaultdict(list)
    for result in results:
        by_category[result["id"].split("-")[0]].append(result["correct"])

    multi = [r for r in results if "strategy_correct" in r]

    return {
        "questions": len(results),
        "outcome_accuracy": round(sum(r["correct"] for r in results) / len(results), 3),
        "strategy_accuracy": (
            round(sum(r["strategy_correct"] for r in multi) / len(multi), 3) if multi else None
        ),
        "per_category": {
            category: f"{sum(values)}/{len(values)}" for category, values in by_category.items()
        },
        "avg_seconds": round(sum(r["seconds"] for r in results) / len(results), 1),
    }


def main() -> None:
    parser = argparse.ArgumentParser(prog="routing_evaluator")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    logging.basicConfig(level=logging.WARNING)
    report = asyncio.run(evaluate(args.dataset))
    # The prompts and models measured: the release gate refuses a report
    # from other versions (python -m app.cli.llmops gate).
    report["versions"] = current_versions()
    print("\n" + json.dumps(report["summary"], indent=2))

    if args.out:
        args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
