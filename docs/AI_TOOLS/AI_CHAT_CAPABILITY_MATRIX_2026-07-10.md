# AI Chat Agents SDK Capability Matrix — 2026-07-10

> **HISTORICAL AS-OF ARTIFACT:** provider availability, profile and Agents SDK results below are not current product or target architecture promises. Use [`BIG_REFACTOR.md`](./BIG_REFACTOR.md) v1.1.

Command:

```powershell
.\.venv\Scripts\python.exe backend\manage.py probe_chat_agents_sdk --all-active-profiles --chat-completions-matrix
```

The probe output is intentionally redacted: it contains no API key, provider URL,
prompt body, or raw provider response.

| Profile | Non-stream tool loop | Stream tool loop | Agent as tool | Release status |
|---|---:|---:|---:|---|
| `free-1` / DeepSeek V4 Flash | Pass | Pass | Pass; manager returned non-empty synthesis and invoked the specialist once | Ready for internal canary |
| `premium-grok-4-5` / Grok 4.5 | Pass | Pass | Pass; marker preserved | Ready for internal canary |
| `premium-gpt-5-5` / GPT-5.5 | HTTP 401 | HTTP 401 | HTTP 401 | Blocked until endpoint entitlement/quota is enabled |

Overall matrix status is **not fully green** because GPT-5.5 authentication/model
access is not active yet. Do not expose that profile to production users until the
same command passes all three checks. DeepSeek may paraphrase the synthetic nested
marker; exact marker replay is diagnostic rather than a compatibility requirement,
because the production manager is expected to synthesize specialist output.
