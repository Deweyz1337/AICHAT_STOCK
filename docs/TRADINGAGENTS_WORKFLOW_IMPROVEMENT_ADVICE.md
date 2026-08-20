# TradingAgents Workflow — Findings & Improvement Advice

**Date:** 2026-07-09  
**Revised:** 2026-07-09 (post-audit + impact sequencing + UI track / phase-event contracts)  
**Based on:** SSI run report, free-tier probe, codebase review, news/search discussion, code audit, execution impact analysis, company AI UI requirements  
**Scope:** Vendored TradingAgents graph + Django `aiagents` + CLAW data + news prefetch + company AI UI (tab, timeline, free/premium education, i18n)  
**Implementation plan:** `docs/superpowers/plans/2026-07-09-tradingagents-workflow-and-ai-ui.md`

### How to read this document

| Part | Sections | Nature |
|------|----------|--------|
| **A — Empirical findings** | §1–§4 | Observed from SSI run + code as it exists today |
| **B — Design proposals** | §5–§12 | Product/engineering recommendations (not all implemented) |
| **B2 — UI track** | §12b | Company AI tab, progress timeline, tier education, i18n |
| **C — Reference** | §13–§18 | Code map, checklist, audit response, impact sequencing |

Mixing findings and proposals without labels reduced credibility in v1; this revision separates them.

### Product decisions locked in

| Decision | Choice |
|----------|--------|
| Free vs premium **LLM graph depth** | Differentiate (depth via rounds/models/`graph_variant`; free default `brief_debate`, not equal to premium) |
| Free vs premium **decision schema** | **Shared** (same final signal contract / structured fields / `data_quality`) |
| Free vs premium **data payload size** | **Differentiated budgets** — same schema, **not** equal thickness (news K, quarters, peers, search queries, brief max). Fat free packs risk context limits, extra tool calls, timeouts (see quality doc **§4.2 J**) |
| **AnySearch web search** | Available for free + premium when enabled, **capped** (free fewer queries); not open LLM tool spam |
| Market / fundamentals data | Prefer CLAW DB; do not replace with search |
| Briefing compiler | **Applies to free and premium** (premium keeps debate *roles*, not full-essay dumps); **per-tier size caps** |
| **Company AI UI** | Dedicated tab; step-by-step phase progress; free vs premium feature education; chrome i18n **vi/en/cn/tw** |
| Engine vs UI sequencing | Phase 1 engine + UI track **in parallel**; phase events are shared contract; UI does not block prefetch |
| Pack expansion gate | After each free-facing pack increase: measure free **completion rate + p95** before next increase |

---

# Part A — Empirical findings

## 1. Context (SSI premium run)

A full end-to-end test run of TradingAgents with premium model `cx/gpt-5.5` on ticker **SSI** (2026-07-09) completed successfully:

| Item | Detail |
|------|--------|
| Signal | **HOLD** |
| Duration | ~12 minutes |
| LLM calls | 15 (all 200 OK, 0 retries) |
| Backend | `https://nick-claw1.tail69eb28.ts.net:8443/v1` |
| Mode | Direct Python script (bypass Celery) |
| Free-tier | Debate phase fails with 502 (prompt too large / timeout) |

---

## 2. What the SSI run proved

