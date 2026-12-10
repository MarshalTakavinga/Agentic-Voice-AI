# contact-center-copilot

**Real-time agent assist that knows when to stay quiet: cited answers from the knowledge base an agent is allowed to read, next-best actions the agent must approve, and an after-call summary that fits a fixed schema.**

[![ci](https://github.com/MarshalTakavinga/Agentic-Voice-AI/actions/workflows/contact-center-copilot.yml/badge.svg)](https://github.com/MarshalTakavinga/Agentic-Voice-AI/actions/workflows/contact-center-copilot.yml)
![python](https://img.shields.io/badge/python-3.12%20%7C%203.13-blue)
![status](https://img.shields.io/badge/status-milestone%201-orange)

Project 04 of the [**Agentic Voice AI**](../README.md) portfolio. Runs on a laptop with no paid accounts; PostgreSQL + pgvector is optional.

---

## The problem

Contact-center agents juggle five to ten tools and search the knowledge base while the customer waits, then spend minutes on after-call notes. Vendor agent-assist is tied to one platform and is hard to inspect. Home-grown RAG usually has two flaws that make agents stop trusting it: it shows answers without saying where they came from, and it ignores who is allowed to read what, so a tier 1 agent sees the billing team's credit policy or a supervisor-only fraud procedure.

## What it does (Milestone 1)

```mermaid
flowchart LR
    T["Transcript stream<br/>WebSocket or HTTP<br/>(simulated calls)"] --> M["Mask<br/>cards removed · numbers to last 4"]
    M --> G
    subgraph G["Assist agent (LangGraph, per segment)"]
        direction LR
        O["observe<br/>intent · entities · sentiment"] --> R["retrieve<br/>agent's groups only"]
        R --> C["compose<br/>cited reply or abstain"]
        C --> A["propose actions<br/>only ones the agent may approve"]
        A --> L["alerts<br/>card numbers · escalation"]
    end
    R <--> KB[("Knowledge base<br/>188 articles, 44 restricted<br/>memory or pgvector")]
    G --> UI["Agent<br/>suggestions with citations"]
    UI -- "approve / dismiss" --> P{"Policy check<br/>groups · limits · customer"}
    P --> CRM["CRM / ticketing / scheduling<br/>(mock adapter)"]
    UI -- "end call" --> S["Summary<br/>schema v1.0 · validated"]
```

* **Permission-aware retrieval.** An agent's groups (tier1, billing, tech, retention, supervisor) are looked up from their API key, never taken from a request. Every store filters to readable articles **before scoring**, so a restricted article can't appear, can't change another article's rank, and in the in-memory store doesn't even feed the term statistics. A restricted article fetched by ID returns 404, not 403, so its existence isn't confirmed.
* **Citations that can't be invented.** Every reply quotes sentences that appear verbatim in an article the agent may read. The eval checks every citation against the source text.
* **Abstention.** A suggestion is shown only when the customer's own words give enough specific evidence for the article. "Hold on, my dog is barking" gets nothing. The threshold is calibrated on held-out data, and each article is suggested once per call.
* **Context carry-over.** "The ring light turned purple" is searched together with the device the agent named two turns earlier, but carried context only helps ranking. It can't make the copilot confident on its own.
* **Actions only with approval.** Articles declare next-best actions (schedule a technician, open a case, apply a credit). The copilot offers only actions the agent's groups may approve, and the policy is checked again at approval time: group, credit limit (retention $25, billing $50, supervisor $100), and an attached customer record. Approvals are idempotent and audited, and agents can also start an action themselves through the same check.
* **Compliance alerts.** If a customer starts reading a card number, it is removed before storage and the agent is told to transfer to the secure payment line, citing the card-handling article.
* **After-call summary.** Reason, disposition, actions with CRM references, entities, articles used, sentiment trend and agent commitments are filled from what actually happened, then validated against a committed [JSON Schema](docs/summary.schema.json).
* **Optional Claude.** With an API key, Claude Haiku can rephrase replies and write the summary notes. Its output is used only if it cites only retrieved articles, states no number those articles don't contain, claims no action the agent didn't take, and repeats no masked placeholder. Otherwise the deterministic version is used. A daily budget caps spend.

## Example

```text
$ copilot simulate --call evals/calls/01_fiber_los_red.yaml
Copilot session for Ana Rivera (tier1).
customer: It's the NW-500 box. The LOS light on it is red.
   [reply] (0.75) Light meanings: PON: solid green when the fiber link is registered; LOS: red when
           no light is received from the fiber line. If the customer reports a red LOS light, check
           the outage map for the service ZIP; if there is no outage, the fiber line or connector is
           damaged and a technician visit is required.
        ↳ KB-1006 NW-500 fiber gateway: status lights explained
   [knowledge] (0.67) Related articles: NW-500: factory reset; NW-500: firmware updates
   [schedule_technician] Schedule a technician visit
        ↳ KB-1006 NW-500 fiber gateway: status lights explained
   [create_case] Open a case
** agent approved schedule_technician: WO5001
...
{ "reason": "connectivity", "disposition": "follow_up_scheduled",
  "actions": [{"action": "schedule_technician", "reference": "WO5001", ...}],
  "entities": {"equipment": ["NW-500"], ...}, "sentiment": {...}, "notes": "..." }
```

The same call for a tier 1 agent asking to waive a late fee gets the public fee article, never the billing team's waiver policy, and no credit button.

## Results

From [`evals/latest_report.md`](evals/latest_report.md), regenerated and gated in CI on every change. All data is synthetic. Read the limits below before quoting these numbers.

**Retrieval** (held-out half of 376 labeled questions, in-memory store):

| Question style | recall@1 | recall@5 |
|---|---|---|
| Worded like the article (how an agent searches) | 97.9% | 100% |
| Worded like a caller ("the little light on my box is red") | 45.7% | 69.2% |

**Permissions:** 0 restricted articles returned in 88 searches by a tier 1 agent for restricted answers, on both stores. 0 permission violations across 14 replayed calls.

**Abstention** (threshold chosen on the dev half): on the held-out half, 91.3% of shown suggestions cite the right article, and 0 of 40 off-topic utterances trigger one.

**Scripted calls** (14 calls, 24 labeled customer turns, never used for tuning):

| | |
|---|---|
| Reply cites a correct article | 50.0% |
| Reply cites a wrong article | 8.3% |
| Stayed quiet | 41.7% |
| Citation validity (42 citations) | 100% |
| Summary schema-valid / field accuracy | 100% / 100% |

**pgvector store:** the same safety results with somewhat lower recall (94.7% / 59.6% recall@5), because PostgreSQL full-text ranking differs from the in-memory BM25. See [`evals/pgvector_report.md`](evals/pgvector_report.md).

### What these numbers do and don't show

* **The questions and the thesaurus have the same author.** The caller-style paraphrases and the query-expansion thesaurus were both written for this project, so the paraphrase recall is likely optimistic. Real call transcripts are the only honest test, and the eval harness is built to take them.
* **The copilot favors precision over coverage.** It stays quiet on 42% of labeled call turns rather than risk a wrong card in the agent's ear. Most of those misses are vocabulary gaps ("taped" vs "recorded", "can't hear me" vs "one-way audio") that a lexical retriever cannot bridge.
* **The default embedder is lexical, not semantic.** It hashes words and character n-grams, so it catches "restarting" vs "restart" but not "invoice" vs "bill". Sweeping the fusion weight on the dev half showed it adds no ranking signal over BM25 with expansion, so its weight is 0 and it only breaks ties and feeds confidence. The ablation table in the report shows each part's contribution. Plugging in a semantic embedder (`COPILOT_EMBEDDER=sentence_transformers` or `bedrock_titan`) and re-running the dev-split sweep is the main Milestone 2 lever.
* **The eval changed the product.** Replaying calls found that retention agents could not apply the save-offer credits their own KB article describes; the policy and article were fixed together. It also led to two behavior changes: suggest each article once per call, and show only the PCI alert when a card number is spoken. No threshold or weight was tuned on the calls.

## Quick start

```bash
cd 04-contact-center-copilot
python -m venv .venv && source .venv/bin/activate
make install
make test evals                      # 75 tests, gated eval report
make simulate                        # replay a call in the terminal
copilot search "red light on my NW-500" --agent a.rivera
make run                             # then open http://localhost:8000/docs
```

With PostgreSQL + pgvector: `cp .env.example .env && docker compose up --build -d` runs the API on pgvector, and `make evals-pg` runs the eval against it.

Local agent keys are `local-<agent_id>`, e.g. `local-a.rivera` (tier 1) or `local-j.chen` (billing). Any environment other than local/test refuses to start without `COPILOT_AGENT_KEYS`.

## API

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/v1/sessions` | Open a copilot session for a call (`customer_ref` from attached data) |
| `POST` | `/v1/sessions/{id}/segments` | Add a transcript segment; returns new suggestions |
| `WS` | `/v1/sessions/{id}/stream` | Same, streaming: send `{speaker, text}`, receive suggestions |
| `GET` | `/v1/sessions/{id}/suggestions` | Everything suggested so far |
| `POST` | `/v1/sessions/{id}/suggestions/{sid}/decision` | Approve (with `amount` for credits) or dismiss an action |
| `POST` | `/v1/sessions/{id}/actions` | Agent-started action, same policy check |
| `GET` | `/v1/sessions/{id}/transcript` · `/audit` | Masked transcript; approvals and denials |
| `POST` | `/v1/sessions/{id}/end` | Validated after-call summary |
| `GET` | `/v1/kb/search` · `/v1/kb/articles/{id}` | Search and read, filtered to the agent's groups |
| `GET` | `/health/live` · `/health/ready` · `/metrics` | Probes and Prometheus metrics |

All `/v1` routes need `X-API-Key`. Sessions belong to the agent who opened them; other agents get 404. Full spec: [`docs/openapi.json`](docs/openapi.json).

## What is real and what is simulated

| Part | Status |
|---|---|
| Retrieval, permissions, citations, abstention, actions policy, summaries | **Built and tested** (75 tests, 97.5% coverage) |
| In-memory hybrid store | **Built and tested** |
| PostgreSQL + pgvector store | **Tested**: locally on PostgreSQL 16 + pgvector 0.8.1; in CI on a `pgvector/pgvector:pg16` service container |
| Claude rephrasing and summary notes | **Tested against a fake model** (grounding rejections, budget, fallbacks). Not run against the live API in this build |
| sentence-transformers / Bedrock Titan embedders | **Not validated**: written to each library's documented API, excluded from coverage. This build environment cannot reach model hubs or AWS |
| Transcript source | **Simulated**: scripted calls over HTTP/WebSocket. Amazon Connect Contact Lens (Kinesis) and Genesys AudioHook bridges are Milestone 2 |
| CRM, ticketing, scheduling, transfer | **Mock adapter** behind a `CrmPort` interface |
| Knowledge base, agents, calls | **Synthetic**: Northwind Fiber, the fictional ISP that project 01's IVR serves |
| Docker image | Built and smoke-tested in CI (this build environment cannot pull base images); the installed package was run from outside the source tree on both stores |

## Design decisions

| Decision | Why | Trade-off |
|---|---|---|
| Filter by agent group before scoring | A post-filter still lets restricted text shape ranking and term statistics | Per-group statistics are cached per group set |
| Abstain below a calibrated threshold | A wrong card in a live agent's ear costs more than a missing one | 42% of call turns get no reply |
| Confidence from the caller's own words, IDF-weighted, not a ratio | Spoken sentences are long; a ratio punished filler, an absolute sum doesn't | Weights set by inspection, threshold tuned on dev data |
| Extractive replies by default, LLM optional and checked | Verbatim quotes make citations true by construction | Replies read like the KB, not like a person |
| Fusion weight is an embedder property | The lexical embedder earned weight 0 on dev data; a semantic one should be re-tuned | "Hybrid" is nominal until a semantic embedder is plugged in |
| Structured summary fields from session state, never from the LLM | Reason, disposition and actions must match what happened | Notes are plain unless the LLM is enabled |

More in [`docs/decisions.md`](docs/decisions.md). Security notes and known gaps: [`SECURITY.md`](SECURITY.md).

## Roadmap

| Milestone | Scope | Status |
|---|---|---|
| **1. Cited, permission-aware assist** | KB + ACLs, hybrid retrieval (memory, pgvector), abstention, suggestions, actions with approval, alerts, summaries, evals, CI | ✅ this release |
| 2. Real transcripts and semantic retrieval | Amazon Connect Contact Lens / Genesys AudioHook bridges, semantic embedder re-tuned on dev data, short-lived WebSocket tickets for browsers, accessible agent-desktop UI with axe-core in CI | Planned |
| 3. Voice RAG and supervisor view | Spoken answers, supervisor live view of sentiment and alerts, PII redaction from [project 05](../05-voice-pii-guard), tools through the [MCP gateway](../06-cc-tool-gateway) | Planned |

## Layout

```text
copilot/            package: retrieval/, graph.py (assist agent), service.py, api.py, summary.py, evals/
data/kb/            synthetic articles (generated by scripts/generate_kb.py)
data/agents.json    synthetic agent directory and groups
evals/              labeled questions, off-topic set, scripted calls, committed reports
docs/               decisions, summary JSON Schema, OpenAPI
tests/              unit, API, WebSocket, LLM-grounding and pgvector tests
```

## License

MIT. Synthetic data only.
