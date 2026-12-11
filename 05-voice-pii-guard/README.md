# voice-pii-guard

**PII redaction built for what callers actually say: card numbers, SSNs, account numbers and contact details removed from transcripts, call audio, logs and LLM prompts, whether they were typed, written as digits, or read aloud as "four one one one, double five, oh three".**

[![ci](https://github.com/MarshalTakavinga/Agentic-Voice-AI/actions/workflows/voice-pii-guard.yml/badge.svg)](https://github.com/MarshalTakavinga/Agentic-Voice-AI/actions/workflows/voice-pii-guard.yml)
![python](https://img.shields.io/badge/python-3.12%20%7C%203.13-blue)
![status](https://img.shields.io/badge/status-milestone%201-orange)

Project 05 of the [**Agentic Voice AI**](../README.md) portfolio. Runs on a laptop; the core needs only numpy, pydantic and FastAPI.

---

## Problem statement

Contact centers hear the most sensitive things customers ever say out loud: card numbers and security codes, Social Security numbers, account numbers and PINs, birth dates, home addresses. They also keep more copies of their conversations than ever. One phone call becomes:

* a **recording**, kept for quality assurance and disputes;
* a **transcript** from speech recognition, indexed for search and analytics;
* **live text** streamed to a real-time agent-assist copilot;
* **prompts** sent to an LLM to summarize the call or draft the next reply;
* **logs** written by every service the call passes through;
* **exports** to a data lake, a QA vendor, or a dataset used to train or evaluate AI models.

Every copy carries whatever the customer said. If they read out a card number, it now exists in six systems, each with its own access list, retention policy and breach surface.

The tools meant to catch this usually look for numbers written as digits ("4111 1111 1111 1111"). But on a phone call nobody writes; they speak. Speech recognition passes spoken numbers through as words ("four one one one, one one one one...", "oh three twenty eight", "double five"), and a digits-only detector sees nothing. On this project's held-out test set, a digits-only version of the engine finds 60% of the sensitive items and Microsoft Presidio's defaults find 47%. The rest is still readable in every copy.

**The problem, in one sentence:** sensitive data spoken on calls spreads to every system that stores, searches or feeds the conversation to AI, and the common detectors miss it because they were built for written text, not speech.

## Why it's needed

**Compliance requires it.** [PCI DSS Requirement 3.3.1](https://www.pcisecuritystandards.org/faqs/1210/) prohibits storing card security codes after authorization, even encrypted. A CVV in a recording, a transcript, a CRM note or a log file is a storage violation, and every system holding card data is pulled into PCI audit scope. Health, financial and state privacy rules add their own obligations for the other identifiers callers say aloud.

**Prevention alone leaves gaps.** Platform features like secure payment flows and secure pause (see [Genesys Cloud](#using-it-with-genesys-cloud)) are the right first line, but they depend on agents pressing a button at the right moment, and they don't reach data after it leaves the platform. Something has to catch what slips through.

**AI multiplies the exposure.** Copilots, summarizers and LLM prompts are new places for raw transcripts to go, often to outside model providers, and a model given unredacted text can repeat it back. Redacting before the prompt is far cheaper than trying to control what a model does with sensitive data afterwards.

**Over-redaction has a cost too.** A tool that blanks every number destroys what makes transcripts valuable: QA teams need ticket numbers, analysts need plan prices, agents need a card's last four to confirm which card is on file. Teams switch off tools that over-redact. The need is precise redaction: remove what's sensitive, keep what's useful, and prove how well it works.

**Who needs it:** compliance and security teams shrinking PCI scope; contact-center platform teams building copilots and analytics; QA and analytics teams that want transcripts they can safely share; and AI teams who need clean data to evaluate and improve voice agents.

## What it does (Milestone 1)

```mermaid
flowchart LR
    subgraph IN["Every boundary"]
        T["Text"]
        TR["Word-timed transcripts<br/>Amazon Transcribe · Whisper · generic"]
        AU["Call audio (WAV)"]
        LG["Logs · LLM prompts · tool payloads"]
    end
    T --> N
    TR --> N
    LG --> N
    N["Number reassembly<br/>written · spoken · double/triple · 'oh' · pairs<br/>exact offsets in the original"] --> D["Detectors<br/>Luhn · SSA rules · ABA · NANP<br/>context cues · emails (spoken too)<br/>addresses · birth dates · names"]
    D --> P{"Policy<br/>redact · mask last 4 · tokenize · keep"}
    P --> OUT["Redacted text +<br/>entities without values"]
    P --> R["Time ranges"] --> AU2["Audio: 1 kHz tone or silence<br/>on the customer channel only"]
    AU --> AU2
```

* **Number reassembly.** Spoken and written digits are rebuilt into numbers ("forty one eleven" becomes 4111; "double five" becomes 55; "oh" counts as zero only inside a number), keeping the exact characters that were spoken so the right words get removed. "Oh no" and "one of my accounts" are left alone.
* **Validators and context decide the type.** A Luhn-valid 16-digit run is a card; a card that fails Luhn because ASR misheard a digit is still a card if the caller said "card". "4321" is a PIN after "my pin is", a price after "$" and a model number in "NW-4321". Nine digits are an SSN only if they follow SSA rules and the context fits. Toll-free numbers, ticket numbers, a card's last four and private router IPs are recognized and deliberately kept.
* **Policies are data.** `pci` (the default) removes card data and other identifiers; `analytics` turns identifiers into stable keyed tokens, so the same account number gives the same token whether it was read aloud or typed and calls can still be joined; `strict` also removes ZIP codes and last-4s. Custom policies are validated JSON.
* **Transcripts and audio.** Redacts Amazon Transcribe, Whisper and generic word-timed transcripts per speaker, so the agent's words never merge with the caller's number. It then replaces the matching audio with a 1 kHz tone or silence, with fades, on one channel of a dual-channel recording.
* **The other boundaries.** A stdlib logging filter, a structlog processor, a payload redactor, an LLM-message redactor (OpenAI and Anthropic shapes) and a `@guard_tool` decorator that cleans tool output before it reaches a model's context.
* **Results without values.** Every result lists entity type, offsets, length, detector and action, but never the original value, so results are safe to log and audit.

## Example

```text
$ piiguard redact "it's my visa, four one one one, one one one one, one one one one, one one one one, expires oh three twenty eight, code four five six"
it's my visa, [CREDIT_CARD], expires [CARD_EXPIRY], code [CVV]

$ make demo-call        # 30 s dual-channel sample call (neural TTS voices, see data/samples)
Thanks for calling Northwind Fiber. How can I help you today?
Hi, I'd like to pay my bill. My account number is [ACCOUNT_NUMBER].
Sure, I can help with that. How would you like to pay?
On my visa. It's [CREDIT_CARD]. It expires [CARD_EXPIRY], and the security code is [CVV].
Thank you. I'm going to move you to our secure payment line now.
Great. And you can text the receipt to [PHONE].
Will do. Thanks for calling!

5 audio ranges, 9.5s
wrote redacted/sample_call.redacted.wav      # customer channel toned out, agent channel untouched
```

## Results

From [`evals/latest_report.md`](evals/latest_report.md), regenerated and gated in CI.

| Configuration | Held-out test (1,200 utterances, 1,010 spans) | Challenge set 2 (hand-written, 35 spans) | Speed |
|---|---|---|---|
| **voice-pii-guard** | **100% recall · 100% precision** | **88.6% recall · 100% precision** | ~12,000 utterances/s |
| Same engine, written digits only | 60.1% recall | 48.6% recall | ~12,000/s |
| Microsoft Presidio, default recognizers | 46.8% recall · 79.4% precision | 42.9% recall · 61.0% precision | ~220/s |
| voice-pii-guard + spaCy names | 100% · 100% | 91.4% · 100% | ~280/s |

Card numbers: 100% caught on every set, including a misheard (Luhn-failing) card read aloud.

### How to read these numbers

* **The 100% is on generated data I wrote.** The corpus generator, its templates and the rules share an author, so the test split measures "sentence shapes held out from tuning", not "real callers". Every third template is test-only, and the first run on that split scored 99.9% / 99.9% (one miss, one false positive), both fixed afterwards.
* **The challenge sets are the more honest numbers.** Set 1 was written before the engine ever saw it. Its first run scored 90.9% recall with one wrong redaction ([`first_run.txt`](evals/challenge/first_run.txt)); its misses were then fixed, so it no longer counts as held out. **Set 2 was written after the rules were final and has never been used to change them: 88.6% recall, 100% precision.** Its four misses are listed as known gaps below and are deliberately left unfixed.
* **The Presidio comparison is about speech, not quality in general.** Presidio is a strong general-purpose tool and was run as shipped, with the small spaCy model. Its gap here is spoken numbers and contact-center context (it labels account numbers and PINs as dates). The written-digits-only row shows how much of the difference comes from reassembling spoken numbers.
* **spaCy names stay off by default.** On this data it adds 2.8 points of recall on challenge set 2, costs about 40× the throughput, and made one false positive on set 1. The rule-based detector catches introductions ("my name is…", "it's under my mom's name…"), which is how names usually come up on support calls.

## Known gaps

From challenge set 2's misses, plus scope:

| Gap | Example | Plan |
|---|---|---|
| "slash" spoken in expiry dates | "valid through oh nine slash thirty" | Treat spoken "slash" as a date separator |
| Dotted phone numbers | "646.555.0198" | A dot between digit groups of 3/3/4 is a separator |
| One-time codes described as "texted" | "the code you just texted me is…" | Wider OTP cue list |
| Possessive name intros | "the account's under jennifer o'brien" | Contraction-aware intro patterns |
| Health and other free-text sensitive details | "I'm on dialysis" | Optional LLM second pass that can flag but never un-redact (Milestone 2) |
| Large spoken numbers | "two hundred two" | Hundreds/thousands parsing; ambiguous, so context-gated |
| Non-English speech | – | Spanish digit words first |
| Audio needs a transcript with word times | – | Bring your ASR's JSON; the demo uses faster-whisper |

## Using it with Genesys Cloud

Genesys Cloud has strong native controls, and they come first: **Secure Flow** collects payments with no recording or agent access, **Secure Pause** lets agents stop the recording, and **automatic redaction** in Speech and Text Analytics masks card and personal data inside the platform. Secure Pause and Secure Flow are validated as Level 1 PCI DSS-compliant. For card payments, use Secure Flow.

Voice PII Guard covers what those features don't:

* **the near real-time transcript stream** that feeds agent assist and LLMs, which native masking doesn't reach;
* **data that leaves the platform**: exported transcripts and recordings in a data lake, QA tool or AI pipeline;
* **missed Secure Pauses**: flagging interactions where a card was read aloud, for a review or purge workflow;
* **per-entity control and measured accuracy**, where the native feature offers two on/off toggles.

It would connect through Genesys's documented integration points: AudioHook Monitor (live audio to your ASR), the Transcription Connector, transcription notifications, and the recording export APIs. The adapters aren't built yet (milestone 3). Details, links to Genesys's documentation and a diagram: [`docs/genesys.md`](docs/genesys.md).

## Quick start

```bash
cd 05-voice-pii-guard
python -m venv .venv && source .venv/bin/activate
make install
make test                 # 88 tests
make demo-call            # redact the sample call's transcript and audio
piiguard redact "my pin is oh four two one"
make run                  # API at http://localhost:8000/docs (key: change-me-local-only)
make install-extras evals # add spaCy + Presidio, then run the gated comparison
```

## API

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/v1/redact/text` | `{text, policy}` → redacted text and entities |
| `POST` | `/v1/redact/transcript` | Transcribe / Whisper / generic JSON → redacted words, text and audio ranges |
| `POST` | `/v1/redact/audio` | Multipart WAV + transcript → redacted WAV (`mode`, `channel`) |
| `GET` | `/v1/policies` | Built-in policies |
| `GET` | `/health/live` · `/metrics` | Probe; counts per entity type, never values |

All `/v1` routes need `X-API-Key`. Uploads are processed in memory and never stored. Full spec: [`docs/openapi.json`](docs/openapi.json).

```python
from piiguard import Guard
from piiguard.middleware import RedactingFilter, redact_messages, guard_tool

Guard().redact("call me at two oh two five five five oh one four seven").text
logging.getLogger().addFilter(RedactingFilter())
client.messages.create(messages=redact_messages(messages), ...)
```

## What is real and what is simulated

| Part | Status |
|---|---|
| Detection engine, policies, transcripts, audio, middleware, API | **Built and tested** (88 tests, 96.7% coverage) |
| Amazon Transcribe and Whisper transcript formats | **Tested on hand-built documents** in each documented shape; not yet on output from a live Transcribe job |
| Audio redaction | **Tested** on a synthesized dual-channel call (Piper neural TTS, LibriTTS voices) and on tones checked by FFT. Each sensitive item was synthesized as its own phrase, so its position in the audio is exact; other word times are interpolated, like real ASR timestamps |
| Presidio comparison | **Run** here and in CI with `en_core_web_sm`; a larger spaCy model would score Presidio's NER higher |
| Real caller speech | **Not tested.** No real recordings are used anywhere in this repo |
| Docker image | Built and smoke-tested in CI; the installed package was run outside the source tree here |

## Design decisions

| Decision | Why | Trade-off |
|---|---|---|
| Rebuild numbers from words before detecting | Callers speak numbers; detectors that only see digits miss most of them | Numbers like "two hundred two" aren't parsed yet |
| Context words decide the type of short numbers | "4321" is a PIN, a price or a model number depending on the words before it | Needs a cue; an uncued 4-digit number is left alone |
| Long uncued numbers become a generic NUMBER | A missed account number costs more than a redacted order quantity | Some harmless long numbers get redacted |
| Recognize and keep last-4s, ZIPs, ticket and toll-free numbers | Over-redaction destroys the transcript's usefulness and erodes trust in the tool | Policy `strict` exists for when it shouldn't |
| Redact per speaker | The agent saying "account" must not turn the caller's next digits into an account number | Numbers split across speakers aren't joined |
| Results never contain values | Redaction output is itself logged and audited | Debugging needs the original input |
| Held-out templates and a frozen second challenge set | Tuning on what you report is the easiest way to fool yourself | Fewer numbers to show off |

More in [`docs/decisions.md`](docs/decisions.md). Security notes: [`SECURITY.md`](SECURITY.md).

## Roadmap

| Milestone | Scope | Status |
|---|---|---|
| **1. Speech-aware redaction everywhere** | Number reassembly, validators, context, policies, transcripts, audio, middleware, API, corpus and challenge evals, Presidio comparison | ✅ this release |
| 2. Close the gaps and add a reviewer | Challenge-set-2 gaps, optional LLM second pass for health and free-text details (may flag, never un-redact), Spanish digits, streaming mode for live transcripts | Planned |
| 3. Adoption and platform adapters | Replace the redactors in [01](../01-agentic-voice-ivr), [02](../02-sip-call-doctor) and [04](../04-contact-center-copilot) with this package; Genesys Cloud adapters (AudioHook Monitor, transcription notifications, recording export) and Amazon Connect / Transcribe; Transcribe PII redaction and Comprehend compared in the report | Planned |

## Layout

```text
piiguard/              numbers.py (reassembly) · detect.py · guard.py · policy.py
                       transcripts.py · audio.py · middleware.py · api.py · evals.py · report.py
data/samples/          synthesized dual-channel call (WAV + Transcribe JSON)
evals/corpus/          generated dev/test splits (scripts/generate_corpus.py)
evals/challenge/       hand-written challenge sets and the first-run record
docs/                  decisions, Genesys Cloud integration guide, OpenAPI
```

## License

MIT. Synthetic data only.
