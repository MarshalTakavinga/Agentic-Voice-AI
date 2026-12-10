import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from tests.conftest import hdr


def open_session(client, role="tier1", ref="CUST-10000002"):
    r = client.post("/v1/sessions", json={"customer_ref": ref}, headers=hdr(role))
    assert r.status_code == 201
    return r.json()["session_id"]


def test_auth_required(client):
    assert client.post("/v1/sessions", json={}).status_code == 401
    assert client.post("/v1/sessions", json={}, headers={"X-API-Key": "bad"}).status_code == 401
    assert client.get("/v1/kb/search", params={"q": "router"}).status_code == 401


def test_session_flow(client):
    r = client.post("/v1/sessions", json={"customer_ref": "CUST-10000002"}, headers=hdr("tier1"))
    body = r.json()
    assert body["groups"] == ["tier1"] and body["agent_id"] == "a.rivera"
    sid = body["session_id"]
    seg = client.post(
        f"/v1/sessions/{sid}/segments",
        headers=hdr("tier1"),
        json={"speaker": "customer", "text": "The LOS light on my NW-500 is red"},
    )
    assert seg.status_code == 200 and seg.json()["segment"] == 0
    kinds = [s["kind"] for s in seg.json()["suggestions"]]
    assert kinds[0] == "reply" and "action" in kinds
    action = next(s for s in seg.json()["suggestions"] if s["action"] == "schedule_technician")
    d = client.post(
        f"/v1/sessions/{sid}/suggestions/{action['id']}/decision",
        headers=hdr("tier1"),
        json={"approve": True},
    )
    assert d.status_code == 200 and d.json()["result"]["reference"].startswith("WO")
    assert len(client.get(f"/v1/sessions/{sid}/suggestions", headers=hdr("tier1")).json()) >= 3
    client.post(
        f"/v1/sessions/{sid}/segments",
        headers=hdr("tier1"),
        json={"speaker": "customer", "text": "my account is 10000002"},
    )
    tr = client.get(f"/v1/sessions/{sid}/transcript", headers=hdr("tier1")).json()
    assert tr[1]["text"] == "my account is [NUM ••0002]"
    audit = client.get(f"/v1/sessions/{sid}/audit", headers=hdr("tier1")).json()
    assert audit[0]["decision"] == "approved"
    summary = client.post(f"/v1/sessions/{sid}/end", headers=hdr("tier1")).json()
    assert summary["schema_version"] == "1.0" and summary["disposition"] == "follow_up_scheduled"
    late = client.post(
        f"/v1/sessions/{sid}/segments",
        headers=hdr("tier1"),
        json={"speaker": "customer", "text": "one more question please"},
    )
    assert late.status_code == 409


def test_other_agents_cannot_see_a_session(client):
    sid = open_session(client)
    for method, path in [
        ("get", "suggestions"),
        ("get", "transcript"),
        ("get", "audit"),
        ("post", "end"),
    ]:
        r = getattr(client, method)(f"/v1/sessions/{sid}/{path}", headers=hdr("billing"))
        assert r.status_code == 404
    r = client.post(
        f"/v1/sessions/{sid}/segments",
        headers=hdr("billing"),
        json={"speaker": "customer", "text": "hello there"},
    )
    assert r.status_code == 404


def test_validation_errors(client):
    r = client.post("/v1/sessions", json={"customer_ref": "drop table"}, headers=hdr("tier1"))
    assert r.status_code == 422
    sid = open_session(client)
    r = client.post(
        f"/v1/sessions/{sid}/segments",
        headers=hdr("tier1"),
        json={"speaker": "robot", "text": "hi"},
    )
    assert r.status_code == 422
    r = client.post(
        f"/v1/sessions/{sid}/segments",
        headers=hdr("tier1"),
        json={"speaker": "customer", "text": "x" * 5000},
    )
    assert r.status_code == 422


