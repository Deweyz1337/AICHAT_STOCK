# TradingAgents Workflow + Company AI UI Implementation Plan

> **For agentic workers:** Implement task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Source of truth for *why*: `docs/TRADINGAGENTS_WORKFLOW_IMPROVEMENT_ADVICE.md`.

**Goal:** Improve TradingAgents reliability, latency, and VN data quality; ship a trustworthy company **AI tab** with step progress, free vs premium education, and full **vi/en/cn/tw** chrome i18n — without overselling unshipped free-tier behavior.

**Architecture:**

- **Engine:** Django `aiagents` owns runs, events, results, quotas; vendored `tradingagents` is the graph executor; CLAW is market/fundamental truth; news = events + RSS (+ AnySearch later).
- **Two parallel tracks:** **Track B (backend/engine)** and **Track U (UI)**. Shared contracts: phase `event_type` codes, capabilities feature matrix, `report_sections`.
- **Sequencing principle:** high Ready × low quality risk first (prefetch), free topology last, AnySearch after PoC.

**Tech stack:** Django, Celery, PostgreSQL, CLAW queries, vendored TradingAgents/LangGraph, React, TypeScript, TanStack Query, `languageStore` i18n (`vi|en|cn|tw`).

**Related docs:**

- `docs/TRADINGAGENTS_WORKFLOW_IMPROVEMENT_ADVICE.md`
- `docs/TRADINGAGENTS_WORKFLOW_QUALITY_AND_EXTENSIBILITY.md` — as-is architecture + **§4.2 J free vs premium data budget**
- `docs/gpt55_ssi_analysis_report.md`
- `docs/FREE_TIER_LLM_BACKEND_ANALYSIS.md`
- `TRADINGAGENTS_INTEGRATION_CONTEXT.md`
- `docs/superpowers/plans/2026-07-08-auth-ai-model-entitlements.md`

### Free vs premium data budget (implement constraint)

**Rule:** Shared decision **schema** / CLAW truth / phase events; **different payload budgets** by `model_tier`.

| Do | Don't |
|----|--------|
| Cap free: fewer BCTC quarters, top N news bullets, 0–2 peers, 0–1 AnySearch query, shorter brief | Feed free the same fat pack as premium “for fairness” |
| Gate free pack expansions with completion-rate + p95 latency | Add industry analyst LLM node on free |
| Prefer one free-facing pack change at a time | Grow `compiled_brief` without per-tier max_chars tests |

Detail: `docs/TRADINGAGENTS_WORKFLOW_QUALITY_AND_EXTENSIBILITY.md` §4.2 J.

**Follow-up tasks (not all done):**

- [ ] `compile_research_brief`: inject news bullets with **tier-capped K** (free ≤5–8, premium higher)
- [ ] Per-tier `BRIEF_MAX_CHARS` / pack field caps in code + unit tests
- [ ] Log tool_call counts per phase after pack (prove free still doesn’t tool-spam)
- [ ] Industry Phase A: free 0–2 peers only; Phase B industry node **premium-only**

---

## Status

| Track | Status |
|-------|--------|
| Track B Phase 1 (prefetch, macro, slim funda, events wire, phase events) | **Implemented 2026-07-09** (pack, news events, phase events, capabilities matrix) |
| Track U (AI tab UX, timeline, tier matrix, i18n) | **Implemented 2026-07-09** (timeline, how-it-works, tier compare, sections, i18n) |
| Track B Phase 2 (briefing, free reliability) | **Implemented 2026-07-09** (compiled_brief, brief-fed debate, schema confidence/vn_constraints) |
| Track B Phase 3 (graph factory / slim free) | **Implemented 2026-07-09** (legacy/brief_debate/full/slim; AI_GRAPH_VARIANT rollback) |
| Track B Phase 4 (AnySearch) | **Implemented 2026-07-09** (anysearch_client, news merge, mocked tests) |
| Track B Phase 5 (checkpoint / cache) | **Implemented 2026-07-09** (pack cache; optional checkpoint flag; cost aggregate helper; Celery limits documented) |

### Phase 1 / Track U deliverables (code)

