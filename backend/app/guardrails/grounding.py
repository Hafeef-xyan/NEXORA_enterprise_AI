"""Check a document answer against the sources it was written from.

Two cheap, deterministic checks (no extra model call):

- citations: every "Source N" the answer cites is one of the sources
  actually given to the model;
- numbers: every number in the answer (days, amounts, percentages)
  appears in those sources or in the question.

A model that invents a policy figure almost always invents a number,
so the second check catches the most harmful kind of made-up answer.
It cannot judge wording; it is a guard, not a proof of correctness.
"""

import re
from dataclasses import dataclass, field

CITATION = re.compile(r"\bSource\s*(\d+)", re.IGNORECASE)
# Citation and page references, list markers: not claims.
REFERENCE = re.compile(
    r"\b(?:Sources?|Pages?|Sections?|Clauses?|p\.)\s*(?:no\.?)?\s*[:#]?\s*\d+(?:\.\d+)*"
    r"(?:\s*(?:,|and|&|-|to)\s*\d+(?:\.\d+)*)*",
    re.IGNORECASE,
)
LIST_MARKER = re.compile(r"(?m)^\s*\d+[.)]\s")
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")

UNGROUNDED_NOTE = (
    "Note: some details in this answer could not be matched to the "
    "source documents. Please check the cited documents before relying "
    "on them."
)


@dataclass
class GroundingResult:
    grounded: bool
    unknown_citations: list[int] = field(default_factory=list)
    unsupported_numbers: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "grounded": self.grounded,
            "unknown_citations": self.unknown_citations,
            "unsupported_numbers": self.unsupported_numbers,
        }


def _normalize(number: str) -> str:
    """'1,200.00' -> '1200', '18' -> '18' (drop separators and .0 tails)."""

    value = number.replace(",", "")
    if "." in value:
        whole, _, fraction = value.partition(".")
        value = whole if not fraction.strip("0") else f"{whole}.{fraction.rstrip('0')}"
    return value.lstrip("0") or "0"


def _numbers(text: str) -> set[str]:
    return {_normalize(match) for match in NUMBER.findall(text)}


# Indian amount words: "13 lakh" in a question and "13,00,000" in the
# answer are the same number.
_INDIAN_UNITS = {"lakh": 100_000, "lakhs": 100_000, "crore": 10_000_000, "crores": 10_000_000}
_AMOUNT_WORDS = re.compile(r"(\d+(?:\.\d+)?)\s*(lakhs?|crores?)\b", re.IGNORECASE)


def _amount_words(text: str) -> set[str]:
    values = set()
    for number, unit in _AMOUNT_WORDS.findall(text):
        value = float(number) * _INDIAN_UNITS[unit.lower()]
        values.add(_normalize(f"{value:.2f}"))
    return values


def check_grounding(answer: str, sources: list[str], question: str = "") -> GroundingResult:
    """sources: the text of each source, in the order the model saw them."""

    cited = {int(number) for number in CITATION.findall(answer)}
    unknown = sorted(n for n in cited if not 1 <= n <= len(sources))

    claims = LIST_MARKER.sub(" ", REFERENCE.sub(" ", answer))
    everything = " ".join([*sources, question])
    known = _numbers(everything) | _amount_words(everything)
    unsupported = sorted(
        {match for match in NUMBER.findall(claims) if _normalize(match) not in known}
    )

    return GroundingResult(
        grounded=not unknown and not unsupported,
        unknown_citations=unknown,
        unsupported_numbers=unsupported,
    )


# --- Figures in data answers ------------------------------------------------
#
# A data agent's answer is checked against the tool results it read:
# every figure must be one of the values the tools returned, or the
# question's, allowing for honest rounding ("2,675,711" or "2.68
# million" for 2675711.04). Citations don't apply. A figure the agent
# calculated (a difference, a share) is reported too: it may be right,
# but it isn't in the data, so the person is told to check it.

_SCALES = {
    "thousand": 1_000,
    "k": 1_000,
    "lakh": 100_000,
    "lakhs": 100_000,
    "million": 1_000_000,
    "mn": 1_000_000,
    "m": 1_000_000,
    "crore": 10_000_000,
    "crores": 10_000_000,
    "cr": 10_000_000,
    "billion": 1_000_000_000,
    "bn": 1_000_000_000,
}
_FIGURE = re.compile(
    r"(\d+(?:[.,]\d+)*)(?:\s*(thousand|k|lakhs?|million|mn|m|crores?|cr|billion|bn)\b)?",
    re.IGNORECASE,
)
_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")


def _value(number: str) -> tuple[float, int] | None:
    """'2,675,711.04' -> (2675711.04, 2): the value and its decimals."""

    text = number.replace(",", "")
    try:
        value = float(text)
    except ValueError:
        return None
    decimals = len(text.partition(".")[2])
    return value, decimals


@dataclass
class FiguresResult:
    grounded: bool
    unsupported_numbers: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"grounded": self.grounded, "unsupported_numbers": self.unsupported_numbers}


def check_figures(answer: str, sources: list[str], question: str = "") -> FiguresResult:
    """Every figure in a data answer, against the data it was written
    from (tool results, or the agents' answers for a combined answer)."""

    known: list[float] = []
    for text in [*sources, question]:
        # A date's parts are figures too ("31 January").
        text = _DATE.sub(lambda match: match.group(0).replace("-", " "), text)
        for match in NUMBER.findall(text):
            parsed = _value(match)
            if parsed is not None:
                known.append(parsed[0])
        known.extend(float(value) for value in _amount_words(text))
    known_set = set(known)

    claims = LIST_MARKER.sub(" ", REFERENCE.sub(" ", answer))
    claims = _DATE.sub(lambda match: match.group(0).replace("-", " "), claims)
    unsupported: set[str] = set()

    for match in _FIGURE.finditer(claims):
        number, unit = match.group(1), (match.group(2) or "").lower()
        parsed = _value(number)
        if parsed is None:
            continue
        value, decimals = parsed
        scale = _SCALES.get(unit, 1)
        claimed = value * scale
        # Rounded to the claim's own precision: half its last digit.
        tolerance = 0.5 * (10 ** -decimals) * scale + 1e-9
        if claimed in known_set or any(abs(k - claimed) <= tolerance for k in known):
            continue
        unsupported.add(match.group(0).strip())

    return FiguresResult(grounded=not unsupported, unsupported_numbers=sorted(unsupported))
