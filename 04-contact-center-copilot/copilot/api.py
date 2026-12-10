"""HTTP and WebSocket API.

Every /v1 route authenticates the agent from the X-API-Key header. A session belongs to the agent
who opened it; anyone else gets 404. Restricted articles also return 404 rather than 403, so the
API never confirms that an article exists to someone who cannot read it.
"""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, WebSocket, status
from fastapi.websockets import WebSocketDisconnect
from pydantic import BaseModel, Field, ValidationError

from copilot.actions import PolicyError
from copilot.agents import Agent
from copilot.kb import Article
from copilot.retrieval.base import make_query
from copilot.service import Conflict, Copilot, NotFound
from copilot.suggest import Suggestion, citation
from copilot.summary import Summary


class OpenSession(BaseModel):
    customer_ref: str | None = Field(default=None, description="CRM reference from attached data")


class SessionOut(BaseModel):
    session_id: str
    agent_id: str
    groups: list[str]
    customer_ref: str | None


class SegmentIn(BaseModel):
    speaker: Literal["customer", "agent"]
    text: str = Field(min_length=1)


class SegmentOut(BaseModel):
    segment: int
    suggestions: list[Suggestion]


class Decision(BaseModel):
    approve: bool = True
    amount: float | None = Field(default=None, gt=0, le=10000)


class ActionIn(BaseModel):
    action: str = Field(min_length=1, max_length=64)
    amount: float | None = Field(default=None, gt=0, le=10000)


class SearchHit(BaseModel):
    article_id: str
    title: str
    category: str
    confidence: float
    quote: str


def build_router(copilot: Copilot, authenticate) -> APIRouter:
    router = APIRouter(prefix="/v1")

    def agent(x_api_key: Annotated[str | None, Header()] = None) -> Agent:
        found = authenticate(x_api_key)
        if found is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid or missing API key")
        return found

    def missing() -> HTTPException:
        return HTTPException(status.HTTP_404_NOT_FOUND, "not found")

    @router.post("/sessions", response_model=SessionOut, status_code=201)
    def open_session(body: OpenSession, who: Agent = Depends(agent)) -> SessionOut:
        try:
            s = copilot.open(who, body.customer_ref)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except Conflict as exc:
            raise HTTPException(503, str(exc)) from exc
        return SessionOut(
            session_id=s.id, agent_id=who.id, groups=sorted(who.groups), customer_ref=s.customer_ref
        )

    @router.post("/sessions/{session_id}/segments", response_model=SegmentOut)
    def add_segment(session_id: str, body: SegmentIn, who: Agent = Depends(agent)) -> SegmentOut:
        try:
            new = copilot.add_segment(session_id, who, body.speaker, body.text)
            index = len(copilot.get(session_id, who).segments) - 1
        except NotFound as exc:
            raise missing() from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from exc
        return SegmentOut(segment=index, suggestions=new)

    @router.get("/sessions/{session_id}/suggestions", response_model=list[Suggestion])
    def suggestions(session_id: str, who: Agent = Depends(agent)) -> list[Suggestion]:
        try:
            return copilot.get(session_id, who).suggestions
        except NotFound as exc:
            raise missing() from exc

    @router.get("/sessions/{session_id}/transcript")
    def transcript(session_id: str, who: Agent = Depends(agent)) -> list[dict]:
        try:
            s = copilot.get(session_id, who)
        except NotFound as exc:
            raise missing() from exc
        return [{"segment": i, "speaker": sp, "text": tx} for i, (sp, tx) in enumerate(s.segments)]

    @router.post(
        "/sessions/{session_id}/suggestions/{suggestion_id}/decision", response_model=Suggestion
    )
    def decide(
        session_id: str, suggestion_id: str, body: Decision, who: Agent = Depends(agent)
    ) -> Suggestion:
        try:
            return copilot.decide(
                session_id, who, suggestion_id, approve=body.approve, amount=body.amount
            )
        except NotFound as exc:
            raise missing() from exc
        except PolicyError as exc:
            code = 403 if exc.code == "forbidden" else 422
            raise HTTPException(code, {"code": exc.code, "message": str(exc)}) from exc
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from exc

    @router.post("/sessions/{session_id}/actions", response_model=Suggestion, status_code=201)
    def act(session_id: str, body: ActionIn, who: Agent = Depends(agent)) -> Suggestion:
        try:
            return copilot.act(session_id, who, body.action, body.amount)
        except NotFound as exc:
            raise missing() from exc
        except PolicyError as exc:
            code = 403 if exc.code == "forbidden" else 422
            raise HTTPException(code, {"code": exc.code, "message": str(exc)}) from exc
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from exc

    @router.get("/sessions/{session_id}/audit")
    def audit(session_id: str, who: Agent = Depends(agent)) -> list[dict]:
        try:
            return copilot.get(session_id, who).audit
        except NotFound as exc:
            raise missing() from exc

    @router.post("/sessions/{session_id}/end", response_model=Summary)
    def end(session_id: str, who: Agent = Depends(agent)) -> Summary:
        try:
            return copilot.end(session_id, who)
        except NotFound as exc:
            raise missing() from exc

    @router.get("/kb/search", response_model=list[SearchHit])
    def search(
        q: Annotated[str, Query(min_length=2, max_length=300)],
        k: Annotated[int, Query(ge=1, le=10)] = 5,
        who: Agent = Depends(agent),
    ) -> list[SearchHit]:
        query = make_query(q, copilot.embedder, expansion=copilot.settings.query_expansion)
        hits = copilot.index.search(query, who.groups, k)
        terms = set(query.terms) | set(query.expanded)
        return [
            SearchHit(
                article_id=h.article.id,
                title=h.article.title,
                category=h.article.category,
                confidence=h.confidence,
                quote=citation(h.article, terms, limit=1).quotes[0],
            )
            for h in hits
        ]

    @router.get("/kb/articles/{article_id}", response_model=Article)
    def article(article_id: str, who: Agent = Depends(agent)) -> Article:
        found = copilot.index.get(article_id, who.groups)
        if found is None:
            raise missing()
        return found

    @router.websocket("/sessions/{session_id}/stream")
    async def stream(ws: WebSocket, session_id: str) -> None:
        """Send {"speaker", "text"} messages; receive {"segment", "suggestions"} for each.

        Authenticates with the X-API-Key header on the upgrade request. Server-side transcript
        sources (Contact Lens, AudioHook bridges) can set headers; browsers cannot, so a browser
        agent desktop would use a short-lived ticket instead (roadmap, milestone 2).
        """
        who = authenticate(ws.headers.get("x-api-key"))
        if who is None:
            await ws.close(code=4401)
            return
        try:
            copilot.get(session_id, who)
        except NotFound:
            await ws.close(code=4404)
            return
        await ws.accept()
        try:
            while True:
                raw = await ws.receive_json()
                try:
                    seg = SegmentIn.model_validate(raw)
                    new = copilot.add_segment(session_id, who, seg.speaker, seg.text)
                    index = len(copilot.get(session_id, who).segments) - 1
                except (ValidationError, ValueError) as exc:
                    await ws.send_json({"error": "invalid_segment", "detail": str(exc)[:200]})
                    continue
                except (Conflict, NotFound) as exc:
                    await ws.send_json({"error": "session_unavailable", "detail": str(exc)})
                    await ws.close(code=4409)
                    return
                await ws.send_json(
                    SegmentOut(segment=index, suggestions=new).model_dump(mode="json")
                )
        except WebSocketDisconnect:
            return

    return router
