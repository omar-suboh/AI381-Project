"""Input checks run before the message reaches the LLM.

Only the input-size limit lives here for now. PII redaction and
prompt-injection detection (Member 3) plug into `check_input` so the API and
the metrics stay the same: return a GuardResult with allowed=False and a
reason to block, or a rewritten `text` to pass a cleaned message on.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class GuardResult:
    allowed: bool
    text: str
    reason: str | None = None


def check_input(text: str, max_chars: int) -> GuardResult:
    cleaned = (text or "").strip()
    if not cleaned:
        return GuardResult(False, cleaned, "empty_input")
    if len(cleaned) > max_chars:
        return GuardResult(False, cleaned, "input_too_long")
    return GuardResult(True, cleaned)
