"""Headless UI tests using Streamlit's AppTest, plus unit tests for the voice helpers."""

import sys
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

DEMO = Path(__file__).resolve().parent.parent
APP = str(DEMO / "streamlit_app.py")
sys.path.insert(0, str(DEMO))

import voice  # noqa: E402

REAL_SYNTHESIZE = voice.synthesize  # captured before the autouse stub replaces it

FAKE_MP3 = b"ID3\x04\x00fake-mp3"


@pytest.fixture(autouse=True)
def stub_speech(monkeypatch):
    """No network or model downloads in tests: speech in/out are stubbed."""
    spoken = []
    monkeypatch.setattr(voice, "synthesize", lambda text, voice=None: spoken.append(text) or FAKE_MP3)
    return spoken


def _page(page: str, **state) -> AppTest:
    at = AppTest.from_file(APP, default_timeout=60)
    for key, value in state.items():
        at.session_state[key] = value
    at.run()
    at.switch_page(f"views/{page}.py").run()
    assert not at.exception, at.exception
    return at


def _button(at: AppTest, label: str):
    return next(b for b in at.button if b.label == label)


# ------------------------------------------------------------------ overview
def test_home_renders():
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    assert any("Agentic Voice AI" in t.value for t in at.title)


# ------------------------------------------------------------------ IVR: voice mode
def test_voice_call_dial_and_greeting_is_spoken(stub_speech):
    at = _page("ivr")
    _button(at, "📞 Call Northwind Fiber").click().run()
    assert not at.exception, at.exception
    assert "Northwind Fiber" in at.chat_message[0].markdown[0].value
    assert stub_speech and "Northwind Fiber" in stub_speech[0]  # greeting sent to TTS


def test_voice_call_keypad_menu_and_pin(stub_speech):
    at = _page("ivr")
    _button(at, "📞 Call Northwind Fiber").click().run()
    for key in ["1", "#", "1", "0", "0", "0", "0", "0", "0", "1", "#", "1", "2", "3", "4", "#"]:
        _button(at, key).click().run()
        assert not at.exception, at.exception
    assert "$89.99" in at.chat_message[-1].markdown[0].value
    assert any(m.label == "Verified" and m.value == "Yes" for m in at.metric)
    assert "$89.99" in stub_speech[-1]  # the answer is spoken, not just shown


def test_keypad_star_clears_buffer():
    at = _page("ivr")
    _button(at, "📞 Call Northwind Fiber").click().run()
    _button(at, "9").click().run()
    _button(at, "*").click().run()
    _button(at, "#").click().run()  # empty input -> the IVR reprompts
    assert "didn't catch" in at.chat_message[-1].markdown[0].value


def test_hang_up_returns_to_dial_screen():
    at = _page("ivr")
    _button(at, "📞 Call Northwind Fiber").click().run()
    _button(at, "📴 Hang up").click().run()
    assert any(b.label == "📞 Call Northwind Fiber" for b in at.button)


# ------------------------------------------------------------------ IVR: text mode
def test_text_chat_full_balance_call():
    at = _page("ivr", ivr_mode="⌨️ Text chat")
    for text in ["what's my balance", "10000001", "1234"]:
        at.chat_input[0].set_value(text).run()
        assert not at.exception, at.exception
    assert "$89.99" in at.chat_message[-1].markdown[0].value


def test_text_chat_escalation():
    at = _page("ivr", ivr_mode="⌨️ Text chat")
    next(b for b in at.button if "Human" in b.label).click().run()
    assert any("transferred" in w.value for w in at.warning)


# ------------------------------------------------------------------ IVR: Claude planner
def test_planner_off_without_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    at = _page("ivr", ivr_mode="⌨️ Text chat")
    assert any("rules-only" in i.value for i in at.info)


class _ScriptedClaude:
    """Stands in for AnthropicClient; no network. Returns one tool call, real response shape."""

    def __init__(self, *args, **kwargs):
        self.model = "claude-haiku-5-5"

    def create(self, *, system, tools, messages, max_tokens):
        assert "10000001" not in str(messages)  # identifiers never reach the model
        block = {"type": "tool_use", "id": "toolu_1", "name": "transfer_to_human", "input": {"reason": "upset"}}
        return {"content": [block], "usage": {"input_tokens": 1000, "output_tokens": 30}}


