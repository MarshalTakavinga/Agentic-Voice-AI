"""Build the sample call in data/samples/: a natural-sounding dual-channel call plus a transcript.

Speech: Piper neural TTS with the LibriTTS "high" voice (dataset CC BY 4.0, openslr.org/60),
two different speakers: agent on channel 0, customer on channel 1. 16 kHz, 16-bit.

Timing: Piper's voice can't report word positions, so each line is synthesized phrase by phrase.
Sensitive items ({...} in SCRIPT) are their own phrase, so their start and end in the audio are
exact; that is what the redactor needs. Word times inside a phrase are interpolated by word length,
much like the approximate word timestamps a real speech recognizer produces.

    pip install piper-tts scipy
    # voice: https://github.com/rhasspy/piper/releases/download/v0.0.2/voice-en-us-libritts-high.tar.gz
    python scripts/make_sample_call.py --voice path/to/en-us-libritts-high.onnx

Writes sample_call.wav and sample_call.json (Amazon Transcribe shape, channel labels).
"""

from __future__ import annotations

import argparse
import io
import json
import re
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
RATE = 16000
SPEAKERS = {"agent": 322, "customer": 483}  # LibriTTS speaker ids: higher and lower voice
CHANNEL = {"agent": "ch_0", "customer": "ch_1"}
PHRASE_GAP = 0.12  # a short breath before reading a number
TURN_GAP = 0.45

SCRIPT = [
    ("agent", "Thanks for calling Northwind Fiber. How can I help you today?"),
    (
        "customer",
        "Hi, I'd like to pay my bill. My account number is {one oh oh oh, two three four five}.",
    ),
    ("agent", "Sure, I can help with that. How would you like to pay?"),
    (
        "customer",
        "On my visa. It's {four one one one, one one one one, one one one one, one one one one}.",
    ),
    ("customer", "It expires {oh three, twenty eight}, and the security code is {four five six}."),
    ("agent", "Thank you. I'm going to move you to our secure payment line now."),
    (
        "customer",
        "Great. And you can text the receipt to {two oh two, five five five, oh one four seven}.",
    ),
    ("agent", "Will do. Thanks for calling!"),
]


def phrases(line: str) -> list[tuple[str, bool]]:
    """Split a line into (text, sensitive) phrases at {...} markers."""
    out: list[tuple[str, bool]] = []
    for part in re.split(r"(\{[^}]*\})", line):
        text = part.strip("{} ")
        # punctuation right after a {...} item (". " or ", and ...") belongs to that item
        lead = re.match(r"^[.,!?]+", text)
        if lead and out:
            out[-1] = (out[-1][0] + lead.group(0), out[-1][1])
            text = text[lead.end() :].strip()
        if text:
            out.append((text, part.startswith("{")))
    return out


def synth(voice, text: str, speaker: int) -> np.ndarray:
    from piper import SynthesisConfig

    cfg = SynthesisConfig(speaker_id=speaker, length_scale=0.95, noise_scale=0.6, noise_w_scale=0.7)
    audio = np.concatenate([c.audio_float_array for c in voice.synthesize(text, cfg)])
    from scipy.signal import resample_poly

    audio = resample_poly(audio, RATE, voice.config.sample_rate)
    loud = np.nonzero(np.abs(audio) > 0.02)[0]
    return audio[max(0, loud[0] - 160) : loud[-1] + 160] if len(loud) else audio


def words_with_times(text: str, start: float, end: float) -> list[tuple[str, float, float]]:
    """Spread a phrase's duration over its words by length."""
    words = text.split()
    weights = np.array([len(re.sub(r"\W", "", w)) + 1 for w in words], dtype=float)
    edges = start + np.concatenate([[0], np.cumsum(weights)]) / weights.sum() * (end - start)
    return [(w, float(edges[i]), float(edges[i + 1])) for i, w in enumerate(words)]


def main() -> None:
    from piper import PiperVoice

    ap = argparse.ArgumentParser()
    ap.add_argument("--voice", required=True, help="path to en-us-libritts-high.onnx")
    voice = PiperVoice.load(ap.parse_args().voice)

    clips: list[tuple[int, np.ndarray, float]] = []
    items = []
    t = 0.4
    for speaker, line in SCRIPT:
        for n, (text, _sensitive) in enumerate(phrases(line)):
            if n:
                t += PHRASE_GAP
            audio = synth(voice, text, SPEAKERS[speaker])
            start, end = t, t + len(audio) / RATE
            clips.append((0 if speaker == "agent" else 1, audio, start))
            for word, ws, we in words_with_times(text, start, end):
                core, punct = re.match(r"^(.*?)([.,!?]*)$", word).groups()
                items.append(
                    {
                        "type": "pronunciation",
                        "start_time": f"{ws:.3f}",
                        "end_time": f"{we:.3f}",
                        "channel_label": CHANNEL[speaker],
                        "alternatives": [{"confidence": "1.0", "content": core}],
                    }
                )
                if punct:
                    items.append(
                        {
                            "type": "punctuation",
                            "channel_label": CHANNEL[speaker],
                            "alternatives": [{"confidence": "0.0", "content": punct}],
                        }
                    )
            t = end
        t += TURN_GAP
    stereo = np.zeros((int((t + 0.3) * RATE), 2))
    for ch, audio, start in clips:
        a = int(start * RATE)
        stereo[a : a + len(audio), ch] += audio
    stereo = np.clip(stereo * 0.9 * 32767, -32768, 32767).astype("<i2")
    out = ROOT / "data" / "samples"
    out.mkdir(parents=True, exist_ok=True)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(stereo.tobytes())
    (out / "sample_call.wav").write_bytes(buf.getvalue())
    transcript = {
        "jobName": "sample-call",
        "status": "COMPLETED",
        "results": {"channel_labels": {"number_of_channels": 2}, "items": items},
    }
    (out / "sample_call.json").write_text(
        json.dumps(transcript, indent=1) + "\n", encoding="utf-8", newline="\n"
    )
    words = sum(1 for i in items if i["type"] == "pronunciation")
    print(f"{t:.1f}s, {words} words")


if __name__ == "__main__":
    main()
