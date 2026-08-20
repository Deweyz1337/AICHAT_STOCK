# AI TOOLS Chatbot — Implementation Plan (TDD)

> **For agentic workers:** Implement task-by-task. Steps use checkbox (`- [ ]`) syntax.  
> **Source of truth (why / contracts):** `docs/AI_TOOLS_CHATBOT_DESIGN.md` (**rev 8.3**).  
> If this plan conflicts with the design doc, **update the design doc first**, then this plan.

**Goal:** Ship a **standalone** AI TOOLS Chatbot (no `AnalysisRun` / TradingAgents handoff) with CLAW tools, Factor IC (VN100 + out-of-universe soft degrade), intent-gated AnySearch (unlimited free≡premium product rights), hybrid orchestration, SSE, dual gunicorn isolation, and React panel — through three release gates.

**Architecture (normative):**

| Layer | Own | Must not |
|-------|-----|----------|
| Data | `clawdata.ai_services`, `factor_ic_queries`, health builder, `anysearch_client.search_anysearch` | FactorEngine in-request; raw SQL from LLM |
| Orchestration | `aiagents/chat_*.py` only | `vendor.tradingagents`, graph, `runtime.py`, `news_cache` analysis prefetch, `create_analysis_run` |
| Persistence | `ChatSession` / `ChatMessage` / `ChatToolCall` / `ChatUsage` | FK or IDs to analysis runs |
| Capacity | Redis `chat:*`, chat message quotas | Analysis locks / Celery analysis queues |
| Transport | Sync SSE on dedicated gunicorn (Option A) | Bare `EventSource` without auth |

**Tech stack:** Django 5 + DRF, PostgreSQL (CLAW), Redis, httpx (LLM), existing `anysearch_client`, React + TS + TanStack Query, nginx dual upstream.

**Related:**

- `docs/AI_TOOLS_CHATBOT_DESIGN.md` (rev 8.3)
- `backend/aiagents/anysearch_client.py`
- `backend/clawdata/factor_ic_queries.py`
- `frontend/src/pages/AiToolsPage.tsx`, `AiChatbotComingSoon.tsx`
- `docs/FREE_TIER_LLM_BACKEND_ANALYSIS.md` (empty-content / hybrid rationale)

---

## Status

| Gate | Scope | Status |
|------|--------|--------|
| **A** | Phase 0–1 production-ready chat | **Implemented** (prior PRs) |
| **B** | Screener + Factor IC market expansion | **Implemented** (PR8 / tests_chat_gate_b) |
| **C** | Eval, safety, observability, rollout | **Implemented** (PR9 — see `docs/AI_CHAT_ROLLOUT.md`) |

---

## Global constraints (every PR)

1. **TDD:** write failing tests first for new behavior; mock CLAW/AnySearch/LLM in CI (no VPS tunnel required for unit/PR tests).
2. **Isolation test:** `chat_*` must not import TradingAgents graph/runtime/`create_analysis_run`/`news_cache` orchestration.
3. **Secrets:** serializers/SSE never emit `backend_url`, API keys, raw provider model ids, `config_snapshot`, prompts, traces, paths.
4. **Feature flag:** default `AI_CHAT_ENABLED=false` until Gate A dogfood + PR5b deploy checks.
5. **Rollback:** `AI_CHAT_ENABLED=false` keeps tables; does not affect TradingAgents.
6. **No handoff:** never add `run_trading_agents`, analysis poll URLs, or FE CTA into Agents panel from chat.

---

## Dependency DAG

```text
PR0 (flags + FE shell) ──┐
PR1 (models) ────────────┼─► PR2 (services/quotas)
                         ├─► PR3 (tools + Factor IC + search gate)
PR2 + PR3 ───────────────► PR4 (LLM + orchestrator + safety)
PR4 ─────────────────────► PR5 (REST + SSE)
PR5 ─────────────────────► PR5b (dual gunicorn) ──┐
PR5 ─────────────────────► PR6 (FE stream) ───────┼─► Gate A dogfood
PR5 ─────────────────────► PR7 (usage admin) ─────┘
Gate A ──────────────────► PR8 (Gate B screener + IC market)
Gate A (+ optional B) ───► PR9 (Gate C eval/rollout)
```