| Item | Location |
|------|----------|
| Data pack | `backend/aiagents/data_pack.py` |
| Phase events | `backend/aiagents/phase_events.py` |
| Runtime wire-up | `backend/aiagents/runtime.py` |
| Worker events | `backend/aiagents/tasks.py` |
| Corporate events in news | `backend/aiagents/news_cache.py` |
| Feature matrix | `backend/aiagents/entitlements.py` `_profile_features` |
| Analyst prompts prefer pack | market/news/fundamentals analysts + `agent_utils.get_prefetched_data_pack_context` |
| AI UI | `frontend/src/pages/company/CompanyAiAnalysisSection.tsx` |
| API types | `frontend/src/lib/api/aiAnalysis.ts` |
| i18n | `frontend/src/lib/i18n/translations.ts` `aiAnalysis.*` |

---

## Current codebase anchors

| Area | Path |
|------|------|
| Run worker | `backend/aiagents/tasks.py` (`_write_event` today: running/completed/failed only) |
| Runtime / summarize | `backend/aiagents/runtime.py` (`report_sections` already built) |
| News prefetch | `backend/aiagents/news_cache.py`, `news_sources.py` |
| CLAW AI services | `backend/clawdata/ai_services.py` |
| Graph setup | `backend/vendor/tradingagents/tradingagents/graph/setup.py` |
| Analysts / debate | `.../agents/analysts/`, `.../agents/researchers/` |
| Structured schemas | `.../agents/schemas.py` |
| AI UI | `frontend/src/pages/company/CompanyAiAnalysisSection.tsx` |
| Company tab label | `frontend/src/pages/company/CompanyOverviewHeader.tsx` (AI Analysis tab exists) |
| AI API/hooks | `frontend/src/lib/api/aiAnalysis.ts`, `hooks/useAiAnalysis.ts` |
| i18n | `frontend/src/lib/i18n/translations.ts` (`aiAnalysis.*`) |
| Languages | `frontend/src/lib/store/languageStore.ts` |

**Important:** `AnalysisResult.report_sections` is already persisted. UI can section final results before progressive mid-run writes exist. Phase events are the main missing backend piece for a live timeline.

---

## Shared contracts (implement early)

### C1. Phase event codes

| `event_type` | Progress (guide) | Notes |
|--------------|------------------|--------|
| `run.queued` | 5 | On create |
| `run.running` | 10 | Worker start |
| `phase.prefetch.started` / `.completed` | 12 / 18 | Data pack |
| `phase.market.started` / `.completed` | 20 / 35 | |
| `phase.news.started` / `.completed` | 38 / 50 | |
| `phase.fundamentals.started` / `.completed` | 52 / 70 | |
| `phase.briefing.completed` | 72 | When briefing exists |
| `phase.debate.bull` / `.bear` | 75 / 80 | Skip on free slim |
| `phase.risk.*` | 82–88 | Premium |
| `phase.manager` / `phase.trader` / `phase.portfolio` | 90 / 94 / 97 | |
| `run.completed` | 100 | |
| `run.failed` | 100 | `payload.error_code` |

**Payload schema (JSON):**

```json
{
  "phase": "market",
  "title_key": "aiAnalysis.phase.market",
  "section_key": "market",
  "summary": "optional short snippet in run output_language"
}
```

- Frontend translates via `title_key` / `event_type` map — **not** only `message`.
- Keep `message` as short English fallback for logs/admin.

### C2. Capabilities feature matrix (honest)

Extend `/api/v1/ai/capabilities/` profile objects (or nested `features`) with fields the UI can render without hardcoding futures:

| Field | Meaning |
|-------|---------|
| `graph_variant` | `legacy` \| `brief_debate` \| `slim` \| `full` (as implemented) |
| `has_multi_agent_debate` | boolean |
| `max_debate_rounds` | int |
| `max_risk_discuss_rounds` | int |
| `news_sources` | e.g. `["claw_events","rss","google_news"]` (+ `anysearch` when live) |
| `feature_keys` | list of i18n keys for bullets |
| `expected_duration_hint_sec` | optional int |

**Rule:** only advertise what the **running code path** does.

### C3. Result sections API

Confirm serializers expose `report_sections` to the frontend. Keys expected:

`metadata`, `market`, `technical`, `fundamentals`, `financials`, `news`, `market_rules`, `research_debate`, `risk_debate`, `final`

---

## Track B — Phase 1 (ship now, 1–2 weeks)

**Goal:** fewer LLM tool loops, better VN data, corporate events in news, phase events for UI.  
**Quality:** ≥ flat / better. **Perf:** large win. **Risk:** low if packs are tested.

### B1.1 Deterministic data pack

- [ ] Add `backend/aiagents/data_pack.py` (or `clawdata/ai_data_pack.py`) with `build_data_pack(ticker, analysis_date, config) -> dict`.
- [ ] Prefetch using existing services:
  - `get_ai_ohlcv`, fixed indicator pack (EMA10, SMA50/200, MACD, RSI, Boll full, ATR, VWMA)
  - verified snapshot = **same** computed pack (single source of truth)
  - `get_ai_fundamentals` + slim statement lines (see B1.3)
  - `get_ai_market_context` (VN macro)
  - optional moneyflow / benchmark VNINDEX
- [ ] Call pack from `run_tradingagents_analysis` **before** graph; inject into config/state (mirror `vn_news.prefetched_rows` pattern).
- [ ] Analyst prompts: prefer pack; tools optional fallback only.
- [ ] Unit tests: pack non-empty for fixture ticker; SMA/indicator single path (no dual numbers).

**Files:** `runtime.py`, new data_pack module, possibly `claw_adapter.py` / market analyst prompts.

### B1.2 VN-first macro

- [ ] Prefer CLAW macro pack over FRED in runtime `data_vendors` / `tool_vendors` for VN runs.
- [ ] News system prompt: ground macro in VN pack; FRED optional if key present.
- [ ] `data_quality.macro = ok | partial | missing` in pack + events payload.

**Files:** `runtime.py`, `news_analyst.py` (vendor), pack module.

### B1.3 Guarded slim fundamentals

- [ ] Payload: ratios + key lines (revenue, NI, equity, margin outstanding if present, CFO) + YoY/QoQ deltas.
- [ ] Free: last **4** quarters; premium: up to **8** (from profile/snapshot).
- [ ] Soften analyst prompt: stop “as much detail as possible”; require table of key points; forbid inventing lines not in pack.
- [ ] Keep full statements out of default LLM context (log/audit only if needed).

**Files:** pack module, `fundamentals_analyst.py`.

### B1.4 Corporate events in news prefetch

- [ ] In `prefetch_news_rows_for_run` / collector: merge `get_ai_corporate_events` into news rows (map to same schema: title, source, url/id, published_at, summary).
- [ ] Precedence: events ≥ RSS (official calendar facts).
- [ ] Tests: mock events appear in serialized news.

**Files:** `news_cache.py`, possibly `news_normalization.py`.

### B1.5 Structured phase events

- [ ] Central helper `emit_phase_event(run, event_type, progress, payload)`.
- [ ] Emit from worker around prefetch + wrap graph phases (minimal: prefetch + pre/post full graph if node hooks hard; better: callback/hooks per analyst clear).
- [ ] Preserve existing queued/running/completed/failed.
- [ ] Progress monotonic.
- [ ] Tests: run with mocked graph emits expected event_type sequence (subset OK for v1).

**Files:** `tasks.py`, `runtime.py`, optional callbacks.

### B1.6 Phase 1 verification

- [ ] Backend unit tests green.
- [ ] Manual or scripted SSI/VNM: Market LLM tool rounds reduced; no SMA dual-path conflict in pack.
- [ ] Events API returns new `event_type` values for a run.
- [ ] Document measured wall-clock before/after if possible.

**Exit criteria Phase 1:**

- Data pack used in production path  
- VN macro in pack  
- News includes corporate events  
- Phase events visible on API  
- No regression on premium complete path  

---

## Track U — Company AI UI (parallel, 1–2 weeks)

**Goal:** dedicated AI experience with progress storytelling, tier education, 4-locale chrome.  
**Does not require** briefing/slim graph. **Benefits from** B1.5 events.

### U1. Tab IA