def test_actions_policy_over_http(client):
    sid = open_session(client)
    r = client.post(
        f"/v1/sessions/{sid}/actions",
        headers=hdr("tier1"),
        json={"action": "apply_credit", "amount": 10},
    )
    assert r.status_code == 403 and r.json()["detail"]["code"] == "forbidden"
    r = client.post(
        f"/v1/sessions/{sid}/actions", headers=hdr("tier1"), json={"action": "create_case"}
    )
    assert r.status_code == 201 and r.json()["source"] == "agent"
    r = client.post(
        f"/v1/sessions/{sid}/actions",
        headers=hdr("tier1"),
        json={"action": "create_case", "amount": 5},
    )
    assert r.status_code == 422
    bill = open_session(client, "billing")
    r = client.post(
        f"/v1/sessions/{bill}/actions",
        headers=hdr("billing"),
        json={"action": "apply_credit", "amount": 51},
    )
    assert r.status_code == 422 and r.json()["detail"]["code"] == "over_limit"
    r = client.post(
        f"/v1/sessions/{sid}/suggestions/sg_missing/decision",
        headers=hdr("tier1"),
        json={"approve": True},
    )
    assert r.status_code == 404
    client.post(f"/v1/sessions/{sid}/end", headers=hdr("tier1"))
    r = client.post(
        f"/v1/sessions/{sid}/actions", headers=hdr("tier1"), json={"action": "create_case"}
    )
    assert r.status_code == 409
    assert (
        client.post(
            "/v1/sessions/cs_nope/actions", headers=hdr("tier1"), json={"action": "create_case"}
        ).status_code
        == 404
    )


def test_kb_search_and_articles_respect_groups(client, articles):
    restricted = next(a for a in articles if a.slug == "credit-limits")
    t1 = client.get(
        "/v1/kb/search",
        params={"q": "credit limit billing specialists", "k": 10},
        headers=hdr("tier1"),
    ).json()
    assert restricted.id not in [h["article_id"] for h in t1]
    bill = client.get(
        "/v1/kb/search", params={"q": "credit limit billing specialists"}, headers=hdr("billing")
    ).json()
    assert bill[0]["article_id"] == restricted.id and bill[0]["quote"] in restricted.body
    assert client.get(f"/v1/kb/articles/{restricted.id}", headers=hdr("tier1")).status_code == 404
    assert (
        client.get(f"/v1/kb/articles/{restricted.id}", headers=hdr("billing")).json()["slug"]
        == "credit-limits"
    )
    assert client.get("/v1/kb/articles/KB-0", headers=hdr("billing")).status_code == 404


def test_websocket_stream(client):
    sid = open_session(client)
    with client.websocket_connect(f"/v1/sessions/{sid}/stream", headers=hdr("tier1")) as ws:
        ws.send_json({"speaker": "customer", "text": "How much is the paper bill fee?"})
        msg = ws.receive_json()
        assert msg["segment"] == 0 and msg["suggestions"][0]["kind"] == "reply"
        ws.send_json({"speaker": "nobody", "text": ""})
        assert ws.receive_json()["error"] == "invalid_segment"
        client.post(f"/v1/sessions/{sid}/end", headers=hdr("tier1"))
        ws.send_json({"speaker": "customer", "text": "still there?"})
        assert ws.receive_json()["error"] == "session_unavailable"


def test_websocket_rejects_bad_auth_and_foreign_sessions(client):
    sid = open_session(client)
    url = f"/v1/sessions/{sid}/stream"
    with pytest.raises(WebSocketDisconnect) as e, client.websocket_connect(url) as ws:
        ws.receive_json()
    assert e.value.code == 4401
    with (
        pytest.raises(WebSocketDisconnect) as e,
        client.websocket_connect(url, headers=hdr("billing")) as ws,
    ):
        ws.receive_json()
    assert e.value.code == 4404


def test_health_and_metrics(client):
    assert client.get("/health/live").json() == {"status": "ok"}
    ready = client.get("/health/ready").json()
    assert ready["store"] == "memory" and ready["embedder"] == "hashing-v1"
    sid = open_session(client)
    client.post(
        f"/v1/sessions/{sid}/segments",
        headers=hdr("tier1"),
        json={"speaker": "customer", "text": "How much is the paper bill fee?"},
    )
    text = client.get("/metrics").text
    assert "copilot_segments_total" in text and "copilot_suggestions_total" in text


def test_session_capacity(settings, index, embedder):
    from copilot.config import Settings
    from copilot.main import create_app
    from copilot.service import Copilot

    s = Settings(env="test", max_sessions=1)
    client = TestClient(create_app(s, Copilot(s, index=index, embedder=embedder)))
    open_session(client)
    assert client.post("/v1/sessions", json={}, headers=hdr("tier1")).status_code == 503


def test_lazy_module_app(monkeypatch):
    monkeypatch.setenv("COPILOT_ENV", "test")
    from copilot.config import get_settings
    from copilot.main import _App

    get_settings.cache_clear()
    with TestClient(_App()) as client:
        assert client.get("/health/live").status_code == 200
    get_settings.cache_clear()
