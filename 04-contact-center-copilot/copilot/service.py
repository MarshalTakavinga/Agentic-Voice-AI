"""Copilot sessions: one per live call, owned by the agent who opened it."""

from __future__ import annotations

import re
import threading
import time
import uuid
from dataclasses import dataclass, field

from copilot.actions import CrmPort, MockCrm, PolicyError, check
from copilot.agents import Agent
from copilot.config import Settings
from copilot.embeddings import build_embedder
from copilot.graph import build_graph
from copilot.kb import Article
from copilot.llm import LLM, AnthropicClient, Budget
from copilot.observability import ACTIONS, LLM_FALLBACKS, SEGMENT_LATENCY, SEGMENTS, SUMMARIES, log
from copilot.redaction import mask
from copilot.retrieval import build_index
from copilot.retrieval.base import Index
from copilot.suggest import Suggestion
from copilot.summary import ActionTaken, ArticleRef, Summary, build_summary, llm_notes
from copilot.tracker import TrackState

CUSTOMER_REF = re.compile(r"^[A-Z]{2,6}-[A-Z0-9]{1,16}$")


class NotFound(Exception):
    pass


class Conflict(Exception):
    pass


@dataclass
class Session:
    id: str
    agent: Agent
    customer_ref: str | None
    created: float = field(default_factory=time.time)
    last_seen: float = field(default_factory=time.time)
    segments: list[tuple[str, str]] = field(default_factory=list)  # (speaker, masked text)
    track: TrackState = field(default_factory=TrackState)
    suggestions: list[Suggestion] = field(default_factory=list)
    offered_actions: set[str] = field(default_factory=set)
    suggested_articles: set[str] = field(default_factory=set)
    alerts: set[str] = field(default_factory=set)
    actions_taken: list[ActionTaken] = field(default_factory=list)
    audit: list[dict] = field(default_factory=list)
    summary: Summary | None = None
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)


