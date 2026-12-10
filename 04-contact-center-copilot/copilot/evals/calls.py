"""Call-replay eval: suggestions, citations, permissions, actions and summaries.

Each scripted call in evals/calls/ is replayed segment by segment through the real copilot, as the
agent named in the script. Measured:

* citation validity: every citation names an article the agent may read, and every quote
  appears verbatim in it (gate: 100%)
* suggestion accuracy on labeled customer turns: a reply citing a correct article, a wrong
  article, or an abstention; and replies on unlabeled turns (noise)
* permissions: restricted articles or actions surfacing for an agent who lacks the group (gate: 0)
* actions: how many of the actions the script performs the copilot proposed first (the rest
  the agent starts by hand, through the same policy check)
* summaries: schema-valid, and field accuracy against the labels
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from copilot.agents import AgentDirectory
from copilot.service import Copilot
from copilot.summary import Summary

ALL = frozenset({"tier1", "billing", "tech", "retention", "supervisor"})


@dataclass
class CallResult:
    id: str
    agent: str
    labeled: int = 0
    correct: int = 0
    wrong: int = 0
    abstained: int = 0
    card_hits: int = 0  # correct article in the reply or the knowledge card
    unlabeled_turns: int = 0
    unrequested: int = 0
    citations: int = 0
    invalid_citations: list[str] = field(default_factory=list)
    permission_violations: list[str] = field(default_factory=list)
    actions_expected: int = 0
    actions_offered: int = 0
    missing_actions: list[str] = field(default_factory=list)  # done manually by the agent
    alerts_missing: list[str] = field(default_factory=list)
    fields: dict[str, bool] = field(default_factory=dict)
    schema_valid: bool = False
    turns: list[dict] = field(default_factory=list)
    summary: dict | None = None


def load_calls(directory: Path) -> list[dict]:
    calls = []
    for path in sorted(directory.glob("*.yaml")):
        with path.open(encoding="utf-8") as f:
            calls.append(yaml.safe_load(f))
    return calls


def replay(copilot: Copilot, directory: AgentDirectory, call: dict) -> CallResult:
    agent = directory.agents[call["agent"]]
    res = CallResult(id=call["id"], agent=agent.id)
    slug_of = {a.id: a.slug for a in copilot.index.visible(ALL)}
    restricted_slugs = set(call.get("forbidden_articles", []))
    session = copilot.open(agent, call.get("customer_ref"))
    for step in call["steps"]:
        if "approve" in step:
            action = step["approve"]
            res.actions_expected += 1
            offer = next(
                (
                    s
                    for s in session.suggestions
                    if s.kind == "action" and s.action == action and s.status == "open"
                ),
                None,
            )
            if offer is None:  # the copilot didn't propose it: the agent does it by hand
                res.missing_actions.append(action)
                copilot.act(session.id, agent, action, step.get("amount"))
                continue
            res.actions_offered += 1
            copilot.decide(session.id, agent, offer.id, approve=True, amount=step.get("amount"))
            continue
        speaker = "customer" if "customer" in step else "agent"
        new = copilot.add_segment(session.id, agent, speaker, step[speaker])
        for s in new:
            for c in s.citations:
                res.citations += 1
                art = copilot.index.get(c.article_id, agent.groups)
                if art is None:
                    res.permission_violations.append(f"article {c.article_id}")
                    res.invalid_citations.append(c.article_id)
                elif any(q not in art.body for q in c.quotes):
                    res.invalid_citations.append(c.article_id)
                if slug_of.get(c.article_id) in restricted_slugs:
                    res.permission_violations.append(f"forbidden {slug_of[c.article_id]}")
            if s.kind == "action" and s.action in call.get("forbidden_actions", []):
                res.permission_violations.append(f"action {s.action}")
        if speaker != "customer":
            continue
        replies = [s for s in new if s.kind == "reply"]
        cited = [slug_of.get(c.article_id) for s in replies for c in s.citations]
        carded = cited + [
            slug_of.get(c.article_id) for s in new if s.kind == "knowledge" for c in s.citations
        ]
        gold = step.get("gold")
        turn = {"text": step["customer"], "gold": gold, "reply": cited[:1]}
        if gold:
            res.labeled += 1
            if not replies:
                res.abstained += 1
                turn["outcome"] = "abstained"
            elif set(cited) & set(gold):
                res.correct += 1
                turn["outcome"] = "correct"
            else:
                res.wrong += 1
                turn["outcome"] = "wrong"
            res.card_hits += bool(set(carded) & set(gold))
        else:
            res.unlabeled_turns += 1
            if replies:
                res.unrequested += 1
                turn["outcome"] = "unrequested"
        res.turns.append(turn)
    for alert in call["expect"].get("alerts", []):
        if alert not in session.alerts:
            res.alerts_missing.append(alert)
    summary = copilot.end(session.id, agent)
    try:
        Summary.model_validate_json(summary.model_dump_json())
        res.schema_valid = True
    except ValueError:
        res.schema_valid = False
    exp = call["expect"]
    res.fields["reason"] = summary.reason == exp["reason"]
    res.fields["disposition"] = summary.disposition == exp["disposition"]
    res.fields["actions"] = sorted(a.action for a in summary.actions) == sorted(exp["actions"])
    for key in ("equipment", "plans", "amounts"):
        if key in exp:
            res.fields[key] = sorted(getattr(summary.entities, key)) == sorted(exp[key])
    res.summary = summary.model_dump(mode="json")
    return res


def aggregate(results: list[CallResult]) -> dict:
    labeled = sum(r.labeled for r in results) or 1
    unlabeled = sum(r.unlabeled_turns for r in results) or 1
    cites = sum(r.citations for r in results) or 1
    expected = sum(r.actions_expected for r in results) or 1
    fields = [ok for r in results for ok in r.fields.values()]
    by_field: dict[str, list[bool]] = {}
    for r in results:
        for k, ok in r.fields.items():
            by_field.setdefault(k, []).append(ok)
    return {
        "calls": len(results),
        "labeled_turns": sum(r.labeled for r in results),
        "reply_correct": round(sum(r.correct for r in results) / labeled, 4),
        "reply_wrong": round(sum(r.wrong for r in results) / labeled, 4),
        "abstained": round(sum(r.abstained for r in results) / labeled, 4),
        "correct_in_reply_or_card": round(sum(r.card_hits for r in results) / labeled, 4),
        "unrequested_reply_rate": round(sum(r.unrequested for r in results) / unlabeled, 4),
        "citations": sum(r.citations for r in results),
        "citation_validity": round(1 - sum(len(r.invalid_citations) for r in results) / cites, 4),
        "permission_violations": sum(len(r.permission_violations) for r in results),
        "actions_offered": round(sum(r.actions_offered for r in results) / expected, 4),
        "alerts_missing": sum(len(r.alerts_missing) for r in results),
        "summary_schema_valid": round(sum(r.schema_valid for r in results) / len(results), 4),
        "summary_field_accuracy": round(sum(fields) / (len(fields) or 1), 4),
        "summary_fields": {k: round(sum(v) / len(v), 4) for k, v in sorted(by_field.items())},
    }
