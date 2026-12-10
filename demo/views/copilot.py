"""Agent-assist UI for project 04: replay or type a call, see cited suggestions, approve actions."""

from pathlib import Path

import pandas as pd
import streamlit as st
import yaml

from copilot.actions import CATALOG, PolicyError, credit_limit
from copilot.agents import load_directory
from copilot.config import Settings
from copilot.retrieval.base import make_query
from copilot.service import Copilot

ROOT = Path(__file__).resolve().parents[2]
PROJECT = ROOT / "04-contact-center-copilot"
CALLS = PROJECT / "evals" / "calls"
REPO = "https://github.com/MarshalTakavinga/Agentic-Voice-AI/blob/main/04-contact-center-copilot"
KIND_ICON = {"reply": "💬", "knowledge": "📚", "action": "⚡", "alert": "🚨"}


@st.cache_resource
def _copilot() -> tuple[Copilot, object]:
    # The demo never spends LLM budget: replies and summaries are the deterministic versions.
    settings = Settings(env="test", log_level="WARNING", llm_enabled=False, max_sessions=500)
    return Copilot(settings), load_directory(settings)


@st.cache_data
def _calls() -> dict[str, dict]:
    calls = {}
    for path in sorted(CALLS.glob("*.yaml")):
        call = yaml.safe_load(path.read_text(encoding="utf-8"))
        calls[call["id"]] = call
    return calls


copilot, directory = _copilot()
calls = _calls()


def _agent_label(agent_id: str) -> str:
    a = directory.agents[agent_id]
    return f"{a.name} ({', '.join(sorted(a.groups - {'tier1'})) or 'tier 1'})"


def _reset(agent_id: str, customer_ref: str | None, call_id: str | None = None) -> None:
    session = copilot.open(directory.agents[agent_id], customer_ref)
    st.session_state.cp_session = session.id
    st.session_state.cp_agent = agent_id
    st.session_state.cp_call = call_id
    st.session_state.cp_step = 0
    st.session_state.cp_summary = None
    st.session_state.cp_error = None


def _session():
    return copilot.get(st.session_state.cp_session, directory.agents[st.session_state.cp_agent])


def _play_step(call: dict) -> None:
    agent = directory.agents[st.session_state.cp_agent]
    step = call["steps"][st.session_state.cp_step]
    st.session_state.cp_step += 1
    if "approve" in step:
        session = _session()
        offer = next(
            (
                s
                for s in session.suggestions
                if s.kind == "action" and s.action == step["approve"] and s.status == "open"
            ),
            None,
        )
        if offer:
            copilot.decide(session.id, agent, offer.id, approve=True, amount=step.get("amount"))
        else:
            copilot.act(session.id, agent, step["approve"], step.get("amount"))
        return
    speaker = "customer" if "customer" in step else "agent"
    copilot.add_segment(st.session_state.cp_session, agent, speaker, step[speaker])


st.title("🧑‍💼 Contact Center Copilot")
st.caption(
    "Real-time agent assist on a synthetic Northwind Fiber knowledge base (188 articles, 44 "
    "restricted by team). Suggestions cite the article sentences they come from; actions run only "
    "when the agent approves them; the copilot stays quiet when it isn't confident."
)

mode = st.radio("Mode", ["▶️ Replay a scripted call", "⌨️ Type a call"], horizontal=True, key="cp_mode")

if mode.startswith("▶️"):
    call_id = st.selectbox(
        "Call", list(calls), format_func=lambda c: f"{c.replace('_', ' ')}: {calls[c]['description']}", key="cp_pick"
    )
    call = calls[call_id]
    if st.session_state.get("cp_call") != call_id:
        _reset(call["agent"], call.get("customer_ref"), call_id)
    st.markdown(f"Agent: **{_agent_label(call['agent'])}** · customer `{call.get('customer_ref')}`")
    done = st.session_state.cp_step >= len(call["steps"])
    b1, b2, b3 = st.columns(3)
    if b1.button("Next turn", disabled=done or bool(st.session_state.cp_summary), use_container_width=True):
        _play_step(call)
        st.rerun()
    if b2.button("Play to the end", disabled=done or bool(st.session_state.cp_summary), use_container_width=True):
        while st.session_state.cp_step < len(call["steps"]):
            _play_step(call)
        st.rerun()
    if b3.button("Restart call", use_container_width=True):
        _reset(call["agent"], call.get("customer_ref"), call_id)
        st.rerun()
else:
    agent_id = st.selectbox("Signed in as", list(directory.agents), format_func=_agent_label, key="cp_typed_agent")
    if st.session_state.get("cp_call") != "typed" or st.session_state.get("cp_agent") != agent_id:
        _reset(agent_id, "CUST-10000002", "typed")
    with st.form("cp_line", clear_on_submit=True):
        c1, c2 = st.columns([1, 4])
        speaker = c1.selectbox("Speaker", ["customer", "agent"])
        text = c2.text_input("Says", placeholder="e.g. the LOS light on my NW-500 is red")
        sent = st.form_submit_button("Send", disabled=bool(st.session_state.cp_summary))
    if sent and text.strip():
        try:
            copilot.add_segment(st.session_state.cp_session, directory.agents[st.session_state.cp_agent], speaker, text)
        except ValueError as exc:
            st.session_state.cp_error = str(exc)
        st.rerun()
    if st.button("Start a new call"):
        _reset(agent_id, "CUST-10000002", "typed")
        st.rerun()

