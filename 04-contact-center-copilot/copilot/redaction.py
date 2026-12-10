"""Masking applied to transcript text before it is stored, logged, searched or sent to a model.

This is the minimum a copilot needs to be safe to run; project 05 (voice-pii-guard) is the full
treatment (spoken numbers, NER, audio). Rules here are deliberately simple and conservative:

* 13 to 19 digit runs that pass the Luhn check are card numbers and are removed entirely.
* Other runs of 7 or more digits (account and phone numbers) keep only their last 4 digits,
  which is what agents use to confirm an account.
* SSN-shaped numbers (123-45-6789) are removed.
* Email addresses keep only their domain.
"""

from __future__ import annotations

import re

_SSN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_EMAIL = re.compile(r"\b[\w.+-]+@([\w-]+\.[\w.-]+)\b")
# Digits possibly separated by single spaces or dashes, as ASR and agents write them.
_DIGITS = re.compile(r"(?<![\w-])\d(?:[ -]?\d){6,22}(?![\w-])")


def luhn_ok(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def _mask_digits(m: re.Match[str]) -> str:
    digits = re.sub(r"\D", "", m.group(0))
    if 13 <= len(digits) <= 19 and luhn_ok(digits):
        return "[CARD]"
    return f"[NUM ••{digits[-4:]}]"


def mask(text: str) -> str:
    text = _SSN.sub("[SSN]", text or "")
    text = _EMAIL.sub(lambda m: f"[EMAIL @{m.group(1)}]", text)
    return _DIGITS.sub(_mask_digits, text)
