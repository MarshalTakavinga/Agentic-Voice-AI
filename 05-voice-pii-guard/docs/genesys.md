# Using Voice PII Guard with Genesys Cloud

Genesys Cloud already has strong native controls for sensitive data. This page says what they
cover, where they stop, and where a redaction layer like this one fits. In short: **use Genesys's
native features first, and use this for the data that leaves the platform or that the native
features miss.**

Status: the integration points below are documented by Genesys; the adapters that connect them to
this project are **not built yet** (roadmap, milestone 3). Everything here was checked against
Genesys's public documentation in December 2026.

## What Genesys Cloud does natively

| Feature | What it does | Limits |
|---|---|---|
| [Secure Flow](https://help.genesys.cloud/articles/secure-flows/) | Moves the caller into an IVR flow that collects payment details with no recording and no agent access | Only covers what goes through the flow |
| [Secure Pause](https://help.mypurecloud.com/articles/pause-interactions-recording-protect-sensitive-information/) | The agent pauses the recording while a customer reads sensitive details | Manual: agents can forget to press it, or forget to resume |
| [Automatic redaction](https://help.mypurecloud.com/articles/enable-automatic-redaction-of-sensitive-information/) (Speech and Text Analytics) | Masks payment card and personal information in recordings and transcripts | Best effort; two toggles (cards, personal info) rather than per-entity control; language dependent; users with the `ViewSensitiveData` permission see the original |

Genesys states that Secure Pause and Secure Flow have been validated by an external Qualified
Security Assessor as Level 1 PCI DSS-compliant
([PCI DSS compliance](https://help.mypurecloud.com/?p=133895)). **For card
payments, use Secure Flow.** Preventing the card number from being recorded beats detecting it
afterwards, and this project does not change that.

## Where the native features stop

1. **The near real-time transcript stream.** Community reports say the near real-time transcription
   feed (the `v2.conversations.{id}.transcription` notification topic) isn't redacted. Secure Pause
   is the only protection there. That stream is what feeds real-time agent assist and LLM
   features.
2. **Data that leaves the platform.** Exported transcripts and recordings in a data lake,
   analytics warehouse, QA tool, search index, AI training set or integration log are outside
   Genesys's masking.
3. **Missed Secure Pauses.** When an agent forgets, the card number is in the recording. Genesys has
   [no recording policy](https://help.genesys.cloud/faqs/category/sensitive-data-masking/) that
   deletes recordings with sensitive data; it suggests a custom solution with the Content Search
   and Purge APIs.
4. **Entity-level control and evidence.** Teams that need to choose exactly which types are
   removed, keep useful numbers (ticket numbers, a card's last four), or show measured accuracy to
   an auditor need more than an on/off switch.

## Where Voice PII Guard plugs in

```mermaid
flowchart LR
    C["Caller"] --> G["Genesys Cloud"]
    G -- "payments" --> SF["Secure Flow<br/>(native, PCI-validated)"]
    G -- "AudioHook Monitor<br/>(live audio, WebSocket)" --> ASR["Your ASR<br/>(Transcribe, Whisper...)"]
    G -- "transcription notifications<br/>(EventBridge / Notification API)" --> PG
    ASR --> PG["Voice PII Guard"]
    G -- "recording + transcript export<br/>(Recording / STA APIs)" --> PG
    PG --> CP["Real-time copilot / LLM"]
    PG --> DL["Data lake · analytics · QA"]
    PG --> AU["Audit: interactions with<br/>card data → purge workflow"]
```

| Integration point | How it works | What Voice PII Guard adds |
|---|---|---|
| [AudioHook Monitor](https://help.genesys.cloud/articles/audiohook-monitor-overview/) | Streams live call audio to your WebSocket server; Genesys doesn't store it | Run your ASR, then redact each utterance before the copilot or an LLM sees it |
| [Transcription Connector](https://help.genesys.cloud/articles/transcription-connector-overview/) | Lets a third-party transcription service stream back transcripts | Redact transcripts at the source, before they enter Genesys or your pipeline |
| Transcription notifications (EventBridge / Notification API) | Near real-time transcript events | Redact the live text stream that native masking doesn't cover |
| Recording and transcript export APIs | Pull recordings and word-timed transcripts after the call | Produce redacted transcripts and toned-out audio for storage outside Genesys |
| Content Search + Purge APIs | Find and delete interactions | Flag interactions where card data was spoken (a missed Secure Pause) to feed a purge or review workflow |

## Talking points

* Genesys's native tools come first: Secure Flow for payments, Secure Pause for agents, automatic
  masking inside the platform.
* This project is the safety net at the edges: live transcript streams, exports, AI pipelines and
  missed pauses.
* It's measured: per-entity recall and precision on held-out data, including spoken numbers, with
  a comparison against Microsoft Presidio (see [the eval report](../evals/latest_report.md)).
