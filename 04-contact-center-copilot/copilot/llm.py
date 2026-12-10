"""Optional Claude client with a hard daily budget.

The copilot works fully without it. When enabled, Claude only rephrases: it receives masked
transcript text and the articles retrieval already chose, and everything it returns is checked
(see ``suggest.grounded`` and ``summary.validate_llm``) before an agent sees it.
"""

from __future__ import annotations

import threading
import time
from datetime import UTC, datetime
from typing import Any, Protocol

import httpx

# USD per million tokens. Source: Claude API pricing page (Oct 2026), as used by project 01.
PRICES = {"claude-haiku-5-5": {"input": 0.10, "output": 0.50}}


class ModelClient(Protocol):
    model: str

    def tool_call(self, *, system: str, user: str, tool: dict, max_tokens: int) -> dict:
        """Force one call of ``tool``; return {"input": {...}, "usage": {...}}."""
        ...


class AnthropicClient:
    """Minimal Messages API client (no SDK). The tool is forced, temperature is 0."""

    URL = "https://api.anthropic.com/v1/messages"

    def __init__(
        self, api_key: str, model: str, timeout_s: float = 6.0, client: httpx.Client | None = None
    ):
        self.model = model
        self._headers = {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        self._http = client or httpx.Client(timeout=timeout_s)

    def tool_call(self, *, system: str, user: str, tool: dict, max_tokens: int) -> dict:
        body = {
            "model": self.model,
            "max_tokens": max_tokens,
            "temperature": 0,
            "system": system,
            "tools": [tool],
            "tool_choice": {"type": "tool", "name": tool["name"]},
            "messages": [{"role": "user", "content": user}],
        }
        resp = self._http.post(self.URL, headers=self._headers, json=body)
        resp.raise_for_status()
        data = resp.json()
        block = next(b for b in data["content"] if b.get("type") == "tool_use")
        return {"input": block["input"], "usage": data.get("usage", {})}


class Budget:
    """Process-wide daily spend cap. Over budget, callers fall back to deterministic output."""

    def __init__(self, daily_usd: float, model: str):
        self.daily_usd = daily_usd
        self.price = PRICES.get(model, {"input": 1.0, "output": 5.0})  # unknown: assume pricier
        self._lock = threading.Lock()
        self._day = ""
        self.spent = 0.0

    def _roll(self) -> None:
        today = datetime.now(UTC).date().isoformat()
        if today != self._day:
            self._day, self.spent = today, 0.0

    def available(self) -> bool:
        with self._lock:
            self._roll()
            return self.spent < self.daily_usd

    def charge(self, usage: dict[str, Any]) -> float:
        cost = (
            usage.get("input_tokens", 0) * self.price["input"]
            + usage.get("output_tokens", 0) * self.price["output"]
        ) / 1_000_000
        with self._lock:
            self._roll()
            self.spent += cost
        return cost


class LLM:
    """A model client plus its budget; ``call`` returns None instead of raising."""

    def __init__(self, client: ModelClient, budget: Budget, max_tokens: int = 300):
        self.client = client
        self.budget = budget
        self.max_tokens = max_tokens
        self.last_error: str | None = None

    def call(self, *, system: str, user: str, tool: dict) -> dict | None:
        if not self.budget.available():
            self.last_error = "budget"
            return None
        t0 = time.perf_counter()
        try:
            out = self.client.tool_call(
                system=system, user=user, tool=tool, max_tokens=self.max_tokens
            )
        except Exception as exc:  # network, HTTP, malformed response: all fall back
            self.last_error = type(exc).__name__
            return None
        self.budget.charge(out.get("usage", {}))
        self.last_error = None
        out["latency_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        return out["input"] if isinstance(out.get("input"), dict) else None
