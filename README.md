# Agentic Voice AI

**AI agents that are safe to put on a phone line — and the tooling to debug the phone line too.**

**[▶️ Try the live demo](https://agentic-voice-ai.streamlit.app)**

A portfolio of ten projects applying agentic AI to VoIP, IVR and contact-center modernization, by **Marshal Takavinga**. Each numbered folder is an independently runnable project with its own README, tests and CI workflow.

[![ivr](https://github.com/MarshalTakavinga/Agentic-Voice-AI/actions/workflows/ivr.yml/badge.svg)](https://github.com/MarshalTakavinga/Agentic-Voice-AI/actions/workflows/ivr.yml)
[![sip-call-doctor](https://github.com/MarshalTakavinga/Agentic-Voice-AI/actions/workflows/sip-call-doctor.yml/badge.svg)](https://github.com/MarshalTakavinga/Agentic-Voice-AI/actions/workflows/sip-call-doctor.yml)
[![voice-agent-evals](https://github.com/MarshalTakavinga/Agentic-Voice-AI/actions/workflows/voice-agent-evals.yml/badge.svg)](https://github.com/MarshalTakavinga/Agentic-Voice-AI/actions/workflows/voice-agent-evals.yml)
[![contact-center-copilot](https://github.com/MarshalTakavinga/Agentic-Voice-AI/actions/workflows/contact-center-copilot.yml/badge.svg)](https://github.com/MarshalTakavinga/Agentic-Voice-AI/actions/workflows/contact-center-copilot.yml)
[![voice-pii-guard](https://github.com/MarshalTakavinga/Agentic-Voice-AI/actions/workflows/voice-pii-guard.yml/badge.svg)](https://github.com/MarshalTakavinga/Agentic-Voice-AI/actions/workflows/voice-pii-guard.yml)
[![demo](https://github.com/MarshalTakavinga/Agentic-Voice-AI/actions/workflows/demo.yml/badge.svg)](https://github.com/MarshalTakavinga/Agentic-Voice-AI/actions/workflows/demo.yml)

---

## The portfolio

| # | Project | What it does | Tier | Status | Folder |
|---|---|---|---|---|---|
| 1 | **Agentic Voice IVR** | Conversational IVR that verifies callers, completes multi-step requests through guarded tool calls, and warm-transfers with context | Flagship | ✅ Milestones 1–3 built | [`01-agentic-voice-ivr/`](01-agentic-voice-ivr) |
| 2 | **SIP Call Doctor** | Diagnoses one-way audio, NAT, codec, auth and quality faults from packet captures, with evidence-cited AI explanations | Flagship | ✅ Milestone 1 built | [`02-sip-call-doctor/`](02-sip-call-doctor) |
| 3 | **Voice Agent Evals** | Black-box gate for voice agents: scripted calls, ASR-noise variants, an independent policy oracle, latency and correctness-checked load; found and fixed three speech gaps in 01 | Advanced | ✅ Milestone 1 built | [`03-voice-agent-evals/`](03-voice-agent-evals) |
| 4 | **Contact Center Copilot** | Real-time agent assist: answers quoted from the articles each agent may read, actions the agent approves, schema-validated after-call summaries; stays quiet when unsure | Flagship | ✅ Milestone 1 built | [`04-contact-center-copilot/`](04-contact-center-copilot) |
| 5 | **Voice PII Guard** | Redacts card numbers, SSNs, account numbers and contact details that callers read aloud, across transcripts, call audio, logs and LLM payloads; measured against Microsoft Presidio | Advanced | ✅ Milestone 1 built | [`05-voice-pii-guard/`](05-voice-pii-guard) |
| 6 | Contact Center Tool Gateway | MCP server exposing CRM/ACD actions with scopes, consent and audit | Intermediate | Planned | [`06-cc-tool-gateway/`](06-cc-tool-gateway) |
| 7 | Voice Agent Orchestrator | Supervisor + specialist agents with least-privilege tools per specialist | Advanced | Planned | [`07-voice-agent-orchestrator/`](07-voice-agent-orchestrator) |
| 8 | IVR Modernizer | Converts legacy DTMF/VoiceXML trees into conversational flows with provable path coverage | Intermediate | Planned | [`08-ivr-modernizer/`](08-ivr-modernizer) |
| 9 | VoIP Quality Sentinel | Anomaly detection on MOS, jitter, loss and PDD, linked to packet-level evidence | Advanced | Planned | [`09-voip-quality-sentinel/`](09-voip-quality-sentinel) |
| 10 | Smart Call Router | Explainable routing recommendations evaluated in a discrete-event simulator | Intermediate | Planned | [`10-smart-call-router/`](10-smart-call-router) |

"Planned" folders contain the specification and a starter skeleton only. Status changes here only when the code exists and its CI is green.

## Interactive demo

### ▶️ [agentic-voice-ai.streamlit.app](https://agentic-voice-ai.streamlit.app)

**Call the IVR with your voice**: speak, hear it answer, use the keypad, and watch its state and tool audit trail update every turn. Or **diagnose SIP captures** and see packet-cited findings with ladder diagrams. Or **run the eval suite** against the IVR and watch the gates, and see what speech recognition does to a sentence you type. Or **work a support call with the copilot** as a tier 1 agent, a billing specialist or a supervisor, and see cited suggestions, approvals and the after-call summary. Or **redact a call**: type how a caller reads out a card number, or play a sample call before and after its card, account and phone numbers are toned out. Free hosting may take about 30 seconds to wake up on the first visit.

Run it locally:

```bash
pip install -r demo/requirements.txt
streamlit run demo/streamlit_app.py
```

See [`demo/`](demo) for details and for publishing a free public link on Streamlit Community Cloud.

## Design principles behind every project

| Principle | In practice |
|---|---|
| **Guardrails in code, not prompts** | Authorization, identity binding and consent for side effects are enforced by the tool layer and proven by tests. Models propose; code decides. |
| **Measure deterministically, explain with AI** | Identifiers and measurements come from deterministic code. LLM output is accepted only when grounded, with automatic fallback when it isn't. |
| **Honest engineering** | Each README separates what is tested live from what is simulated. Eval results come from CI, with their limits stated. |
| **Runs on a laptop** | Synthetic data and mock adapters by default; no paid account is needed to evaluate the work. Cloud adapters sit behind the same interfaces. |
| **Privacy by default** | Credentials leave state after use; phone numbers and digit runs are redacted from logs and reports; audio payloads are never stored. |

## Shared architecture

```mermaid
flowchart LR
    CH["Channels<br/>PSTN · Twilio · Amazon Connect<br/>Genesys · WebRTC · pcap"] --> EDGE["API edge<br/>auth · webhook signatures"]
    EDGE --> AG["Agent runtime<br/>LangGraph state machines"]
    AG --> MG["Model gateway<br/>Bedrock · OpenAI · Ollama<br/>with fallback"]
    AG --> GR["Guardrail layer<br/>auth · binding · consent · audit"]
    GR --> AD["Enterprise ports<br/>CRM · billing · WFM · KB · ACD"]
    AD --> MK["Mock adapters<br/>(default)"]
    AD -.-> LV["Live adapters<br/>(labeled by status)"]
    AG --> OB["Observability<br/>structlog · Prometheus · OpenTelemetry"]
    EV["Evals (project 3)<br/>gates every change to 01"] -.-> EDGE
```

## Try it

```bash
git clone https://github.com/MarshalTakavinga/Agentic-Voice-AI && cd Agentic-Voice-AI

# 01: talk to the IVR in your terminal
cd 01-agentic-voice-ivr
pip install -r requirements.lock && pip install -e ".[dev]"
python scripts/simulate_call.py
cd ..

# 02: diagnose a NAT one-way-audio capture
cd 02-sip-call-doctor
pip install -r requirements.lock && pip install -e ".[dev]"
python -m sipdoc analyze captures/nat_one_way_audio.pcap
cd ..

# 03: evaluate the IVR from the outside (needs 01 installed, as above)
cd 03-voice-agent-evals
pip install -r requirements.lock && pip install -e ".[dev]"
make ivr          # 111 calls: scenarios, ASR-noise variants, injection attacks, gates
cd ..

# 04: replay a support call through the agent-assist copilot
cd 04-contact-center-copilot
pip install -r requirements.lock && pip install -e ".[dev]"
make simulate     # cited suggestions, an approved action, the after-call summary
make evals        # retrieval, permission-leak probes, 14 held-out calls, gates
cd ..

# 05: redact a call's transcript and audio, including numbers read aloud
cd 05-voice-pii-guard
pip install -r requirements.lock && pip install -e ".[dev]"
make demo-call    # sample call: redacted transcript + toned-out WAV
piiguard redact "my card is four one one one one one one one one one one one one one one one"
```

Use a separate virtual environment per project; each pins its own dependencies.

## Repository layout

```text
01-…/ to 10-…/        one project per folder: own README, pyproject, tests, Dockerfile
.github/workflows/    one CI workflow per built project, triggered only by changes to its folder
demo/                 Streamlit app running projects 01 to 05 in the browser
docs/                 portfolio strategy, roadmap and reference material
```

## About

Cloud and enterprise architect (Azure Solutions Architect Expert, AWS Professional-level certified) with a background in network engineering — routing, SD-WAN, firewalls and telecom operations — completing an M.S. in Information Systems Technology at George Washington University.

## License

MIT. All data in this repository is synthetic.
