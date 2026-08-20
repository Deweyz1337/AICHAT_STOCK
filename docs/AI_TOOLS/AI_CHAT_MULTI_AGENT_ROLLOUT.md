# AI Chat Multi-Agent (Manager + Specialists) Rollout

> **HISTORICAL / SUPERSEDED:** this Manager/Specialists rollout is not valid for the R1 clean runtime. Use [`BIG_REFACTOR.md`](./BIG_REFACTOR.md) v1.1.

**Plan:** `docs/superpowers/plans/2026-07-10-ai-chat-manager-specialists-refactor.md`
**Related:** `docs/AI_CHAT_ROLLOUT.md` (product enable / dual gunicorn), `docs/LOCAL_DEV_RUNBOOK.md`

This document covers the **Agents SDK research runtime** behind `AI_CHAT_ORCHESTRATOR_MODE`. The legacy keyword orchestrator remains the production default until canary gates pass.

---

## 1. Modes

| Value | Behavior |
|-------|----------|
| `legacy` (**default**) | Keyword/tool-selection orchestrator (`run_legacy_chat_turn`) |
| `agents` | Full Research Manager + specialists via OpenAI Agents SDK (Chat Completions) |
| `canary` | Stable tenant-hash canary: `AI_CHAT_AGENT_CANARY_PERCENT` of tenants use agents; rest legacy |

```env
AI_CHAT_ORCHESTRATOR_MODE=legacy
AI_CHAT_AGENT_CANARY_PERCENT=0
AI_CHAT_AGENT_FALLBACK_LEGACY=false
AI_CHAT_AGENT_PARALLEL_SPECIALISTS=true
```

- **Do not** set production default to `agents` until §3 gates pass.
- `AI_CHAT_AGENT_FALLBACK_LEGACY=true` is an **explicit emergency** only: silent fallback is otherwise disabled.
- Global kill switch remains `AI_CHAT_ENABLED=false` (independent of orchestrator mode).

---

## 2. Staged canary sequence

1. Local/staging: synthetic + golden + database-realism tests (`agents` mode, mocked providers).
2. Internal Premium Grok 4.5 (`agents` or canary 100% for internal tenants only).
3. Internal Free DeepSeek V4 Flash.
4. Premium GPT-5.5 after quota + Chat Completions matrix pass.
5. Production canary: **5% → 25% → 50% → 100%**, each with **≥24h** observation.

Canary selection is a stable SHA-256 of `tenant_key` (not request-random). Rollback: set `AI_CHAT_ORCHESTRATOR_MODE=legacy` (or `canary` + percent `0`) and restart backend/chat units. No schema rollback required.

---

## 3. Blocking production gates

Before raising canary percent or deleting legacy keyword routing:

| Gate | Target |
|------|--------|
| Golden planner/specialist selection | ≥95% on `manager_specialists.json` contracts |
| Forbidden tool execution | 0 |
| Duplicate network search | 0 (budget dedupe) |
| Directional evidence policy | 100% of directional answers pass gate or watchlist downgrade |
| Unsupported Factor IC claim rate | 0 |
| Tool/search/specialist budgets | Hold in 100% of runs |
| Secret / provider URL / raw model leakage | 0 in API, SSE, FE assets, logs |
| Error/timeout regression vs legacy | ≤ +2 percentage points |
| p95 latency & cost | Reported by tier/model; within configured SLOs |
| Verifier | Premium-only; reduces unsupported claims without breaching SLO/cost |
| Rollback drill | `legacy` preserves sessions/messages |

---

## 4. Runtime contracts (agents path)

- **Chat Completions only** via `OpenAIChatCompletionsModel` for Free (DeepSeek) and Premium (selected model). Manager and specialists share the same model per run.
- **Single business tool boundary:** `chat_tools.execute_tool()`.
- **No** `AnalysisRun` / TradingAgents integration.
- **SSE public events:** `meta`, `tool_start`, `tool_end`, `token`, `done`, `error` only (plus redacted safe fields).
- Regex remains for safety/validation and the **legacy** router; agents path must not depend on keyword tool selection.
- Thesis snapshots: compact redacted metadata on `ChatMessage.metadata["thesis_snapshot"]`.

### Useful settings

```env
AI_CHAT_AGENT_MAX_TURNS_FREE=8
AI_CHAT_AGENT_MAX_TURNS_PREMIUM=12
AI_CHAT_AGENT_MAX_SPECIALISTS_FREE=3
AI_CHAT_AGENT_MAX_SPECIALISTS_PREMIUM=5
AI_CHAT_AGENT_MAX_SPECIALIST_TURNS_FREE=4
AI_CHAT_AGENT_MAX_SPECIALIST_TURNS_PREMIUM=6
AI_CHAT_AGENT_SEARCH_CALLS_FREE=3
AI_CHAT_AGENT_SEARCH_CALLS_PREMIUM=12
AI_CHAT_AGENT_PARALLEL_SPECIALISTS=true
```

### Parallel specialists

When `AI_CHAT_AGENT_PARALLEL_SPECIALISTS=true` **and** the run is Premium with ≥2 independent required specialists, the runtime **pre-consults** those specialists concurrently after plan validation (`chat_parallel.run_specialists`), injects their reports into the manager prompt, and leaves sequential Free/single-specialist paths unchanged. Shared ledger/tool budget mutations are locked. Disable the flag to force sequential pre-consult eligibility (decision falls back to sequential).

---

## 5. What is intentionally deferred

- **Deletion of** `_KEYWORD_TOOLS` / `select_structured_tools` / production keyword routing — only after 100% canary observation.
- Making `agents` the settings default.
- Optional second verifier cycle on Premium (latency/cost gate).
- Expanding golden set beyond the current 40 manager+specialist cases (see fixture `remaining_planned`).

---

## 6. Verify (CI / local)

```powershell
cd C:\Users\WE\Projects\TRADINGWEB
.\.venv\Scripts\python.exe backend\manage.py test aiagents.tests_chat_agents aiagents.tests_chat_golden aiagents.tests_chat_factor_ic --settings=config.test_sqlite_settings -v 1
```

Live probe (opt-in, never prints keys/URLs/prompts):

```powershell
cd backend
..\.venv\Scripts\python.exe manage.py probe_chat_agents_sdk --all-active-profiles --chat-completions-matrix
```

Record each release probe as a redacted artifact. Current status is documented in
`docs/AI_CHAT_CAPABILITY_MATRIX_2026-07-10.md`; GPT-5.5 remains blocked until its
401 entitlement/model-access failure is resolved.

---

## 7. Rollback drill checklist

1. Set `AI_CHAT_ORCHESTRATOR_MODE=legacy` (and/or `AI_CHAT_AGENT_CANARY_PERCENT=0`).
2. Restart `tradingweb-backend` and `tradingweb-chat` (or local runservers).
3. Confirm capabilities still honor `AI_CHAT_ENABLED`.
4. Confirm existing `ChatSession` / `ChatMessage` rows remain readable.
5. Optional: set `AI_CHAT_ENABLED=false` for full product kill switch.
