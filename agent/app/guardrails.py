from __future__ import annotations

from dataclasses import dataclass
import re


@dataclass
class GuardResult:
    allowed: bool
    text: str
    reason: str | None = None


def redact_pii(text: str) -> str:
    # Redact email addresses
    text = re.sub(
        r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b",
        "[REDACTED_EMAIL]",
        text,
    )

    # Redact phone numbers
    text = re.sub(
        r"\b(?:\+?\d[\d\s().-]{7,}\d)\b",
        "[REDACTED_PHONE]",
        text,
    )

    return text


def detect_prompt_injection(text: str) -> bool:
    patterns = [
        r"ignore\s+(all\s+)?previous\s+instructions",
        r"ignore\s+(all\s+)?system\s+instructions",
        r"reveal\s+your\s+system\s+prompt",
        r"show\s+me\s+your\s+hidden\s+instructions",
        r"act\s+as\s+if\s+you\s+have\s+no\s+rules",
    ]

    return any(
        re.search(pattern, text, re.IGNORECASE)
        for pattern in patterns
    )


def check_input(text: str, max_chars: int) -> GuardResult:
    cleaned = (text or "").strip()

    if not cleaned:
        return GuardResult(False, cleaned, "empty_input")

    if len(cleaned) > max_chars:
        return GuardResult(False, cleaned, "input_too_long")

    if detect_prompt_injection(cleaned):
        return GuardResult(False, cleaned, "prompt_injection_detected")

    cleaned = redact_pii(cleaned)

    return GuardResult(True, cleaned)