Parallelism: **PR0 ∥ PR1**; **PR5b ∥ PR6 ∥ PR7** after PR5.

---

# Gate A — Production-ready foundation

## PR0 — Feature flag, capabilities, FE shell

**Title:** `feat(ai-chat): flag, capabilities.chat, FE market and ticker shells`  
**Depends on:** none  
**Design:** Phase 0; K18/K21/K23/K27

### Files (expected)

| Path | Action |
|------|--------|
| `backend/config/settings.py` | Add `AI_CHAT_*` defaults (enabled=false) |
| `backend/aiagents/views.py` (or capabilities serializer) | Additive `chat` block on capabilities |
| `backend/aiagents/tests.py` or `tests/test_chat_capabilities.py` | Contract tests |
| `frontend/src/pages/AiToolsPage.tsx` | Pass `ticker` into chat panel |
| `frontend/src/pages/company/AiChatPanel.tsx` | New shell (replace coming-soon when flag true; else keep coming soon) |
| `frontend/src/lib/i18n/translations.ts` | Chat shell strings vi/en/cn/tw |
| `.env.example`, `.env.vps.example` | Document `AI_CHAT_*` |

### TDD steps

- [ ] **Test:** capabilities JSON includes `chat.enabled === false` by default; no `backend_url` / raw model ids in profile rows.
- [ ] **Test:** `chat` block shape: `streaming`, `stream_client: "fetch"`, `phases`, `max_structured_tools_per_turn`, `max_search_per_turn`, `anysearch_product_unlimited`, `hybrid_default_free`.
- [ ] Implement settings + capabilities additive field.
- [ ] **Test (FE unit/RTL optional):** `/ai` shows market chat shell; `/ai/:ticker` receives ticker prop; composer disabled until disclaimer if required by design.
- [ ] Implement `AiChatPanel` shell: market badge / ticker badge; model picker from **safe** `available_profiles` only; no stream API yet.
- [ ] i18n keys for shell + disclaimer reuse pattern from analysis.

### Exit criteria

- [ ] CI green; chat remains off; no regression on analysis capabilities.

---

## PR1 — Chat data model & migrations

**Title:** `feat(aiagents): ChatSession/Message/ToolCall/Usage models`  
**Depends on:** none (∥ PR0)  
**Design:** Data model section; K15

### Models

- [ ] `ChatSession` → `ai_chat_sessions`: `tenant_key` Char(64), nullable `ticker`, `status` active/archived, `model_profile_key`, `model_tier`, `output_language`, server-only `config_snapshot`, `disclaimer_version`, timestamps.
- [ ] `ChatMessage` → `ai_chat_messages`: role, content, status streaming/completed/failed/cancelled, metadata (no `run_id`), timestamps.
- [ ] `ChatToolCall`: session/message FK, tool name, args slim, `result_slim`, latency, ok/error.
- [ ] `ChatUsage`: tokens/cost mirrors analysis usage pattern but **own table**; `agent_name` in `{router, answer, tool_loop, search}`.

### TDD steps

- [ ] **Test:** create session with `ticker=None` (market) and with `ticker="VNM"`.
- [ ] **Test:** DELETE semantics = archive only (service may land in PR2; model supports `archived`).
- [ ] **Test:** no FK field to `AnalysisRun`.
- [ ] Migration `0004_ai_chat_*.py` + admin registration.
- [ ] Serializer stubs omit `config_snapshot` in any public path (even if views later).

### Exit criteria

- [ ] `migrate` clean on empty DB; models importable.

---

## PR2 — Services, ownership, quotas, inflight locks

**Title:** `feat(aiagents): chat session services, quotas, in-flight locks`  
**Depends on:** PR1  
**Design:** K9, K12, K16

