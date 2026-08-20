# Local Browser Acceptance — R1

This procedure tests the v2 serving UI without a VPS, Nginx, Redis, provider,
or production database. It is a local acceptance aid, not a release gate for
real CLAW data or deployment behavior.

## Isolated runtime

`config.settings_chat_local` is deliberately non-production:

- it enables Chat v2 and `AI_CHAT_LOCAL_FIXTURES` only in this settings module;
- it stores the chat lifecycle tables in a disposable SQLite file;
- it skips the PostgreSQL-only `clawdata` migration;
- port-level fixture adapters provide ACB/FPT/HPG financial facts, OHLCV,
  screener rows and Factor IC rows.

Start the service after choosing a disposable file path:

```powershell
cd backend
$env:DJANGO_SETTINGS_MODULE = 'config.settings_chat_local'
$env:AI_CHAT_LOCAL_DB = 'C:\tmp\tradingweb-ai-chat-e2e.sqlite3'
python manage.py migrate --noinput
python -m uvicorn config.asgi_chat:application --host 127.0.0.1 --port 8001
```

In a second terminal:

```powershell
cd frontend
$env:VITE_CHAT_PROXY = '1'
npm run dev -- --host 127.0.0.1
```

Open `http://127.0.0.1:5173/ai`.

## Required acceptance cases

| Question | Expected outcome |
|---|---|
| `ROE và ROA của ACB` | financial ratio, two structured evidence receipts visible in the disclosure |
| `ROE của XXX` | `insufficient` answer with Vietnamese safe-degradation text; no fabricated evidence |
| `Dòng tiền kinh doanh của ACB` | cash-flow answer with a structured receipt |
| `So sánh ROE FPT và HPG` | comparison answer with evidence for both symbols |
| `Giá cổ phiếu ACB` | OHLCV answer and receipt |
| `Lọc cổ phiếu ROE > 15 và P/E < 12` | screener result and receipt |
| `Factor IC` | Factor IC answer and receipt |
| `P/E là gì?` | stable education answer without a financial-data receipt |

Verified locally on 2026-07-18: all eight question cases above, evidence
disclosure, **New chat**, and browser refresh recovery of the latest completed
turn. The existing fixture data completes too quickly to make a meaningful
manual cancel timing test; cancel/reconnect protocol is covered by the 51-case
local evaluator and must remain in that suite. Manual keyboard/screen-reader
and non-Vietnamese locale review are still release gates.

## Real-data multilingual acceptance record

On 2026-07-19, the same browser surface was run against the split local ASGI
processes and the VPS PostgreSQL tunnel (no Nginx, Redis, provider or deploy).
Representative turns passed for `vi`, `en`, `zh-CN` and `zh-TW`, including
source-owned company/industry names, verified corporate-event titles,
locale-scoped transcript recovery, refresh recovery and evidence disclosure.
The 12-check record is
[`r1_browser_multilingual_real_20260719_095900.json`](../../../output/ai_chat_eval/r1_browser_multilingual_real_20260719_095900.json).
This supplements rather than replaces the fixture matrix above. Native-speaker,
accessibility and compliance approval remain manual gates.

## Provenance boundary

Fixture evidence uses `local_fixture.*` source references. It proves the UI
renders contract receipts and degradation, not that the displayed values are
real market facts. The real-data tunnel evaluator and PostgreSQL integration
suite remain the source of truth for CLAW correctness.
