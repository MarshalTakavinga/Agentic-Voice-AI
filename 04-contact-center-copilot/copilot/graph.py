"""The assist agent: a LangGraph state machine run once per transcript segment.

    observe ─(substantive customer turn)─▶ retrieve ─▶ compose ─▶ propose_actions ─┐
       │                                                                          ▼
       └─────────────────────────────(otherwise)─────────────────────────────▶ alerts ─▶ END

* observe: track intents, entities, sentiment and compliance cues from the masked segment.
* retrieve: query = the customer's words + entities carried from earlier in the call (so "it's
  red now" searches with the device named two turns ago), filtered to the agent's groups.
* compose: a cited reply if retrieval is confident, otherwise nothing (an abstention is better
  than a wrong answer in an agent's ear). Each article is suggested once per call. Claude may
  rephrase; grounding decides if it's kept.
* propose_actions: next-best actions from the top article, only those the agent may approve.
* alerts: card numbers spoken on the call, and customers who are escalating.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, TypedDict

from langgraph.graph import END, StateGraph

from copilot.actions import CATALOG, allowed_actions
from copilot.observability import ABSTENTIONS, LLM_FALLBACKS, RETRIEVAL_LATENCY, SUGGESTIONS
from copilot.retrieval.base import Hit, Query, make_query
from copilot.suggest import Suggestion, citation, extractive_reply, knowledge_card, llm_reply
from copilot.tracker import escalation_needed, is_substantive, track

if TYPE_CHECKING:
    from copilot.service import Copilot


class TurnState(TypedDict, total=False):
    session: Any  # copilot.service.Session (LangGraph resolves these hints at runtime)
    speaker: str
    text: str  # masked
    index: int
    query: Query | None
    hits: list[Hit]
    new: list[Suggestion]


def build_graph(copilot: Copilot):
    settings = copilot.settings

    def observe(st: TurnState) -> dict[str, Any]:
        track(st["session"].track, st["speaker"], st["text"], st["index"])
        return {"new": [], "hits": [], "query": None}

    def route(st: TurnState) -> str:
        if st["speaker"] == "customer" and is_substantive(st["text"]):
            return "retrieve"
        return "alerts"

    def retrieve(st: TurnState) -> dict[str, Any]:
        session = st["session"]
        text = st["text"]
        carried = [t for t in session.track.context_terms() if t.lower() not in text.lower()]
        query = make_query(
            text, copilot.embedder, expansion=settings.query_expansion, context=carried
        )
        with RETRIEVAL_LATENCY.labels(copilot.index.name).time():
            hits = copilot.index.search(query, session.agent.groups, settings.top_k)
        return {"query": query, "hits": hits}

    def compose(st: TurnState) -> dict[str, Any]:
        hits, query, index = st["hits"], st["query"], st["index"]
        session = st["session"]
        if "[CARD]" in st["text"]:
            return {}  # a card number was spoken: the PCI alert is the only thing to show
        # Each article is suggested once per call; repeating a card the agent has seen is noise.
        confident = [
            h
            for h in hits
            if h.confidence >= settings.min_confidence
            and h.article.id not in session.suggested_articles
        ]
        if not confident:
            ABSTENTIONS.inc()
            return {}
        new: list[Suggestion] = []
        reply = None
        if copilot.llm is not None:
            context = [f"{sp}: {tx}" for sp, tx in st["session"].segments]
            reply, reason = llm_reply(copilot.llm, confident[:3], query, context, index)
            if reply is None:
                LLM_FALLBACKS.labels("reply", reason).inc()
        if reply is None:
            reply = extractive_reply(confident[0], query, index)
        new.append(reply)
        if len(confident) > 1:
            new.append(knowledge_card(confident[1:3], query, index))
        for sg in new:
            session.suggested_articles.update(c.article_id for c in sg.citations)
        return {"new": new}

    def propose_actions(st: TurnState) -> dict[str, Any]:
        session = st["session"]
        replies = [s for s in st["new"] if s.kind == "reply"]
        if not replies:
            return {}
        top = st["hits"][0].article
        if top.id != replies[0].citations[0].article_id:  # LLM may have led with another article
            top = next(
                h.article for h in st["hits"] if h.article.id == replies[0].citations[0].article_id
            )
        allowed = allowed_actions(session.agent.groups)
        terms = set(st["query"].terms)
        new = list(st["new"])
        for action in top.actions:
            key = f"{action}:{top.id}" if action == "send_article" else action
            if action not in allowed or key in session.offered_actions:
                continue
            session.offered_actions.add(key)
            new.append(
                Suggestion(
                    kind="action",
                    segment=st["index"],
                    action=action,
                    text=CATALOG[action].label,
                    source="rules",
                    citations=[citation(top, terms, limit=1)],
                )
            )
        return {"new": new}

    def alerts(st: TurnState) -> dict[str, Any]:
        session = st["session"]
        new = list(st.get("new", []))
        groups = session.agent.groups
        if session.track.card_cue and "card" not in session.alerts:
            session.alerts.add("card")
            pci = copilot.article_by_slug("pci-card-numbers", groups)
            if pci:
                session.suggested_articles.add(pci.id)
            new.append(
                Suggestion(
                    kind="alert",
                    segment=st["index"],
                    source="rules",
                    text="The customer started reading a card number. It was removed from the "
                    "transcript. Stop them and transfer to the secure payment line.",
                    citations=[citation(pci, {"card", "transfer"}, limit=2)] if pci else [],
                )
            )
        if escalation_needed(session.track) and "escalation" not in session.alerts:
            session.alerts.add("escalation")
            new.append(
                Suggestion(
                    kind="alert",
                    segment=st["index"],
                    source="rules",
                    text="The customer is escalating. Acknowledge the frustration "
                    "and consider asking a supervisor to join.",
                )
            )
            if "escalate_supervisor" not in session.offered_actions:
                session.offered_actions.add("escalate_supervisor")
                new.append(
                    Suggestion(
                        kind="action",
                        segment=st["index"],
                        source="rules",
                        action="escalate_supervisor",
                        text=CATALOG["escalate_supervisor"].label,
                    )
                )
        for s in new:
            SUGGESTIONS.labels(s.kind, s.source).inc()
        return {"new": new}

    g = StateGraph(TurnState)
    g.add_node("observe", observe)
    g.add_node("retrieve", retrieve)
    g.add_node("compose", compose)
    g.add_node("propose_actions", propose_actions)
    g.add_node("alerts", alerts)
    g.set_entry_point("observe")
    g.add_conditional_edges("observe", route, {"retrieve": "retrieve", "alerts": "alerts"})
    g.add_edge("retrieve", "compose")
    g.add_edge("compose", "propose_actions")
    g.add_edge("propose_actions", "alerts")
    g.add_edge("alerts", END)
    return g.compile()
