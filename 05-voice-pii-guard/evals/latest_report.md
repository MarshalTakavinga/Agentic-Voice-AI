# Voice PII Guard: eval report

Generated 2026-12-11T03:51:42+00:00. All data synthetic. Policy `pci`. Scoring: a sensitive span counts as caught when at least 90% of its characters are replaced; redacting a hard negative or unlabeled text is a false positive.

## Gates: PASS

| Set | Metric | Rule | Value | |
|---|---|---|---|---|
| test | recall | >= 0.98 | 100.0% | ✅ |
| test | precision | >= 0.97 | 100.0% | ✅ |
| test | CREDIT_CARD | >= 0.995 | 100.0% | ✅ |
| test | US_SSN | >= 0.99 | 100.0% | ✅ |
| test | hard_negatives_redacted | <= 2 | 0 | ✅ |
| challenge | CREDIT_CARD | == 1.0 | 100.0% | ✅ |
| challenge2 | CREDIT_CARD | == 1.0 | 100.0% | ✅ |
| challenge2 | recall | >= 0.85 | 88.6% | ✅ |

## Comparison

| Configuration | Set | Recall | Precision | False positives | Leaked chars | Utterances/s |
|---|---|---|---|---|---|---|
| piiguard | test | 100.0% | 100.0% | 0 | 0.0% | 13,884 |
| piiguard | challenge2 | 88.6% | 100.0% | 0 | 9.3% | 15,054 |
| piiguard | challenge | 100.0% | 100.0% | 0 | 0.2% | 14,551 |
| written digits only | test | 60.1% | 100.0% | 0 | 66.5% | 14,867 |
| written digits only | challenge2 | 48.6% | 100.0% | 0 | 69.0% | 16,582 |
| written digits only | challenge | 59.1% | 100.0% | 0 | 63.6% | 15,344 |
| piiguard + spaCy names | test | 100.0% | 100.0% | 0 | 0.0% | 291 |
| piiguard + spaCy names | challenge2 | 91.4% | 100.0% | 0 | 7.2% | 278 |
| piiguard + spaCy names | challenge | 100.0% | 97.8% | 1 | 0.2% | 280 |
| Presidio (defaults) | test | 46.8% | 79.4% | 301 | 68.1% | 222 |
| Presidio (defaults) | challenge2 | 42.9% | 61.0% | 16 | 69.0% | 274 |
| Presidio (defaults) | challenge | 40.9% | 67.2% | 19 | 68.0% | 284 |

Sets: test 1200 utterances (1010 sensitive spans), dev 1200 (1043), challenge 60 (44), challenge2 50 (35).

## Per entity type (piiguard)

| Type | Test n | Test recall | Test precision | Type correct | Challenge2 n | Challenge2 recall |
|---|---|---|---|---|---|---|
| ACCOUNT_NUMBER | 56 | 100.0% | 100.0% | 100.0% | 3 | 100.0% |
| ADDRESS | 41 | 100.0% | 100.0% | 100.0% | 2 | 100.0% |
| BANK_ACCOUNT | 49 | 100.0% | 100.0% | 100.0% | 1 | 100.0% |
| BANK_ROUTING | 49 | 100.0% | 100.0% | 100.0% | 1 | 100.0% |
| CARD_EXPIRY | 49 | 100.0% | 100.0% | 100.0% | 2 | 50.0% |
| CREDIT_CARD | 148 | 100.0% | 100.0% | 100.0% | 5 | 100.0% |
| CVV | 0 | – | – | – | 2 | 100.0% |
| DATE_OF_BIRTH | 48 | 100.0% | 100.0% | 100.0% | 3 | 100.0% |
| EMAIL | 118 | 100.0% | 100.0% | 100.0% | 2 | 100.0% |
| OTP | 0 | – | – | – | 1 | 0.0% |
| PERSON | 162 | 100.0% | 100.0% | 100.0% | 4 | 75.0% |
| PHONE | 142 | 100.0% | 100.0% | 100.0% | 4 | 75.0% |
| PIN | 100 | 100.0% | 100.0% | 100.0% | 2 | 100.0% |
| US_SSN | 48 | 100.0% | 100.0% | 100.0% | 3 | 100.0% |

## Challenge set history

`challenge.txt` first run, before any fix: recall 90.9% on 44 sensitive spans, one wrong redaction (a private router IP); precision 95.5% as recorded in [`first_run.txt`](challenge/first_run.txt), 97.7% under the corrected scoring (the original scorer counted a redacted hard negative twice). Its misses were fixed, so its current score is no longer a held-out number. `challenge2.txt` was written after the rules were final and has not been used for any change.

## Throughput

13,123 utterances/s (690,950 chars/s, mean 52.7 chars), single process, rule engine only.

## Challenge2 misses and false positives

- missed CARD_EXPIRY: "it says valid through oh nine slash thirty"
- missed PHONE: "you can text 646.555.0198"
- missed OTP: "the code you just texted me is seven seven three oh one two"
- missed PERSON: "the account's under jennifer o'brien"