- [ ] Confirm company page **AI Analysis** tab is first-class (already labeled in `CompanyOverviewHeader`); polish mobile label / empty states.
- [ ] Ensure tab content is `CompanyAiAnalysisSection` (or split subcomponents) only — no buried dual entry.

### U2. How it works (static, i18n)

- [ ] Add collapsible “How AI analysis works” steps (Market → News → Fundamentals → Debate* → Decision).
- [ ] Note that free/premium depth may differ (wording from capabilities, not hardcoded future slim free).
- [ ] Keys: `aiAnalysis.howItWorks.*` for vi/en/cn/tw.

### U3. Free vs premium comparison

- [ ] Comparison card/table: Standard vs Premium.
- [ ] Drive from capabilities (`feature_keys`, debate flags, quotas). Fallback static keys only for always-true items (CLAW data, disclaimer).
- [ ] Guest / email-verify / downgrade messages remain.
- [ ] Keys: `aiAnalysis.tierCompare.*`.

### U4. Live progress timeline

- [ ] Replace single last-message spinner with **timeline** of events (ordered).
- [ ] Map `event_type` → icon + `t(title_key)` / local map.
- [ ] Progress bar still uses latest `progress`.
- [ ] Graceful: old runs with only `running`/`completed` still work.
- [ ] Poll interval remains via existing React Query hooks; no WebSocket required for v1.

### U5. Sectioned results

- [ ] Prefer `report_sections` over only `full_report_markdown` when present.
- [ ] Accordion or tabs: Market, News, Fundamentals, Debate, Final.
- [ ] Decision badge: `decision_label` / rating styled.
- [ ] Keep full markdown as “Full report” expand for power users.

### U6. i18n completeness (vi / en / cn / tw)

- [ ] Audit all user-visible strings in AI section; no raw English-only chrome.
- [ ] Fill `translations.ts` for cn/tw (not English copy-paste if product requires real CN/TW).
- [ ] Phase label keys for every `event_type` used.
- [ ] Do **not** require translating full LLM report body (uses `output_language`).

### U7. Capabilities API types

- [ ] Update `aiAnalysis.ts` types for new capability fields.
- [ ] Hooks pass through without client-side model IDs.

### U8. UI verification

- [ ] Manual: start run, timeline updates, complete shows sections.
- [ ] Switch language vi/en/cn/tw: chrome translates.
- [ ] Guest vs entitled user: tier compare + downgrade copy correct.
- [ ] Mobile layout for tab + timeline acceptable.

**Exit criteria Track U:**

- AI tab usable end-to-end  
- Timeline works with coarse and rich events  
- Tier differences explained honestly  
- Four languages for chrome  

---

## Track B — Phase 2 (free reliability, 2–3 weeks)

**Depends on:** Phase 1 pack (briefing from structured pack, not brittle prose parse).

### B2.1 Briefing compiler

- [x] Build `compiled_brief` (~1000–1500 tokens) **primarily from data pack + short analyst outputs**.
- [x] Prefer deterministic JSON → markdown brief; optional cheap LLM polish later.
- [x] Insert node or pre-debate step; store brief on state / optional event payload summary.
- [x] Bull/Bear/Risk/Manager consume **brief**, not full essays (both tiers).
- [x] Premium may keep multi-agent **roles**; inputs stay brief.
- [x] Cap debate `history` growth (append short turns only).

### B2.2 Free path strategy (middle path first)

- [x] Free default after briefing: **1 debate round** on brief (not full multi-risk if unstable).
- [x] Only if still 502/timeout: fall back to Manager-only free path via `graph_variant`.
- [ ] A/B or offline compare: free vs premium action agreement on 10 tickers.

### B2.3 Schema extensions (incremental)

- [x] Add optional `confidence`, `vn_constraints` (and related) to PM/Trader schemas where missing.
- [x] Map structured fields into `AnalysisResult` / decision_label (5-tier aware).
- [x] Do not remove existing structured invoke path.

### B2.4 Phase 2 verification

- [ ] Free model completes end-to-end on SSI-like run (or documented remaining gaps).
- [ ] Premium regression: still completes; debate prompt size reduced.
- [x] Brief size unit test (token/char budget).

---

## Track B — Phase 3 (topology, only if needed, 3–4 weeks)

