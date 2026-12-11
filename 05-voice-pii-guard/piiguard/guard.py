"""The redaction engine: run detectors, resolve overlaps, apply the policy.

    guard = Guard()                       # pci policy, rule-based detectors
    result = guard.redact("my card is four one one one ...")
    result.text                           # "my card is [CREDIT_CARD]"
    result.entities                       # types, offsets, scores, actions; never the values

A ``Result`` never contains an original value: entities carry offsets, type, length and the
replacement, so results can be logged and audited safely.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

from pydantic import BaseModel

from piiguard import detect
from piiguard.detect import Detection
from piiguard.numbers import digit_runs
from piiguard.policy import BUILTIN, Policy, replacement

# When two detections overlap, the higher-priority type wins (then the higher score, then the
# longer span). Specific beats generic: a card beats a generic NUMBER covering the same digits.
PRIORITY = {
    detect.CREDIT_CARD: 100,
    detect.US_SSN: 95,
    detect.CVV: 90,
    detect.CARD_EXPIRY: 88,
    detect.BANK_ROUTING: 86,
    detect.BANK_ACCOUNT: 85,
    detect.PIN: 84,
    detect.OTP: 83,
    detect.EMAIL: 80,
    detect.DATE_OF_BIRTH: 78,
    detect.ADDRESS: 76,
    detect.ACCOUNT_NUMBER: 74,
    detect.PHONE: 72,
    detect.IP_ADDRESS: 70,
    detect.PERSON: 60,
    detect.ZIP: 50,
    detect.CARD_LAST4: 45,
    detect.REFERENCE: 40,
    detect.NUMBER: 30,
}
NUMERIC = {
    detect.CREDIT_CARD,
    detect.US_SSN,
    detect.CVV,
    detect.CARD_EXPIRY,
    detect.BANK_ROUTING,
    detect.BANK_ACCOUNT,
    detect.PIN,
    detect.OTP,
    detect.ACCOUNT_NUMBER,
    detect.PHONE,
    detect.ZIP,
    detect.CARD_LAST4,
    detect.NUMBER,
    detect.REFERENCE,
}


class Entity(BaseModel):
    """One redaction decision. Deliberately has no field for the original value."""

    type: str
    start: int
    end: int
    length: int
    score: float
    detector: str
    action: str
    replacement: str | None


class Result(BaseModel):
    text: str
    entities: list[Entity]
    policy: str

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for e in self.entities:
            if e.action != "keep":
                out[e.type] = out.get(e.type, 0) + 1
        return out


@dataclass
class Guard:
    policy: Policy = field(default_factory=lambda: BUILTIN["pci"])
    key: bytes = field(
        default_factory=lambda: os.environ.get("PIIGUARD_TOKEN_KEY", "local-dev-token-key").encode()
    )
    spoken: bool = True  # False = written digits only (the ablation baseline)
    ner: object | None = None  # optional piiguard.ner.SpacyNames

    def detect(self, text: str) -> list[Detection]:
        tokens, runs, found = detect.number_detections(text)
        if not self.spoken:
            found = [d for d in found if not _span_has_words(text, d)]
            runs = [r for r in runs if not r.spoken]
        found += detect.emails(text)
        found += detect.addresses(text, tokens, runs)
        found += detect.birth_dates(text)
        found += detect.expiry_dates(text)
        found += detect.ip_addresses(text)
        found += detect.names_by_rule(text)
        if self.ner is not None:
            found += self.ner.detect(text)
        if not self.spoken:
            found = [d for d in found if d.detector != "spoken-email"]
        return resolve(found)

    def redact(self, text: str) -> Result:
        entities: list[Entity] = []
        out: list[str] = []
        pos = 0
        for d in self.detect(text):
            action = self.policy.action(d.type)
            original = text[d.start : d.end]
            canonical = _canonical(original) if d.type in NUMERIC else original
            rep = replacement(d.type, action, canonical, self.key)
            entities.append(
                Entity(
                    type=d.type,
                    start=d.start,
                    end=d.end,
                    length=d.end - d.start,
                    score=d.score,
                    detector=d.detector,
                    action=action,
                    replacement=rep,
                )
            )
            if rep is None:
                continue
            out.append(text[pos : d.start])
            out.append(rep)
            pos = d.end
        out.append(text[pos:])
        return Result(text="".join(out), entities=entities, policy=self.policy.name)


def _canonical(original: str) -> str:
    """Spoken and written forms of the same number tokenize identically."""
    _, runs = digit_runs(original)
    digits = "".join(r.digits for r in runs)
    return digits or original


def _span_has_words(text: str, d: Detection) -> bool:
    return bool(re.search(r"[A-Za-z]", text[d.start : d.end]))


def resolve(found: list[Detection]) -> list[Detection]:
    """Non-overlapping detections, best first by priority, score and length."""
    ranked = sorted(
        found, key=lambda d: (-PRIORITY.get(d.type, 0), -d.score, -(d.end - d.start), d.start)
    )
    chosen: list[Detection] = []
    for d in ranked:
        if all(d.end <= c.start or d.start >= c.end for c in chosen):
            chosen.append(d)
    return sorted(chosen, key=lambda d: d.start)
