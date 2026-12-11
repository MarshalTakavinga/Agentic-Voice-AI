"""Redaction at the other boundaries: application logs, LLM prompts and tool payloads.

    logging.getLogger().addFilter(RedactingFilter())           # stdlib logging
    structlog.configure(processors=[..., structlog_processor(), ...])
    safe = redact_payload({"customer": {"phone": "202 555 0147"}})
    messages = redact_messages(messages)                       # before an LLM call
    @guard_tool()                                              # tool output -> back into a prompt
    def lookup_customer(...): ...

These generalize the ad-hoc redactors in projects 01, 02 and 04: one engine, one policy, the same
spoken-number handling everywhere.
"""

from __future__ import annotations

import functools
import logging
from collections.abc import Callable
from typing import Any

from piiguard.guard import Guard

# Values under these keys are dropped whatever they contain.
SECRET_KEYS = frozenset(
    {
        "password",
        "passwd",
        "secret",
        "token",
        "api_key",
        "apikey",
        "authorization",
        "x-api-key",
        "pin",
        "cvv",
        "ssn",
        "card_number",
        "account_number",
        "auth_token",
        "cookie",
    }
)


def redact_payload(
    value: Any, guard: Guard | None = None, *, key: str | None = None, _depth: int = 0
) -> Any:
    """Recursively redact strings in dicts, lists and tuples; drop secret-named keys."""
    guard = guard or _default()
    if _depth > 50:
        return "[TOO_DEEP]"
    if key is not None and key.lower() in SECRET_KEYS:
        return "[REDACTED]"
    if isinstance(value, str):
        return guard.redact(value).text
    if isinstance(value, dict):
        return {
            k: redact_payload(v, guard, key=str(k), _depth=_depth + 1) for k, v in value.items()
        }
    if isinstance(value, list | tuple):
        out = [redact_payload(v, guard, _depth=_depth + 1) for v in value]
        return type(value)(out) if isinstance(value, tuple) else out
    if isinstance(value, int) and not isinstance(value, bool) and len(str(abs(value))) >= 7:
        return guard.redact(str(value)).text  # numbers stored as ints are still numbers
    return value


def redact_messages(messages: list[dict], guard: Guard | None = None) -> list[dict]:
    """Chat messages (OpenAI or Anthropic shape) with every text part redacted."""
    guard = guard or _default()
    out = []
    for m in messages:
        content = m.get("content")
        if isinstance(content, str):
            content = guard.redact(content).text
        elif isinstance(content, list):
            content = [
                {**part, "text": guard.redact(part["text"]).text}
                if isinstance(part, dict) and isinstance(part.get("text"), str)
                else redact_payload(part, guard)
                for part in content
            ]
        out.append({**m, "content": content})
    return out


def guard_tool(guard: Guard | None = None) -> Callable:
    """Decorator: a tool's return value is redacted before it can reach a model's context."""

    def wrap(fn: Callable) -> Callable:
        @functools.wraps(fn)
        def inner(*args, **kwargs):
            return redact_payload(fn(*args, **kwargs), guard)

        return inner

    return wrap


class RedactingFilter(logging.Filter):
    """stdlib logging filter: the formatted message and any extra fields are redacted."""

    def __init__(self, guard: Guard | None = None):
        super().__init__()
        self.guard = guard or _default()

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = self.guard.redact(record.getMessage()).text
        record.args = ()
        for k, v in list(record.__dict__.items()):
            if k in _STANDARD_ATTRS or k.startswith("_"):
                continue
            record.__dict__[k] = redact_payload(v, self.guard, key=k)
        return True


def structlog_processor(guard: Guard | None = None) -> Callable:
    g = guard or _default()

    def processor(_logger: Any, _method: str, event: dict[str, Any]) -> dict[str, Any]:
        return {k: redact_payload(v, g, key=k) for k, v in event.items()}

    return processor


_STANDARD_ATTRS = frozenset(vars(logging.LogRecord("x", 0, "x", 0, "x", None, None)))
_GUARD: Guard | None = None


def _default() -> Guard:
    global _GUARD
    if _GUARD is None:
        _GUARD = Guard()
    return _GUARD
