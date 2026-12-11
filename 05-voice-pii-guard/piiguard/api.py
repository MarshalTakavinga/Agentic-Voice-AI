"""HTTP service: redact text, transcripts and call audio. Nothing submitted is stored.

uvicorn piiguard.api:app --port 8000      then open http://localhost:8000/docs
"""

from __future__ import annotations

import json
import os
import secrets
from functools import lru_cache
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Response, UploadFile
from prometheus_client import CONTENT_TYPE_LATEST, Counter, generate_latest
from pydantic import BaseModel, Field

from piiguard import __version__
from piiguard.audio import redact_audio
from piiguard.guard import Guard, Result
from piiguard.policy import BUILTIN, Policy
from piiguard.transcripts import TranscriptResult, redact_transcript

MAX_TEXT = 100_000
MAX_AUDIO_BYTES = 50 * 1024 * 1024
MAX_TRANSCRIPT_BYTES = 10 * 1024 * 1024

REDACTIONS = Counter("piiguard_redactions_total", "Entities redacted", ["type", "surface"])
REQUESTS = Counter("piiguard_requests_total", "Redaction requests", ["surface"])


class TextIn(BaseModel):
    text: str = Field(max_length=MAX_TEXT)
    policy: str | Policy = "pci"


class TranscriptIn(BaseModel):
    transcript: dict[str, Any]
    format: Literal["transcribe", "whisper", "generic"] | None = None
    policy: str | Policy = "pci"
    pad_seconds: float = Field(default=0.1, ge=0, le=1)


@lru_cache
def _api_key() -> str:
    key = os.environ.get("PIIGUARD_API_KEY", "")
    if not key and os.environ.get("PIIGUARD_ENV", "local") not in ("local", "test"):
        raise RuntimeError("PIIGUARD_API_KEY must be set outside local/test")
    return key or "change-me-local-only"


def _auth(x_api_key: Annotated[str | None, Header()] = None) -> None:
    if not x_api_key or not secrets.compare_digest(x_api_key.encode(), _api_key().encode()):
        raise HTTPException(401, "invalid or missing API key")


def _guard(policy: str | Policy) -> Guard:
    if isinstance(policy, Policy):
        return Guard(policy=policy)
    if policy not in BUILTIN:
        raise HTTPException(422, f"unknown policy {policy!r}; built in: {sorted(BUILTIN)}")
    return Guard(policy=BUILTIN[policy])


def _count(result_entities, surface: str) -> None:
    REQUESTS.labels(surface).inc()
    for e in result_entities:
        if e.action != "keep":
            REDACTIONS.labels(e.type, surface).inc()


app = FastAPI(
    title="Voice PII Guard",
    version=__version__,
    description="Redacts card numbers, SSNs, account numbers, contact details and more from "
    "text, word-timed transcripts and call audio, including numbers read aloud. Synthetic data "
    "only; submitted content is processed in memory and never stored.",
)


@app.post("/v1/redact/text", response_model=Result, dependencies=[Depends(_auth)])
def redact_text(body: TextIn) -> Result:
    result = _guard(body.policy).redact(body.text)
    _count(result.entities, "text")
    return result


@app.post("/v1/redact/transcript", response_model=TranscriptResult, dependencies=[Depends(_auth)])
def redact_transcript_route(body: TranscriptIn) -> TranscriptResult:
    try:
        result = redact_transcript(
            body.transcript, _guard(body.policy), body.format, body.pad_seconds
        )
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(422, f"could not read transcript: {exc}") from exc
    _count(result.entities, "transcript")
    return result


@app.post(
    "/v1/redact/audio",
    dependencies=[Depends(_auth)],
    responses={200: {"content": {"audio/wav": {}}}},
)
async def redact_audio_route(
    audio: UploadFile = File(description="16-bit PCM WAV"),
    transcript: UploadFile = File(description="word-timed transcript JSON for the same audio"),
    mode: Literal["beep", "silence"] = Form("beep"),
    channel: int | None = Form(None, description="only edit this channel (e.g. the customer)"),
    policy: str = Form("pci"),
) -> Response:
    raw_audio = await audio.read(MAX_AUDIO_BYTES + 1)
    raw_transcript = await transcript.read(MAX_TRANSCRIPT_BYTES + 1)
    if len(raw_audio) > MAX_AUDIO_BYTES or len(raw_transcript) > MAX_TRANSCRIPT_BYTES:
        raise HTTPException(413, "file too large")
    try:
        result = redact_transcript(json.loads(raw_transcript), _guard(policy))
        out = redact_audio(raw_audio, result.ranges, mode=mode, channel=channel)
    except (ValueError, KeyError, TypeError, EOFError) as exc:
        raise HTTPException(422, f"could not process: {exc}") from exc
    _count(result.entities, "audio")
    return Response(
        out,
        media_type="audio/wav",
        headers={
            "X-Redacted-Ranges": str(len(result.ranges)),
            "X-Redacted-Seconds": f"{sum(r.end - r.start for r in result.ranges):.2f}",
        },
    )


@app.get("/v1/policies", dependencies=[Depends(_auth)])
def policies() -> dict[str, Policy]:
    return BUILTIN


@app.get("/health/live", include_in_schema=False)
def live() -> dict:
    return {"status": "ok"}


@app.get("/metrics", include_in_schema=False)
def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
