"""Build the sample call in data/samples/: dual-channel speech plus a word-timed transcript.

Each word is synthesized separately with espeak-ng (customer and agent in different voices, on
different channels), so the word timestamps are exact rather than estimated by speech
recognition. The transcript is written in Amazon Transcribe's JSON shape with channel labels.

    python scripts/make_sample_call.py      # needs espeak-ng on PATH

Outputs sample_call.wav (8 kHz, 16-bit, ch0 = agent, ch1 = customer) and sample_call.json.
"""

from __future__ import annotations

import io
import json
import shutil
import subprocess  # noqa: S404 - fixed local command, no user input
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
RATE = 8000
GAP = 0.08  # seconds between words
TURN_GAP = 0.5

SCRIPT = [
    ("agent", "thanks for calling northwind fiber, how can I help"),
    ("customer", "hi I want to pay my bill, my account number is one oh oh oh two three four five"),
    ("agent", "sure, and how would you like to pay"),
    ("customer", "on my visa, four one one one, one one one one, one one one one, one one one one"),
    ("customer", "it expires oh three twenty eight and the security code is four five six"),
    ("agent", "thank you, I'm moving you to our secure payment line now"),
    (
        "customer",
        "great, and you can text the receipt to two oh two five five five oh one four seven",
    ),
]
VOICES = {"agent": ("en-us", 165), "customer": ("en-us+f3", 150)}
CHANNEL = {"agent": "ch_0", "customer": "ch_1"}


def speak(word: str, speaker: str) -> np.ndarray:
    voice, speed = VOICES[speaker]
    exe = shutil.which("espeak-ng")
    if exe is None:
        raise SystemExit("espeak-ng not found")
    wav = subprocess.run(  # noqa: S603 - fixed local command, script-controlled arguments
        [exe, "-v", voice, "-s", str(speed), "--stdout", word],
        check=True,
        capture_output=True,
    ).stdout
    with wave.open(io.BytesIO(wav), "rb") as w:
        rate = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float64)
    # resample to 8 kHz (telephone rate) by linear interpolation
    n = int(len(x) * RATE / rate)
    x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x)
    # trim leading/trailing silence so timestamps hug the word
    loud = np.nonzero(np.abs(x) > 300)[0]
    return x[loud[0] : loud[-1] + 1] if len(loud) else x


def main() -> None:
    chunks: list[tuple[str, np.ndarray]] = []
    items = []
    t = 0.3
    for speaker, line in SCRIPT:
        for raw in line.split():
            word = raw.strip(",")
            audio = speak(word, speaker)
            start, end = t, t + len(audio) / RATE
            chunks.append((speaker, audio, start))
            items.append(
                {
                    "type": "pronunciation",
                    "start_time": f"{start:.3f}",
                    "end_time": f"{end:.3f}",
                    "channel_label": CHANNEL[speaker],
                    "alternatives": [{"confidence": "1.0", "content": word}],
                }
            )
            if raw.endswith(","):
                items.append(
                    {
                        "type": "punctuation",
                        "channel_label": CHANNEL[speaker],
                        "alternatives": [{"confidence": "0.0", "content": ","}],
                    }
                )
            t = end + GAP
        t += TURN_GAP
    total = int((t + 0.3) * RATE)
    stereo = np.zeros((total, 2))
    for speaker, audio, start in chunks:
        a = int(start * RATE)
        stereo[a : a + len(audio), 0 if speaker == "agent" else 1] += audio
    out = ROOT / "data" / "samples"
    out.mkdir(parents=True, exist_ok=True)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(np.clip(stereo, -32768, 32767).astype("<i2").tobytes())
    (out / "sample_call.wav").write_bytes(buf.getvalue())
    transcript = {
        "jobName": "sample-call",
        "status": "COMPLETED",
        "results": {"channel_labels": {"number_of_channels": 2}, "items": items},
    }
    (out / "sample_call.json").write_text(
        json.dumps(transcript, indent=1) + "\n", encoding="utf-8", newline="\n"
    )
    print(f"{t:.1f}s, {len([i for i in items if i['type'] == 'pronunciation'])} words")


if __name__ == "__main__":
    main()
