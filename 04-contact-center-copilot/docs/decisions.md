# Design decisions

## 1. Permissions are enforced before scoring, from server-side identity

**Decision.** The agent's groups come from the API key via the agent directory. Every store filters to readable articles before any ranking: the in-memory store scores only permitted rows and computes BM25 statistics over them; the pgvector store puts `groups && $agent_groups` in the WHERE clause of both the vector and the full-text query.

**Rejected.** Retrieve top-k, then drop what the agent can't read. That leaks in three ways: the agent may get fewer than k results (revealing that hidden ones ranked higher), restricted text shapes IDF and therefore the scores of visible articles, and a bug in the post-filter exposes everything.

**Proof.** `test_restricted_articles_do_not_change_visible_scores` builds the index with and without a restricted article and asserts identical scores for the visible ones. The eval runs 88 leak probes per store; the gate is zero.

## 2. Abstain rather than guess

**Decision.** A reply is shown only when the top article's confidence reaches a threshold (0.50), chosen on the dev half of the question set plus a set of 40 off-topic utterances.

**Why.** An agent reads suggestions while talking. A confidently wrong card costs more than no card: the agent either repeats something false or learns to ignore the panel. Precision of shown suggestions is the metric that protects trust.

**Cost.** On scripted calls the copilot stays quiet on 42% of labeled turns. That number is reported, not hidden.

## 3. Confidence counts the caller's own words, as an absolute amount of evidence

**Decision.** Confidence = 0.45 × (1 − e^(−ΣIDF(matched caller terms)/8)) + 0.35 × (share of the title matched) + 0.20 × scaled cosine.

**History.** The first version divided matched terms by query terms. It worked on short eval questions and failed on real speech: "No, it was the first time, can you take off the late charge as a one-time courtesy" has many incidental words, so the ratio fell below the threshold even when the right article was on top. Measuring the features on call turns against off-topic utterances showed that absolute matched IDF and title match separate the two cleanly. The threshold was then re-chosen on the question dev split and off-topic set; the calls stayed held out.

**Carried context.** A device named earlier in the call is added to the query with a lower weight but excluded from confidence. Otherwise "my account number is ..." two turns after "NW-500" retrieved NW-500 articles with high confidence.

## 4. The hashing embedder gets zero fusion weight

**Decision.** Fusion weight is a property of the embedder. The default hashing embedder has weight 0; external semantic embedders default to 1.0 and are marked as needing a re-tune.

**Why.** A sweep on the dev half (0, 0.25, 0.35, 0.5, 0.75, 1.0) found every non-zero weight lowered recall: the hashed vectors carry the same lexical evidence BM25 already uses, plus noise. Shipping weight 0.5 because "hybrid" sounds better would have made the system measurably worse. The vector path still exists, breaks ties, feeds confidence, and is what a semantic embedder will use.

## 5. Each article is suggested once per call

**Decision.** Articles already shown in a reply, knowledge card or alert are skipped for the rest of the session.

**Why.** Replaying calls showed the same article reappearing on follow-up turns ("can you take that off?" after the fee article). Agents treat repeated cards as noise. This was a behavior change found with the call set; no threshold was changed.

## 6. Actions are proposals until the agent approves, and policy is re-checked at approval

**Decision.** The copilot proposes actions declared on articles, filtered to what the agent's groups may approve. Approval re-checks group, amount limit and customer record, is idempotent per suggestion, and is audited, including denials. Agents can start actions themselves through the same check.

**Found by the eval.** Retention agents could not apply the save-offer credits their own KB article describes. The policy (retention, $25) and the credit-authority article were fixed together, so the knowledge base and the code state the same rule.

## 7. Structured summary fields never come from the LLM

**Decision.** Reason, disposition, actions, entities and articles used are filled from session state: what the tracker saw and what was approved. The optional LLM writes only the free-text notes, which are rejected if they contain a number absent from the masked transcript, a masked placeholder, or a claim of an action that wasn't taken.

**Why.** A CRM integration acts on disposition and actions. Those must match reality even when the model is wrong, unavailable or over budget.

## 8. Evaluate on held-out data and say what was tuned

**Decision.** Questions are split by article into dev (odd) and test (even). The fusion weight and confidence threshold were chosen on dev; the report's headline is test. The 14 scripted calls were never used to tune a number.

**Limit, stated in the README.** The same author wrote the paraphrase questions and the query-expansion thesaurus, so paraphrase recall is likely optimistic. Only real transcripts settle it.
