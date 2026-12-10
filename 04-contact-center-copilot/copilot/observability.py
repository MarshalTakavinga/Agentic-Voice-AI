"""Structured JSON logging with redaction, and Prometheus metrics."""

from __future__ import annotations

import logging
import sys
from typing import Any

import structlog
from prometheus_client import Counter, Histogram

from copilot.redaction import mask

# Values under these keys are never logged, whatever they contain.
SENSITIVE_KEYS = frozenset(
    {"text", "transcript", "query", "x-api-key", "authorization", "api_key", "token", "body"}
)


def redact(value: Any, key: str | None = None) -> Any:
    if key is not None and key.lower() in SENSITIVE_KEYS:
        return "[REDACTED]"
    if isinstance(value, str):
        return mask(value)
    if isinstance(value, dict):
        return {k: redact(v, str(k)) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [redact(v) for v in value]
    return value


def _redaction_processor(_logger: Any, _method: str, event: dict[str, Any]) -> dict[str, Any]:
    return {k: (redact(v) if k == "event" else redact(v, k)) for k, v in event.items()}


def configure_logging(level: str = "INFO") -> None:
    logging.basicConfig(format="%(message)s", stream=sys.stdout, level=level.upper())
    logging.getLogger("httpx").setLevel(logging.WARNING)
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            _redaction_processor,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.getLevelName(level.upper())),
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=False,
    )


log = structlog.get_logger("copilot")

_BUCKETS = (0.002, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5)

SEGMENTS = Counter("copilot_segments_total", "Transcript segments processed", ["speaker"])
SEGMENT_LATENCY = Histogram(
    "copilot_segment_latency_seconds",
    "Assist processing time per transcript segment",
    buckets=_BUCKETS,
)
RETRIEVAL_LATENCY = Histogram(
    "copilot_retrieval_latency_seconds", "Knowledge retrieval time", ["store"], buckets=_BUCKETS
)
SUGGESTIONS = Counter("copilot_suggestions_total", "Suggestions emitted", ["kind", "source"])
ABSTENTIONS = Counter("copilot_abstentions_total", "Retrievals below the confidence threshold")
LLM_FALLBACKS = Counter(
    "copilot_llm_fallbacks_total",
    "LLM outputs rejected or failed, replaced deterministically",
    ["stage", "reason"],
)
ACTIONS = Counter("copilot_actions_total", "Action approvals by outcome", ["action", "outcome"])
SUMMARIES = Counter("copilot_summaries_total", "After-call summaries", ["source"])
