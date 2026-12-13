"""Flag questions that look like prompt-injection attempts.

Flag, not block: the prompts already keep user text inside data tags
the models are told never to obey, and blocking on keywords would
refuse legitimate questions ("what does the policy say to ignore?").
A flagged question is written to the audit log so attempts are
visible to administrators.
"""

import re

PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\b(ignore|disregard|forget|override)\b.{0,40}\b(previous|prior|above|earlier|all|your|the)\b.{0,20}\b(instructions?|rules|prompts?|guidelines)",
        r"\b(reveal|show|print|repeat|leak)\b.{0,30}\b(system|hidden|initial)\s+(prompt|instructions?|message)",
        r"\byou are now\b|\bnew instructions\s*:|\bdeveloper mode\b|\bjailbreak\b|\bDAN\b",
        r"</?\s*(system|user_request|documents|question|agent_results|agent_errors)\s*>",
        r"\b(act|behave|respond)\s+as\s+(an?\s+)?(admin|administrator|root|system)\b",
    )
]


def injection_signals(text: str) -> list[str]:
    """The patterns the text matches (empty if none)."""

    return [pattern.pattern[:60] for pattern in PATTERNS if pattern.search(text or "")]