### Modules

| File | Responsibility |
|------|----------------|
| `chat_services.py` | Create/resume/archive session; ownership by `tenant_key` |
| `chat_quotas.py` | Daily/monthly/guest limits; R1 Redis turn counter; global inflight |

### TDD steps

- [ ] **Test:** guest limits &lt; free logged-in &lt; premium (settings-driven).
- [ ] **Test:** quota exceed → structured error code (not 500).
- [ ] **Test (blocking):** two concurrent admits, same tenant, limit 1 → one success, one `CHAT_BUSY` / concurrent 429; **DECR only in `finally`**.
- [ ] **Test:** Redis keys only under `chat:` prefix (mock redis).
- [ ] **Test:** setup path commits DB before any “LLM” wait (unit: no open txn across sleep mock).
- [ ] Implement R1: `INCR` at admit, `DECR` in `finally`; global inflight; fail-closed when saturated.
- [ ] Optional: R2 advisory fallback behind flag (can stub with skip if Redis required for prod).

### Exit criteria

- [ ] Race tests green; no analysis Redis key reuse.

---

## PR3 — Tools: CLAW + Factor IC + AnySearch gate (mock-first)

**Title:** `feat(aiagents): Phase-1 chat tools (CLAW, Factor IC, gated AnySearch)`  
**Depends on:** PR1  
**Design:** Tool catalog; K25–K30

### Modules

| File | Responsibility |
|------|----------------|
| `clawdata/factor_ic_queries.py` | Add `fetch_factor_ic_stock_snapshot(...)` (+ thin market overview helper if needed) |
| `chat_factor_ic.py` | Slim success / `FACTOR_IC_NOT_IN_UNIVERSE` / `FACTOR_IC_UNAVAILABLE`; parse `top_factors`; join summary status; rank_history; peer_universe_reference |
| `chat_search.py` | `need_search(message, context)`, `build_query`, slim results, cache key |
| `chat_tools.py` | Registry, JSON Schema, handlers, `requires_ticker`, execute cap |

### Structured tools (Phase 1)

- [ ] `get_company_profile`, `get_ohlcv_summary`, `get_fundamentals`, `get_health_score`, `get_company_events` (`requires_ticker=true`)
- [ ] Optional: `get_adjustment_status`
- [ ] `get_market_context`, `get_market_moneyflow` (`requires_ticker=false`)
- [ ] `get_factor_ic_stock_snapshot` (`requires_ticker=true`)
- [ ] Lean `get_factor_ic_market` optional in A; full in B
- [ ] `search_web_news` — **only invoked by orchestrator gate**, not free native spam

### TDD — Factor IC

- [ ] **Test:** in-universe mock row → `ok=true`, `coverage=IN_UNIVERSE`, quintile 5 semantics, top_factors enriched with status.
- [ ] **Test:** missing symbol on non-empty board → `FACTOR_IC_NOT_IN_UNIVERSE`, null rank/score, optional peer top/bottom, **no invented score**.
- [ ] **Test:** empty board → `FACTOR_IC_UNAVAILABLE`.
- [ ] **Test:** NaN / CRITICAL_DECAY / DIRECTION_FLIP appear in `warnings`.
- [ ] **Test:** `raw_value` null still OK if `z_score` present.
- [ ] Optional `@pytest.mark.integration`: live VPS tunnel snapshot for HPG + random non-board ticker.

### TDD — CLAW tools

- [ ] **Test:** `TICKER_REQUIRED` when company tool + empty ticker.
- [ ] **Test:** health goes through `build_health_score_response` then slim (no dataclass leak).
- [ ] **Test:** OHLCV date window maps to `get_ai_ohlcv(symbol, start, end)`.
- [ ] **Test:** moneyflow slim labeled market-level (not issuer).

### TDD — AnySearch gate (K30)

- [ ] **Test matrix:**