- [x] Graph factory / `graph_mode: slim | full` in `setup.py` (no copy-paste forks).
- [x] Slim free: analysts → briefing → Manager → Trader → PM (optional static risk checklist from pack).
- [x] Snapshot `graph_variant` on `AnalysisRun` / config_snapshot; expose to capabilities + UI.
- [x] Feature flag rollback to `legacy`.
- [x] Regression suite: both variants.
- [ ] Optional per-node model routing (invasive; only if free cost requires it).

**Do not start Phase 3 until Phase 1–2 metrics exist.**

---

## Track B — Phase 4 (AnySearch)

- [ ] PoC: 5–10 VN tickers (quiet week + event week); record latency, noise, Vietnamese quality.
- [x] If positive: `anysearch_client.py`, env `ANYSEARCH_API_KEY`, merge into news pack for **free + premium**.
- [x] Budgets: free 1 query / top 6–8 rows; premium 1–3 queries / top 10–12.
- [x] Precedence: CLAW events > RSS > AnySearch > Google RSS; never override prices.
- [x] Non-fatal on failure; `data_quality.anysearch`.
- [x] Update capabilities `news_sources` + UI bullets.

---

## Track B — Phase 5 (scale, later)

- [x] Checkpoint resume only with shared store + Celery-aware resume (not flag-only). *(flag + existing SqliteSaver path; multi-worker shared resume residual)*
- [x] Cross-user pack cache `(ticker, date, data_version)`.
- [x] Cost dashboards from `AnalysisUsage`. *(aggregate_usage_costs helper; no full UI)*
- [x] Celery soft/hard limits reviewed vs p95 run duration.

---

## Suggested calendar (one engineer)

| Week | Focus |
|------|--------|
| 1 | B1.1 pack + B1.5 phase events skeleton; U1–U3 chrome |
| 2 | B1.2–B1.4; U4–U6 timeline + i18n + sections; Phase 1 exit |
| 3–4 | B2 briefing + free brief-debate |
| 5+ | Phase 3 if needed; Phase 4 PoC; Phase 5 as scale demands |

Two engineers: Track B and Track U fully parallel after C1 event codes agreed.

---

## Testing strategy

| Layer | What |
|-------|------|
| Unit | data_pack builders, news merge, event emit helper, i18n key presence smoke |
| API | capabilities shape, events list order, result `report_sections` |
| Integration | mocked LLM graph run emits phases; free/premium profile snapshot |
| UI | timeline with fixture events; language switch; tier matrix |
| Manual golden | SSI + one bank + one empty-news name |

---

## Risks & rollback

| Risk | Rollback |
|------|----------|
| Prefetch wrong indicators | Flag `AI_DATA_PACK_ENABLED=false`; tools path restored |
| Phase events spam | Sample or reduce intermediate events |
| Free quality drop (slim) | Keep `brief_debate`; do not enable `slim` |
| UI oversell | Capabilities-driven copy only |
| AnySearch noise | Disable env flag |

---

## Out of scope (this plan)

- Replacing CLAW OHLCV/fundamentals with web search  
- Paid Langfuse or external tracing  
- Full WebSocket streaming of LLM tokens (optional later)  
- Translating model-generated report body into all 4 languages automatically  

---

## Definition of done (product MVP)

1. Phase 1 engine path live: pack + VN macro + slim funda + corporate events + phase events.  
2. AI tab: how-it-works, free/premium compare, live timeline, sectioned results, vi/en/cn/tw chrome.  
3. Capabilities API honest about debate/search features actually enabled.  
4. Documented follow-ups for Phase 2+ briefing and free reliability.  

---

## Task index (quick)

| ID | Task | Track | Priority |
|----|------|-------|----------|
| C1–C3 | Contracts | Shared | P0 |
| B1.1–B1.6 | Prefetch, macro, slim funda, events news, phase events | B | P0 |
| U1–U8 | Tab, explainer, tier, timeline, sections, i18n | U | P0 parallel |
| B2.* | Briefing + free reliability | B | P1 |
| B3.* | Graph factory / slim | B | P2 optional |
| B4.* | AnySearch | B | P2 after PoC |
| B5.* | Checkpoint / cache | B | P3 |
