"""Deterministic call-state tracking: intents, entities, sentiment and compliance cues.

Everything here is rules, so it is fast (well under a millisecond per segment), free, testable and
explainable to a supervisor. The LLM is never needed to know what the call is about.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from copilot.text import STOPWORDS, raw_tokens, stem

REASONS = (
    "connectivity",
    "equipment",
    "billing",
    "plans",
    "scheduling",
    "cancellation",
    "voice",
    "account",
    "moving",
    "other",
)

# Stems that signal each reason. Counted per customer segment; the call's reason is the one with
# the most evidence over the call. The caller's first statement of a reason counts double
# (people lead with why they called), and ties go to the reason with more business impact.
TIE_PRIORITY = (
    "cancellation",
    "moving",
    "scheduling",
    "voice",
    "connectivity",
    "equipment",
    "billing",
    "plans",
    "account",
    "other",
)
_INTENT_WORDS: dict[str, str] = {
    "connectivity": "outage internet down slow speed wifi connect connection offline drop buffer "
    "lag ping dns vpn signal",
    "equipment": "router gateway light modem reset ont satellite mesh firmware box blinking",
    "billing": "bill charge fee pay payment paid refund credit autopay statement balance overdue "
    "late due price cost dollar",
    "plans": "plan upgrade downgrade gig mbps faster",
    "scheduling": "technician appointment visit reschedule installer window tech schedule",
    "cancellation": "cancel leave quit switch competitor provider",
    "voice": "phone landline voicemail dial forward fax echo",
    "account": "pin password verify holder",
    "moving": "move relocate address apartment",
}


def _stems(words: str) -> frozenset[str]:
    """Cue lists are written as plain words and matched by stem, like the thesaurus."""
    return frozenset(stem(w) for w in words.split())


_INTENT_STEMS = {reason: _stems(words) for reason, words in _INTENT_WORDS.items()}

_EQUIPMENT = re.compile(r"\b(NW-?\d{3}|ONT-?X1|NW-Mesh Satellite|mesh satellite)\b", re.I)
_PLAN = re.compile(r"\b(Fiber (?:300|500|1 Gig|2 Gig|5 Gig)|Basic 100)\b", re.I)
_SIP_CODE = re.compile(
    r"\b(?:SIP\s*)?(4\d\d|5\d\d)\b(?=\s*(?:error|not acceptable|forbidden|"
    r"unauthorized|response|code))",
    re.I,
)
_AMOUNT = re.compile(r"\$\s?\d+(?:\.\d{2})?")
_ZIP = re.compile(r"\b\d{5}\b")

_NEGATIVE = _stems(
    "angry frustrated frustrating ridiculous terrible awful useless unacceptable "
    "worst hate furious upset annoyed disappointed horrible sick tired again "
    "wasted never"
)
_POSITIVE = _stems("thank thanks great perfect awesome appreciate working helpful glad good")
_ESCALATION = re.compile(
    r"\b(supervisor|manager|lawyer|attorney|sue|the news|reporter|fcc|complaint|regulator)\b", re.I
)
_RESOLVED = re.compile(
    r"\b(that worked|it'?s working|working now|back up|fixed|all set|that'?s all|perfect, thanks|"
    r"thanks,? that helps|that helps|great,? thank)\b",
    re.I,
)
_COMMITMENT = re.compile(
    r"\b(i'?ll|i will|we'?ll|we will|i'?ve (?:scheduled|opened|sent|created|set up))\b[^.?!]*",
    re.I,
)

_SMALL_TALK_TEXT = """
    yes yeah yep no nope ok okay sure thanks thank hello hi hey bye right mhm uh um hmm great
"""
_SMALL_TALK = frozenset(_SMALL_TALK_TEXT.split())


@dataclass
class TrackState:
    reasons: dict[str, int] = field(default_factory=dict)
    first_seen: dict[str, int] = field(default_factory=dict)
    equipment: list[str] = field(default_factory=list)
    plans: list[str] = field(default_factory=list)
    sip_codes: list[str] = field(default_factory=list)
    amounts: list[str] = field(default_factory=list)
    zips: list[str] = field(default_factory=list)
    sentiment: list[float] = field(default_factory=list)  # per customer segment
    resolved_cue: bool = False
    escalation_cue: bool = False
    card_cue: bool = False
    commitments: list[str] = field(default_factory=list)

    @property
    def reason(self) -> str:
        if not self.reasons:
            return "other"
        return min(self.reasons, key=lambda r: (-self.reasons[r], TIE_PRIORITY.index(r)))

    @property
    def secondary(self) -> list[str]:
        main = self.reason
        return sorted((r for r in self.reasons if r != main), key=lambda r: self.first_seen[r])

    def context_terms(self) -> list[str]:
        """Entities worth carrying into the next query ("it's red now" -> which device?)."""
        return [*self.equipment[-1:], *self.plans[-1:], *self.sip_codes[-1:]]


def _canon_equipment(raw: str) -> str:
    up = raw.upper().replace(" ", "-")
    if "MESH" in up:
        return "NW-Mesh Satellite"
    if up.startswith("ONT"):
        return "ONT-X1"
    return re.sub(r"^NW-?", "NW-", up)


def _add(seq: list[str], value: str) -> None:
    if value not in seq:
        seq.append(value)


def sentiment_score(text: str) -> float:
    stems = [stem(t) for t in raw_tokens(text)]
    neg = sum(s in _NEGATIVE for s in stems) + text.count("!") * 0.5
    pos = sum(s in _POSITIVE for s in stems)
    if neg == pos == 0:
        return 0.0
    return round((pos - neg) / (pos + neg), 3)


def is_substantive(text: str) -> bool:
    """Worth a retrieval: a question or a problem statement, not "yes" or a string of digits."""
    words = [w for w in raw_tokens(text) if not w.isdigit()]
    content = [w for w in words if w not in STOPWORDS and w not in _SMALL_TALK]
    return len(content) >= 2


def track(state: TrackState, speaker: str, text: str, index: int) -> None:
    """Update ``state`` from one masked segment."""
    if speaker == "customer":
        stems = {stem(t) for t in raw_tokens(text)} | set(raw_tokens(text))
        opening = not state.reasons  # the first customer segment that states any reason
        for reason, cues in _INTENT_STEMS.items():
            hits = len(stems & cues)
            if hits:
                state.reasons[reason] = state.reasons.get(reason, 0) + hits * (2 if opening else 1)
                state.first_seen.setdefault(reason, index)
        state.sentiment.append(sentiment_score(text))
        if _ESCALATION.search(text):
            state.escalation_cue = True
        if _RESOLVED.search(text):
            state.resolved_cue = True
        if "[CARD]" in text:
            state.card_cue = True
        for z in _ZIP.findall(text):
            _add(state.zips, z)
    else:
        for m in _COMMITMENT.finditer(text):
            _add(state.commitments, m.group(0).strip()[:160])
    for m in _EQUIPMENT.finditer(text):
        _add(state.equipment, _canon_equipment(m.group(1)))
    for m in _PLAN.finditer(text):
        _add(state.plans, m.group(1).title().replace("Gig", "Gig"))
    for m in _SIP_CODE.finditer(text):
        _add(state.sip_codes, m.group(1))
    for m in _AMOUNT.finditer(text):
        _add(state.amounts, m.group(0).replace(" ", ""))


def escalation_needed(state: TrackState) -> bool:
    """Explicit escalation language, or two consecutive clearly negative customer segments."""
    s = state.sentiment
    return state.escalation_cue or (len(s) >= 2 and s[-1] <= -0.5 and s[-2] <= -0.5)
