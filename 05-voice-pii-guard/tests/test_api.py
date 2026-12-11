import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from piiguard import api

SAMPLES = Path(__file__).resolve().parent.parent / "data" / "samples"
H = {"X-API-Key": "change-me-local-only"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("PIIGUARD_API_KEY", raising=False)
    monkeypatch.setenv("PIIGUARD_ENV", "test")
    api._api_key.cache_clear()
    yield TestClient(api.app)
    api._api_key.cache_clear()


def test_auth(client):
    assert client.post("/v1/redact/text", json={"text": "x"}).status_code == 401
    assert (
        client.post(
            "/v1/redact/text", json={"text": "x"}, headers={"X-API-Key": "nope"}
        ).status_code
        == 401
    )


def test_text_and_policies(client):
    r = client.post("/v1/redact/text", headers=H, json={"text": "pin 4321, zip 60614"})
    assert r.json()["text"] == "pin [PIN], zip 60614"
    r = client.post("/v1/redact/text", headers=H, json={"text": "zip is 60614", "policy": "strict"})
    assert r.json()["text"] == "zip is [ZIP]"
    custom = {"name": "mine", "actions": {"PIN": "keep"}}
    r = client.post("/v1/redact/text", headers=H, json={"text": "pin 4321", "policy": custom})
    assert r.json()["text"] == "pin 4321"
    assert (
        client.post("/v1/redact/text", headers=H, json={"text": "x", "policy": "nope"}).status_code
        == 422
    )
    assert set(client.get("/v1/policies", headers=H).json()) == {"pci", "analytics", "strict"}


def test_transcript_route(client):
    data = json.loads((SAMPLES / "sample_call.json").read_text())
    r = client.post("/v1/redact/transcript", headers=H, json={"transcript": data})
    body = r.json()
    assert r.status_code == 200 and body["format"] == "transcribe" and len(body["ranges"]) == 5
    bad = client.post("/v1/redact/transcript", headers=H, json={"transcript": {"x": 1}})
    assert bad.status_code == 422


def test_audio_route(client):
    files = {
        "audio": ("c.wav", (SAMPLES / "sample_call.wav").read_bytes(), "audio/wav"),
        "transcript": ("c.json", (SAMPLES / "sample_call.json").read_bytes(), "application/json"),
    }
    r = client.post("/v1/redact/audio", headers=H, files=files, data={"channel": "1"})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav"
    assert r.headers["x-redacted-ranges"] == "5" and r.content[:4] == b"RIFF"
    files["audio"] = ("c.wav", b"not a wav", "audio/wav")
    assert client.post("/v1/redact/audio", headers=H, files=files).status_code == 422


def test_audio_too_large(client, monkeypatch):
    monkeypatch.setattr(api, "MAX_AUDIO_BYTES", 10)
    files = {"audio": ("c.wav", b"x" * 20, "audio/wav"), "transcript": ("t.json", b"{}", "a/j")}
    assert client.post("/v1/redact/audio", headers=H, files=files).status_code == 413


def test_health_metrics_and_prod_key(client, monkeypatch):
    assert client.get("/health/live").json() == {"status": "ok"}
    client.post("/v1/redact/text", headers=H, json={"text": "pin 4321"})
    assert 'piiguard_redactions_total{surface="text",type="PIN"}' in client.get("/metrics").text
    monkeypatch.setenv("PIIGUARD_ENV", "prod")
    api._api_key.cache_clear()
    with pytest.raises(RuntimeError):
        api._api_key()
