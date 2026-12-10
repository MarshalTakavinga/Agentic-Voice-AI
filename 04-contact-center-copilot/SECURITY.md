# Security

Portfolio reference implementation on synthetic data. Not security-assessed.

## Reporting

Open a private security advisory on the repository rather than a public issue.

## Controls

| Control | Implementation |
|---|---|
| Agent identity | API key per agent, compared in constant time against every configured key; groups come from the server-side directory, never from requests |
| Knowledge permissions | Group filter applied before scoring in both stores (SQL WHERE clause for pgvector); restricted articles return 404 |
| Session isolation | Sessions belong to the opening agent; others get 404 on every route and the WebSocket |
| Actions | Proposals only; approval re-checks group, credit limit and customer record; idempotent; approvals and denials audited |
| Transcript data | Masked before storage, retrieval, logging or any LLM call: Luhn-valid card numbers removed, long digit runs reduced to the last 4, SSNs and email local parts removed |
| Logs | Structured JSON; transcript and query fields never logged; remaining strings masked |
| LLM output | Accepted only when grounded (citations ⊆ retrieved articles, numbers present in sources, no claimed actions, no placeholders); daily spend cap |
| SQL | Literal statements with bound parameters only; full-text query built from alphanumeric tokens |
| Input limits | Segment length, segments per session, open sessions, customer reference format |
| Production guard | Startup fails outside local/test unless `COPILOT_AGENT_KEYS` is set |
| Container | Non-root user, read-only filesystem in Compose, Trivy scan in CI |
| Supply chain | Pinned lockfile, pip-audit and Bandit in CI, Dependabot |

## Known gaps

| Gap | Risk | Planned fix |
|---|---|---|
| Static API keys per agent | No expiry, MFA or SSO; key theft equals agent impersonation | OIDC from the agent desktop with short-lived tokens |
| WebSocket auth needs a header | Browsers can't set it; a browser client would need a different scheme | Short-lived single-use tickets (Milestone 2) |
| Sessions are in process memory | Lost on restart; not shared between replicas | Redis-backed sessions, as in project 01 milestone 3 |
| Masking is rule-based | Spoken numbers ("four one one one") and names are not caught | Project 05 (voice-pii-guard) |
| No per-agent rate limiting | One key can exhaust capacity | Gateway throttling and per-key quotas |
| Audit log is per session, in memory | Not tamper-evident or durable | Append-only store shipped to the SIEM |
