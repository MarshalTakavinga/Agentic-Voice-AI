"""Redact word-timestamped transcripts and return the audio time ranges to remove.

Reads the three shapes call recordings usually come with:

* Amazon Transcribe: ``results.items[]`` with ``start_time``/``end_time`` strings, punctuation
  items without times, optional ``speaker_label`` or ``channel_label``.
* OpenAI Whisper / faster-whisper ``verbose_json``: ``segments[].words[]`` (or top-level
  ``words[]``) with ``word``, ``start``, ``end``.
* Generic: ``{"words": [{"text", "start", "end", "speaker"?}]}``.

The words are joined into one text (per speaker, so a number split across turns is not merged
with the other party's words), redacted with the same engine as plain text, and every word that
overlaps a redacted span is replaced and its time range returned for the audio redactor.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from piiguard.guard import Entity, Guard


class Word(BaseModel):
    text: str
    start: float
    end: float
    speaker: str | None = None


class TimeRange(BaseModel):
    start: float
    end: float
    type: str
    speaker: str | None = None


class TranscriptResult(BaseModel):
    format: str
    words: list[Word]  # redacted words, same timing as the input
    text: str  # redacted plain text
    ranges: list[TimeRange]  # merged audio ranges to beep or silence
    entities: list[Entity]


def detect_format(data: dict[str, Any]) -> str:
    if isinstance(data.get("results"), dict) and "items" in data["results"]:
        return "transcribe"
    if "segments" in data:
        return "whisper"
    if "words" in data:
        return "generic"
    raise ValueError("unrecognized transcript: expected Transcribe, Whisper or generic words JSON")


def parse(data: dict[str, Any], fmt: str | None = None) -> tuple[str, list[Word]]:
    fmt = fmt or detect_format(data)
    words: list[Word] = []
    if fmt == "transcribe":
        for item in data["results"]["items"]:
            content = item["alternatives"][0]["content"]
            if item.get("type") == "punctuation":
                if words:
                    words[-1] = words[-1].model_copy(update={"text": words[-1].text + content})
                continue
            words.append(
                Word(
                    text=content,
                    start=float(item["start_time"]),
                    end=float(item["end_time"]),
                    speaker=item.get("speaker_label") or item.get("channel_label"),
                )
            )
    elif fmt == "whisper":
        raw = [w for seg in data.get("segments", []) for w in seg.get("words", [])]
        raw = raw or data.get("words", [])
        for w in raw:
            text = str(w["word"]).strip()
            if text:
                words.append(
                    Word(
                        text=text,
                        start=float(w["start"]),
                        end=float(w["end"]),
                        speaker=w.get("speaker"),
                    )
                )
    elif fmt == "generic":
        for w in data["words"]:
            words.append(
                Word(
                    text=str(w["text"]).strip(),
                    start=float(w["start"]),
                    end=float(w["end"]),
                    speaker=w.get("speaker"),
                )
            )
    else:
        raise ValueError(f"unknown format {fmt!r}")
    for w in words:
        if w.end < w.start or w.start < 0:
            raise ValueError("word timings must be non-negative and end after start")
    return fmt, words


def redact_words(
    words: list[Word], guard: Guard, pad: float = 0.1, fmt: str = "generic"
) -> TranscriptResult:
    out = [w.model_copy() for w in words]
    ranges: list[TimeRange] = []
    entities: list[Entity] = []
    texts: list[str] = []
    # Group consecutive words by speaker: each turn is redacted on its own text.
    i = 0
    while i < len(words):
        j = i
        while j < len(words) and words[j].speaker == words[i].speaker:
            j += 1
        turn = words[i:j]
        offsets, parts, pos = [], [], 0
        for w in turn:
            offsets.append((pos, pos + len(w.text)))
            parts.append(w.text)
            pos += len(w.text) + 1
        text = " ".join(parts)
        result = guard.redact(text)
        texts.append(result.text)
        for e in result.entities:
            if e.action == "keep":
                continue
            entities.append(e)
            hit = [k for k, (s, en) in enumerate(offsets) if s < e.end and en > e.start]
            for n, k in enumerate(hit):
                out[i + k] = out[i + k].model_copy(update={"text": e.replacement if n == 0 else ""})
            if hit:
                ranges.append(
                    TimeRange(
                        start=max(0.0, turn[hit[0]].start - pad),
                        end=turn[hit[-1]].end + pad,
                        type=e.type,
                        speaker=turn[0].speaker,
                    )
                )
        i = j
    return TranscriptResult(
        format=fmt,
        words=[w for w in out if w.text],
        text="\n".join(texts),
        ranges=merge(ranges),
        entities=entities,
    )


def merge(ranges: list[TimeRange]) -> list[TimeRange]:
    merged: list[TimeRange] = []
    for r in sorted(ranges, key=lambda r: (r.speaker or "", r.start)):
        last = merged[-1] if merged else None
        if last and last.speaker == r.speaker and r.start <= last.end:
            types = last.type if r.type in last.type.split("+") else f"{last.type}+{r.type}"
            merged[-1] = last.model_copy(update={"end": max(last.end, r.end), "type": types})
        else:
            merged.append(r)
    return sorted(merged, key=lambda r: r.start)


def redact_transcript(
    data: dict[str, Any], guard: Guard, fmt: str | None = None, pad: float = 0.1
) -> TranscriptResult:
    fmt, words = parse(data, fmt)
    return redact_words(words, guard, pad=pad, fmt=fmt)