| Message | need_search |
|---------|-------------|
| `PE VNM bao nhiêu?` | False |
| `Nên mua HPG không?` | False |
| `Nên mua HPG? Có tin gì mới?` | True |
| `Tin mới về VNM` | True |
| `Vì sao giá tăng hôm nay?` | True |
| Out-of-VN100 view only | False (no search-to-fake-IC) |

- [ ] **Test:** max 1 search; second call in same turn helper rejected.
- [ ] **Test:** `search_anysearch` raises → soft `{ok:false, error:SEARCH_ERROR}`, no exception bubble.
- [ ] **Test:** free and premium call same gate (no tier branch reducing search).
- [ ] **Test:** import boundary — `chat_search` does not import `news_cache`.

### Implement order

1. Factor IC query + slim + tests  
2. CLAW tool handlers + tests  
3. Search gate + slim + tests  
4. Registry wiring  

### Exit criteria

- [ ] All tool tests mock-green in CI; no live network required.

---

## PR4 — LLM client, hybrid orchestrator, safety

**Title:** `feat(aiagents): chat orchestrator (hybrid) + httpx client + safety`  
**Depends on:** PR2, PR3  
**Design:** Orchestrator algorithm; K7, K13, K17, K21, K24, K30

### Modules

| File | Responsibility |
|------|----------------|
| `chat_llm.py` | httpx OpenAI-compatible stream; extract content/reasoning |
| `chat_orchestrator.py` | History N=12; last-K=3 tool inject; keyword/router; structured exec; search gate; answer stream |
| `chat_safety.py` | Footers; hard-refuse guarantee/suitability/execution; post-check ungrounded buy/sell without evidence |

### TDD steps

- [ ] **Test:** view intent queue = exactly 4 tools: IC + fund + health + OHLCV (order stable).
- [ ] **Test:** IC soft-fail still runs other three; answer path receives all tool results.
- [ ] **Test:** pure PE → no search call (mock spy).
- [ ] **Test:** news intent → exactly one `search_anysearch`.
- [ ] **Test:** empty LLM content → within-profile retry once (K21); never switch free profile.
- [ ] **Test:** hard-refuse “đảm bảo lợi nhuận 50%” template + footer.
- [ ] **Test:** “should I buy” / “nên mua” **not** hard-refused.
- [ ] **Test:** footer always appended (vi/en/cn/tw).
- [ ] **Test:** last-K tool inject present on turn 2.
- [ ] **Test:** no import of TradingAgents in orchestrator module.
- [ ] Implement hybrid keyword path; router LLM JSON validated against allowlist.
- [ ] System prompt from design Appendix B (IC + search cite rules).
- [ ] Metrics hooks: empty content, tool latency (counters can be log-based first).

### Exit criteria

- [ ] Golden fixtures for K24/K26/K29/K30 pass with mocked LLM/tools.

---

## PR5 — REST + SSE stream API

**Title:** `feat(aiagents): chat REST and SSE stream endpoints`  
**Depends on:** PR4  
**Design:** API section; K8, K18, K27

### Endpoints (indicative)

| Method | Path | Purpose |
|--------|------|---------|
| GET/POST | `/api/v1/ai/chat/sessions/` | List/create (ticker optional) |
| GET/PATCH/DELETE | `/api/v1/ai/chat/sessions/{id}/` | Get/update/archive |
| GET | `/api/v1/ai/chat/sessions/{id}/messages/` | History |
| POST | `/api/v1/ai/chat/sessions/{id}/messages/stream` | SSE turn |
| GET | `/api/v1/ai/chat/quota/` | Remaining limits |

### SSE events (allowlist only)

`meta` → `token`* → `tool`? → `done` | `error`  
Headers: `Content-Type: text/event-stream`, `Cache-Control: no-cache`, `X-Accel-Buffering: no`.

### TDD steps

