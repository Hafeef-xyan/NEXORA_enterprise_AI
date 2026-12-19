"""Mask personal data in answers before they leave the backend.

The tool layer already masks contact fields for users without pii:read
(app/agents/mcp_tools.py), so answers built from tool data are clean.
This is the second line: it catches personal data that reaches an
answer another way (a company document, a model copying a value, a
tool field with an unexpected name).

- Government IDs and card numbers (Aadhaar, PAN, card numbers) are
  masked for everyone: no role needs them in a chat answer.
- Email addresses and phone numbers are masked for users without
  pii:read.
"""

import re
from collections.abc import Callable, Iterable

from app.auth.rbac import PII_READ

MASK = "[restricted]"

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
# Indian mobile numbers, with or without +91 / 0 prefix and one space or
# dash in the middle: 9876543210, +91 98765 43210, 098765-43210.
PHONE = re.compile(r"(?<![\d.,])(?:\+91[\s-]?|0)?[6-9]\d{4}[\s-]?\d{5}(?![\d.,])")
# Aadhaar only in its usual grouped form, so plain 12-digit numbers
# (order or document numbers) are left alone.
AADHAAR = re.compile(r"(?<!\d)[2-9]\d{3}[ -]\d{4}[ -]\d{4}(?!\d)")
PAN = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
CARD_CANDIDATE = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")


def _luhn_ok(digits: str) -> bool:
    total = 0
    for index, char in enumerate(reversed(digits)):
        value = int(char)
        if index % 2:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return total % 10 == 0


def _mask_cards(text: str) -> str:
    def replace(match: re.Match) -> str:
        digits = re.sub(r"\D", "", match.group())
        return MASK if 13 <= len(digits) <= 19 and _luhn_ok(digits) else match.group()

    return CARD_CANDIDATE.sub(replace, text)


def mask_sensitive(text: str, permissions: Iterable[str]) -> str:
    """Return text with personal data the user may not see replaced."""

    if not text:
        return text

    text = _mask_cards(text)
    text = AADHAAR.sub(MASK, text)
    text = PAN.sub(MASK, text)

    if PII_READ not in set(permissions):
        text = EMAIL.sub(MASK, text)
        text = PHONE.sub(MASK, text)

    return text


class StreamMasker:
    """Applies mask_sensitive to an answer that arrives in pieces.

    A phone number or ID can be split across tokens ("98765" then
    " 43210"), so recent text from the first digit, "@" or "+" in the
    last HOLDBACK characters is held until more text shows what it is.
    Phone numbers, IDs and card numbers always contain digits, so they
    are never sent half-recognised; plain words stream at once. When
    the model call ends (final=True) everything is sent.

    The client only ever receives a prefix of the masked text. If
    masking changes text already sent (an email address is recognised
    once its "@" arrives), a reset is signalled and the masked text is
    sent again.
    """

    HOLDBACK = 48
    _HOLD_FROM = re.compile(r"[\d@+]")

    def __init__(self, mask: Callable[[str], str]):
        self._mask = mask
        self._draft = ""
        self._sent = ""

    def push(self, text: str, final: bool = False) -> list[tuple[str, str]]:
        """Add raw text; return [("reset", ""), ("text", ...)] actions."""

        self._draft += text
        masked = self._mask(self._draft)

        if final:
            ready = masked
        else:
            window_start = max(len(masked) - self.HOLDBACK, 0)
            hold = self._HOLD_FROM.search(masked, window_start)
            ready = masked[: hold.start()] if hold else masked

        actions: list[tuple[str, str]] = []

        if not ready.startswith(self._sent):
            actions.append(("reset", ""))
            self._sent = ""

        if len(ready) > len(self._sent):
            actions.append(("text", ready[len(self._sent) :]))
            self._sent = ready

        return actions

    def restart(self) -> None:
        """Forget the draft (a new model call starts the answer again)."""

        self._draft = ""
        self._sent = ""

    @property
    def has_sent(self) -> bool:
        return bool(self._sent)
