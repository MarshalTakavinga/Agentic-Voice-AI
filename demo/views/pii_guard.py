"""Redaction UI for project 05: text, the spoken-number comparison, and call audio."""

import html
import json
from pathlib import Path

import pandas as pd
import streamlit as st

from piiguard import BUILTIN, Guard
from piiguard.audio import redact_audio
from piiguard.transcripts import redact_transcript

ROOT = Path(__file__).resolve().parents[2]
PROJECT = ROOT / "05-voice-pii-guard"
SAMPLES = PROJECT / "data" / "samples"
REPO = "https://github.com/MarshalTakavinga/Agentic-Voice-AI/blob/main/05-voice-pii-guard"
MAX_UPLOAD_MB = 20

EXAMPLES = {
    "Card read aloud": "it's my visa, four one one one, one one one one, one one one one, one one "
    "one one, expires oh three twenty eight, code four five six",
    "Account, PIN and phone": "my account number is one oh oh oh two three four five, the pin is "
    "double seven double three, and you can call me back at two oh two five five five oh one "
    "four seven",
    "Social and birthday": "my social is two one nine, oh nine, nine nine nine nine and I was "
    "born march fourteenth nineteen eighty five",
    "Email, name, address": "this is dana whitfield, email dana dot whitfield at gmail dot com, "
    "I live at forty two maple street apartment 3b",
    "Things it keeps": "I paid $89.99 for the Fiber 1 Gig plan, ticket number 48213377, the card "
    "ending in 1111, my zip is 60614, and I called 1 800 555 0199",
}


def highlighted(text: str, entities) -> str:
    """Original text with each detection marked; colors show redacted vs kept."""
    out, pos = [], 0
    for e in entities:
        out.append(html.escape(text[pos : e.start]))
        color = "#fde2e1" if e.action != "keep" else "#e3f1e6"
        out.append(
            f'<mark style="background:{color};padding:0 3px;border-radius:3px" '
            f'title="{e.type}">{html.escape(text[e.start : e.end])}'
            f'<sub style="font-size:0.65em"> {e.type}</sub></mark>'
        )
        pos = e.end
    out.append(html.escape(text[pos:]))
    return "".join(out)


st.title("🛡️ Voice PII Guard")
st.caption(
    "Redaction built for what callers say out loud: card numbers, SSNs, account numbers and "
    "contact details, written as digits or spoken as words. Everything runs in your session; "
    "nothing typed or uploaded is stored."
)

tab_text, tab_audio = st.tabs(["📝 Text", "🔊 Call audio"])

with tab_text:
    pick = st.selectbox("Example", list(EXAMPLES), key="pg_example")
    # keyed per example, so choosing another example replaces the text
    text = st.text_area("Transcript text", value=EXAMPLES[pick], height=110, key=f"pg_text_{pick}")
    policy = st.radio(
        "Policy",
        list(BUILTIN),
        horizontal=True,
        key="pg_policy",
        help="pci: remove card data and identifiers (default). analytics: stable "
        "tokens instead of values. strict: also ZIP codes and last-4s.",
    )
    guard = Guard(policy=BUILTIN[policy])
    result = guard.redact(text)
    st.markdown("**Redacted**")
    st.code(result.text, language=None, wrap_lines=True)
    st.markdown("**What it found** (red: removed · green: recognized and kept)")
    st.markdown(f'<div style="line-height:2">{highlighted(text, result.entities)}</div>', unsafe_allow_html=True)
    if result.entities:
        st.dataframe(
            pd.DataFrame(
                [
                    {"type": e.type, "detector": e.detector, "action": e.action, "chars": e.length, "score": e.score}
                    for e in result.entities
                ]
            ),
            hide_index=True,
            use_container_width=True,
        )
    st.caption("The table has no column for the original value: results never carry one.")

    digits_only = Guard(policy=BUILTIN[policy], spoken=False).redact(text)
    with st.expander("Compare: the same engine seeing written digits only"):
        st.code(digits_only.text, language=None, wrap_lines=True)
        missed = len([e for e in result.entities if e.action != "keep"]) - len(
            [e for e in digits_only.entities if e.action != "keep"]
        )
        st.markdown(
            f"Digits-only detection misses **{max(0, missed)}** of the items above. "
            "On the held-out test set it finds 60% of sensitive spans; the full engine "
            "finds 100%, and Microsoft Presidio's defaults 47%."
        )

with tab_audio:
    st.markdown(
        "A 55-second dual-channel call (agent left, customer right). The speech was synthesized "
        "word by word, so the word timestamps are exact. Redaction replaces the customer's "
        "account number, card, expiry, security code and phone number with a tone, and leaves "
        "the agent's channel untouched."
    )
    source = st.radio("Call", ["Sample call", "Upload a WAV and its transcript"], horizontal=True, key="pg_source")
    wav = transcript = None
    if source == "Sample call":
        wav = (SAMPLES / "sample_call.wav").read_bytes()
        transcript = json.loads((SAMPLES / "sample_call.json").read_text(encoding="utf-8"))
    else:
        c1, c2 = st.columns(2)
        up_wav = c1.file_uploader("16-bit PCM WAV", type=["wav"])
        up_json = c2.file_uploader("Transcript JSON (Transcribe, Whisper or generic)", type=["json"])
        if up_wav and up_json:
            if up_wav.size > MAX_UPLOAD_MB * 1024 * 1024:
                st.error(f"Please upload audio under {MAX_UPLOAD_MB} MB.")
                st.stop()
            wav = up_wav.getvalue()
            try:
                transcript = json.loads(up_json.getvalue())
            except json.JSONDecodeError:
                st.error("That transcript isn't valid JSON.")
                st.stop()
        else:
            st.info("Upload both files to redact your own call.")
    if wav is not None and transcript is not None:
        mode = st.radio("Replace with", ["beep", "silence"], horizontal=True, key="pg_mode")
        channel_choice = st.selectbox("Channel", ["Customer only (channel 1)", "All channels"], key="pg_channel")
        channel = 1 if channel_choice.startswith("Customer") else None
        try:
            red = redact_transcript(transcript, Guard())
            out = redact_audio(wav, red.ranges, mode=mode, channel=channel)
        except (ValueError, KeyError, TypeError) as exc:
            st.error(f"Couldn't process that call: {exc}")
            st.stop()
        m = st.columns(3)
        m[0].metric("Items redacted", len(red.entities))
        m[1].metric("Audio ranges", len(red.ranges))
        m[2].metric("Seconds removed", f"{sum(r.end - r.start for r in red.ranges):.1f}")
        a1, a2 = st.columns(2)
        a1.markdown("**Original**")
        a1.audio(wav, format="audio/wav")
        a2.markdown("**Redacted**")
        a2.audio(out, format="audio/wav")
        st.markdown("**Redacted transcript**")
        st.code(red.text, language=None, wrap_lines=True)
        st.dataframe(
            pd.DataFrame(
                [
                    {"from (s)": round(r.start, 2), "to (s)": round(r.end, 2), "type": r.type, "speaker": r.speaker}
                    for r in red.ranges
                ]
            ),
            hide_index=True,
            use_container_width=True,
        )
        st.download_button("Download redacted WAV", out, file_name="redacted_call.wav", mime="audio/wav")

st.caption(f"Eval report, known gaps and source: [05-voice-pii-guard]({REPO}).")
