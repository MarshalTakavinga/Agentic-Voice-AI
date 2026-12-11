# Security

Portfolio reference implementation on synthetic data. Not security-assessed, and not a PCI DSS or HIPAA compliance claim: redaction reduces exposure, it doesn't certify a system.

## Reporting

Open a private security advisory on the repository rather than a public issue.

## Controls

| Control | Implementation |
|---|---|
| No retention | Text, transcripts and audio are processed in memory; nothing submitted is written to disk or logged |
| No values in results | Entities carry type, offsets and length only; metrics count by type |
| API access | `X-API-Key`, constant-time comparison; startup fails outside local/test without `PIIGUARD_API_KEY` |
| Input limits | 100k characters of text, 50 MB audio, 10 MB transcript, 4 hours of audio; 16-bit PCM only |
| Tokenization | Keyed HMAC-SHA256 (`PIIGUARD_TOKEN_KEY`); tokens can't be reversed without the key, and rotating the key unlinks them |
| Secret-named fields | Payload and log redaction drop values under keys like `password`, `token`, `pin`, `cvv`, `ssn` |
| Container | Non-root user, no data files in the image, Trivy scan in CI |
| Supply chain | Pinned lockfile, pip-audit and Bandit in CI, Dependabot |

## Known gaps

| Gap | Risk |
|---|---|
| Rule-based detection | Phrasings outside the cue lists are missed: see "Known gaps" in the README, measured on challenge set 2 |
| No free-text sensitive details | Health conditions, account security answers and similar are not detected (planned: an LLM second pass that can flag but never un-redact) |
| Audio redaction depends on transcript timing | Bad ASR timestamps mean the tone can land beside the spoken digits; ranges are padded 100 ms, which isn't a guarantee |
| Short tokens | Tokens are truncated to 40 bits: fine for joining analytics, not a substitute for a vault |
| Single shared API key | No per-client keys, scopes or rate limits |