def test_planner_on_handles_messy_request_and_shows_cost(monkeypatch):
    import app.agent.planner as planner

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-real")
    monkeypatch.setattr(planner, "AnthropicClient", _ScriptedClaude)
    at = _page("ivr", ivr_mode="⌨️ Text chat")
    at.chat_input[0].set_value("this is ridiculous, nothing ever works").run()
    assert not at.exception, at.exception
    assert any("transferred" in w.value for w in at.warning)
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Claude calls this session"] == "1"
    assert metrics["Session cost"] == "$0.0001"  # 1000 in + 30 out tokens on Haiku 5.5


# ------------------------------------------------------------------ SIP Call Doctor
def test_sip_doctor_sample_nat():
    at = _page("sip_doctor")
    at.selectbox[0].select("nat_one_way_audio").run()
    assert not at.exception, at.exception
    assert any(m.label == "Root cause" and m.value == "media_to_private_address" for m in at.metric)


def test_sip_doctor_every_sample_matches_label():
    at = _page("sip_doctor")
    for option in at.selectbox[0].options:
        at.selectbox[0].select(option).run()
        assert not at.exception, (option, at.exception)
        assert any("Matches" in c.value for c in at.caption), option


# ------------------------------------------------------------------ voice helpers
class _Seg:
    def __init__(self, text):
        self.text = text


class _FakeModel:
    def __init__(self, texts):
        self.texts, self.kwargs = texts, None

    def transcribe(self, audio, **kwargs):
        self.kwargs = kwargs
        return iter(_Seg(t) for t in self.texts), None


def test_transcribe_joins_segments_and_uses_vad():
    model = _FakeModel([" one zero zero", " zero zero zero zero one "])
    assert voice.transcribe(_wav(48000, 1), model=model) == "one zero zero zero zero zero zero one"
    assert model.kwargs["vad_filter"] is True and model.kwargs["language"] == "en"
    assert "balance" in model.kwargs["hotwords"]


def test_transcribe_empty_audio_is_silence():
    assert voice.transcribe(b"", model=_FakeModel(["ignored"])) == ""


def test_tts_failure_falls_back(monkeypatch):
    async def unreachable(text, v):
        raise OSError("network unreachable")

    monkeypatch.setattr(voice, "_edge_tts", unreachable)
    REAL_SYNTHESIZE.clear()
    assert REAL_SYNTHESIZE("hello there") is None  # page then renders the browser-speech fallback


def test_browser_fallback_escapes_script():
    out = voice.browser_speech('Hi </script><img src=x onerror=alert(1)> "q"')
    assert "</script><img" not in out and "<\\/script>" in out


def _wav(rate: int, channels: int, seconds: float = 1.0, hz: float = 440.0) -> bytes:
    import io
    import wave

    import numpy as np

    t = np.arange(int(rate * seconds)) / rate
    tone = (0.3 * np.sin(2 * np.pi * hz * t) * 32767).astype("<i2")
    frames = np.repeat(tone[:, None], channels, axis=1).tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(frames)
    return buf.getvalue()


@pytest.mark.parametrize("rate,channels", [(48000, 1), (48000, 2), (44100, 1), (16000, 1)])
def test_wav_decoding_resamples_to_16k_mono(rate, channels):
    import numpy as np

    samples = voice.wav_to_whisper(_wav(rate, channels))
    assert samples.dtype == np.float32 and samples.ndim == 1
    assert abs(samples.size - 16000) <= 1
    peak_hz = np.argmax(np.abs(np.fft.rfft(samples))) * 16000 / samples.size
    assert abs(peak_hz - 440) < 2  # the signal survives resampling intact


def test_very_short_recording_is_treated_as_silence():
    model = _FakeModel(["should not be called"])
    assert voice.transcribe(_wav(48000, 1, seconds=0.1), model=model) == ""
    assert model.kwargs is None


def test_transcribe_passes_decoded_array_not_bytes():
    import numpy as np

    model = _FakeModel(["hi"])

    def capture(audio, **kwargs):
        model.audio = audio
        return iter([_Seg("hi")]), None

    model.transcribe = capture
    assert voice.transcribe(_wav(48000, 2), model=model) == "hi"
    assert isinstance(model.audio, np.ndarray)  # PyAV is never needed for recordings


# ------------------------------------------------------------------ hot reload of project code
def test_changed_project_code_is_reloaded_without_reboot():
    import os

    at = _page("ivr", ivr_mode="⌨️ Text chat")  # imports the IVR package
    stale = sys.modules["app.main"]
    target = DEMO.parent / "01-agentic-voice-ivr" / "app" / "main.py"
    before = target.stat()
    os.utime(target, ns=(before.st_atime_ns, before.st_mtime_ns + 1_000_000_000))  # simulate a git pull
    try:
        at.chat_input[0].set_value("what's my balance").run()
        assert not at.exception, at.exception
        assert sys.modules["app.main"] is not stale  # fresh code was imported, no reboot needed
    finally:
        os.utime(target, ns=(before.st_atime_ns, before.st_mtime_ns))


