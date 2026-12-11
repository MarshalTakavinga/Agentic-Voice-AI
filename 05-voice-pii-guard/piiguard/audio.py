"""Remove sensitive stretches from call audio: a tone or silence over each time range.

Works on 16-bit PCM WAV, mono or multi-channel, with numpy only. For a dual-channel recording
(customer on one channel, agent on the other) ``channel`` limits the edit to one side, so the
agent's words are untouched. Edges get a 5 ms fade so the edit doesn't click. Other formats can be
converted first: ``ffmpeg -i call.mp3 -ac 2 -ar 8000 -sample_fmt s16 call.wav``.
"""

from __future__ import annotations

import io
import wave
from typing import Literal

import numpy as np

from piiguard.transcripts import TimeRange

BEEP_HZ = 1000.0
BEEP_LEVEL = 0.25  # of full scale, about -12 dBFS
FADE_S = 0.005
MAX_SECONDS = 4 * 3600


def read_wav(data: bytes) -> tuple[np.ndarray, int]:
    try:
        return _read_wav(data)
    except (wave.Error, EOFError) as exc:
        raise ValueError(f"not a readable WAV file: {exc}") from exc


def _read_wav(data: bytes) -> tuple[np.ndarray, int]:
    with wave.open(io.BytesIO(data), "rb") as w:
        if w.getsampwidth() != 2:
            raise ValueError("only 16-bit PCM WAV is supported (convert with ffmpeg first)")
        rate, channels, frames = w.getframerate(), w.getnchannels(), w.getnframes()
        if frames / rate > MAX_SECONDS:
            raise ValueError("audio longer than 4 hours")
        samples = np.frombuffer(w.readframes(frames), dtype="<i2")
    return samples.reshape(-1, channels).copy(), rate


def write_wav(samples: np.ndarray, rate: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(samples.shape[1])
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(samples.astype("<i2").tobytes())
    return buf.getvalue()


def redact_audio(
    data: bytes,
    ranges: list[TimeRange],
    mode: Literal["beep", "silence"] = "beep",
    channel: int | None = None,
) -> bytes:
    samples, rate = read_wav(data)
    n, channels = samples.shape
    if channel is not None and not 0 <= channel < channels:
        raise ValueError(f"channel {channel} out of range for {channels}-channel audio")
    cols = [channel] if channel is not None else list(range(channels))
    fade = max(1, int(FADE_S * rate))
    for r in ranges:
        a, b = max(0, int(r.start * rate)), min(n, int(np.ceil(r.end * rate)))
        if b <= a:
            continue
        length = b - a
        if mode == "beep":
            t = np.arange(length) / rate
            fill = BEEP_LEVEL * 32767 * np.sin(2 * np.pi * BEEP_HZ * t)
        else:
            fill = np.zeros(length)
        env = np.ones(length)
        k = min(fade, length // 2)
        if k:
            env[:k] = np.linspace(0, 1, k)
            env[-k:] = np.linspace(1, 0, k)
        for c in cols:
            samples[a:b, c] = np.clip(fill * env, -32768, 32767).astype("<i2")
    return write_wav(samples, rate)