class Copilot:
    def __init__(
        self,
        settings: Settings,
        index: Index | None = None,
        embedder=None,
        crm: CrmPort | None = None,
        llm: LLM | None = None,
    ):
        self.settings = settings
        if embedder is None:
            embedder = getattr(index, "embedder", None) or build_embedder(
                settings.embedder,
                st_model=settings.st_model,
                bedrock_embed_model=settings.bedrock_embed_model,
                aws_region=settings.aws_region,
            )
        self.embedder = embedder
        self.index = index or build_index(settings)
        self.crm = crm or MockCrm()
        if llm is None and settings.llm_enabled and settings.anthropic_api_key.get_secret_value():
            llm = LLM(
                AnthropicClient(
                    settings.anthropic_api_key.get_secret_value(),
                    settings.llm_model,
                    settings.llm_timeout_s,
                ),
                Budget(settings.llm_daily_budget_usd, settings.llm_model),
                settings.llm_max_tokens,
            )
        self.llm = llm
        self.graph = build_graph(self)
        self._sessions: dict[str, Session] = {}
        self._lock = threading.Lock()
        self._slugs: dict[str, str] = {}

    # ------------------------------------------------------------------ helpers
    def article_by_slug(self, slug: str, groups: frozenset[str]) -> Article | None:
        if not self._slugs:
            self._slugs = {
                a.slug: a.id for a in self.index.visible(frozenset({"supervisor", "tier1"}))
            }
        aid = self._slugs.get(slug)
        return self.index.get(aid, groups) if aid else None

    def _expire(self) -> None:
        cutoff = time.time() - self.settings.session_ttl_s
        for sid in [s for s, v in self._sessions.items() if v.last_seen < cutoff]:
            del self._sessions[sid]

    def get(self, session_id: str, agent: Agent) -> Session:
        with self._lock:
            self._expire()
            session = self._sessions.get(session_id)
        # Another agent's session is reported as missing, not forbidden: no existence oracle.
        if session is None or session.agent.id != agent.id:
            raise NotFound(session_id)
        session.last_seen = time.time()
        return session

    # ------------------------------------------------------------------ lifecycle
    def open(self, agent: Agent, customer_ref: str | None = None) -> Session:
        if customer_ref is not None and not CUSTOMER_REF.match(customer_ref):
            raise ValueError("customer_ref must look like CUST-12345")
        with self._lock:
            self._expire()
            if len(self._sessions) >= self.settings.max_sessions:
                raise Conflict("too many open sessions")
            session = Session(
                id="cs_" + uuid.uuid4().hex[:16], agent=agent, customer_ref=customer_ref
            )
            self._sessions[session.id] = session
        log.info("session_opened", session_id=session.id, agent_id=agent.id)
        return session

    def add_segment(
        self, session_id: str, agent: Agent, speaker: str, text: str
    ) -> list[Suggestion]:
        if speaker not in ("customer", "agent"):
            raise ValueError("speaker must be 'customer' or 'agent'")
        if not text.strip() or len(text) > self.settings.max_segment_chars:
            raise ValueError(f"text must be 1 to {self.settings.max_segment_chars} characters")
        session = self.get(session_id, agent)
        with session.lock:
            if session.summary is not None:
                raise Conflict("session has ended")
            if len(session.segments) >= self.settings.max_segments:
                raise Conflict("segment limit reached")
            masked = mask(text)  # the raw text is never stored
            index = len(session.segments)
            session.segments.append((speaker, masked))
            SEGMENTS.labels(speaker).inc()
            with SEGMENT_LATENCY.time():
                out = self.graph.invoke(
                    {"session": session, "speaker": speaker, "text": masked, "index": index}
                )
            new = out.get("new", [])
            session.suggestions.extend(new)
            return new

    def decide(
        self,
        session_id: str,
        agent: Agent,
        suggestion_id: str,
        *,
        approve: bool,
        amount: float | None = None,
    ) -> Suggestion:
        session = self.get(session_id, agent)
        with session.lock:
            if session.summary is not None:
                raise Conflict("session has ended")
            sg = next((s for s in session.suggestions if s.id == suggestion_id), None)
            if sg is None or sg.kind != "action":
                raise NotFound(suggestion_id)
            if sg.status != "open":  # idempotent: a retried approval returns the first result
                return sg
            if not approve:
                sg.status = "dismissed"
                session.audit.append(
                    {
                        "suggestion": sg.id,
                        "action": sg.action,
                        "decision": "dismissed",
                        "agent": agent.id,
                    }
                )
                return sg
            try:
                check(sg.action, agent.groups, session.customer_ref, amount)
            except PolicyError as exc:
                ACTIONS.labels(sg.action, exc.code).inc()
                session.audit.append(
                    {
                        "suggestion": sg.id,
                        "action": sg.action,
                        "decision": "denied",
                        "reason": exc.code,
                        "agent": agent.id,
                    }
                )
                raise
            params = {"article_id": sg.citations[0].article_id} if sg.citations else {}
            if amount is not None:
                params["amount"] = round(amount, 2)
            record = self.crm.execute(sg.action, session.customer_ref, params)
            sg.status, sg.result = "approved", record
            detail = f"${amount:.2f}" if amount is not None else params.get("article_id", "")
            session.actions_taken.append(
                ActionTaken(action=sg.action, reference=record["reference"], detail=detail)
            )
            session.audit.append(
                {
                    "suggestion": sg.id,
                    "action": sg.action,
                    "decision": "approved",
                    "reference": record["reference"],
                    "agent": agent.id,
                }
            )
            ACTIONS.labels(sg.action, "approved").inc()
            log.info(
                "action_approved",
                session_id=session.id,
                action=sg.action,
                reference=record["reference"],
            )
            return sg

    def act(
        self, session_id: str, agent: Agent, action: str, amount: float | None = None
    ) -> Suggestion:
        """An action the agent starts without a suggestion (a manual "open case" button).
        Recorded as an action suggestion with source "agent", then approved through exactly
        the same policy check as a copilot proposal."""
        session = self.get(session_id, agent)
        with session.lock:
            if session.summary is not None:
                raise Conflict("session has ended")
            sg = Suggestion(
                kind="action",
                segment=max(0, len(session.segments) - 1),
                action=action,
                text=f"Agent action: {action}",
                source="agent",
            )
            session.suggestions.append(sg)
        try:
            return self.decide(session_id, agent, sg.id, approve=True, amount=amount)
        except PolicyError:
            sg.status = "dismissed"
            raise

    def end(self, session_id: str, agent: Agent) -> Summary:
        session = self.get(session_id, agent)
        with session.lock:
            if session.summary is not None:
                return session.summary
            seen: dict[str, ArticleRef] = {}
            for s in session.suggestions:
                if s.kind in ("reply", "alert"):
                    for c in s.citations:
                        seen.setdefault(c.article_id, ArticleRef(id=c.article_id, title=c.title))
            summary = build_summary(
                session_id=session.id,
                agent_id=agent.id,
                customer_ref=session.customer_ref,
                segments=len(session.segments),
                state=session.track,
                actions=session.actions_taken,
                articles=list(seen.values()),
                escalation_flagged="escalation" in session.alerts,
            )
            if self.llm is not None:
                summary, reason = llm_notes(
                    self.llm, summary, [f"{sp}: {tx}" for sp, tx in session.segments]
                )
                if reason != "ok":
                    LLM_FALLBACKS.labels("summary", reason).inc()
            Summary.model_validate(summary.model_dump())  # schema check on the final object
            session.summary = summary
            SUMMARIES.labels(summary.notes_source).inc()
            return summary
