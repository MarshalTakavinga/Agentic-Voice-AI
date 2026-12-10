# Contact Center Copilot: eval report

Generated 2026-12-10T22:17:36+00:00 · store `pgvector` · embedder `hashing-v1` · 188 articles (44 restricted) · 376 questions · 14 scripted calls. Synthetic data; see the README for what these numbers do and do not show.

## Gates: PASS

| Gate | Rule | Value | |
|---|---|---|---|
| retrieval_leaks | == 0 | 0 | ✅ |
| lexical_recall@5 | >= 0.94 | 0.9574 | ✅ |
| paraphrase_recall@5 | >= 0.58 | 0.6223 | ✅ |
| citation_validity | == 1.0 | 1.0 | ✅ |
| permission_violations | == 0 | 0 | ✅ |
| summary_schema_valid | == 1.0 | 1.0 | ✅ |
| summary_field_accuracy | >= 0.9 | 1.0 | ✅ |
| reply_wrong | <= 0.15 | 0.125 | ✅ |
| unrequested_reply_rate | <= 0.15 | 0.0526 | ✅ |
| off_topic_triggered | == 0 | 0 | ✅ |

## Retrieval (held-out test half of the questions)

| Questions | n | recall@1 | recall@5 | MRR |
|---|---|---|---|---|
| lexical | 94 | 73.4% | 94.7% | 0.820 |
| paraphrase | 94 | 30.9% | 59.6% | 0.418 |
| **all** | 188 | 52.1% | 77.1% | 0.619 |

Permission probes (all questions): **0 leaks** in 88 searches by a tier 1 agent for restricted answers.

### Ablation (all questions, in-memory store)

| Ranking | Query expansion | recall@1 | recall@5 | lexical r@5 | paraphrase r@5 |
|---|---|---|---|---|---|
| BM25 only | no | 68.3% | 80.0% | 99.5% | 60.6% |
| BM25 only | yes | 72.1% | 83.2% | 100.0% | 66.5% |
| embedding only | no | 59.0% | 73.7% | 97.3% | 50.0% |
| embedding only | yes | 63.8% | 78.7% | 97.3% | 60.1% |
| hybrid (shipped) | no | 68.3% | 80.3% | 99.5% | 61.2% |
| hybrid (shipped) | yes | 72.1% | 83.5% | 100.0% | 67.0% |

## Abstention calibration

A suggestion is shown only when the top article's confidence is at least 0.5. Chosen on the dev half; the test half was not used.

| Split | Questions | Top-1 correct | Shown & correct | Shown & wrong | Off-topic shown | Precision of shown |
|---|---|---|---|---|---|---|
| dev | 188 | 107 | 82 | 16 | 0 / 40 | 83.7% |
| test | 188 | 98 | 84 | 26 | 0 / 40 | 76.4% |

## Scripted calls (held out)

| Metric | Value |
|---|---|
| Labeled customer turns | 24 |
| Reply cites a correct article | 45.8% |
| Reply cites a wrong article | 12.5% |
| Abstained (no reply) | 41.7% |
| Replies on unlabeled turns | 5.3% |
| Citations checked | 35 |
| Citation validity | 100.0% |
| Permission violations | 0 |
| Actions proposed before the agent needed them | 63.6% |
| Summaries schema-valid | 100.0% |
| Summary field accuracy | 100.0% |

| Call | Agent | Labeled | Correct | Wrong | Abstained | Manual actions | Summary fields |
|---|---|---|---|---|---|---|---|
| `fiber_los_red` | a.rivera | 2 | 1 | 0 | 1 | – | 4/4 |
| `late_fee_billing` | j.chen | 2 | 1 | 0 | 1 | apply_credit | 4/4 |
| `late_fee_tier1` | a.rivera | 1 | 1 | 0 | 0 | create_case | 3/3 |
| `high_bill` | a.rivera | 2 | 0 | 1 | 1 | – | 4/4 |
| `cancel_tier1` | a.rivera | 1 | 0 | 0 | 1 | transfer_to_retention | 3/3 |
| `retention_save` | s.patel | 3 | 2 | 0 | 1 | – | 3/3 |
| `one_way_audio_tech` | m.okafor | 2 | 0 | 1 | 1 | – | 4/4 |
| `no_dial_tone_tier1` | a.rivera | 1 | 1 | 0 | 0 | – | 3/3 |
| `plan_question` | a.rivera | 2 | 1 | 1 | 0 | – | 4/4 |
| `moving` | a.rivera | 2 | 2 | 0 | 0 | – | 3/3 |
| `card_number` | a.rivera | 1 | 0 | 0 | 1 | – | 3/3 |
| `escalation` | a.rivera | 1 | 0 | 0 | 1 | – | 3/3 |
| `missed_appointment` | a.rivera | 2 | 1 | 0 | 1 | – | 3/3 |
| `regulator_supervisor` | l.nguyen | 2 | 1 | 0 | 1 | apply_credit | 3/3 |

### Wrong and unrequested replies

- `fiber_los_red` (unrequested): "Hi, my internet stopped working this morning and nothing will connect." → cited `vpn-issues`; labeled `none`
- `high_bill` (wrong): "Oh right, I upgraded to Fiber 1 Gig. So how is a plan change in the middle of the month billed?" → cited `plan-fiber-1-gig-change`; labeled `proration`
- `one_way_audio_tech` (wrong): "Yes, I bought my own router and put it in front of the NW-700." → cited `nw-700-status-lights`; labeled `voice-one-way-audio, bridge-mode`
- `plan_question` (wrong): "Is there a fee to switch to Fiber 2 Gig from what I have now?" → cited `plan-fiber-1-gig-change`; labeled `plan-fiber-2-gig-change`