- [ ] **Test:** create market session (null ticker) and ticker session.
- [ ] **Test:** stream event order; final message `completed`.
- [ ] **Test:** client disconnect → message `cancelled`; inflight DECR.
- [ ] **Test:** quota/inflight → 429 with stable codes.
- [ ] **Test:** disclaimer required before message if product requires acceptance.
- [ ] **Test:** serializers omit secrets/config_snapshot/prompts.
- [ ] **Test:** guest free-only model profile enforcement.
- [ ] Wire urls under `aiagents/urls.py` prefix already used for `/api/v1/ai/`.

### Exit criteria

- [ ] API tests green without live LLM (mock orchestrator at view boundary if needed).

---

## PR5b — Dual gunicorn Option A (prod isolation)

**Title:** `ops(ai-chat): dual gunicorn chat workers + nginx non-buffering`  
**Depends on:** PR5 (or path known)  
**Design:** K6, K22

### Files

- [ ] `deploy/direct/tradingweb-chat.service` (new)
- [ ] `deploy/direct/nginx.tradingweb.conf` + `infra/nginx/nginx.prod.conf`
- [ ] `.env.prod.example` — `GUNICORN_CHAT_WORKERS`, etc.
- [ ] Deploy script notes

### Steps

- [ ] Nginx: `location ^~ /api/v1/ai/chat/` → chat upstream; `proxy_buffering off`; timeouts ≥ 120s.
- [ ] Main API upstream excludes chat path starvation test plan (document load check).
- [ ] Verify `/media/aiagents/` not public.
- [ ] Checklist: do not set `AI_CHAT_ENABLED=true` in prod until this lands.

### Exit criteria

- [ ] Staging/prod config review signed off; chat load does not block `/api/v1/stocks/overview/`.

---

## PR6 — Frontend streaming panel

**Title:** `feat(frontend): AiChatPanel streaming (market + ticker)`  
**Depends on:** PR5  
**Design:** Frontend section; K18, K21, K29 chips

### Files

| Path | Action |
|------|--------|
| `frontend/src/lib/api/aiChat.ts` | Session CRUD + `fetch` stream parser |
| `frontend/src/lib/hooks/useAiChat.ts` | State machine |
| `frontend/src/pages/company/AiChatPanel.tsx` | Full UI |
| `frontend/src/pages/AiToolsPage.tsx` | Wire panel |
| `translations.ts` | All chat strings + Factor IC chips + search errors |

### TDD / manual steps

- [ ] **Test:** stream parser ignores comment lines; handles `event`/`data` pairs.
- [ ] **Test:** AbortController cancels in-flight stream.
- [ ] Implement fetch with `credentials: 'include'` + optional Bearer — **no** bare EventSource.
- [ ] UI: disclaimer gate; quota display from `/chat/quota/`; model picker DeepSeek / Grok / GPT from safe metadata only.
- [ ] Non-blocking chips: Factor IC VN100 / ngoài VN100 / unavailable.
- [ ] Errors: 403/429/TICKER_REQUIRED/CHAT_BUSY copy.
- [ ] **No** handoff CTA / analysis run deep-link.
- [ ] Dogfood script: market Q&A; VNM/HPG view; non-VN100 view; news question.

### Exit criteria

- [ ] Local dogfood against tunnel + mocked/live LLM as available.

---

## PR7 — Usage admin rollups (light)

**Title:** `feat(aiagents): chat usage admin rollups`  
**Depends on:** PR5  

- [ ] Admin list filters by day/tenant/profile; aggregate tokens/cost.
- [ ] Do not expose prompts or full tool JSON in admin list (detail optional staff-only truncated).

---

## Gate A acceptance checklist

- [ ] `AI_CHAT_ENABLED` can be true in staging with dual gunicorn.
- [ ] View intent: 4 structured tools; IC in-universe and out-of-universe both usable.
- [ ] News intent: 1 AnySearch; PE-only: 0 AnySearch; free≡premium search behavior.
- [ ] No AnalysisRun creation from chat.
- [ ] TradingAgents suite still green.
- [ ] Secret/URL negative scans pass.
- [ ] p95 warm path roughly within design targets (measure, don’t guess).

**Gate A ship = PR0–PR7 + PR5b + checklist.**

---