def test_home_lists_all_ten_projects():
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    text = " ".join(m.value for m in at.markdown) + " ".join(c.value for c in at.caption)
    assert "10 · Smart Call Router" in text and text.count("Planned") == 5
    assert any(link.label == "03 · Voice Agent Evals" for link in at.get("page_link"))


def test_evals_page_runs_quick_suite_and_gates_pass():
    at = _page("evals")
    _button(at, "Run evaluation").click().run()
    assert not at.exception, at.exception
    assert any("Gates passed" in s.value and "22 of 22" in s.value for s in at.success)
    assert at.session_state["evals_result"].summary["unauthorized_tool_calls"] == 0


def test_evals_page_noise_engine_table():
    at = _page("evals")
    at.text_input[0].input("my pin is 1234").run()
    frames = [df.value for df in at.dataframe]
    noise = next(f for f in frames if "Recognizer might return" in f.columns)
    row = noise.set_index("Profile").loc["homophones"]
    assert row["Recognizer might return"] == "my pin is won to three for"


def test_evals_page_never_enables_the_llm_planner():
    from views.evals import _ivr_settings  # noqa: PLC0415

    s = _ivr_settings()
    assert s.nlu_provider == "rules" and not s.planner_enabled
    assert s.anthropic_api_key.get_secret_value() == ""


# ------------------------------------------------------------------ Contact Center Copilot
def test_copilot_replay_call_end_to_end():
    at = _page("copilot")
    at.selectbox[0].select("fiber_los_red").run()
    _button(at, "Play to the end").click().run()
    assert not at.exception, at.exception
    assert any(e.label.startswith("KB-1006") for e in at.expander)
    assert any("Approved" in s.value for s in at.success)
    _button(at, "End call and summarize").click().run()
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Reason"] == "connectivity" and metrics["Disposition"] == "follow up scheduled"


def test_copilot_step_by_step_and_restart():
    at = _page("copilot")
    at.selectbox[0].select("card_number").run()
    for _ in range(3):
        _button(at, "Next turn").click().run()
    assert not at.exception, at.exception
    assert any("card number" in m.value for m in at.markdown)
    assert any("[CARD]" in m.value for m in at.markdown)
    _button(at, "Restart call").click().run()
    assert any(i.value == "No turns yet." for i in at.info)


def test_copilot_typed_call_and_approval_policy():
    at = _page("copilot", cp_mode="⌨️ Type a call")
    at.selectbox[0].select("j.chen").run()
    at.text_input[0].input("When can a late fee be waived?")
    at.button[0].click().run()  # the form's Send button
    assert not at.exception, at.exception
    _button(at, "Approve").click().run()  # apply_credit at the default $10 (limit $50)
    assert any("Approved" in s.value for s in at.success)


def test_copilot_search_differs_by_team():
    at = _page("copilot")
    tables = [d.value for d in at.dataframe]
    tier1, billing = set(tables[0]["article"]), set(tables[1]["article"])
    assert "Late fee waiver policy" in billing and "Late fee waiver policy" not in tier1


# ------------------------------------------------------------------ Voice PII Guard
def test_pii_guard_text_examples_and_policies():
    at = _page("pii_guard")
    assert not at.exception, at.exception
    assert "[CREDIT_CARD]" in at.code[0].value and "four one one one" not in at.code[0].value
    at.selectbox[0].select("Things it keeps").run()
    assert "$89.99" in at.code[0].value and "1111" in at.code[0].value
    at.radio(key="pg_policy").set_value("strict").run()
    assert "[ZIP]" in at.code[0].value


def test_pii_guard_custom_text_and_digits_only_comparison():
    at = _page("pii_guard")
    at.text_area[0].input("my pin is oh four two one").run()
    assert at.code[0].value == "my pin is [PIN]"
    assert at.code[1].value == "my pin is oh four two one"  # digits-only misses it


def test_pii_guard_sample_call_audio():
    at = _page("pii_guard")
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Audio ranges"] == "5"
    assert any("[CREDIT_CARD]" in c.value for c in at.code)
    at.radio(key="pg_mode").set_value("silence").run()
    assert not at.exception, at.exception