if st.session_state.get("cp_error"):
    st.warning(st.session_state.cp_error)

session = _session()
agent = directory.agents[st.session_state.cp_agent]
left, right = st.columns([5, 6], gap="large")

with left:
    st.subheader("Transcript")
    st.caption("Stored masked: card numbers are removed and long numbers keep their last 4 digits.")
    if not session.segments:
        st.info("No turns yet.")
    for i, (speaker, text) in enumerate(session.segments):
        with st.chat_message(
            "user" if speaker == "customer" else "assistant", avatar="🙋" if speaker == "customer" else "🎧"
        ):
            st.markdown(f"**{speaker}** · {text}")
            n = sum(1 for s in session.suggestions if s.segment == i and s.kind != "action")
            if speaker == "customer" and n == 0:
                st.caption("copilot stayed quiet")

with right:
    st.subheader("Copilot")
    if not session.suggestions:
        st.info("Suggestions appear here as the customer speaks.")
    for s in reversed(session.suggestions):
        with st.container(border=True):
            conf = f" · confidence {s.confidence:.2f}" if s.confidence is not None else ""
            st.markdown(f"{KIND_ICON[s.kind]} **{s.kind}**{conf} · turn {s.segment + 1}")
            if s.kind == "action":
                st.markdown(f"**{CATALOG[s.action].label if s.action in CATALOG else s.text}**")
                if s.status == "open" and not st.session_state.cp_summary:
                    amount = None
                    if CATALOG[s.action].takes_amount:
                        amount = st.number_input(
                            f"Amount (your limit ${credit_limit(agent.groups):.0f})",
                            min_value=1.0,
                            max_value=1000.0,
                            value=10.0,
                            step=5.0,
                            key=f"amt_{s.id}",
                        )
                    a1, a2 = st.columns(2)
                    if a1.button("Approve", key=f"ok_{s.id}", use_container_width=True):
                        try:
                            copilot.decide(session.id, agent, s.id, approve=True, amount=amount)
                        except PolicyError as exc:
                            st.session_state.cp_error = f"Denied ({exc.code}): {exc}"
                        st.rerun()
                    if a2.button("Dismiss", key=f"no_{s.id}", use_container_width=True):
                        copilot.decide(session.id, agent, s.id, approve=False)
                        st.rerun()
                elif s.status == "approved":
                    st.success(f"Approved · {s.result['reference']}", icon="✅")
                else:
                    st.caption(s.status)
            else:
                st.markdown(s.text if s.kind != "knowledge" else "")
            for c in s.citations:
                with st.expander(f"{c.article_id} · {c.title}"):
                    for q in c.quotes:
                        st.markdown(f"> {q}")

st.divider()
if st.session_state.cp_summary is None:
    if st.button("End call and summarize", type="primary", disabled=not session.segments):
        st.session_state.cp_summary = copilot.end(session.id, agent).model_dump(mode="json")
        st.rerun()
else:
    summary = st.session_state.cp_summary
    st.subheader("After-call summary")
    m = st.columns(4)
    m[0].metric("Reason", summary["reason"])
    m[1].metric("Disposition", summary["disposition"].replace("_", " "))
    m[2].metric("Actions", len(summary["actions"]))
    m[3].metric("Sentiment", summary["sentiment"]["trend"])
    st.markdown(summary["notes"])
    with st.expander("Full summary (validated against schema v1.0)"):
        st.json(summary)

st.divider()
st.subheader("Same question, different teams")
st.caption(
    "Retrieval filters to each agent's groups before scoring. Restricted articles never "
    "appear, and never shift what a tier 1 agent sees."
)
q = st.text_input("Search the knowledge base", value="can the late fee be waived", key="cp_q")
if q.strip():
    cols = st.columns(3)
    for col, agent_id in zip(cols, ["a.rivera", "j.chen", "l.nguyen"], strict=True):
        a = directory.agents[agent_id]
        hits = copilot.index.search(make_query(q, copilot.embedder), a.groups, 4)
        col.markdown(f"**{_agent_label(agent_id)}**")
        col.dataframe(
            pd.DataFrame(
                [
                    {
                        "article": h.article.title,
                        "team": ", ".join(g for g in h.article.groups if g != "supervisor") or "supervisor",
                        "conf": round(h.confidence, 2),
                    }
                    for h in hits
                ]
            ),
            hide_index=True,
            use_container_width=True,
        )

st.caption(
    f"Eval results, design decisions and source: [04-contact-center-copilot]({REPO}). "
    "This page uses the deterministic composer; Claude rephrasing is off in the demo."
)