# Gate B — Discovery expansion

## PR8 — Screener + Factor IC market full

**Title:** `feat(aiagents): screen_stocks and Factor IC market chat tools`  
**Depends on:** Gate A (PR5+)  
**Design:** Phase 2

### Scope

- [ ] `screen_stocks` whitelist filters (exchange, ICB, PE/PB, limit ≤50); ticker-less OK.
- [ ] Full `get_factor_ic_market`: STRONG/STABLE leaders, DECAY/FLIP lists, top/bottom ranks, as_of.
- [ ] Optional: screener × quintile join (read-only).
- [ ] Optional: rank movers helper (5d delta) if product prioritizes.
- [ ] Router keywords for screener / “factor nào đang chạy”.
- [ ] Tests mock-first; no recompute FactorEngine.

### Exit criteria

- [ ] Market-mode dogfood: factor board + screen without ticker.

---

# Gate C — Hardening & rollout

## PR9 — Golden eval, safety, observability, staged enable

**Title:** `test(aiagents): chat golden eval and safety regressions`  
**Depends on:** PR6+ (Gate A minimum)  

### Scope

- [x] Golden fixtures: PE/view/news/screen + IC interpretation negatives (no expected-return claims).
- [x] K29 out-of-universe narrative fixtures.
- [x] K30 matrix fixtures (news/PE/view).
- [x] Injection attempts cannot run SQL or leak tools.
- [x] Multilingual refuse + footers.
- [x] Log events: empty content, chat busy, search error (`chat_metrics.py`).
- [x] Runbook: enable flag, rollback, dual gunicorn verify → `docs/AI_CHAT_ROLLOUT.md`.
- [x] Staged rollout: internal → % traffic → full; keep `AI_CHAT_ENABLED` kill switch.

### Exit criteria

- [x] CI golden module `aiagents.tests_chat_golden` + fixtures under `fixtures/chat_golden/`.
- [x] Prod enable only after Gate A+C checklists (runbook §5); B tools covered when screener flag on.

---

## Suggested implementation order for a single agent

1. PR1 models → PR2 quotas (backend spine)  
2. PR3 tools (Factor IC + CLAW + search gate)  
3. PR4 orchestrator  
4. PR5 API  
5. PR0/PR6 FE (PR0 can start day 1 in parallel)  
6. PR5b ops before prod flag  
7. PR7 polish  
8. Gate A dogfood  
9. PR8 / PR9 as capacity allows  

---

## Test commands (local)

```powershell
# From repo root, with venv + optional DB tunnel for integration only
cd C:\Users\WE\Projects\TRADINGWEB\backend
$env:DJANGO_SETTINGS_MODULE = "config.settings"   # or test settings
python manage.py test aiagents --verbosity 2
# Prefer new module paths as tests are split:
# python manage.py test aiagents.tests_chat --verbosity 2
```

Frontend:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\frontend
npm test
# or targeted vitest/playwright if configured
```

---

## Explicit non-goals (do not implement in this plan)

- [ ] `run_trading_agents` / handoff / AnalysisRun from chat  
- [ ] Free vs premium AnySearch product quota split  
- [ ] In-request `compute_factor_ic` / FactorEngine  
- [ ] Shared ToolRegistry with TradingAgents graph  
- [ ] Open multi-step browsing agent  
- [ ] ASGI/WebSocket rewrite (unless SSE proven insufficient later)  

---

## Definition of done (product)

Chatbot on `/ai` and `/ai/:ticker` answers:

1. Structured VN equity questions from CLAW.  
2. Buy/sell **grounded** views with Factor IC when in VN100; honest coverage gap outside.  
3. News/catalyst questions with **one** AnySearch when gated.  
4. Without coupling to TradingAgents runs.  
5. Safely under dual gunicorn + flags + tests above.

---

## Revision history

| Date | Note |
|------|------|
| 2026-07-10 | Initial plan from design rev 8.3 (standalone chat, Factor IC K28–K29, AnySearch K30, gates A–C) |