| Fact | Precise reading |
|------|-----------------|
| 15 LLM calls, ~12 min, signal HOLD | Premium path is viable end-to-end |
| Market: **5** LLM calls (#1–#5) | **4 tool-oriented rounds + 1 report write-up** — tool-chasing is the waste, not the final synthesis |
| Fundamentals wall clock ~**200s** (gap #7→#8) | Includes **tool fan-out** (fundamentals + 3 statements) **plus** LLM synthesis — not “pure LLM for 200s” |
| Free-tier dies at Bull/Bear | Full report dump into debate prompts is the root failure mode |
| FRED missing, Polymarket OK | Macro tooling is US-centric; VN product needs a different macro spine |
| SMA200 tool vs snapshot mismatch | Dual indicator paths create silent inconsistency |

### 2.1 Timeline summary (from SSI report)

| Phase | Approx. window | LLM calls | Notes |
|-------|----------------|-----------|--------|
| Market | 12:32–12:36 | #1–#5 | #1–#4 tool loops; **#5 = Market Report** (~7s). News tools at 12:36:37 are not an LLM call. |
| News | 12:36–12:37 | #6–#7 | FRED warnings; Polymarket OK; no SSI company media in window |
| Fundamentals | 12:37–12:40 | #8 | Heaviest wall segment (~200s): data fetch + long synthesis over 8 quarters |
| Bull / Bear | 12:40–12:42 | #9–#10 | Free-tier failure zone |
| Risk | 12:42–12:43 | #11–#12 | Aggressive + Conservative (Neutral may be in path depending on rounds) |
| Research Manager + Trader | 12:43–12:44 | #13–#14 | Investment plan + trade proposal |
| Portfolio Manager | 12:44:52 | #15 | Final HOLD |

### 2.2 Final decision highlights

- **Action:** Hold  
- **Price:** 27.20  
- **Stop:** 26.75  
- **Resistance:** 27.80–27.83  
- **Horizon:** 1–3 months  
- **VN constraints cited:** T+2, ±7% band (HOSE), foreign room  

---

## 3. How the graph actually works (code reality)

### 3.1 Mermaid vs reality

The SSI report diagram *implies* parallel analysts. The real graph in `backend/vendor/tradingagents/tradingagents/graph/setup.py` is **strictly sequential**:

```text
START
  → Market Analyst (+ tool loop)
  → News Analyst (+ tool loop)
  → Fundamentals Analyst (+ tool loop)
  → Bull Researcher
  → Bear Researcher
  → Research Manager
  → Trader
  → Aggressive Analyst
  → Conservative Analyst
  → Neutral Analyst
  → Portfolio Manager
  → END
```

Conditional logic (`conditional_logic.py`):

- Debate ends when `count >= 2 * max_debate_rounds`, then → Research Manager  
- Risk ends when `count >= 3 * max_risk_discuss_rounds`, then → Portfolio Manager  

### 3.2 Integration ownership

| Layer | Owner | Path |
|-------|--------|------|
| Customer API, quotas, entitlements, runs | Django `aiagents` | `backend/aiagents/` |
| Execution engine | Vendored TradingAgents | `backend/vendor/tradingagents/` |
| Market/fundamentals data | CLAW adapters | `dataflows/claw_adapter.py`, `clawdata.ai_services` |
| Config from run snapshot | `runtime.build_tradingagents_config` | `backend/aiagents/runtime.py` |

Production path: `run_tradingagents_analysis(run)` → Celery worker.  
SSI smoke path: `test_gpt55_ssi.py` (direct graph, bypass Celery).

### 3.3 Model profiles today

`seed_ai_model_profiles.py`:

- **Free:** same model for `quick_think_llm` and `deep_think_llm`; shared `max_debate_rounds` from settings (typically 1)  
- **Premium:** can set distinct quick/deep; `max_debate_rounds=2`, `max_risk_discuss_rounds=2`  

Free and premium largely share the **same graph topology**; free is not a lighter product path yet.

### 3.4 Why debate kills free-tier (verified in code)

Bull/Bear nodes (`bull_researcher.py`, `bear_researcher.py`) inject **full** reports into one f-string prompt:

- `market_report`  
- `sentiment_report`  
- `news_report`  
- `fundamentals_report`  
- conversation `history` (appended each round)  

SSI fundamentals narrative alone was very large (multi-section report over 8 quarters of statements). Free-tier upstream proxies time out (502 after retries). GPT-5.5 handled the debate in ~1.5 minutes; free models did not.

### 3.5 Market: 5 LLM calls, what they were

From SSI call log (not “5 identical wastes”):

| Call | Role |
|------|------|
| #1 | Decide/call `get_stock_data` |
| #2 | Call ~8 indicators |
| #3 | Call `get_verified_market_snapshot` |
| #4 | Call extra indicators (`boll_ub` / `boll_lb` / `vwma`) |
| #5 | **Write Market Report** (synthesis, ~7s) |

`market_analyst.py` lets the LLM choose tools. **Prefetch should eliminate #1–#4**; #5 (or equivalent single synthesis) remains.

### 3.6 Fundamentals: heavy wall time, mixed causes

`fundamentals_analyst.py` asks for comprehensive detail and binds four tools. Call #8’s ~200s wall clock is best read as:

1. Parallel/sequential tool execution returning large statement payloads  
2. LLM processing a huge context into a long report  

Prefetch + slim pack can cut (1) and shrink (2). Do not claim “the model alone thinks for 200s.”

### 3.7 Structured output already exists (do not invent from zero)

**Finding (code):** Research Manager, Trader, and Portfolio Manager already use Pydantic schemas + `invoke_structured_or_freetext()`:

| Node | Schema (`agents/schemas.py`) | Notable fields |
|------|------------------------------|----------------|
| Research Manager | `ResearchPlan` | `recommendation`, `rationale`, `strategic_actions` |
| Trader | `TraderProposal` | `action`, `reasoning`, `entry_price`, `stop_loss`, `position_sizing` |
| Portfolio Manager | `PortfolioDecision` | `rating` (5-tier), `executive_summary`, `investment_thesis`, `price_target`, `time_horizon` |

`SignalProcessor` extracts rating from rendered PM markdown via `parse_rating` (no second LLM).

**Django side:** `runtime.parse_decision_label()` maps rendered final text into coarse `BUY/HOLD/SELL/UNKNOWN` for product storage. That mapping is **lossy** vs 5-tier `Buy/Overweight/Hold/Underweight/Sell` and is a **fallback-style label extract**, not the primary in-graph decision mechanism.

**Implication for proposals:** *extend* existing schemas and improve Django mapping — do not present structured output as missing.

### 3.8 Checkpointing is off — more than a boolean

`runtime.py` sets `checkpoint_enabled: False`. Code exists under `graph/checkpointer.py` (SQLite-oriented helpers).

**Finding:** Turning this on for production is **not** “set flag = free-tier resume.” It needs shared durable store, Celery retry that knows how to resume, and safe `AgentState` serialization. Treat full checkpoint resume as a **later, multi-week** workstream — not Phase A.

### 3.9 Data plane already available

For **price / fundamentals / indicators / VN macro**, new market vendors are mostly **not** required. Need a **prefetch + packing layer** over CLAW.

| Domain | Already in stack | AI entry points |
|--------|------------------|-----------------|
| OHLCV | CLAW daily candles | `get_ai_ohlcv` |
| Profile | Company detail | `get_ai_company_profile` |
| Fundamentals / ratios | CLAW fundamental analysis | `get_ai_fundamentals` |
| Statements | Financial reports | `get_ai_financial_statements` |
| Corporate events + dividends | CLAW events/dividends | `get_ai_corporate_events` |
| Money flow | Foreign / prop / overview | `get_ai_money_flow` |
| VN macro heatmap | `core_macro` | `get_ai_market_context` → `fetch_macro_heatmap` |
| Benchmark | VNINDEX via OHLCV | `get_ai_benchmark` |
| News (web) | CafeF / VnExpress / VietStock RSS + Google News RSS | `collect_vn_news_rows` → `prefetch_news_rows_for_run` |

**Gap (code):** config text mentions `claw_events_and_vn_rss`, but `prefetch_news_rows_for_run` currently only does RSS (+ Google News RSS). It does **not** yet merge `get_ai_corporate_events`. AnySearch client **does not exist** yet (proposal only).

### 3.10 Free-tier model constraints (from probe doc)

From `docs/FREE_TIER_LLM_BACKEND_ANALYSIS.md`:

| Model | Role recommendation | Notes |
|-------|---------------------|--------|
| `oc/hy3-free` | Primary for short / tool steps | Stable, no reasoning token tax |
| `oc/mimo-v2.5-free` | Long-form synthesis | Only free model reliable on long output in probes |
| `oc/deepseek-v4-flash-free` | Secondary reasoning | High reasoning overhead; empty content if `max_tokens` too low |
| `oc/nemotron-3-ultra-free` | Avoid | Timeouts, empty content, cold starts |

Additional constraints: shared reasoning+content `max_tokens`; ~2000 proxy system tokens; handle `reasoning` vs `reasoning_content`; long tasks need 180–300s HTTP timeouts; MiMo may default to Chinese without language instruction.

### 3.11 Systems not fully audited yet

These exist in vendor code but were **not** deeply validated in the SSI write-up:

| System | Location | Open question |
|--------|----------|---------------|
| Memory / past lessons | `agents/utils/memory.py`, `past_context` on state | Does cross-run memory help or pollute context / free-tier size? |
| Debate history growth | Bull/Bear append to `history` string | With `max_debate_rounds=2`, history holds multiple full arguments even after briefing |

---

# Part B — Design proposals

## 4. Quality impact of the redesign (expectations)

| Kind of quality | What drives it | Expected effect |
|-----------------|----------------|-----------------|
| **Factual accuracy** (price, RSI, P/E) | Data plane | Often **improves** with prefetch + single snapshot |
| **Decision quality** (action + levels) | Key facts + structure | **Can stay similar** if briefing keeps decision fields |
| **Narrative richness** | Prompt length + model + debate | **Drops on free** if debate removed; **stays high on premium** if multi-agent roles remain |

Differentiate **graph depth / verbosity / models**, not two unrelated analysis philosophies. Share data pack + final contract; vary depth.

---

## 5. Priority 0 — Fix free-tier without needing GPT-5.5

Free-tier failure is primarily a **prompt architecture** problem, not a model-swap problem.

### 5.1 Briefing compiler (highest leverage) — **both tiers**

After analysts finish (or after deterministic packs), add a **deterministic packer** and/or cheap-LLM node that emits a fixed brief (~800–1500 tokens), not full essays:

```json
{
  "price": 27.20,
  "signal_tech": "HOLD",
  "key_levels": {
    "support": [26.75, 26.96],
    "resistance": [27.33, 27.83]
  },
  "indicators": {
    "rsi": 51.75,
    "macd": -0.06,
    "sma50": 27.33,
    "sma200": 29.42
  },
  "fundamentals": {
    "pe": 13.17,
    "pb": 1.79,
    "roe": 0.1386,
    "de": 1.35,
    "q_ni_yoy": 0.51
  },
  "news": {
    "ticker_catalysts": [],
    "macro": ["Fed cut 2026 ~21%"],
    "risks": []
  },
  "data_quality": {
    "fred": "missing",
    "sma200_conflict": true
  }
}
```

**Clarification (resolves v1 ambiguity):**

| Tier | Inputs to later nodes | Topology |
|------|----------------------|----------|
| **Free** | Brief only | No Bull/Bear/Risk multi-agent (Manager → Trader → PM) |
| **Premium** | **Brief only** (not full analyst essays) | Keep Bull/Bear + Risk *roles* and rounds |

Premium becomes faster/cheaper because **inputs shrink**, not because premium keeps dumping 13–15 section reports into debate. “Full debate” means **full multi-agent structure on briefs**, not full raw reports.

**Debate history rule:** append short arguments or rolling summaries, not unbounded accumulation of full prose rounds.

| Benefit | Cost / risk |
|---------|-------------|
| Unblocks free-tier debate path (or free path without debate) | Brief schema design + extraction bugs |
| Cuts premium debate tokens | Over-compression can drop edge-case nuance |
| Shared implementation for both tiers | Need tests that premium regression stays acceptable |

### 5.2 Tiered graph topologies (profile-aware)

| Tier | Recommended graph |
|------|-------------------|
| **Free / Standard** | Prefetch → slim Market → slim News → slim Fundamentals → briefing → Research Manager → Trader → Portfolio Manager |
| **Premium** | Prefetch → analysts → briefing → Bull/Bear → Risk panel → Manager → Trader → PM |

**Prerequisite:** introduce a **graph factory / builder** (or config-driven topology). Today `setup.py` hardcodes wiring and string path maps; forking topologies by copy-paste is fragile. `AgentState` will still carry shared fields even on slim paths — that is OK if unused fields stay empty.

| Benefit | Cost / risk |
|---------|-------------|
| Free completes reliably | Dual-path testing and feature flags |
| Clear product differentiation | Slim graph quality may lag premium on hard names |
| | Rollback needed if free quality is unacceptable (see §11) |

### 5.3 Per-node model routing (free)

| Role | Free model choice |
|------|-------------------|
| Short steps / routing | `oc/hy3-free` |
| Long report synthesis | `oc/mimo-v2.5-free` |
| Debate | Prefer omit on free; if kept, only on brief |

Wire phase-aware `max_tokens` and HTTP timeouts (e.g. 60s short steps vs 180–300s long synthesis).

---

## 6. Priority 1 — Cut latency: stop letting the LLM fetch data

### 6.1 Deterministic data prefetch

**Today (SSI Market):** 4 LLM tool rounds before the report.

**Proposed:**

```text
Prefetch (Python, no LLM)
  → fixed OHLCV window
  → fixed indicator pack (EMA10, SMA50/200, MACD, RSI, Boll full, ATR, VWMA)
  → verified snapshot (single source of truth)
  → fundamentals pack (ratios + key lines, last 4–8 quarters)
  → news pack (events + RSS + AnySearch; see §8)
  → VN macro pack
→ Analysts synthesize from packs (0–1 optional tool calls)
```

Expected Market path: **~1 synthesis LLM call** instead of 5 (4 tools + 1 report).

| Benefit | Cost / risk |
|---------|-------------|
| Large latency cut; fewer provider failures | Must keep indicator math consistent with today’s snapshot |
| Removes dual-path SMA class bugs if single pack | Prefetch bugs become systematic (all runs wrong the same way) |

### 6.2 Parallel analysts after prefetch

Once tools are gone, Market / News / Fundamentals can run in parallel.

**Rough premium target:** ~12 min sequential → **~5–7 min** (estimate; validate with measurement).

| Risk | Mitigation |
|------|------------|
| Parallelism complexity in LangGraph / Celery | Start sequential + prefetch; parallel as Phase C |
| Harder partial-failure attribution | Phase markers + per-analyst status |

### 6.3 Slim fundamentals payload

Inject ratios, key lines, YoY/QoQ deltas; free: 4 quarters; premium: up to 8. Keep full statements in DB/logs for audit, not default LLM context.

---

## 7. Priority 2 — Data quality & Vietnam product fit

### 7.1 Macro: VN-first, not FRED-first

Prefer: (1) CLAW / VN macro, (2) Polymarket / global narrative, (3) FRED only if key set. Empty FRED → `data_quality.macro = partial`, non-fatal.

### 7.2 Single source of truth for prices / indicators

Compute indicators once; snapshot = that pack; unit-test CA-adjusted OHLCV for SSI-like names.

### 7.3 News empty-week behavior

Empty media for 7 days can be valid. Expand lookback; prefer CLAW events; AnySearch for free+premium; sector fallback; allow explicit “no attributed news” for HOLD. Always inject `prefetched_rows` — agent must not re-fetch blindly.

---

## 8. News pack + AnySearch (**proposal**, product-approved)

> **Label:** Design proposal. Not validated in the SSI empirical run. Client code does not exist yet. Product decision: **free and premium both use AnySearch** (different budgets).

### 8.1 Role of search

Search improves **News coverage and freshness**. It does **not** replace CLAW prices/fundamentals and does **not** fix free-tier debate timeouts.

| Layer | Helped by AnySearch? |
|--------|----------------------|
| OHLCV / fundamentals / official events | No — CLAW is truth |
| Media / catalysts / sector chatter | Yes |
| Free-tier debate 502 | No (unless news is capped into brief) |

### 8.2 News pack pipeline (all tiers)

```text
build_news_pack(ticker, date)   # Python prefetch — not LLM-driven
  1. CLAW corporate events + dividends     (highest trust for official items)
  2. VN RSS + alias match                  (existing)
  3. AnySearch                             (free + premium; budgets below)
  4. Google News RSS                       (optional if still sparse)
       ↓
  normalize → dedupe → rank → top K
       ↓
  vn_news.prefetched_rows + data_quality counts
```

### 8.3 Conflict resolution (precedence)

When sources disagree:

| Priority | Source | Wins on |
|----------|--------|---------|
| 1 | CLAW corporate events / dividends | Official dates, event types, dividend facts |
| 2 | High-quality VN RSS (matched aliases) | Attributed media headlines |
| 3 | AnySearch | Supplemental media discovery |
| 4 | Google News RSS | Last-resort discovery |

**Never** override CLAW OHLCV, ratios, or statement numbers with search text.  
If search claims a catalyst not in events/RSS, News Analyst must mark it as **unverified media** and not invent certainty. Prefer URL-attributed rows only.

### 8.4 Integration rules

| Rule | Detail |
|------|--------|
| Who calls search? | Prefetch in Python only |
| Who may use it? | Free + premium |
| LLM sees | Title, source, date, URL, short snippet |
| Failure | Non-fatal; continue with events+RSS; `data_quality.anysearch = error` |
| Secrets | `ANYSEARCH_API_KEY` in env only; never commit |

Illustrative API (verify against current vendor docs before implement):

```http
POST https://api.anysearch.com/v1/search
Authorization: Bearer ${ANYSEARCH_API_KEY}
Content-Type: application/json

{
  "query": "\"SSI\" CTCP Chứng khoán SSI",
  "max_results": 10
}
```

Avoid bare `tin tuc SSI` (false positives). Prefer ticker + company name from CLAW profile.

### 8.5 Free vs premium search budgets

| Setting | Free / Standard | Premium |
|---------|-----------------|---------|
| Enabled | Yes | Yes |
| Queries / run | 1 | 1–3 |
| `max_results` / query | 5–8 | 8–10 |
| Rows kept after merge | Top 6–8 | Top 10–12 |
| Full-page extract | No (MVP) | Optional later |

Downstream nodes consume **news brief fields**, not raw 10-hit dumps.

| Benefit | Cost / risk |
|---------|-------------|
| Better recall than RSS alone | Latency, quota, noisy titles |
| Shared channel for all users | Need rate limits per tenant/day |
| | No SSI A/B yet — measure before celebrating quality |

### 8.6 Implementation sketch

1. Settings: `ANYSEARCH_API_KEY`, `ANYSEARCH_ENABLED`, optional base URL  
2. `aiagents/anysearch_client.py`  
3. Extend prefetch: events + AnySearch + budgets from `model_tier`  
4. Tests with mocks; non-fatal on 5xx  
5. Rotate any key ever pasted into chat/logs  

---

## 9. Priority 3 — Graph / product upgrades

### 9.1 Extend existing structured schemas (not greenfield)

**Already implemented:** `ResearchPlan`, `TraderProposal`, `PortfolioDecision` + structured invoke.

**Proposed extensions (examples):**

- `confidence` (0–1) on PM / Trader  
- Explicit `targets[]`, `invalidation`, `vn_constraints[]`  
- Align Django `decision_label` with 5-tier ratings (or store both `rating` and coarse `action`)  
- Persist structured JSON on `AnalysisResult`, not only markdown slices  

`parse_decision_label` remains a coarse helper; primary truth should be structured fields when present.

### 9.2 Cap report verbosity by tier

| Tier | Target report length |
|------|----------------------|
| Free | 400–800 tokens per analyst |
| Premium | 1500–3000 tokens + optional appendix |

### 9.3 Checkpoint / resume (deprioritized)

Desirable after free-tier is reliable via briefing + slim graph. Requires shared store + Celery resume design. **Not** Phase A.

### 9.4 Cache packs by `(ticker, trade_date, data_version)`

Share OHLCV/indicator/fundamentals/macro packs across users same day; re-run LLM synthesis as needed.

### 9.5 Phase observability

Persist per phase: timing, model, tokens, cost, tools, `data_quality`, errors. Align with Phase 1–8 markers for ops/UI.

---

## 10. Priority 4 — Ops & reliability

1. **Encoding:** `PYTHONIOENCODING=utf-8` permanent on Windows workers.  
2. **Production path:** Celery + `run_tradingagents_analysis` is truth; smoke scripts are not.  
3. **Timeouts & retries:** long timeouts on long nodes; **one** compress-and-retry after fat-prompt failure.  
4. **Reasoning models:** handle both reasoning content fields; shared `max_tokens` budget.  
5. **Health gate:** fail fast if free endpoint is cold/erroring.  
6. **Celery soft/hard time limits:** must exceed worst-case premium run (today ~12+ min) or runs die mid-graph.  
7. **Multi-tenant rate limits:** LLM backend + AnySearch quotas under concurrent free users.  

---

## 11. Risks, failure modes, and rollback

### 11.1 Architecture risks

| Risk | What can go wrong | Mitigation |
|------|-------------------|------------|
| Dual topology without factory | Divergent bugs, copy-paste `setup.py` | Graph builder + shared path maps |
| Debate history accumulation | Briefs help once; multi-round still bloats | Cap history; summarize prior turns |
| Memory / `past_context` | Pollutes free context; wrong lessons | Audit before enabling; tier gate memory |
| Partial analyst failure | Whole graph crashes today | Policy: continue with `data_quality` flags vs abort |
| Result shape drift | Free vs premium sections differ | `result_schema_version` on `AnalysisResult` |
| Prefetch systematic error | All users get same wrong SMA | Golden tests on SSI/VNM fixtures |
| AnySearch noise | Fake catalysts | Precedence table §8.3; attribution required |

### 11.2 Partial failure policy (proposed default)

| Failure | Proposed behavior |
|---------|-------------------|
| News / AnySearch down | Continue; empty or partial news; flag quality |
| Macro missing | Continue; `macro=partial` |
| Fundamentals pack empty | Prefer **abort** or `NO_DATA` — do not invent statements |
| Market OHLCV empty | **Abort** — cannot trade without price |
| Single debate node timeout (premium) | Retry once on brief; else degrade to Manager-only with flag |

### 11.3 Cost / benefit (directional)

| Work | Saves | Costs |
|------|-------|-------|
| Briefing compiler | Thousands of debate tokens; free-tier completions | Design + ~1 week eng |
| Prefetch | 3–4 Market LLM rounds; part of fundamentals wall time | Pack code + tests |
| Slim free graph | Entire debate/risk LLM cost on free | Product quality gap vs premium |
| AnySearch | News recall | API quota, latency, noise filtering |
| Checkpoint resume | Rerun waste after mid-fail | Shared store + Celery complexity (high) |

Exact GPT-5.5 $ per 15-call run should be computed from `DbUsageCallbackHandler` / price tables once production metering is trusted — not guessed here.

### 11.4 Rollback

- Feature flag / profile field: `graph_variant = legacy | slim_v1 | premium_v1`  
- `ANYSEARCH_ENABLED=false` without code rollback  
- Keep legacy sequential graph path until free slim path passes quality gates (action agreement rate, number hallucination rate, completion rate)

---

## 12. Suggested roadmap (impact-analysis order)

**Principle:** high Ready × low quality risk first; dual-topology last; UI in parallel.

| Phase | Work | Quality | Perf | Estimate |
|-------|------|---------|------|----------|
| **1 — Ship now** | Deterministic data pack; VN-first macro; guarded slim fundamentals; corporate events in news pack; **structured phase events** for UI | ≥ flat / better | Large win | **1–2 weeks** |
| **U — UI (parallel)** | Company AI tab; how-it-works; free/premium matrix; timeline; sectioned results; i18n vi/en/cn/tw | Trust / clarity | UX wait feels shorter | **1–2 weeks** (chrome first) |
| **2 — Free reliability** | Briefing from pack (both tiers); debate nodes read brief only; free try **1 debate round** before deleting debate; schema extensions | Needs A/B | Debate cheaper | **2–3 weeks** |
| **3 — Topology (if needed)** | Graph factory; free slim only if debate-on-brief fails or cost too high; optional per-node routing | Free risk if no debate | Free faster | **3–4 weeks** |
| **4 — Search** | AnySearch PoC → integrate free+premium with budgets | Maybe better news | +latency | After PoC |
| **5 — Scale** | Checkpoint resume; pack cache; cost dashboards | — | Resume / multi-user | Later |

**Do not** start Phase 3 slim free graph before Phase 1–2 baselines exist.

**UI does not replace Phase 1.** It raises priority of **phase event contracts** and **honest tier feature flags** (see §12b).

---

## 12b. UI track & shared contracts

### Product requirements

| Requirement | Detail |
|-------------|--------|
| Placement | Dedicated **company AI tab** (first-class nav) |
| Progress | **Step-by-step** status: pipeline phases, current step, history |
| Interaction visibility | User sees Market → News → Fundamentals → (Debate) → Decision |
| Results | Sectioned / progressive results, not only one raw markdown dump |
| Free vs premium | Clear **feature comparison** (not only model name / crown) |
| i18n | All chrome in `vi` / `en` / `cn` / `tw` |

### Current UI baseline

| Piece | Location | Gap |
|-------|----------|-----|
| Section | `CompanyAiAnalysisSection.tsx` | Needs tab IA + richer timeline |
| Events poll | `useAiAnalysisEvents` | Messages coarse; not phase-coded |
| Result | `full_report_markdown` in `<pre>` | No section accordion |
| Tier picker | capabilities + profile buttons | Weak feature education |
| i18n | `frontend/src/lib/i18n/translations.ts` `aiAnalysis.*` | Incomplete; cn/tw often copy en |

### Shared contracts (UI ↔ backend)

#### Phase events

Stable `AnalysisEvent.event_type` codes (examples):

`run.queued`, `phase.prefetch.*`, `phase.market.*`, `phase.news.*`, `phase.fundamentals.*`, `phase.briefing.*`, `phase.debate.*`, `phase.manager`, `phase.trader`, `phase.portfolio`, `run.completed`, `run.failed`

Payload should include `phase`, `title_key` (for i18n), optional short `summary`, optional `section_key`. Frontend maps codes → 4-locale labels. Do not rely on English-only `message` for i18n.

#### Tier feature matrix

Drive free vs premium UI from `/api/v1/ai/capabilities/` (graph_variant, has_multi_agent_debate, debate rounds, search budgets, feature bullet keys). **Do not advertise unshipped free features.**

#### Result sections

Expose `report_sections` (market, news, fundamentals, debates, final) for accordion UI; decision badge from structured rating when present.

### Does UI change the engine plan?

| Question | Answer |
|----------|--------|
| Invalidates prefetch / briefing / tiered graph? | **No** |
| Changes priorities? | **Yes, slightly** — phase events + capabilities matrix earlier |
| Parallelizable? | **Yes** |

---

## 13. What not to do

- Do **not** only swap free models hoping debate works — prompt size is the root cause.  
- Do **not** increase `max_debate_rounds` on free to match premium.  
- Do **not** keep “as much detail as possible” prompts if free-tier or unit cost matters.  
- Do **not** treat FRED as required for VN equity analysis.  
- Do **not** use AnySearch as truth for prices or financial statements.  
- Do **not** let the LLM open-loop call search many times per run.  
- Do **not** gate AnySearch to premium only — free and premium both use it (budgets differ).  
- Do **not** claim structured decision output is missing — **extend** `schemas.py`.  
- Do **not** treat checkpoint as a one-line enable.  
- Do **not** commit API keys; rotate any key exposed in chat or logs.  
- Do **not** dump full analyst essays into premium debate after briefing lands.  
- Do **not** ship free slim graph as the first free fix before briefing + measurement.  
- Do **not** advertise free/premium feature differences in UI that the backend does not yet implement.  
- Do **not** put long untranslated prose in `AnalysisEvent.message` as the only progress signal.  

---

# Part C — Reference

## 14. Key code map

| Area | Location |
|------|----------|
| Graph wiring | `backend/vendor/tradingagents/tradingagents/graph/setup.py` |
| Debate / risk conditionals | `.../graph/conditional_logic.py` |
| Orchestrator | `.../graph/trading_graph.py` |
| Checkpoint helpers | `.../graph/checkpointer.py` |
| Market / News / Fundamentals analysts | `.../agents/analysts/` |
| Bull / Bear | `.../agents/researchers/` |
| Risk debaters | `.../agents/risk_mgmt/` |
| RM / PM / Trader | `.../agents/managers/`, `.../agents/trader/` |
| **Existing structured schemas** | `.../agents/schemas.py` |
| Structured invoke helper | `.../agents/utils/structured.py` |
| Signal / rating parse | `.../graph/signal_processing.py`, `.../agents/utils/rating.py` |
| Memory | `.../agents/utils/memory.py` |
| CLAW data | `.../dataflows/claw_adapter.py` |
| VN news adapter | `.../dataflows/vn_news_adapter.py` |
| News prefetch / RSS | `backend/aiagents/news_cache.py`, `news_sources.py` |
| AnySearch client (planned) | e.g. `backend/aiagents/anysearch_client.py` |
| Corporate events (DB) | `clawdata.ai_services.get_ai_corporate_events` |
| Runtime / label helper | `backend/aiagents/runtime.py` |
| Run create / snapshot | `backend/aiagents/services.py` |
| Celery task | `backend/aiagents/tasks.py` |
| Profile seed | `backend/aiagents/management/commands/seed_ai_model_profiles.py` |
| SSI smoke test | `test_gpt55_ssi.py` |
| Company AI UI | `frontend/src/pages/company/CompanyAiAnalysisSection.tsx` |
| AI API / hooks | `frontend/src/lib/api/aiAnalysis.ts`, `hooks/useAiAnalysis.ts` |
| AI i18n keys | `frontend/src/lib/i18n/translations.ts` (`aiAnalysis.*`) |
| Language type | `frontend/src/lib/store/languageStore.ts` (`vi\|en\|cn\|tw`) |
| SSI success report | `docs/gpt55_ssi_analysis_report.md` |
| Free model probe | `docs/FREE_TIER_LLM_BACKEND_ANALYSIS.md` |
| Integration handoff | `TRADINGAGENTS_INTEGRATION_CONTEXT.md` |
| This advice | `docs/TRADINGAGENTS_WORKFLOW_IMPROVEMENT_ADVICE.md` |
| Implement plan | `docs/superpowers/plans/2026-07-09-tradingagents-workflow-and-ai-ui.md` |

---

## 15. Bottom line

1. **Findings:** Premium full graph works on CLAW (~12 min, HOLD). Free-tier fails because Bull/Bear ingest full reports. Market wastes **4 tool LLM rounds** before a 5th write-up. Fundamentals ~200s is **fetch + synthesis**. Structured decision schemas **already exist**.  
2. **Do first (engine):** deterministic prefetch + VN macro + guarded slim fundamentals + corporate events in news.  
3. **Do in parallel (product):** company AI tab, step timeline, free/premium education, full i18n chrome — needs **phase event codes** early.  
4. **Then free reliability:** briefing for **both** tiers; try free debate-on-brief before deleting debate.  
5. **Later:** graph factory / slim free; AnySearch after PoC; checkpoint last.  
6. **News:** AnySearch for free and premium when integrated; CLAW events always first for official facts.  
7. **Data budget:** free ≠ premium payload size. Shared **contract**, tiered **budgets** — more rows/search/peers on free can re-break context limits and raise call count (quality doc **§4.2 J**).

**Highest leverage for latency / data truth:** deterministic prefetch.  
**Highest leverage for free-tier reliability:** briefing (+ optional short debate), not model swap alone — and **not** stuffing free with premium-sized packs.  
**Highest leverage for user trust:** phase timeline + honest tier matrix + i18n.

---

## 16. Implementation checklist

### Product

- [x] Free vs premium depth differentiated (intent)  
- [x] Shared data packs / decision contract  
- [x] Briefing for both tiers; premium multi-agent on briefs  
- [x] AnySearch for free + premium (when shipped)  
- [x] Company AI tab + step UX + 4-locale i18n (intent)  
- [ ] Target latency SLOs  
- [ ] Production free/premium model IDs in env  
- [ ] Partial-failure policy signed off (§11.2)  
- [ ] Honest free/premium feature matrix copy signed off  

### Engineering — Phase 1

- [ ] Prefetch pack (OHLCV, indicators, fundamentals slim, macro)  
- [ ] Wire `get_ai_corporate_events` into news prefetch  
- [ ] VN-first macro in pack / tool routing  
- [ ] Guarded slim fundamentals prompt + payload  
- [ ] Structured phase events from worker  

### Engineering — UI (parallel)

- [ ] Company page AI tab IA  
- [ ] How-it-works + free/premium comparison (i18n)  
- [ ] Event timeline UI (`event_type` → labels)  
- [ ] Sectioned result view  
- [ ] Complete `aiAnalysis.*` keys vi/en/cn/tw  
- [ ] Capabilities fields for feature matrix  

### Engineering — later

- [ ] Briefing compiler + size bounds tests  
- [ ] Graph factory + `graph_variant` flag  
- [ ] Free brief-debate then optional slim path  
- [ ] AnySearch client + PoC + budgets  
- [ ] Extend `schemas.py` + Django rating mapping  
- [ ] Celery time limits vs max run duration  
- [ ] Checkpoint / pack cache  

### Ops

- [ ] `ANYSEARCH_API_KEY` in `.env` and VPS env (when used)  
- [ ] Rotate any leaked key  
- [ ] Monitor LLM + AnySearch quotas  
- [ ] Rollback switches documented  

**Full task breakdown:** `docs/superpowers/plans/2026-07-09-tradingagents-workflow-and-ai-ui.md`

---

## 17. Response to audit (2026-07-09)

External audit rated the prior draft **~7.5/10**. Revisions applied:

| Audit point | Disposition |
|-------------|-------------|
| Free-tier root cause = prompt size | **Accepted** (kept as primary finding) |
| Graph is sequential | **Accepted** |
| Briefing / prefetch highest leverage | **Accepted** |
| Market “5 calls” wrong → “4” | **Partially rejected:** still **5 LLM calls**; clarified as **4 tools + 1 report** |
| Fundamentals ~200s pure LLM | **Accepted correction:** tool fetch + synthesis |
| Structured output already exists | **Accepted:** rewrote §3.7 / §9.1 as extend-not-invent |
| AnySearch too speculative in findings | **Accepted process:** moved to Part B, labeled proposal; product still free+premium |
| Checkpoint underestimated | **Accepted:** multi-week, deprioritized |
| Phase A 1–2 weeks too optimistic | **Accepted:** **3–4 weeks** for free reliability package; Phase 1 ship-now is 1–2 weeks |
| Dual topology / history / memory risks | **Accepted:** §11 + §3.11 |
| “Premium full debate” vs briefing contradiction | **Clarified:** both tiers use briefs; premium keeps roles only |
| CLAW vs AnySearch conflict | **Accepted:** precedence §8.3 |
| Missing cost, Celery timeout, versioning, rollback | **Accepted:** §10–§11 |

### Impact analysis (execution readiness) — adopted

| Point | Disposition |
|-------|-------------|
| Prefetch / VN macro / slim funda = do first | **Adopted** as Phase 1 |
| Slim free graph high quality risk if first | **Adopted** — Phase 3 only after brief+measure |
| Briefing quality risk if over-compress | **Adopted** — pack-based brief ~1–1.5k tokens; key lines kept |
| AnySearch PoC before commit | **Adopted** as Phase 4 |
| Free middle path: brief + short debate before no-debate | **Adopted** in Phase 2 |

### UI requirements — adopted

| Point | Disposition |
|-------|-------------|
| Dedicated AI tab + step progress | **Adopted** §12b + implement plan Track U |
| Free vs premium feature education | **Adopted** via capabilities matrix |
| i18n vi/en/cn/tw for chrome | **Adopted** |
| UI vs engine plan conflict | **No invalidation**; phase events elevated into Phase 1 |

---

## 18. Related documents

- `docs/gpt55_ssi_analysis_report.md` — SSI premium successful run  
- `docs/FREE_TIER_LLM_BACKEND_ANALYSIS.md` — free model probe  
- `docs/TRADINGAGENTS_WORKFLOW_IMPROVEMENT_ADVICE.md` — this file  
- `docs/TRADINGAGENTS_WORKFLOW_QUALITY_AND_EXTENSIBILITY.md` — **as-is vs gốc + code audit gaps** (news-in-brief, tool policy, runtime vendors, free risk trio, industry proposal)  
- `docs/superpowers/plans/2026-07-09-tradingagents-workflow-and-ai-ui.md` — **implementation plan**  
- `TRADINGAGENTS_INTEGRATION_CONTEXT.md` — architecture / deploy handoff  
- `docs/superpowers/plans/2026-07-07-tradingweb-tradingagents-vn-ai-analysis.md`  
- `docs/superpowers/plans/2026-07-08-auth-ai-model-entitlements.md`  
- AnySearch docs: https://www.anysearch.com/docs (verify before implement)  

### Code-audit follow-ups (see quality doc §4.2 / §11)

Do not treat as already shipped without re-checking code:

1. **News bullets in `compile_research_brief`** — gap; high leverage before industry debate.  
2. **Tool-call rate with full pack** — prefetch win is prompt policy until measured/enforced.  
3. **`services` snapshot vs `runtime` vendor map** — document or align.  
4. **Free `brief_debate` still runs risk trio** — timeout attribution.  
5. **Industry/peers** — proposal only; needs CLAW peer data.  
6. **Free vs premium data budget (§4.2 J)** — do **not** dump the same fat pack into free; more rows/search/peers can re-trigger free context limits and extra LLM calls. Share decision **contract**, split **payload / rounds / optional nodes** by tier; measure free completion after every pack expansion.  
