"""Next-best actions: proposed by the copilot, executed only when the agent approves.

The copilot never acts on its own. An action suggestion becomes a side effect only through the
approve endpoint, called by the agent who owns the session, and the policy below is checked again
at that moment (suggestions are not trusted just because the copilot made them). Each action
declares the agent groups allowed to approve it, so a tier 1 agent is never even offered a credit.
"""

from __future__ import annotations

import itertools
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol


@dataclass(frozen=True)
class ActionSpec:
    name: str
    label: str
    groups: frozenset[str]
    needs_customer: bool = True
    takes_amount: bool = False


CATALOG: dict[str, ActionSpec] = {
    a.name: a
    for a in (
        ActionSpec(
            "send_article", "Text the customer a link to this article", frozenset({"tier1"})
        ),
        ActionSpec("create_case", "Open a case", frozenset({"tier1"})),
        ActionSpec("schedule_technician", "Schedule a technician visit", frozenset({"tier1"})),
        ActionSpec(
            "transfer_to_retention",
            "Warm-transfer to retention",
            frozenset({"tier1"}),
            needs_customer=False,
        ),
        ActionSpec(
            "escalate_supervisor",
            "Ask a supervisor to join",
            frozenset({"tier1"}),
            needs_customer=False,
        ),
        ActionSpec(
            "apply_credit",
            "Apply a bill credit",
            frozenset({"billing", "retention", "supervisor"}),
            takes_amount=True,
        ),
    )
}

# Per-approval credit authority, from the "Billing credit authority limits" article.
CREDIT_LIMITS = {"supervisor": 100.0, "billing": 50.0, "retention": 25.0}


class PolicyError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def allowed_actions(groups: frozenset[str]) -> set[str]:
    return {name for name, spec in CATALOG.items() if spec.groups & groups}


def credit_limit(groups: frozenset[str]) -> float:
    return max((v for g, v in CREDIT_LIMITS.items() if g in groups), default=0.0)


def check(
    action: str, groups: frozenset[str], customer_ref: str | None, amount: float | None
) -> ActionSpec:
    spec = CATALOG.get(action)
    if spec is None:
        raise PolicyError("unknown_action", f"unknown action {action!r}")
    if not spec.groups & groups:
        raise PolicyError("forbidden", "your groups cannot approve this action")
    if spec.needs_customer and not customer_ref:
        raise PolicyError("no_customer", "this call has no customer record attached")
    if spec.takes_amount:
        if amount is None or amount <= 0:
            raise PolicyError("amount_required", "a positive amount is required")
        limit = credit_limit(groups)
        if amount > limit:
            raise PolicyError("over_limit", f"amount exceeds your limit of ${limit:.0f}")
    elif amount is not None:
        raise PolicyError("unexpected_amount", "this action does not take an amount")
    return spec


# ------------------------------------------------------------------ system of record port
class CrmPort(Protocol):
    def execute(self, action: str, customer_ref: str | None, params: dict[str, Any]) -> dict: ...


class MockCrm:
    """In-memory stand-in for the CRM, ticketing, scheduling and transfer systems."""

    def __init__(self):
        self._seq = itertools.count(5001)
        self._lock = threading.Lock()
        self.records: list[dict] = []

    def execute(self, action: str, customer_ref: str | None, params: dict[str, Any]) -> dict:
        with self._lock:
            ref = {
                "send_article": "SMS",
                "create_case": "CS",
                "schedule_technician": "WO",
                "transfer_to_retention": "TR",
                "escalate_supervisor": "ES",
                "apply_credit": "CR",
            }[action] + str(next(self._seq))
            record = {
                "reference": ref,
                "action": action,
                "customer_ref": customer_ref,
                "params": params,
                "at": datetime.now(UTC).isoformat(timespec="seconds"),
            }
            self.records.append(record)
            return record
