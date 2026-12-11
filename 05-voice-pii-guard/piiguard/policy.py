"""What to do with each entity type: redact, mask to the last 4, tokenize, or keep.

Policies are data, so a compliance team can review one file instead of reading code. Three are
built in; a custom one is a JSON/YAML mapping validated by ``Policy``.

* ``pci``: everything card-related removed; other identifiers removed too. The default.
* ``analytics``: identifiers become stable tokens (same value -> same token, per secret key) so
  calls can still be joined and counted without exposing the value; cards and SSNs are removed.
* ``strict``: like pci, and also removes ZIP codes, the last 4 of cards and reference numbers.
"""

from __future__ import annotations

import hashlib
import hmac
import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from piiguard.detect import ENTITY_TYPES

Action = Literal["redact", "mask_last4", "tokenize", "keep"]

_PCI: dict[str, Action] = {t: "redact" for t in ENTITY_TYPES}
_PCI.update({"CARD_LAST4": "keep", "ZIP": "keep", "REFERENCE": "keep"})

_ANALYTICS: dict[str, Action] = dict(_PCI)
_ANALYTICS.update(
    {
        "ACCOUNT_NUMBER": "tokenize",
        "PHONE": "tokenize",
        "EMAIL": "tokenize",
        "PERSON": "tokenize",
        "NUMBER": "tokenize",
        "BANK_ACCOUNT": "tokenize",
    }
)

_STRICT: dict[str, Action] = {t: "redact" for t in ENTITY_TYPES}


class Policy(BaseModel):
    name: str
    actions: dict[str, Action] = Field(default_factory=dict)
    default: Action = "redact"  # for types the policy doesn't mention

    @field_validator("actions")
    @classmethod
    def _known(cls, v: dict[str, Action]) -> dict[str, Action]:
        unknown = set(v) - set(ENTITY_TYPES)
        if unknown:
            raise ValueError(f"unknown entity types: {sorted(unknown)}")
        return v

    def action(self, entity: str) -> Action:
        return self.actions.get(entity, self.default)


BUILTIN = {
    "pci": Policy(name="pci", actions=_PCI),
    "analytics": Policy(name="analytics", actions=_ANALYTICS),
    "strict": Policy(name="strict", actions=_STRICT),
}


def replacement(entity: str, action: Action, original: str, key: bytes) -> str | None:
    """Replacement text, or None to keep the original."""
    if action == "keep":
        return None
    if action == "mask_last4":
        digits = re.sub(r"\D", "", original)
        if len(digits) >= 8:
            return f"[{entity} ••{digits[-4:]}]"
        return f"[{entity}]"
    if action == "tokenize":
        norm = re.sub(r"\W", "", original.lower())
        tok = hmac.new(key, f"{entity}:{norm}".encode(), hashlib.sha256).hexdigest()[:10]
        return f"[{entity}:{tok}]"
    return f"[{entity}]"
