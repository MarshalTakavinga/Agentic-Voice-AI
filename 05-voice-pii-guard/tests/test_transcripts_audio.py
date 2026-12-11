import io
import json
import wave
from pathlib import Path

import numpy as np
import pytest

from piiguard.audio import read_wav, redact_audio, write_wav
from piiguard.guard import Guard
from piiguard.transcripts import TimeRange, detect_format, merge, parse, redact_transcript

SAMPLES = Path(__file__).resolve().parent.parent / "data" / "samples"


def words(*items):
    return {
        "words": [
            {"text": t, "start": s, "end": e, **({"speaker": sp} if sp else {})}
            for t, s, e, sp in items
        ]
    }


def test_generic_transcript_ranges_and_words():
    data = words(
        ("my", 0.0, 0.2, None),
        ("pin", 0.2, 0.4, None),
        ("is", 0.4, 0.5, None),
        ("four", 0.5, 0.7, None),
        ("three", 0.7, 0.9, None),
        ("two", 0.9, 1.1, None),
        ("one", 1.1, 1.3, None),
        ("thanks", 1.4, 1.7, None),
    )
    r = redact_transcript(data, Guard(), pad=0.05)
    assert r.text == "my pin is [PIN] thanks"
    assert [w.text for w in r.words] == ["my", "pin", "is", "[PIN]", "thanks"]
    assert len(r.ranges) == 1 and r.ranges[0].type == "PIN"
    assert r.ranges[0].start == pytest.approx(0.45) and r.ranges[0].end == pytest.approx(1.35)


def test_speakers_are_redacted_separately():
    data = words(
        ("account", 0, 0.3, "agent"),
        ("is", 0.3, 0.4, "agent"),
        ("one", 1, 1.1, "customer"),
        ("two", 1.1, 1.2, "customer"),
    )
    r = redact_transcript(data, Guard())
    # "account" (agent) must not turn the customer's "one two" into an account number
    assert r.ranges == [] and r.text == "account is\none two"


def test_whisper_and_transcribe_formats():
    whisper = {
        "segments": [
            {
                "words": [
                    {"word": " card", "start": 0, "end": 0.3},
                    {"word": " 4111111111111111", "start": 0.3, "end": 2},
                ]
            }
        ]
    }
    assert detect_format(whisper) == "whisper"
    assert redact_transcript(whisper, Guard()).text == "card [CREDIT_CARD]"
    data = json.loads((SAMPLES / "sample_call.json").read_text())
    assert detect_format(data) == "transcribe"
    fmt, ws = parse(data)
    assert fmt == "transcribe" and ws[0].speaker == "ch_0"
    r = redact_transcript(data, Guard())
    assert {x.type for x in r.ranges} == {
        "ACCOUNT_NUMBER",
        "CREDIT_CARD",
        "CARD_EXPIRY",
        "CVV",
        "PHONE",
    }
    assert all(x.speaker == "ch_1" for x in r.ranges)
    assert "4111" not in r.model_dump_json() and "four one one one" not in r.text


def test_bad_transcripts():
    with pytest.raises(ValueError):
        detect_format({"nope": 1})
    with pytest.raises(ValueError):
        parse(words(("x", 2.0, 1.0, None)))
    with pytest.raises(ValueError):
        parse({"words": []}, "mp3")


def test_merge_overlapping_ranges():
    m = merge(
        [
            TimeRange(start=0, end=1, type="A"),
            TimeRange(start=0.5, end=2, type="B"),
            TimeRange(start=3, end=4, type="A"),
        ]
    )
    assert [(r.start, r.end, r.type) for r in m] == [(0, 2, "A+B"), (3, 4, "A")]


def _tone(seconds=1.0, rate=8000, channels=2):
    t = np.arange(int(rate * seconds)) / rate
    x = (0.3 * 32767 * np.sin(2 * np.pi * 300 * t)).astype("<i2")
    return write_wav(np.repeat(x[:, None], channels, axis=1), rate)


def test_audio_beep_and_silence_only_inside_ranges_and_channel():
    wav = _tone()
    rng = [TimeRange(start=0.25, end=0.5, type="PIN")]
    a, rate = read_wav(wav)
    b, _ = read_wav(redact_audio(wav, rng, mode="silence", channel=1))
    assert (a[:, 0] == b[:, 0]).all()  # other channel untouched
    assert (a[:2000, 1] == b[:2000, 1]).all() and (a[4000:, 1] == b[4000:, 1]).all()
    assert np.abs(b[2100:3900, 1]).max() == 0
    c, _ = read_wav(redact_audio(wav, rng, mode="beep"))
    seg = c[2100:3900, 0].astype(float)
    freqs = np.fft.rfftfreq(len(seg), 1 / rate)
    assert abs(freqs[np.argmax(np.abs(np.fft.rfft(seg)))] - 1000) < 10  # a 1 kHz tone
    assert redact_audio(wav, [TimeRange(start=5, end=6, type="X")]) == wav  # out of range


def test_audio_errors():
    with pytest.raises(ValueError):
        redact_audio(_tone(), [], channel=3)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(1)
        w.setframerate(8000)
        w.writeframes(b"\x80" * 800)
    with pytest.raises(ValueError):
        read_wav(buf.getvalue())


def test_sample_call_audio_end_to_end():
    data = json.loads((SAMPLES / "sample_call.json").read_text())
    r = redact_transcript(data, Guard())
    wav = (SAMPLES / "sample_call.wav").read_bytes()
    a, _ = read_wav(wav)
    b, _ = read_wav(redact_audio(wav, r.ranges, channel=1))
    assert (a[:, 0] == b[:, 0]).all() and (a[:, 1] != b[:, 1]).sum() > 0
