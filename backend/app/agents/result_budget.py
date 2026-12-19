"""Fit agent results into a model's context window.

Agent answers are passed on to other prompts: to the next agent in a
sequential run, to the handoff planner and to the synthesis step. All
run with a fixed num_ctx (AGENT_NUM_CTX). Ollama does not reject a
prompt that is too long: it silently drops the start of it, which is
where the system prompt and rules are. So every prompt that embeds
agent results gets them through compact_agent_results first.
"""

import json
from collections.abc import Mapping
from typing import Any

TRUNCATION_MARKER = "\n[... answer shortened to fit the context window]"


def _prompt_len(text: str) -> int:
    """Length of text once JSON-encoded into a prompt (newlines become \\n)."""

    # Same encoding as the json.dumps calls that build the prompts.
    return len(json.dumps(text, ensure_ascii=False)) - 2


def _shorten(text: str, budget: int) -> str:
    """Cut text so its prompt length, marker included, fits budget."""

    cut = min(len(text), budget)
    while cut > 0:
        candidate = text[:cut].rstrip() + TRUNCATION_MARKER
        excess = _prompt_len(candidate) - budget
        if excess <= 0:
            return candidate
        cut -= excess
    return TRUNCATION_MARKER if _prompt_len(TRUNCATION_MARKER) <= budget else ""


def _answer_text(result: Any) -> str:
    if isinstance(result, Mapping):
        return str(result.get("answer") or "")
    return str(result or "")


def compact_agent_results(
    results: Mapping[str, Any],
    max_chars: int,
) -> dict[str, dict[str, str]]:
    """Keep each agent's answer, shortened so all of them fit max_chars.

    Lengths are measured as the text appears JSON-encoded in a prompt.
    Only the answer is kept (status, sources and other fields are not
    needed by the next prompt). Short answers are kept whole and their
    unused share goes to the longer ones, so one long answer cannot
    crowd out the rest.
    """

    answers = {agent: _answer_text(result) for agent, result in results.items()}
    if sum(_prompt_len(text) for text in answers.values()) <= max_chars:
        return {agent: {"answer": text} for agent, text in answers.items()}

    kept: dict[str, str] = {}
    remaining = max_chars
    # Shortest first, so their leftover budget flows to the longer ones.
    by_length = sorted(answers, key=lambda agent: _prompt_len(answers[agent]))

    for index, agent in enumerate(by_length):
        share = remaining // (len(by_length) - index)
        text = answers[agent]
        if _prompt_len(text) > share:
            text = _shorten(text, share)
        kept[agent] = text
        remaining -= _prompt_len(text)

    # Keep the original agent order.
    return {agent: {"answer": kept[agent]} for agent in answers}
