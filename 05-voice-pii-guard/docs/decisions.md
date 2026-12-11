# Design decisions

## 1. Rebuild numbers from speech before detecting anything

**Decision.** `numbers.digit_runs` turns written, spoken and mixed digit sequences into digit strings with their exact character span in the original text. Every number detector works on those runs.

**Why.** Speech recognition writes "four one one one" as words. A detector that only looks for digits sees nothing. In the eval, the same engine restricted to written digits drops from 100% to 60.1% recall on the test split and to 48.6% on challenge set 2.

**Guardrails against over-matching.** A spoken run needs at least two number words; "oh"/"o" is zero only inside a run or right before another digit; fillers (uh, um) and separators (space, comma, dash, parentheses, "dash") may sit between digits, but any other word ends the run; a period directly between two written numbers is a decimal point.

## 2. Context decides the type of short numbers; checksums decide the long ones

**Decision.** Luhn identifies cards; SSA area/group/serial rules gate SSNs; the ABA checksum gates routing numbers; NANP rules gate phone numbers. Short numbers (3–8 digits) are typed by the cue word that ends closest before them ("pin", "cvv", "expires", "ending in", "zip"...). On a tie, the longer phrase wins, so "verification code" (OTP) beats the bare "code" (CVV). Two exceptions: "card" never decides a short number (in "the cvv on the back of the card is 468", "cvv" decides), and an SSN cue anywhere in the window outranks generic cues like "account".

**Why.** "4321" is a PIN, a price or a model number depending only on its neighbors.

## 3. Bias toward recall for long numbers, toward precision for known-harmless ones

**Decision.** A number of 7 or more digits with no telling context is redacted as a generic NUMBER. A Luhn-failing 13–19 digit run is still a card when "card" is nearby (a misheard digit). But a card's last four, ZIP codes, ticket/order/confirmation numbers, toll-free business lines and private or loopback IPs are recognized and kept by the default policy.

**Why.** For a contact-center transcript, a missed account number is an incident; a redacted order quantity is an annoyance. Over-redaction still matters: a transcript where every number is gone is useless to QA and analytics, and teams turn off tools that do that.

## 4. Policies are data

**Decision.** Each entity type maps to `redact`, `mask_last4`, `tokenize` (keyed HMAC-SHA256, truncated) or `keep`. Three built-in policies; custom ones are validated JSON, with unknown entity types rejected.

**Tokenization detail.** Numeric values are canonicalized to digits before hashing, so "account 10000002" and "account one oh oh oh oh oh oh two" produce the same token. The key comes from `PIIGUARD_TOKEN_KEY`; rotating it changes every token.

## 5. Transcripts are redacted per speaker, audio per channel

**Decision.** Consecutive words from the same speaker or channel form a turn, and each turn is redacted on its own. Matching words are replaced in the original timing structure, and their time ranges (padded 100 ms, then merged) drive the audio edit. Audio edits can be restricted to one channel.

**Why.** On a dual-channel call, the agent saying "what's your account number" must not make the agent's own words part of the caller's account number, and the agent's audio shouldn't be toned out.

## 6. Results never carry values

**Decision.** `Entity` has type, offsets, length, score, detector, action and replacement. There is no field for the original. API metrics count by type only.

## 7. Evaluate on what wasn't tuned, and keep the first run

**Decision.**
* Generated corpus: every third template is test-only. The dev split was used for tuning.
* First run on the test split: 99.9% recall / 99.9% precision. One miss ("the passcode is oh oh double oh": a leading "oh" followed by "oh" didn't start a run) and one false positive ("my daughter is ravi she's...": "she's" passed the name filter). Both were fixed; the current 100% includes those fixes.
* Challenge set 1 was hand-written before the engine ran on it. First run: 90.9% recall, with one wrong redaction (a private router IP). The original scorer recorded that as 95.5% precision because it counted a redacted hard negative twice; corrected, it is 97.7%. The misses (CVV phrasing, a parenthesized area code, a titled name, "under my mom's name", the private IP) were fixed, so set 1 is now a regression set, not a held-out one.
* Challenge set 2 was written after the rules were final and its gate (recall ≥ 85%) was set before its first run. Result: 88.6% recall, 100% precision. Its four misses are documented as known gaps and intentionally not fixed, so the number stays honest.

**Scorer fix.** The first version of the scorer counted a redaction that hit a hard negative both as a hard-negative hit and as an unlabeled false positive. Fixing it raised Presidio's measured precision from 74.6% to 79.4% on the test split; this engine's numbers were unaffected.

## 8. spaCy NER is optional

**Decision.** Rule-based name detection is the default; `Guard(ner=piiguard.ner.load())` adds spaCy.

**Why.** On this data spaCy adds 2.8 points of recall on challenge set 2, reduces throughput about 40× (roughly 12,000 to 280 utterances per second) and produced one false positive on set 1. Statistical NER is also weaker on lowercase, unpunctuated ASR text. The trade-off is reported, not hidden, and a deployment that sees many names outside introductions can turn it on.
