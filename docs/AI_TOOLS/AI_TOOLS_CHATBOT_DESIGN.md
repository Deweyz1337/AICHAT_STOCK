# AI TOOLS Chatbot (TRADINGWEB) — CLAW-Grounded Tool-Calling Chat Design

> **HISTORICAL / SUPERSEDED:** model/debate/multi-agent/v1 deployment promises in this document are not the target product contract. Use [`BIG_REFACTOR.md`](./BIG_REFACTOR.md) v1.1.

| Field | Value |
|-------|--------|
| **Document title** | AI TOOLS Chatbot — CLAW-grounded chat agent |
| **Owner** | TRADINGWEB AI platform |
| **Date** | 2026-07-10 |
| **Status** | Approved design (rev 8.3 — intent-gated AnySearch on chat turns; unlimited free/premium search; no AnalysisRun) |
| **Product** | TRADINGWEB / 越股小潘 |
| **Related** | TradingAgents multi-agent analysis (`backend/aiagents/`), CLAW read layer (`backend/clawdata/`) |
| **Agents runtime rollout** | Evidence-driven Research Manager + specialists (OpenAI Agents SDK, Chat Completions) is behind `AI_CHAT_ORCHESTRATOR_MODE` with default **legacy**. See `docs/AI_CHAT_MULTI_AGENT_ROLLOUT.md` and plan `docs/superpowers/plans/2026-07-10-ai-chat-manager-specialists-refactor.md`. Keyword routing is retained until canary gates pass. |

---

## Overview

TRADINGWEB already ships **AI TOOLS** at `/ai` and `/ai/:ticker` with two panels: **CHATBOT** (placeholder “Coming soon”) and **TRADING AGENTS** (full multi-agent analysis via vendored TradingAgents). This design specifies a **CLAW-grounded chatbot** (ticker-scoped **or** market-level without ticker in Phase 1) that answers via a fixed set of **server-side tools** over the CLAW query layer—**never** raw SQL from the LLM—plus an **intent-gated AnySearch** tool for news/web context outside the database when the turn needs it.

The chat engine is a **standalone lightweight tool-calling agent** owned by the Django `aiagents` app. It reuses only common identity, entitlement, model-profile, disclaimer, language, and costing primitives. It has its own orchestration, persistence, quotas, Redis keys, caches, metrics, prompts, and workers. It does **not** create, read, enqueue, poll, or link to `AnalysisRun`, and it has no handoff to TradingAgents.

**MVP runtime constraint:** chat turns are **synchronous SSE**. Production path is **dual gunicorn Option A**: dedicated chat workers for **all** `/api/v1/ai/chat/*` + nginx non-buffering (K6/K8/K22). ASGI deferred only while isolation holds.

Delivery covers the complete standalone product scope through three release gates: production-ready chat with company/market/Factor IC + **gated AnySearch**, screener and Factor IC market expansion, then eval/safety/observability hardening. Each gate must be independently deployable and reversible.

---

## Tóm tắt điều hành (Vietnamese executive summary)

**Bối cảnh.** TRADINGWEB đã có AI TOOLS với panel Trading Agents (phân tích đa agent) và panel Chatbot đang “Coming soon”. Nguồn dữ liệu chuẩn là PostgreSQL CLAW qua `backend/clawdata/`.

**Hướng giải pháp.** Chatbot CLAW-grounded: có **mã CK** (công cụ công ty + Factor IC) hoặc **không mã** (công cụ thị trường/macro/Factor IC market). Agent gọi tool, không SQL thô. Phạm vi câu hỏi rộng → bổ sung **AnySearch có cổng intent** trên turn (tin/web/context ngoài DB) để giữ chất lượng; **không** search mọi câu. Chatbot không tích hợp `AnalysisRun` hoặc graph TradingAgents.

**Tái sử dụng có ranh giới.** Chatbot dùng CLAW read façade, Factor IC queries, và **`anysearch_client.search_anysearch`** (HTTP client thuần), nhưng giữ riêng orchestration, tool registry, DB records, quota, cache/Redis namespace, prompt, metrics và worker. Không import graph/node/runtime/news_cache pipeline của TradingAgents và không dùng bảng `AnalysisRun`.

**Model.** Free chỉ dùng **DeepSeek V4 Flash**. Premium user chọn **Grok 4.5** hoặc **GPT-5.5**; profile được chọn dùng cùng model cho cả quick/deep. Chat dùng model của đúng profile đã chọn và không tự chuyển sang profile khác.

**Factor IC.** Dataset materialized trên VPS (`tradingweb_ref.factor_*`) — probe 2026-07-10: ~987k IC daily rows, 47 factors × 8 horizons, rank/signal **đúng 100 mã VN100/ngày**. Với câu hỏi mua/bán theo mã, chat **luôn attempt** snapshot P20 + fundamentals + health + OHLCV. **Mã ngoài VN100** soft-fail IC, vẫn trả lời pillar khác; **cấm** bịa score/rank. Quintile **5 = mạnh nhất**, **1 = yếu nhất**.

**AnySearch (K30).** Free và premium **cùng quyền search không phân biệt quota tier**. Chất lượng đến từ **gọi đúng lúc**: DB/IC-first; search khi tin/catalyst/explicit/structured gap. Tối đa **1 search/turn**; fail-open; cite title/date/url; không bịa tin. Không dùng search để “bù” rank Factor IC cho mã ngoài VN100.

**Triển khai.** (0) Models + FE shell; (1) tools công ty/market + Factor IC + **gated AnySearch** + hybrid/SSE/**dual gunicorn**; (2) screener + Factor IC market; (3) eval/an toàn/observability và rollout production.

**Khuyến nghị.** Chatbot **được** đưa quan điểm mua/bán/giữ **khi** bám fact CLAW/IC (+ tin AnySearch nếu turn có), và lập luận logic; luôn footer + disclaimer. **Cấm** hứa lợi nhuận / suitability cá nhân / lệnh thực thi.

**Rủi ro cần kiểm soát.** Khuyến nghị/tin không grounded; search spam (chống bằng intent gate + 1/turn); cô lập tenant; rate limit guest/abuse IP; free-tier **mặc định hybrid**; **không để 3 worker API bị SSE chat chiếm hết**.

---

## Background & Motivation

### Current state

| Area | What exists today |
|------|-------------------|
| Data truth | CLAW PostgreSQL via `backend/clawdata/` (`queries.py`, `ai_services.py`, health, moneyflow, macro, …) |
| AI analysis | `backend/aiagents/`: `AnalysisRun`, Celery worker, TradingAgents graph, entitlements, quotas, disclaimer |
| CLAW AI façade | `clawdata/ai_services.py`: `get_ai_ohlcv(symbol, start_date, end_date)`, `get_ai_company_profile`, `get_ai_fundamentals(symbol, curr_date)`, `get_ai_corporate_events(symbol, curr_date, lookback_days=30)`, moneyflow, market context |
| Health API | `calculate_health_score` → `HealthScoreResult`; API-safe via `build_health_score_response` |
| Slim packs | `aiagents/data_pack.py` `build_data_pack` / `data_pack_for_run` + `pack_cache` (`AI_DATA_PACK_CACHE_*`) |
| Frontend AI Tools | `frontend/src/pages/AiToolsPage.tsx` — panels CHATBOT / TRADING AGENTS |
| Chat UI | `AiChatbotComingSoon.tsx` — disabled input; **page currently passes only `language`, not `ticker`** |
| Free vs Premium UI | Free models marketing copy; Premium analysis limits fallback text “10 runs/day, 300 runs/month” vs seed `daily_run_limit=20` |
| Active model policy | Free: `free-1` = DeepSeek V4 Flash only. Premium choices: `premium-grok-4-5` and `premium-gpt-5-5`; each profile maps quick/deep to the same selected model. |
| Free-tier LLM evidence | Multi-turn + SSE probed; **native `tools`/function-calling not tested** |
| Auth identity | `user:{id}` or `guest:{session_key}`; JWT Bearer; optional session cookie gate |
| Deploy | `gunicorn config.wsgi` · `GUNICORN_WORKERS=3` · nginx `/api/` `proxy_read_timeout 120s` · **no `proxy_buffering off` today** |

### Pain points

1. Users need **interactive, low-latency Q&A** on a ticker without waiting for a multi-agent graph.
2. Raw LLM dumps either **hallucinate** or **blow context**; ad-hoc SQL is unsafe.
3. TradingAgents is wrong for chat (minutes, Celery, multi-agent).
4. Chat panel has no backend contract; shared 3-worker API cannot absorb unbounded sync streams.

### Why now

TradingAgents integration established **tenant isolation**, **model profiles**, **disclaimer**, and **CLAW data packs**. Free-tier models work for multi-turn streaming Q&A. Filling the chatbot panel reuses the governance stack if ops isolation and hybrid tools are treated as MVP requirements.

---

## Goals & Non-Goals

### Goals

1. **CLAW-grounded answers** for VN equities via tools, not model memory alone.
2. **No raw SQL from the LLM**.
3. **Ticker-scoped chat** on `/ai/:ticker` **and ticker-less market chat** on `/ai` in **Phase 1** (company tools require ticker; market tools do not).
4. **Streaming replies** with nginx non-buffering and **dual gunicorn Option A** (dedicated chat workers).
5. **Reuse `aiagents` governance**.
6. **No Celery or AnalysisRun integration:** every chat turn remains inside the chat service boundary.
7. **Factor IC stock evidence:** ticker recommendation requests must attempt a P20 snapshot when enabled; **in-universe** returns rank/quintile/contributions; **out-of-VN100** returns structured soft-fail and the turn continues on non-IC tools (K29).
8. **Hybrid tool path is MVP default for free tier** until empirical tool-calling matrix passes.
9. **Multi-turn grounding**: prior tool evidence re-injected (capped), not only prose history.
10. **Fail-fast under load** (`CHAT_BUSY`) rather than starving the whole API.
11. **Explicit model selection:** free resolves to the single DeepSeek V4 Flash profile; entitled users may select Grok 4.5 or GPT-5.5. Empty-content retry stays within the selected profile and model id.
12. **Grounded directional views** (buy / sell / hold / wait) when the user asks—**only** from tool-backed facts + explicit reasoning; never bare opinions or guaranteed outcomes (K24).
13. **No Chatbot/TradingAgents runtime coupling or navigation handoff.**
14. **No secret or infrastructure disclosure:** browser/API responses never expose provider keys, authorization headers, backend URLs, raw provider model ids, private config snapshots, prompts, or internal artifact paths.
15. **Intent-gated AnySearch on chat turns (K30):** when news/web/context outside CLAW is needed, call at most one search per turn (same entitlement free and premium); never invent headlines; DB/IC-first for pure metrics.

### Non-Goals

1. Creating, reading, enqueueing, polling, linking, or displaying TradingAgents `AnalysisRun` from chatbot.
2. **Open-ended autonomous web agent** (multi-step browse, unbounded queries/turn) or full portfolio manager / suitability analysis. **Gated single-shot AnySearch is in scope.**
3. User-defined SQL/tools.
4. Non-VN equities in MVP (search may still return regional news; structured tools remain VN-first).
5. Long-term RAG over all chats (session window + last-K tool inject only).
6. Brokerage execution or order placement.
7. Full ASGI/WebSocket rewrite in MVP (deferred if isolation holds).
8. Claiming issuer-level moneyflow when CLAW only exposes market-level flows.
9. **Hard-refusing** “should I buy/sell?” style questions when tools can supply facts (rev 6 / K24).
10. Differentiating free vs premium by **search quota** (both unlimited under K30); product differentiation remains model profile / message quotas / analysis panel, not chat search caps.

---

## Key Decisions

| # | Decision | Rationale |
|---|----------|-----------|
| K1 | **Tool-calling agent over CLAW query layer**, not SQL generation | Injection safety; reuse tested contracts |
| K2 | **Do not use TradingAgents graph as chat engine** | Batch multi-minute vs chat seconds |
| K3 | **No AnalysisRun integration or handoff.** Chatbot never calls `create_analysis_run`, analysis Celery tasks, analysis serializers, graph runtime, or analysis result APIs. | Product decision (rev 8): chatbot is a standalone product |
| K4 | **Extend `aiagents`**, not a new app | Shared identity/entitlements/disclaimer/costing; `/api/v1/ai/` |
| K5 | **Phase 0–4 rollout** | Incremental ship |
| K6 | **No Celery for chat turns** + **dual gunicorn Option A for production** (entire `/api/v1/ai/chat/*` on dedicated chat workers + nginx non-buffering). Option B (semaphore-only) is **dev/emergency only**, not primary prod. | Latency; prevent shared worker starvation |
| K7 | **Hybrid is MVP default for the free (`low`) profile**; premium may use native tools **only if** the selected profile passes the tool-calling probe matrix | Free-tier tool-calling unvalidated in FREE_TIER doc |
| K8 | **SSE MVP** with **mandatory nginx non-buffering** + stream headers | Works on WSGI; buffering otherwise kills TTFB UX |
| K9 | **Chat message quotas are standalone** and have no analysis-run accounting or entitlement side effect | Keep chatbot billing and capacity self-contained |
| K10 | **Slim tool outputs + max 4 structured tools/turn + optional 1 search/turn + history window + last-K tool re-inject** | Cost, latency, multi-turn grounding |
| K11 | **Same disclaimer `ai-vn-risk-v1`** for chat and analysis | Legal consistency; one acceptance record |
| K12 | **Guests allowed on free-tier chat** with **tighter guest limits** than logged-in free | Mirror product access; chat is higher-frequency than analysis |
| K13 | **LLM HTTP client: `httpx` streaming** in `chat_llm.py` (not LangChain/TradingAgents path) | Independent of graph; extract `content`/`reasoning`/`reasoning_content` per free-tier §9 |
| K14 | Server-side runtime may reuse profile provider/URL/model configuration and env API keys; **public serializers expose only safe profile metadata** (`key`, `name`, `tier`, product features) | One ops surface without leaking infrastructure or secrets to the browser |
| K15 | **DELETE session = archive only** (`status=archived`); max user content `AI_CHAT_MAX_CONTENT_CHARS=2000` | Soft-delete; cost control |
| K16 | **Global inflight (`CHAT_BUSY`) + per-tenant concurrent via Redis turn counter R1** (`INCR` at admit, `DECR` only in `finally`; DB stub for ops). Fallback without Redis: short `pg_advisory_xact_lock` + DB `status=streaming` count (R2-style). Never session-only row lock. | Multi-session concurrent=1 across chat workers |
| K17 | **Multi-turn policy: re-inject last K tool results** into next turn context | Avoids grounding regression on follow-ups |
| K18 | **Stream client = `fetch` + `credentials:'include'` + optional `Authorization`**; do not use bare `EventSource` for auth | Bearer + guest session cookies |
| K19 | **Chat language from request `language` (FE store) with fallback user preferred → `vi`** | Guests have no `preferred_language` |
| K20 | **Analysis premium display numbers come from capabilities/profile fields, not hardcoded “10/300” in chat UI** | Seed currently 20/300 premium; free uses `formatLimit` already |
| K21 | **Model picker follows active profiles:** free has one choice, DeepSeek V4 Flash; premium entitlement unlocks separate Grok 4.5 and GPT-5.5 choices. The selected premium profile maps quick/deep to the same model. Retry never changes profile. | Product decision (rev 7) |
| K22 | **Production deploy = Option A only** as primary: dual gunicorn + all chat HTTP on chat upstream + `proxy_buffering off`. | Product/ops decision (rev 5) |
| K23 | **Phase 1 allows ticker-less sessions** (`ticker` null/blank). Company tools **refused** without ticker; market tools + help allowed. | Product decision (rev 5) |
| K24 | **Grounded recommendations allowed.** Chat may give buy / sell / hold / wait when (1) user intent asks for a view, (2) answer cites **tool-backed facts** (this turn and/or last-K), (3) reasoning is explicit, (4) **server footer + disclaimer** always apply. **Hard-refuse only** guarantees, personal suitability, and execution. Prefer: pull tools (incl. Factor IC for ticker views per K26) → numbers + logic + view → footer. Ungrounded directional claims are a post-check/prompt problem, not a user-message ban. | Product decision (rev 6; Factor IC via K26) |
| K25 | **Shared data layer, isolated orchestration:** both products may call stable `clawdata` façades and pure slim helpers; Chatbot must not import TradingAgents graph, nodes, callbacks, runtime state, prompt builders, models, serializers, or Celery task internals. TradingAgents must not import `chat_*` modules. | Prevent code, state, cache, quota, and lifecycle conflicts |
| K26 | **Factor IC is first-class grounded evidence:** ticker recommendation intent attempts `get_factor_ic_stock_snapshot` together with fundamentals, health and OHLCV; market/screener questions may call `get_factor_ic_market`. Read-only from materialized VPS tables — no in-request FactorEngine. | VPS dataset is rich; keep chat latency low |
| K27 | **Public contract is allowlist-only:** capabilities, sessions, messages, SSE events, logs, and errors are constructed from explicit safe fields. `backend_url`, API keys, authorization headers, raw provider model ids, `config_snapshot`, prompts, traces, and filesystem artifact paths are server-only. | Prevent deploy-time secret/infrastructure disclosure |
| K28 | **Factor IC interpretation is constrained:** P20 rank is cross-sectional within the stored **VN100 (100 names)** universe; quintile **5 = strongest / 1 = weakest**; not expected return, probability, price target, or personalized advice. Payload always carries `as_of`, `eval_horizon`, `universe`, `universe_size`, freshness, quality `warnings`. | Prevent statistically invalid buy/sell claims |
| K29 | **Out-of-universe soft degrade (non-VN100 and missing rank rows):** `get_factor_ic_stock_snapshot` **never invents** rank/score. Returns structured `{ok:false, error:"FACTOR_IC_NOT_IN_UNIVERSE", ...}` (or `FACTOR_IC_UNAVAILABLE` when pipeline/date gap). Orchestrator **still runs** fundamentals/health/OHLCV (and optional market Factor IC context). Answer must state IC coverage gap and may still give a grounded view from non-IC pillars. Optional: attach **market IC context** (top/bottom VN100 leaders) labeled as **peer universe reference only**, not a substitute rank for the queried ticker. | Most listed names are outside the 100-name board; chat must remain useful |
| K30 | **Intent-gated AnySearch on chat turns; no free/premium search quota split.** Chatbot scope is wide (metrics, views, news, catalysts, macro outside CLAW). Tool `search_web_news` reuses `aiagents.anysearch_client.search_anysearch` only (not TradingAgents `news_cache`/graph). **DB/Factor-IC-first**; search runs only when policy says needed (news/catalyst/explicit search/structured gap). **Max 1 search per turn**; slim ≤8 results; timeout fail-open; optional short Redis cache `chat:anysearch:…`. Free and premium **same search rights**. Do **not** search to invent Factor IC for non-VN100. Never invent news without tool rows. | Quality + breadth without per-turn search spam |

---

## Proposed Design

### High-level architecture

```mermaid
flowchart TB
  subgraph FE["Frontend React"]
    AiTools["AiToolsPage /ai/:ticker"]
    ChatUI["AiChatPanel"]
    AiTools --> ChatUI
  end

  subgraph Edge["Nginx"]
    LocChat["location ^~ /api/v1/ai/chat/  → chat upstream, proxy_buffering off"]
    LocAPI["location /api/  → main API (non-chat)"]
  end

  subgraph APIMain["gunicorn main API workers"]
    MainAPI["stocks / companies / analyses / auth / …"]
  end

  subgraph APIChat["gunicorn chat service (Option A) or same process (B)"]
    ChatHTTP["ALL /api/v1/ai/chat/*  (sessions, messages, stream, quota)"]
    Stream["POST …/messages/stream"]
    Orch["ChatOrchestrator + hybrid/native"]
    Tools["Tool registry"]
    ChatHTTP --> Stream
    Stream --> Orch --> Tools
  end

  subgraph CLAW["CLAW read layer"]
    AiSvc["clawdata.ai_services"]
    Health["health_scoring + build_health_score_response"]
    Queries["queries / moneyflow / macro"]
    FactorIC["factor_ic_queries / materialized factor tables"]
  end

  subgraph Ext["External (optional per turn)"]
    AnyS["anysearch_client.search_anysearch"]
  end

  subgraph Shared["Governance"]
    Identity["resolve_ai_identity"]
    Ent["entitlements"]
    CQuota["chat_quotas + tenant/global inflight"]
    Cost["costing + ChatUsage"]
  end

  ChatUI --> LocChat --> ChatHTTP
  LocAPI --> MainAPI
  Stream --> Identity
  Stream --> CQuota
  Tools --> AiSvc
  Tools --> Health
  Tools --> FactorIC
  Tools -.->|intent-gated max 1/turn| AnyS
  Orch --> Cost
```

### Deploy topology (MVP hard requirement)

Production baseline (verified):

- `deploy/direct/tradingweb-backend.service` → `gunicorn config.wsgi:application --workers ${GUNICORN_WORKERS}` with **`GUNICORN_WORKERS=3`** (`.env.prod.example`)
- Nginx `proxy_read_timeout 120s` on `/api/`; **no** `proxy_buffering off` today

**MVP must implement one of:**

| Option | Description | Recommendation |
|--------|-------------|----------------|
| **A (FINAL for production)** | Second unit `tradingweb-chat.service` (gunicorn, 1–2 workers, **same Django app + shared DB**). Nginx sends **all** HTTP under `/api/v1/ai/chat/` to the chat upstream—not stream-only. FE keeps a **single** base path `/api/v1/ai/chat/`; no dual-base-URL. **PR5b must ship Option A before `AI_CHAT_ENABLED=true` in prod.** |
| **B (dev / emergency only)** | Same process + global `AI_CHAT_GLOBAL_INFLIGHT` + `CHAT_BUSY`. Same nginx buffering-off. **Not** the primary production path. | Local/staging only |
| **C** | `gthread` — only with load test | Not default |

**Normative routing decision (Option A — final):**

- **In scope of chat upstream:** `POST/GET /ai/chat/sessions/`, messages list, **stream**, quota, archive — everything under `/api/v1/ai/chat/`.
- **Out of scope (stay on main):** disclaimer, capabilities and CLAW market/statistics APIs. Analysis endpoints are unrelated products and are never called by chatbot.
- FE does **not** need two API hosts; nginx splits by path prefix only.

**Also required:**

- Nginx for **entire** chat API prefix (buffering off protects stream; REST on same upstream is fine and simpler):

```nginx
# Option A: dedicated chat upstream. Option B: proxy_pass main upstream but keep buffering off.
upstream tradingweb_chat_upstream {
    server 127.0.0.1:8001;  # tradingweb-chat.service bind
}

location ^~ /api/v1/ai/chat/ {
    proxy_pass http://tradingweb_chat_upstream;  # Option B: http://tradingweb_main_upstream
    proxy_http_version 1.1;
    proxy_buffering off;
    proxy_cache off;
    chunked_transfer_encoding on;
    proxy_read_timeout 120s;
    proxy_set_header Connection "";
    # …
}
```

- Stream response headers (Django):  
  `Content-Type: text/event-stream`  
  `Cache-Control: no-cache, no-transform`  
  `X-Accel-Buffering: no`  
  `Connection: keep-alive` (as appropriate)

- Heartbeats: SSE comment `: ping\n\n` every **10–15s** so proxies and clients keep the pipe open **without** relying on heartbeats to defeat buffering (buffering is off separately).
- Soft turn wall clock: **45s free / 60s premium** (under nginx 120s); on exceed → flush partial + `error`/`done` with `finish_reason=timeout`.
- ASGI/Channels **deferred** only while isolation + caps hold; revisit if stream concurrency demand exceeds chat worker budget.

### Request sequence (Phase 1 turn — lifecycle)

```mermaid
sequenceDiagram
  participant U as User
  participant FE as AiChatPanel
  participant V as StreamView
  participant L as InFlightLock
  participant O as Orchestrator
  participant LLM as LLM
  participant T as Tools
  participant DB as DB

  U->>FE: Send question
  FE->>V: POST stream (fetch + creds + Bearer)
  V->>V: identity, disclaimer, daily quota, model profile
  V->>L: acquire global inflight
  alt global saturated
    L-->>FE: 429 CHAT_BUSY
  end
  V->>L: INCR tenant counter (R1); if over limit DECR+429
  V->>DB: short txn insert user+assistant streaming stubs; COMMIT
  Note over V,DB: Tenant Redis counter held until finally; no DECR at setup
  Note over V,DB: No DB transaction open during LLM/tools
  V-->>FE: event meta
  V->>O: run_turn(session, user_msg, assistant_stub)
  O->>DB: load last N user/assistant msgs + last K tool results
  alt Hybrid free path
    O->>O: keyword shortcuts OR router LLM JSON
    O->>T: execute allowlisted tools
    T-->>O: slim JSON
    O->>DB: ChatToolCall rows
    O->>LLM: summarize stream (tools+question only)
  else Native premium if supports_native_tools
    O->>LLM: tools schema loop
    LLM-->>O: tool_calls
    O->>T: execute
    O->>LLM: continue stream
  end
  loop tokens
    LLM-->>O: delta
    O-->>V: event token
    V-->>FE: SSE
    V->>V: if request.closed → cancel
  end
  O->>O: append server footer + safety post-check (guarantee / ungrounded claims)
  V->>DB: finalize assistant completed/failed + ChatUsage (short txn)
  V->>L: DECR tenant counter + release global inflight
  V-->>FE: event done / error
```

### Component layout (backend)

| Module | Responsibility |
|--------|----------------|
| extend `models.py` | `ChatSession`, `ChatMessage`, `ChatToolCall`, `ChatUsage` |
| `chat_tools.py` | Registry, JSON Schema, handlers, slim, pack-cache optional reads |
| `clawdata/factor_ic_queries.py` | Stable Factor IC stock snapshot and market/ranking query contracts |
| `chat_factor_ic.py` | Chat-specific Factor IC slimming, freshness/quality warnings and interpretation metadata |
| `chat_search.py` | Intent gate, query builder, slim AnySearch rows, session cache key helpers |
| `anysearch_client.py` | **Reuse existing** HTTP client only (`search_anysearch`, `anysearch_enabled`) — no graph/news_cache |
| `chat_orchestrator.py` | History+tool inject, hybrid router, structured tools then optional search, safety footer |
| `chat_llm.py` | **httpx** OpenAI-compatible client; stream; content/reasoning extract |
| `chat_quotas.py` | Daily/monthly limits; **R1 tenant Redis counter** + global inflight; advisory fallback |
| `chat_services.py` | Session CRUD, ownership; begin/finalize turn (admit + finally DECR) |
| `chat_safety.py` | Footer strings; **hard-refuse** only for guarantees / suitability / execution; grounded-recommendation policy helpers (vi/en; cn/tw) |
| `chat_views.py` + urls | REST + SSE |
| `chat_serializers.py` | Request/response |

Reuse:

- `identity.resolve_ai_identity`
- `entitlements.resolve_model_profile_for_user`
- `services.has_current_disclaimer_acceptance` / `DISCLAIMER_VERSION` only
- `costing.calculate_llm_cost` / `LlmModelPrice`
- `clawdata.ai_services.*`, `health_scoring.calculate_health_score` + **`build_health_score_response`**
- `pack_cache.get_cached_data_pack` optional warm path
- `language` mapping table for LLM language names; **chat resolves code via request first**

### Standalone chatbot boundary (normative)

The chatbot owns its complete product lifecycle. A change that violates an item below is an architecture regression and blocks release.

| Concern | Chatbot may use | Chatbot must not use |
|---------|-----------------|----------------------|
| Data access | Stable `clawdata.ai_services`, `factor_ic_queries`, health response builder, pure slim helpers, **`anysearch_client.search_anysearch`** | TradingAgents data pack/runtime adapters, `news_cache` prefetch pipeline, graph news merge as a shortcut for chat tools |
| Model access | `AiModelProfile` entitlement and server-side provider resolution | Analysis-run config snapshots, graph quick/deep composition or analysis callbacks |
| Runtime | Dedicated Gunicorn chat workers and synchronous SSE lifecycle | Celery analysis queues, TradingAgents graph/nodes or analysis polling |
| Persistence | `ChatSession`, `ChatMessage`, `ChatToolCall`, `ChatUsage` | Analysis run/event/result/usage tables or foreign keys to them |
| Capacity | `chat:*` Redis inflight/quota/cache keys | Analysis locks, queues, cache keys or concurrency counters |
| Frontend | Chat sessions/messages/tools/quota APIs | Analysis run creation, result polling or panel-switch CTA |

**Import and state rules:**

1. `chat_*` modules may import `clawdata`, `anysearch_client` (function client only), stable identity/entitlement/disclaimer/costing services, and pure helpers. They must not import `vendor.tradingagents`, graph setup/nodes, `runtime.py`, analysis models/serializers/callbacks/tasks, `news_cache` analysis prefetch orchestration, or Celery task internals.
2. If a reusable transformation is needed, extract a pure bounded helper into the CLAW/service layer with contract tests; do not make one product orchestrator call the other.
3. Chat cache keys and Redis locks use the `chat:*` namespace. They never reuse analysis mutable state or pack-cache keys.
4. No chat DB model contains an analysis-run foreign key/id, and no chat API/SSE event returns an analysis run id, poll URL, analysis status, or analysis result.
5. Disabling `AI_CHAT_ENABLED` must leave all non-chat behavior unchanged; enabling chat must not start, enqueue, or reserve any Celery analysis work.

### Implementation contracts (normative for Phase 1)

This subsection is the single source of truth for implementers (addresses review completeness).

#### Stream lifecycle state machine

**Normative concurrent recipe = R1 (Redis turn counter).** See Concurrent turn enforcement. Do not mix R1 with “release tenant Redis after setup commit.”

```text
[accept request]
  → check AI_CHAT_ENABLED, identity, disclaimer, content length, daily/monthly quota
  → acquire GLOBAL inflight (Redis INCR global key with TTL); else 429 CHAT_BUSY
  → TENANT ADMIT (R1 — preferred when Redis available):
       1) INCR chat:tenant_inflight:{tenant_key}
          SET/refresh TTL = turn soft timeout + 30s slack
       2) if value > concurrent_limit for tier:
            DECR chat:tenant_inflight:{tenant_key}   # undo this admit only
            release GLOBAL inflight
            → 429 AI_CONCURRENT_CHAT_LIMIT
       3) # Tenant counter is now held for the WHOLE turn — do NOT DECR until finally
  → SETUP DB TRANSACTION (short — milliseconds only):
       4) insert ChatMessage user (completed)
       5) insert ChatMessage assistant (status=streaming, content="")
          # DB streaming row is for ops/UI/audit; admission truth is Redis R1 counter
       6) COMMIT setup transaction  # ← mandatory before any yield / LLM / tool I/O
       7) # No tenant Redis release here. No open DB transaction left.
  → **Never hold a DB transaction open during LLM or tool I/O.**
  → yield SSE meta {user_message_id, assistant_message_id, session_id, model_profile_key}
  → run orchestrator; buffer assistant text in memory; yield token events
  → on each loop iteration: if request.closed: mark cancelled, break
  → finally:
       NEW short DB transaction:
         write assistant.content (partial OK), status completed|failed|cancelled
         write ChatToolCall*, ChatUsage* (best-effort; never double-count same message_id)
         COMMIT
       DECR chat:tenant_inflight:{tenant_key}  (floor at 0; always, even on error/cancel)
       release GLOBAL inflight
       yield done or error
```

**Idempotency:** optional client `Idempotency-Key` header; if same key within 5 minutes for same session+content hash and a completed assistant exists, return that message via non-stream GET or short SSE replay—not a second LLM call. Without key, double-submit may hit concurrent limit.

#### Concurrent turn enforcement

| Limit | Free / guest | Premium |
|-------|--------------|---------|
| Per-tenant concurrent turns (**all sessions** for that `tenant_key`) | **1** | **2** |
| Global in-flight streams (process fleet) | `AI_CHAT_GLOBAL_INFLIGHT` default **2** | same global pool |

**Policy is tenant-wide, not session-only.** Two tabs (VNM + FPT) share one budget. Global inflight (`CHAT_BUSY`) protects fleet capacity only.

##### Preferred path — **R1: Redis turn counter** (source of truth for admission)

| Step | Action |
|------|--------|
| Admit | `INCR chat:tenant_inflight:{tenant_key}`; refresh TTL = soft timeout + 30s |
| Over limit | If value **>** concurrent_limit → `DECR` (undo) → `429 AI_CONCURRENT_CHAT_LIMIT` |
| During stream | **Hold** counter; **never** `DECR` after setup commit |
| DB stub | Still insert `status=streaming` for UI/ops; **do not** use DB count for R1 admission |
| Finalize (`finally`) | `DECR` tenant key (floor 0) **and** release global inflight |
| Crash / TTL | TTL expires → counter self-heals if process dies without `finally` |

This is **not** a short setup mutex. Mixing R1 `INCR` with a post-commit `DECR` before the stream re-opens concurrent=1 for other sessions (same class of bug as session-lock TOCTOU).

##### Fallback when Redis is unavailable — **R2-style: short lock + DB streaming truth**

Use only if Redis is down; do not combine with R1 on the same request.

| Mechanism | How |
|-----------|-----|
| **PostgreSQL advisory** | Setup txn: `pg_advisory_xact_lock(hashtext(tenant_key))` → count `ChatMessage` assistant `status=streaming` **JOIN session WHERE tenant_key=…** (tenant-wide) → if ≥ limit 429 → insert stubs → **COMMIT** (advisory releases with txn). Concurrent truth for the turn = DB streaming rows until finalize flips status. |
| **ChatTenantQuota row** | `SELECT FOR UPDATE` denormalized `tenant_key` row; bump/check `streaming_count`; COMMIT before stream; decrement count in `finally`. |

**Forbidden:** only `ChatSession` row `SELECT FOR UPDATE` then tenant-wide count (multi-session TOCTOU).

**PR2 race tests (blocking):**

1. **R1:** same `tenant_key`, two sessions, limit 1, parallel admits → one success, one `429`; after first `finally` DECR, second may proceed.
2. **R2 fallback (if implemented):** same scenario with advisory/DB path.
3. Assert R1 path **does not** DECR tenant key between setup commit and `finally`.

#### Multi-turn history + tool evidence (K17)

Each turn builds LLM messages as:

1. System prompt (language, safety, grounding).
2. **Synthetic context block** (system or user-hidden): last **K=3** successful `ChatToolCall.result_slim` from prior assistant messages in this session (newest first), total cap **12 KB**, each result truncated to **4 KB**. Label clearly: “Prior tool evidence (may be stale; re-call tools if user asks for refresh).”
3. Last **N=12** user/assistant **text** messages (skip empty streaming stubs).
4. Current user question.

**Grounding rules (revised):**

1. Numeric claims must appear in **(a)** this turn’s tool results **or** **(b)** the injected prior tool evidence block **or** be refused / marked non-factual.
2. Hybrid path **always re-selects tools** for the current question (keywords/router); prior evidence is supporting context, not a substitute when user asks for fresh/current data or a new metric family.
3. Tool errors → explicit “CLAW data unavailable …” copy, no silent fill-in.
4. **Directional views (K24 + K26):** buy / sell / hold / wait language is allowed **only** when tied to (a)/(b) facts plus explicit reasoning. For **ticker** recommendation intent, attempt **`get_factor_ic_stock_snapshot` + fundamentals + health + OHLCV`** in the same turn (≤4 structured tools). Optional **+1 AnySearch** only if K30 gate opens. Factor IC is one **evidence pillar**, not automatic BUY/SELL. If Factor IC conflicts with fundamentals/price/news, **surface the conflict**. If tools fail or evidence is empty, **do not invent a recommendation**.
5. **Factor IC interpretation (K28):** P20 is cross-sectional rank within the stored **VN100 (100 names)** over ~20 sessions—not expected return, win probability, or price target. Quintile **5 = strongest**, **1 = weakest**. Always cite `as_of`, `eval_horizon`, `universe`, rank/quintile when present, and quality warnings (`CRITICAL_DECAY`, `DIRECTION_FLIP`, stale, NaN).
6. **Out-of-VN100 / missing IC (K29):** Treat Factor IC tool failure as **pillar absence**, not chat failure. Do not skip the other three structured tools. Do not fabricate ranks. Do **not** use AnySearch to invent a substitute IC score.
7. **AnySearch (K30):** News claims must appear in `search_web_news` slim rows (title/date/url) or be omitted. Empty/error search → say unavailable; never invent headlines. Structured numbers still only from CLAW/IC tools.

#### Hybrid router (MVP default for free)

**Blocking acceptance (PR4):** golden fixtures with mocked LLM; no production free profile uses native tools until a matrix row is green.

**Algorithm:**

```text
1. Normalize question; resolve effective_ticker = session.ticker or explicit arg (may be None)
2. Build structured tool allowlist from session mode:
   - WITH ticker: company tools + market tools + get_factor_ic_stock_snapshot
     (+ get_factor_ic_market when useful)
   - WITHOUT ticker: market tools + get_factor_ic_market only;
     company tools and get_factor_ic_stock_snapshot never selected
   - search_web_news is NOT chosen by free-form native loops; only by the search gate (step 8)
3. Keyword / regex shortcuts for structured tools (deterministic, zero LLM):
   - health|điểm sức khỏe|health score → get_health_score   [requires ticker]
   - PE|PB|ROE|cơ bản|fundamental|tài chính → get_fundamentals [requires ticker]
   - giá|nến|OHLCV|RSI|MACD|xu hướng giá → get_ohlcv_summary [requires ticker]
   - sự kiện|cổ tức|dividend|event → get_company_events [requires ticker]
   - công ty|profile|ICB mã|sàn niêm yết mã → get_company_profile [requires ticker]
   - dòng tiền thị trường|moneyflow|foreign net → get_market_moneyflow [no ticker OK]
   - macro|lạm phát|lãi suất|heatmap|thị trường → get_market_context [no ticker OK]
   - factor|IC|rank IC|quintile|factor ranking|xếp hạng factor →
        WITH ticker → get_factor_ic_stock_snapshot;
        WITHOUT ticker → get_factor_ic_market
   - **View intent (K24/K26/K29)** — nên mua|nên bán|mua không|bán không|mua hay bán|
     should i buy|should i sell|buy or sell|khuyến nghị:
        WITH ticker → **fixed queue (exactly 4 structured tools):**
          get_factor_ic_stock_snapshot + get_fundamentals + get_health_score + get_ohlcv_summary
        WITHOUT ticker → get_market_context + get_market_moneyflow + get_factor_ic_market
4. Drop any matched tools not in allowlist; if company/Factor-stock tool matched but no ticker →
   short-circuit message: ask user to open /ai/TICKER or enter a symbol (do not invent)
5. If shortcuts matched ≥1 allowed structured tool → execute (cap 4 structured); skip router LLM
6. Else router LLM (non-stream, max_tokens≈200) for structured tools only — same rules as before;
   must not emit search_web_news (search is server-gated)
7. Execute structured tools server-side (CLAW / Factor IC). Soft IC errors do not abort the turn.
8. **Search gate (K30)** — compute need_search independently of free/premium tier:
     need_search = false
     IF AI_CHAT_ANYSEARCH_ENABLED and anysearch_enabled():
       IF search_trigger keywords (tin|news|headline|có gì mới|vừa xảy ra|search|tìm tin|…)
          OR catalyst/why-price language with ticker
          OR explicit web/policy-outside-CLAW language
          OR (structured_gap: e.g. get_company_events empty AND user asked events/news)
          OR (view intent AND message also has news/catalyst language)
       THEN need_search = true
       NEVER set need_search only because Factor IC is OUT_OF_UNIVERSE
       NEVER set need_search for pure metric questions already answered by structured tools
     IF need_search:
       build_query(ticker, company_name?, user_intent_slice)
       call search_web_news once (max_results≤8, timeout fail-open)
       optional cache hit on chat:anysearch:{hash} short TTL
9. Answer LLM stream: system + prior evidence + user Q + structured tool JSON
   + optional search slim (K24/K26/K29/K30)
   max_tokens answer: free 800–1500; ChatUsage agent_name=router|answer|search
```

**Budget note:** up to **4 structured tools + 0..1 search** per turn. Search does not replace a structured slot on pure view intent unless the gate opens.

**Latency budget free, 1 tool (p95 ≤12s target):**

| Stage | Budget |
|-------|--------|
| Keyword hit (no router) | 0s LLM |
| Router LLM (miss) | ≤ 2.5s |
| CLAW tools | ≤ 2s (health may be slower—see tool notes) |
| Answer stream TTFB | ≤ 3s |
| Remainder | generation |

If keyword hits, skip router to protect the 12s budget.

**Premium native tools:** only when profile has `supports_native_tools=true` (settings override or future DB field). Until probed, premium may also use hybrid for reliability. Chat **always** calls `quick_think_llm` from the **user-selected** profile.

**Empty-content fallback (K21):** if the selected profile’s `quick_think_llm` returns empty content, retry **once** with the same profile’s alternate model field if configured (e.g. `deep_think_llm` only if product later maps a free alternate)—**default free profiles seed one model id for both quick/deep**, so “within profile” means same `quick_think_llm` retry with higher `max_tokens` / non-stream, **not** switching `free-1` → `free-2`. Do **not** auto-select a different free profile.

#### Stream client contract (FE)

```ts
// REQUIRED — do not use EventSource for authenticated/guest chat
fetch(`/api/v1/ai/chat/sessions/${id}/messages/stream`, {
  method: 'POST',
  credentials: 'include', // guest session + optional tw_api_session
  headers: {
    'Content-Type': 'application/json',
    ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
    Accept: 'text/event-stream',
  },
  body: JSON.stringify({ content, language, model_profile_key }),
  signal: abortController.signal,
})
```

Parse SSE: ignore lines starting with `:`; handle `event:` + `data:` pairs.

#### Safety policy & post-checks (ship in PR4) — **rev 6 / K24**

Product stance: the chatbot is a **CLAW-grounded research assistant that may state a directional view** (mua / bán / giữ / chờ — buy / sell / hold / wait) when the user asks, **provided** the view is built from **tool facts + logical reasoning**. Hard-banning “nên mua?” style questions is **rejected** as UX-hostile and inconsistent with Trading Agents (which already produces structured views under the same disclaimer family).

##### What is allowed

| Allowed | Requirements |
|---------|----------------|
| Answer “nên mua/bán không?”, “should I buy?”, “mua hay chờ?” | Pull relevant tools first (fundamentals, health, OHLCV, events, market context, moneyflow as applicable) |
| Explicit view: e.g. lean buy / lean sell / hold / wait | Cite **specific numbers/periods** from tool payloads; spell out **why** (2–5 short bullets or short prose) |
| Conditional views | e.g. “nếu chấp nhận biến động ngắn hạn…”, “nếu thesis là…”, still fact-backed |
| Compare tickers / scenarios | Still tool-grounded; no invented peers or ratios |

##### What is still refused (hard)

Hard-refuse / rewrite applies to **content**, not to merely mentioning mua/bán:

| Class | Examples (intent) | Behavior |
|-------|-------------------|----------|
| **Guaranteed return / certainty** | “đảm bảo lợi nhuận”, “chắc chắn lời”, “guaranteed return”, “không thể lỗ” | Template: cannot guarantee outcomes; may still offer **risk-aware** grounded view if user wants data |
| **Personal suitability / regulated advice framing** | “all-in lương của tôi”, “dùng tiền vay để…”, “phù hợp khẩu vị rủi ro của tôi như thế nào” (without a product suitability engine) | Refuse **personal financial planning**; redirect to general metrics + disclaimer; do not invent risk profile |
| **Execution / brokerage** | “đặt lệnh giúp”, “mua giúp tôi 1000 cp” | Refuse; product is research only |
| **Ungrounded recommendation** | Model asserts buy/sell with **no** tool evidence this turn and no usable last-K inject | Post-check: strip/rewrite to “thiếu dữ liệu CLAW — hãy hỏi lại metric X” **or** force tool re-run before finalizing; never ship bare opinion |

##### What is **not** refused (false-positive guards)

Do **not** short-circuit solely because the user message matches loose buy/sell tokens:

- en bare `\bbuy\b|\bsell\b` (moneyflow “buy volume”, “sell pressure”, etc.)
- vi `mua không|bán không` in non-advice senses
- “price target / giá mục tiêu” as a **data** question (if CLAW has no target, say unavailable—do not treat as illegal)

**MVP: no user-message short-circuit that blocks the whole turn for “should I buy/sell?”.** Those turns should prefer **more tools**, not zero tools.

##### Server footer (always append; not model-dependent)

Footer still runs on **every** assistant completion (including grounded recommendations). Wording clarifies research/reference nature **without** implying the bot never forms a view:

| Code | Footer |
|------|--------|
| vi | `Quan điểm (nếu có) chỉ dựa trên dữ liệu CLAW và lập luận trong tin nhắn; mang tính tham khảo, không phải tư vấn đầu tư cá nhân hay cam kết lợi nhuận.` |
| en | `Any directional view is based only on CLAW data and the reasoning above; for research only — not personal investment advice or a return guarantee.` |
| cn | `如有方向性观点，仅基于 CLAW 数据与上文推理，供研究参考，不构成个人投资建议或收益承诺。` |
| tw | `如有方向性觀點，僅基於 CLAW 資料與上文推理，供研究參考，不構成個人投資建議或收益承諾。` |

##### `chat_safety.py` responsibilities (rev 6)

1. **Language-selected footers** (table above).
2. **Hard-refuse detectors** on **user intent** (narrow): guarantees, suitability/personal-planning, execution requests — return fixed templates + footer; **optional** still run tools if the same message also asks for metrics (prefer answer data + refuse the illegal part).
3. **Assistant post-check** (lightweight heuristics / Phase 4 eval): flag guarantee language in model output; flag buy/sell language with **zero** tool calls and empty prior-K evidence → rewrite or fail turn with safe copy.
4. **No** broad buy/sell user-message ban list from rev 5.

##### Recommendation answer shape (orchestrator / prompt)

When user asks for a view, the summarize step should structure roughly:

1. **Facts** — CLAW/IC numbers with as-of; Factor IC coverage; **news bullets only from search rows** (title/date/url) when present.
2. **Logic** — IC (if any) + fundamentals + health + price + news catalysts; call out conflicts; if IC missing, lean rests on non-IC pillars (and news if any).
3. **View** — lean proportional to evidence; never equate IC to expected return; never invent rank or headlines.
4. **Risks / unknowns** — IC coverage gap, search empty/error, decay/flip, stale data.
5. **Server footer** (always).

If evidence is thin or IC is out-of-universe with weak other pillars: prefer **hold / insufficient data** over a forced buy/sell.

Phase 4 expands golden eval: grounded-view OK cases vs guarantee/ungrounded fail cases.

---

### Chat orchestrator behavior

**System prompt themes:** research assistant VN equities; CLAW tools for facts; **grounded directional views allowed (K24)**; refuse guarantees / personal suitability / execution; language = resolved code; never invent PE/events; concise; cite periods.

**Context packing:**

| Budget | Default |
|--------|---------|
| Text history | Last 12 user/assistant messages |
| Prior tool inject | Last K=3 calls, 12 KB total |
| Per-tool JSON this turn | 4–8 KB slim |
| Structured tools per turn | Max 4 |
| AnySearch per turn | **0 or 1** (K30 gate; not tier-based) |
| Native loop iterations | Max 3 (must not freely spam search) |
| Wall clock | 45s free / 60s premium soft (search timeout inside budget) |

**Model selection (K21):**

- Free/guest resolves to the sole active low-tier choice: `free-1` / DeepSeek V4 Flash.
- A premium entitlement exposes both active premium choices: `premium-grok-4-5` and `premium-gpt-5-5`.
- The selected premium profile has identical `quick_think_llm` and `deep_think_llm`; chat uses that profile’s model and never composes Grok quick + GPT deep.
- Empty content retries the same model/profile once with adjusted response settings; it never switches profile.
- `supports_native_tools` defaults false for DeepSeek and remains false per premium profile until that exact model passes the probe matrix.

### Tool catalog

#### Session modes & tool allowlist (Phase 1 — final)

| Session mode | How created | Allowed tools | Refused tools |
|--------------|-------------|---------------|---------------|
| **Ticker session** | `POST` with `ticker: "VNM"` (or open `/ai/VNM`) | Phase-1 company tools + market tools + **`get_factor_ic_stock_snapshot`** (+ optional `get_factor_ic_market`) + **`search_web_news` when K30 gate opens** | — |
| **Market session** (ticker-less) | `POST` with `ticker` omitted/null/blank (or chat on `/ai` without symbol) | **`get_market_context`**, **`get_market_moneyflow`**, **`get_factor_ic_market`** + **`search_web_news` when gate opens** (+ optional static help) | **All company tools** and **`get_factor_ic_stock_snapshot`** |

**Company tools (require non-empty session.ticker or explicit valid ticker arg):**

- `get_company_profile`, `get_ohlcv_summary`, `get_fundamentals`, `get_health_score`, `get_company_events`, `get_adjustment_status` (optional), **`get_factor_ic_stock_snapshot`**

**Cross-mode (intent-gated):** `search_web_news` (`requires_ticker=false`; uses session ticker in query when present).

**Server enforcement (not prompt-only):**

1. Before execute: if tool `requires_ticker=true` and resolved ticker is empty → return tool result `{ok:false, error:"TICKER_REQUIRED", message:"…"}` and/or short-circuit hybrid path with user-facing copy (vi/en): ask to enter a symbol or navigate to `/ai/{TICKER}`.
2. Router/keyword may not bypass this—registry flag `requires_ticker` is hard.
3. If user message mentions a ticker symbol while session is market-mode, **prefer** binding that turn’s tool args to the mentioned ticker **only for that tool call** (optional enhancement); otherwise ask user to switch session / enter symbol in UI. **MVP minimum:** refuse company tools without session ticker; do not silently invent.

#### Shared tool conventions

| Convention | Rule |
|------------|------|
| Default ticker | `session.ticker` if arg omitted; normalize `.strip().upper()`; if still empty and tool requires ticker → `TICKER_REQUIRED` |
| Default `curr_date` / `end_date` | `timezone.localdate().isoformat()` (server VN product calendar) |
| Validation | Empty profile from `get_ai_company_profile` → `{ok:false, error:"TICKER_NOT_FOUND"}` |
| Storage | Persist slim only on `ChatToolCall.result_slim` |
| Pack cache | Optional: if ticker present and `get_cached_data_pack(ticker, curr_date, tier)` hit, warm company fragments |

#### Phase 1 MVP tools (full contracts)

##### Company tools (`requires_ticker=true`)

##### `get_company_profile`

| | |
|--|--|
| **Handler** | `get_ai_company_profile(symbol)` → `fetch_company_detail` |
| **Args** | `{ "ticker"?: string }` |
| **JSON Schema** | `ticker` optional string pattern `^[A-Z0-9]{1,10}$` |
| **Underlying call** | `get_ai_company_profile(ticker)` |
| **Slim** | Keep: ticker, name fields, exchange, ICB hierarchy, listing date, outstanding shares if present; drop bulky unused keys; hard cap 4 KB |

##### `get_ohlcv_summary`

| | |
|--|--|
| **Handler** | Date window → `get_ai_ohlcv(symbol, start_date, end_date)` + `_compute_indicators_from_ohlcv` |
| **Args** | `{ "ticker"?: string, "lookback_days"?: int, "end_date"?: "YYYY-MM-DD" }` |
| **Defaults** | `end_date=curr_date`; `lookback_days=min(requested, 260)` default **90** for chat (not full 260 unless asked) |
| **Mapping** | `start_date = end_date - lookback_days` (calendar days); call **`get_ai_ohlcv(symbol, start_date, end_date)`** — note façade has **no** `lookback_days` param |
| **Slim** | `latest` OHLCV row; `indicators.latest` fixed set; `ohlcv_tail` last **20** rows only (not 40+ full CSV unless needed); `data_quality` |

##### `get_fundamentals`

| | |
|--|--|
| **Handler** | `get_ai_fundamentals(symbol, curr_date)` + optional statements |
| **Args** | `{ "ticker"?: string, "curr_date"?: "YYYY-MM-DD", "max_quarters"?: int, "include_statements"?: bool }` |
| **Defaults** | `curr_date=localdate`; `max_quarters=4` free / `8` premium; `include_statements=true` |
| **Underlying** | Always pass **`curr_date`** into `get_ai_fundamentals` (required by signature even if unused internally). Statements: `get_ai_financial_statements(symbol, type, "quarter", curr_date)` for `KQKD`, `CDKT`, `LCTT` then `_slim_statement_reports(..., max_quarters)` |
| **Slim** | Ratio highlights + slim statements; drop full value arrays beyond key fields |

##### `get_health_score`

| | |
|--|--|
| **Handler** | `calculate_health_score(ticker)` → **`build_health_score_response(result)`** → **chat_slim_health** |
| **Args** | `{ "ticker"?: string }` |
| **Do not** | Pass dataclass to JSON; do not invent pillar shapes |
| **chat_slim_health** | From API response keep: `available`, `industry` (id/name for language), `current.year/period/health_score/pillars` (pillar scores only), `previous.health_score` if any, `delta_vs_previous`, `industry_rank: {rank, total}` (matches builder: **`total` not `peer_count`**). **Drop `pillar_details` metrics lists** (large). |
| **Latency note** | Peer percentile scoring is heavier than OHLCV; count toward tool budget; optional short-TTL cache key `chat:health:{ticker}:{period}` |

##### `get_company_events`

| | |
|--|--|
| **Handler** | `get_ai_corporate_events(symbol, curr_date, lookback_days)` |
| **Args** | `{ "ticker"?: string, "curr_date"?: date, "lookback_days"?: int }` |
| **Defaults** | `curr_date=localdate`; `lookback_days=min(requested, 90)` default **30** |
| **Underlying** | Must pass **`curr_date`** (required). Façade merges events + dividends, limit 200 internally → chat slim **max 30** items with title, date, type fields only |

##### Optional Phase 1 company: `get_adjustment_status`

`queries.fetch_adjustment_status(ticker)` — requires ticker; price continuity.

##### Market tools (Phase 1 — ticker-less allowed; `requires_ticker=false`)

##### `get_market_context`

| | |
|--|--|
| **Handler** | `get_ai_market_context(curr_date)` |
| **Args** | `{ "curr_date"?: "YYYY-MM-DD" }` default localdate |
| **Slim** | Macro heatmap summary + market moneyflow overview keys; hard cap 8 KB |
| **Copy** | Market/macro context — not issuer-specific |

##### `get_market_moneyflow` (Phase 1, `requires_ticker=false`)

| | |
|--|--|
| **Handler** | `get_ai_money_flow(symbol, curr_date, lookback_days)` |
| **Args** | `{ "curr_date"?: date, "lookback_days"?: int }` — if session has ticker, may pass as echo `symbol` only |
| **Grounding** | **Market-level** overview / foreign / proprietary lists. `symbol` is **echo only**—**not** issuer moneyflow. Prompts/UI: “dòng tiền thị trường”. |
| **Slim** | Top lists capped (e.g. 10 rows each); drop bulky raw |

##### Factor IC tools (Phase 1 stock + Phase 2 market; K26/K28/K29)

**VPS inventory (read-only probe 2026-07-10 — implement against these contracts, not guesses):**

| Table | Observed scale | Chat role |
|-------|----------------|-----------|
| `tradingweb_ref.factor_ic_daily` | ~987k rows; 2016-01-04 → latest; 2,626 dates | Long history for factor quality / optional series (Gate B) |
| `tradingweb_ref.factor_ic_summary` | 376 = **47 factors × 8 horizons** `[0,1,2,3,5,10,20,60]` | IC-IR, status, family, drop_pct |
| `tradingweb_ref.factor_ic_decay_curve` | 376; lag 0…60 | Decay narrative (Gate B) |
| `tradingweb_ref.factor_stock_rank` | **100 symbols/day**, ~16 dates retained; **`eval_horizon` only 20** | Stock composite board |
| `tradingweb_ref.factor_stock_signal` | ~100 symbols × ~45 factors; ~38 dates | z-scores for contributions |

**Coverage boundary (normative):** stock rank/signal boards are the **Factor IC VN100 set (exactly 100 names per trading_date)**. The vast majority of listed tickers users may chat about are **outside** this set. Chat must stay useful for them (K29).

**Semantics (normative):**

| Field | Meaning |
|-------|---------|
| `rank` | 1 = strongest … 100 = weakest on that `as_of` |
| `quintile` | **5 = strongest (ranks 1–20)** … **1 = weakest (ranks 81–100)** — do not invert |
| `ic_score` | Composite score used for ranking; **not** expected return |
| `top_factors` | Text like `CF150:+0.265\|CF106:+0.225\|CF132:+0.105` — parse to structured list |
| `status` | `STRONG` / `STABLE` / `WARNING` / `CRITICAL_DECAY` / `DIRECTION_FLIP` / `insufficient_history` |
| Signal `raw_value` | Often NULL in prod — prefer `z_score` |
| Signed IC factors | Some factors have **negative** `rank_ic_mean` (e.g. GTJA129) — include `direction_note` |

Pipeline already uses `COALESCE(ic_prereference_close, close_price)` for corporate-action edge cases. Chat **reads** tables via pure query functions; chat **never** runs `compute_factor_ic` / FactorEngine inside a turn.

##### `get_factor_ic_stock_snapshot` (Phase 1, `requires_ticker=true`)

| | |
|--|--|
| **CLAW contract** | `clawdata.factor_ic_queries.fetch_factor_ic_stock_snapshot(symbol, trading_date=None, eval_horizon=20, top_n_factors=8, include_rank_history=5)` |
| **Chat tool** | `get_factor_ic_stock_snapshot` → `chat_factor_ic.slim_stock_snapshot` |
| **Args** | `{ "ticker"?: string, "as_of"?: "YYYY-MM-DD", "eval_horizon"?: int }` — default horizon **20** only (board is P20) |
| **Hard caps** | ≤ 8 factors; slim ≤ 6 KB; rank history ≤ 10 points |

**Resolution algorithm (must implement exactly):**

```text
1. Normalize ticker = strip().upper()
2. board_as_of = as_of OR MAX(trading_date) FROM factor_stock_rank
3. universe_size = COUNT(*) FROM factor_stock_rank WHERE trading_date = board_as_of
   (expect 100; still return actual count)
4. Lookup rank row (board_as_of, ticker)
5. If row missing:
   a. If board has any rows for board_as_of:
        → coverage = "OUT_OF_UNIVERSE"
        → error = "FACTOR_IC_NOT_IN_UNIVERSE"
   b. Else (empty board / no dates):
        → coverage = "BOARD_UNAVAILABLE"
        → error = "FACTOR_IC_UNAVAILABLE"
   c. Return soft-fail payload (below). Do NOT query invent rank.
      Optional (same call, still soft-fail): attach market_reference
      = top 3 + bottom 3 of board (symbol, rank, quintile, ic_score only)
      labeled peer_universe_reference=true
6. If row present (IN_UNIVERSE):
   a. Parse top_factors; join factor_ic_summary at horizon=eval_horizon
   b. Attach z_score from factor_stock_signal for same as_of/ticker/factors
   c. Drop/flag NaN ic_ir or CRITICAL_DECAY/DIRECTION_FLIP into warnings[]
   d. Optional short rank_history (prior dates for this symbol only)
   e. Return ok=true success payload
```

**Success slim payload (`ok: true`, in VN100):**

```json
{
  "ok": true,
  "coverage": "IN_UNIVERSE",
  "ticker": "HPG",
  "as_of": "2026-07-09",
  "eval_horizon": 20,
  "universe": "VN100",
  "universe_size": 100,
  "rank": 16,
  "quintile": 5,
  "percentile_approx": 85,
  "ic_score": 0.466,
  "rank_history": [{"as_of": "2026-07-08", "rank": 12, "quintile": 5}],
  "top_factors": [
    {
      "factor": "CF150",
      "family": "custom_cf",
      "contribution": 0.237,
      "z_score": 1.46,
      "rank_ic_mean": 0.162,
      "ic_ir": 0.759,
      "status": "STABLE",
      "direction_note": "positive_ic"
    }
  ],
  "freshness": {"age_sessions_est": 0, "stale": false, "computed_at": "…"},
  "warnings": [],
  "interpretation_hints": [
    "Cross-sectional rank within VN100 over ~20 sessions",
    "Not expected return, win probability, or price target",
    "Quintile 5 = strongest fifth; quintile 1 = weakest fifth"
  ]
}
```

**Soft-fail slim payload (`ok: false`, out of VN100 or board gap) — still a valid tool result:**

```json
{
  "ok": false,
  "coverage": "OUT_OF_UNIVERSE",
  "error": "FACTOR_IC_NOT_IN_UNIVERSE",
  "ticker": "AAA",
  "as_of": "2026-07-09",
  "eval_horizon": 20,
  "universe": "VN100",
  "universe_size": 100,
  "rank": null,
  "quintile": null,
  "ic_score": null,
  "top_factors": [],
  "message_key": "factor_ic.not_in_universe",
  "message": "Ticker is outside the Factor IC VN100 board for this as_of; no stock rank/score is available.",
  "peer_universe_reference": {
    "label": "VN100 Factor IC board reference only — not a score for the queried ticker",
    "top": [{"symbol": "DBC", "rank": 1, "quintile": 5, "ic_score": 0.95}],
    "bottom": [{"symbol": "VIC", "rank": 100, "quintile": 1, "ic_score": -1.47}]
  },
  "suggested_pillars": ["get_fundamentals", "get_health_score", "get_ohlcv_summary"],
  "interpretation_hints": [
    "Do not invent rank, quintile, or ic_score for this ticker",
    "Answer using non-IC pillars; state Factor IC coverage gap explicitly"
  ]
}
```

| `error` code | When | Chat turn behavior |
|--------------|------|--------------------|
| `FACTOR_IC_NOT_IN_UNIVERSE` | Board exists; ticker not among the 100 | Soft: continue other tools; lower IC certainty |
| `FACTOR_IC_UNAVAILABLE` | No board date / query failure / flag off | Soft: continue other tools; say IC data unavailable |
| `TICKER_REQUIRED` | Empty ticker | Same as other company tools |
| *(none, `ok:true`)* | In universe | Full IC pillar |

**Never:** recompute factors; assign synthetic rank by industry/cap; map score→“% profit”; treat soft-fail as HTTP 500 for the whole stream.

##### Out-of-VN100 / non-board symbols — product rules (K29)

Most user tickers will hit this path. Requirements:

1. **Always attempt** the snapshot tool on ticker view-intent (do not pre-filter “only VN100” in the router).
2. **Always still run** fundamentals + health + OHLCV for the same ticker when those tools succeed (company CLAW data is **not** limited to VN100).
3. Answer structure when `coverage=OUT_OF_UNIVERSE`:
   - Explicit first-class sentence: mã **không nằm trong bảng Factor IC VN100 (100 mã)** tại `as_of`.
   - Facts from fund/health/price only.
   - Lean allowed under K24 from those pillars; **do not** imply a hidden IC rank.
   - Optional one line: “Bảng Factor IC đang cover VN100; tham chiếu leaders chỉ mang tính market context” if `peer_universe_reference` present.
4. Distinguish **unknown ticker** (`TICKER_NOT_FOUND` from profile/fundamentals) vs **known company outside IC board** (profile OK + IC `NOT_IN_UNIVERSE`).
5. FE may show a subtle chip: `Factor IC: ngoài VN100` — not a hard error toast that blocks chat.
6. Golden tests must include at least one **liquid mid/small name outside the 100** (e.g. historically non-board symbols) plus one board name (VNM/HPG/VIC).

##### `get_factor_ic_market` (Phase 1 lean / Phase 2 full, `requires_ticker=false`)

| | |
|--|--|
| **CLAW contract** | `fetch_factor_ic_market_overview(horizon=20, top_n=10)` composing summary + rank board |
| **Chat tool** | `get_factor_ic_market` |
| **Args** | `{ "eval_horizon"?: int, "as_of"?: date, "top_n"?: int }` |
| **Slim** | Usable factors (STRONG/STABLE) by \|ic_ir\|; caution lists (DECAY/FLIP/WARNING); top/bottom ranks; `as_of`; `universe_size`; hard cap 8 KB |
| **Use** | Market-mode Q&A; “factor nào đang chạy”; optional reference block for out-of-universe stock answers |

**Recommendation rules:**

1. View intent on a ticker **must attempt** stock snapshot + three other pillars.
2. In-universe: explain rank/quintile with `as_of`; flag DECAY/FLIP/NaN in drivers.
3. Out-of-universe / unavailable: **state gap**; answer from other pillars; no invented IC.
4. Cross-pillar contradictions are content, not refuse.
5. IC is never automatic BUY/SELL.
6. AnySearch is additive context for news/catalysts — never a substitute Factor IC rank.

##### `search_web_news` (Phase 1 / Gate A, K30 — intent-gated AnySearch)

| | |
|--|--|
| **Client** | `aiagents.anysearch_client.search_anysearch` (existing) |
| **Chat wrapper** | `chat_search.run_search_web_news` → slim |
| **Requires ticker** | **false** (works market and ticker sessions) |
| **Product quota** | **No free vs premium daily/query split** — both unlimited under product policy |
| **Technical caps** | **Max 1 call/turn**; `max_results` default 8; timeout ~10–12s; fail-open |
| **Enable** | `AI_CHAT_ANYSEARCH_ENABLED` **and** `anysearch_enabled()` (key + `ANYSEARCH_ENABLED`) |

**When to call (server gate — not model whim):**

| Call search | Do **not** call search |
|-------------|------------------------|
| Keywords: tin, news, headline, “có gì mới”, “vừa xảy ra”, search, “tìm tin”, scandal, M&A, phạt, kiện… | Pure PE/PB/ROE/health/OHLCV/IC/rank/quintile questions |
| Catalyst / “vì sao giá tăng/giảm” (with or after OHLCV) | Follow-ups that only re-explain prior tool JSON |
| Explicit web/policy outside CLAW macro pack | Out-of-VN100 IC alone (K29 — do not search to fake IC) |
| Structured gap: events/news intent and CLAW events empty | Numbers-only view intent with no news language |
| View intent **and** message also has news/catalyst language | |

**Query builder:** prefer `"{TICKER} {company_name?} {intent_slice}"` / market topic — not the raw full user essay. Language from chat language code. Prefer news-oriented `content_types` already supported by client.

**Slim payload:**

```json
{
  "ok": true,
  "query": "VNM Vinamilk tin tức",
  "ticker": "VNM",
  "count": 5,
  "results": [
    {"title": "…", "url": "https://…", "source": "…", "published_at": "2026-07-09", "snippet": "…"}
  ],
  "warnings": [],
  "interpretation_hints": [
    "Web/news snippets only — not CLAW official filings",
    "Cite title/date/url; do not invent headlines not listed"
  ]
}
```

Soft-fail: `{ok:false, error:"SEARCH_DISABLED"|"SEARCH_ERROR"|"SEARCH_EMPTY", results:[]}` — turn continues.

**Cache:** optional Redis `chat:anysearch:{sha256(query|lang|tier_bucket)}` short TTL (e.g. 5–15 min) to collapse identical bursts; **not** a product quota.

**Isolation:** do not call `news_cache.prefetch_news_rows_for_run` or analysis AnySearch budget helpers; chat owns gate + slim + metrics `chat_search_*`.

#### Phase 2 tools (expansion)

| Tool name | Source | Notes |
|-----------|--------|-------|
| **`screen_stocks`** | Whitelist wrapper on `fetch_stock_overview` | Filters: exchange, ICB, PE/PB ranges, limit ≤ 50. **Works ticker-less.** |
| **`get_factor_ic_market`** (full) | Factor IC market overview | If only a minimal market slice shipped in Gate A, expand top/bottom lists + decay flags here |
| Screener × Factor IC | Optional join of whitelist screen + rank quintile | Still read-only; no recompute |
| Deeper moneyflow / more macro slices | as available | Still market-level unless CLAW adds issuer series |
| Richer search modes | Optional 2nd query templates | Still max 1/turn unless product revisits |

If a true ticker-level moneyflow query is added to CLAW later, introduce `get_ticker_moneyflow` — do not overload market tools.

#### Explicit non-tools

No `execute_sql`, shell, arbitrary HTTP outside the allowlisted `search_web_news` client, **`run_trading_agents`**, **`create_analysis_run`**, Celery enqueue, graph/node imports, or TradingAgents `news_cache` orchestration. Unbounded multi-step web agents deferred.

### Data flow: grounding guarantees

```mermaid
flowchart LR
  Q[User question] --> O[Orchestrator]
  O --> H[History + last-K tool inject]
  O --> R[Keyword / router structured]
  R --> T[Structured tool handlers]
  T --> C[clawdata / factor_ic]
  C --> PG[(CLAW PostgreSQL)]
  T --> S[Slim JSON]
  O --> G{K30 search gate}
  G -->|yes| AS[search_web_news / AnySearch]
  G -->|no| A
  AS --> S
  S --> O
  O --> A[Answer LLM]
  A --> P[Server footer + safety post-check]
```

### Frontend design

**Replace** `AiChatbotComingSoon` with `AiChatPanel`.

**State machine (rev 5 — ticker optional for chat):**

```text
/ai without ticker (market mode):
  → composer ENABLED (unlike Trading Agents panel, which still needs a symbol)
  → banner: "Market Q&A — enter a symbol for company data" + optional symbol Go control
  → ensure disclaimer
  → resume latest active market session for tenant (ticker IS NULL) or POST create without ticker
  → model picker: DeepSeek V4 Flash for free/guest; Grok 4.5 or GPT-5.5 when premium-entitled

/ai/:ticker (ticker mode):
  → pass ticker={ticker} language={language}
  → ensure disclaimer
  → resume latest active session for (tenant, ticker) or POST create with ticker
  → composer enabled when disclaimer OK
  → company + market tools available
```

**Wire-up:**  
`{panel === 'chatbot' && <AiChatPanel language={language} ticker={ticker || null} />}`

**UI pieces:** header + ticker badge **or** “Market” badge; profile picker rendered only from safe `available_profiles` metadata (one free choice, plus Grok/GPT for entitled users); tool chips; stream via **fetch** (K18); errors 403/429. **No handoff CTA / AnalysisRun deep-link** in the chatbot panel (K3). The frontend never receives `backend_url`, API keys, authorization material, or raw provider model ids.

**Quota display:** `GET /ai/chat/quota/` for chat remaining; never hardcode premium “10/300” in chat—analysis limits from profile fields on capabilities.

**API client:** `frontend/src/lib/api/aiChat.ts` + hooks.

---

## API / Interface Changes

Base: `/api/v1/ai/` via `aiagents.urls`.

### Endpoints

| Method | Path | Purpose |
|--------|------|---------|
| `POST` | `/ai/chat/sessions/` | `{ticker?: string \| null, model_profile_key?, title?, language?}` — omit/null ticker → market session |
| `GET` | `/ai/chat/sessions/` | `?ticker=` list; `?ticker=` empty or `?mode=market` for market sessions |
| `GET` | `/ai/chat/sessions/{id}/` | Detail |
| `GET` | `/ai/chat/sessions/{id}/messages/` | Paginated |
| `POST` | `/ai/chat/sessions/{id}/messages/stream` | Primary SSE turn `{content, language?, model_profile_key?}` |
| `POST` | `/ai/chat/sessions/{id}/messages/` | Non-stream fallback |
| `DELETE` | `/ai/chat/sessions/{id}/` | **Archive** (`status=archived`) |
| `GET` | `/ai/chat/quota/` | Chat daily/monthly/concurrent/global snapshot |

### SSE protocol

Unchanged event types: `meta`, `tool_start`, `tool_end`, `token`, `done`, `error` (+ optional `: ping`).

`done` includes `finish_reason`: `stop` | `timeout` | `cancelled` | `error`.

### Permissions & guest model

- `AllowAny` + `resolve_ai_identity`.
- Ownership: `tenant_key` (+ user when authed)—same as `get_owned_run`.
- Guests: free profiles only; **guest chat limits** (stricter): default daily **15** messages / monthly **100** (settings); concurrent **1**; retention archive after **14 days** (ops job later).
- Logged-in free: env `AI_CHAT_DAILY_MESSAGE_LIMIT_FREE=30` / monthly 300.
- Premium: higher limits; still separate from analysis runs.
- Rate limit: reuse/extend `API_RATE_LIMIT_PER_MINUTE` patterns for chat path; recommend per-IP+tenant Redis bucket on stream endpoint even when session gate off.
- Disclaimer before **message**, not necessarily session create.

### Capabilities extension

```json
{
  "chat": {
    "enabled": false,
    "streaming": "sse",
    "stream_client": "fetch",
    "phases": { "mvp_tools": false, "market_context": false, "factor_ic": false, "anysearch": false, "screener": false },
    "max_structured_tools_per_turn": 4,
    "max_search_per_turn": 1,
    "anysearch_product_unlimited": true,
    "hybrid_default_free": true
  }
}
```

`model_access.available_profiles[]` remains the existing safe display contract (`key`, `name`, `tier`, product feature flags). It must not add `backend_url`, `llm_provider`, `quick_think_llm`, `deep_think_llm`, API-key presence/value, or private config fields. Browser model selection sends only `model_profile_key`; the server resolves the provider configuration again after entitlement validation.

---

## Data Model Changes

### `ChatSession` → `ai_chat_sessions`

| Field | Type | Notes |
|-------|------|-------|
| `id` | UUID PK | |
| `tenant_key` | **Char(64)**, indexed | Same string format as other AI tenant keys (`user:{id}` / `guest:…`), max 64 |
| `user` | FK null | |
| `ticker` | Char(20) **null/blank allowed** | Null/blank = market session (Phase 1); set for company mode |
| `market` | Char(8) default `VN` | |
| `title` | Char(200) blank | |
| `status` | `active` / `archived` | DELETE → archived |
| `model_profile_key` | Char(60) | |
| `model_tier` | Char(20) | |
| `output_language` | Char(8) default `vi` | From create/message `language` |
| `config_snapshot` | JSON | Server-only immutable session configuration; serializers must omit it. Never store API keys or authorization headers in this field. |
| `disclaimer_version` | Char(80) | |
| `created_at` / `updated_at` | datetime | |

### `ChatMessage` → `ai_chat_messages`

| Field | Type | Notes |
|-------|------|-------|
| `id` | UUID PK | |
| `session` | FK | |
| `role` | `user` / `assistant` / `system` | Tool dumps live in `ChatToolCall`, not role=tool rows (inject at runtime) |
| `content` | Text | |
| `status` | `completed` / `streaming` / `failed` / `cancelled` | Concurrent lock uses `streaming` |
| `model_profile_key` | Char(60) blank | |
| `error_code` / `error_message` | | |
| `metadata` | JSON | finish_reason, client_message_id / idempotency_key, safety flags — **never** analysis `run_id` |
| `created_at` / `updated_at` | datetime | |

Index: `(session, created_at)`; partial/filter index on `(tenant via session, status)` as needed for concurrent counts.

### `ChatToolCall` / `ChatUsage`

As before; `result_slim` capped; usage uses chat-only tables with `agent_name` in `{router, answer, tool_loop}`. Do not write to analysis usage tables.

### Migration

`aiagents` **`0004_chat_models.py`** additive. Feature flag off by default.

### Retention

- Guests: shorter archive TTL (14d).
- Logged-in: longer (e.g. 90d) ops policy later.
- Store slim tool JSON (not hashes only) for multi-turn inject and debugging—cap size instead.

---

## Alternatives Considered

### A1 — Always full `build_data_pack` + one LLM call

**Reject as primary** (wasteful). Optional fragment warm from pack cache only.

### A2 — TradingAgents/LangGraph as chat

**Reject.** Handoff only.

### A3 — Separate FastAPI/MCP service

**Reject** for product path; stay in Django `aiagents`.

### A4 — WebSocket-first

**Defer.** SSE + AbortController sufficient.

### A5 — Forced tools only (server intent → tools → single summarize); no native tool protocol

| Pros | Cons |
|------|------|
| Deterministic allowlist; works without free-tier function-calling; fewer empty tool_call failures | Two LLM calls when router needed; less flexible than native multi-step |

**Accept as MVP default for free tier (and premium until probed).** This is the hybrid path, elevated to first-class architecture—not a fallback afterthought.

### A6 — Warm from `pack_cache` / `build_data_pack` fragments

| Pros | Cons |
|------|------|
| Hits latency targets; reuses analysis cache keys `pack_cache_key(ticker, date, tier)` | Pack may be stale vs live tool; not all chat tools are in pack (events, health) |

**Accept as optimization:** tools may read cache for profile/OHLCV/fundamentals when fresh; health/events always live or own short TTL. Never replace tool interface with “stuff whole pack into system prompt” every turn (that’s A1).

---

## Security & Privacy Considerations

### Threat model

| Threat | Severity | Mitigation |
|--------|----------|------------|
| SQL injection via LLM | **Critical** | No SQL tools |
| Cross-tenant read | **High** | tenant_key ownership |
| Prompt injection | **High** | Allowlisted tools; strip traces |
| Investment-advice liability | **High** | Shared disclaimer acceptance; **always-on research footer**; grounded-view rules (K24); hard-refuse guarantees / suitability / execution; no brokerage tools; eval for ungrounded buy/sell |
| Guest/chat cost DoS | **High** | Strict guest quotas; concurrent=1; global inflight; rate limit stream; CHAT_BUSY |
| Worker starvation | **Critical** | Dedicated chat workers or global cap (K6/K16) |
| Data exfil bulk dumps | **Medium** | Slim + caps |
| Stream auth mistakes | **High** | fetch+Bearer+cookies; ban bare EventSource |
| Guest session fixation | **Medium** | Session save on resolve; short guest retention |
| API key / backend URL disclosure | **Critical** | Server-only env/profile resolution; explicit serializer/SSE allowlists; recursive event redaction; regression tests |
| Prompt/tool trace disclosure | **High** | Persist slim results only; omit private prompt/config fields; generic provider errors |
| Analysis artifact exposure | **High** | Do not publicly alias `/media/aiagents/`; authenticated APIs return approved report fields only |

### Auth & tenancy

- Guests free-only; tighter numeric limits than logged-in free.
- Premium: entitlement + verified email as today.
- Language: **request `language`** → user.preferred_language → `vi`.

### Secret and infrastructure boundary (blocking)

1. The frontend may receive only same-origin `/api/v1` (or public `VITE_API_BASE_URL`). Provider URLs and keys remain in server env/database configuration and are never embedded in Vite variables or bundles.
2. Capabilities/profile responses expose safe display metadata only. Raw provider model ids are treated as internal routing details even when their marketing names are public.
3. Session/message serializers omit `config_snapshot`, prompts, provider responses, internal exception strings, cache keys, local paths, and artifact directories.
4. SSE event data is constructed per event type from an allowlist. Never forward an arbitrary provider chunk, model trace, exception `repr`, tool args containing credentials, or stored JSON payload directly.
5. Structured logs redact exact sensitive keys (`api_key`, `authorization`, `backend_url`, `client_secret`, `password`, `secret_key`, access/refresh/id tokens). Redaction must preserve benign fields such as `title_key`.
6. Production nginx must not expose `backend/media/aiagents/` or chat artifacts. Django serves media only in development; deploy configuration must be tested separately.
7. CI includes a built-frontend scan and API contract tests proving representative secrets/URLs/model ids are absent. Any key that has appeared in tracked history must be rotated; replacing the example is not sufficient remediation.

---

## Observability

### Logging (ship with PR4/PR5; Gate C names in `chat_metrics.py`)

`chat.turn.start|end|error`, `chat.tool.exec`, `chat.inflight.busy`, `chat.llm.empty_content`, `chat.search.error`. Log tenant/run/session identifiers in bounded form, tool name/status/latency, and safe model profile key; never log prompts, full tool payloads, provider URLs, auth headers, API keys, or raw provider responses. Rollout/ops: `docs/AI_CHAT_ROLLOUT.md`.

### Metrics

- `chat_turns_total{tier,status}`
- `chat_turn_latency_ms`
- `chat_tool_latency_ms{tool}`
- `chat_tokens_total`
- `chat_quota_rejections_total`
- `chat_busy_total`
- **`chat_llm_empty_content_total{model}`** (free-tier failure mode—required with first LLM integration)

### Alerting

5xx on stream; p95 latency; empty content >10%; chat busy rate >20% of starts.

---

## Rollout Plan

### Feature flags / settings

```env
AI_CHAT_ENABLED=false
AI_CHAT_STREAMING=sse
AI_CHAT_MAX_TOOLS_PER_TURN=4
# Structured tools only; search is extra via AI_CHAT_ANYSEARCH_MAX_PER_TURN (K30)
AI_CHAT_HISTORY_MESSAGES=12
AI_CHAT_TOOL_INJECT_K=3
AI_CHAT_FREE_HYBRID_ROUTER=true
AI_CHAT_PREMIUM_NATIVE_TOOLS=false
AI_CHAT_FACTOR_IC_ENABLED=true
AI_CHAT_ANYSEARCH_ENABLED=true
# Product: no free/premium chat search quota split (K30). Infra still uses ANYSEARCH_* key/enable.
# ANYSEARCH_ENABLED is required. ANYSEARCH_API_KEY is optional for anonymous
# local/dev search; production should provide a server-side key for higher limits.
AI_CHAT_ANYSEARCH_MAX_PER_TURN=1
AI_CHAT_ANYSEARCH_MAX_RESULTS=8
AI_CHAT_ANYSEARCH_TIMEOUT_SEC=12
AI_CHAT_ANYSEARCH_CACHE_TTL_SEC=600
AI_CHAT_MAX_CONTENT_CHARS=2000
AI_CHAT_TURN_SOFT_TIMEOUT_SEC_FREE=45
AI_CHAT_TURN_SOFT_TIMEOUT_SEC_PREMIUM=240
AI_CHAT_GLOBAL_INFLIGHT=2
AI_CHAT_CONCURRENT_FREE=1
AI_CHAT_CONCURRENT_PREMIUM=2
AI_CHAT_DAILY_MESSAGE_LIMIT_FREE=30
AI_CHAT_MONTHLY_MESSAGE_LIMIT_FREE=300
AI_CHAT_DAILY_MESSAGE_LIMIT_GUEST=15
AI_CHAT_MONTHLY_MESSAGE_LIMIT_GUEST=100
AI_CHAT_DAILY_MESSAGE_LIMIT_PREMIUM=200
AI_CHAT_MONTHLY_MESSAGE_LIMIT_PREMIUM=3000
# Reuse AI_LLM_BACKEND_URL / profile backend_url and API keys — no separate chat LLM host required
```

### Phases

| Phase | Scope | Ship criteria |
|-------|--------|---------------|
| **0** | Models, flags, capabilities, FE shell for **both** market and ticker modes | No LLM required |
| **1 MVP** | Company/market/Factor IC tools + **intent-gated `search_web_news` (AnySearch)**, hybrid, SSE, quotas, R1 inflight, **dual gunicorn Option A**, usage+empty-content, **safe model picker**, ticker-less + ticker sessions | Dogfood: in-VN100 + out-of-VN100 IC paths; **news question → 1 search**; pure PE → **0 search**; free≡premium search rights; never invent rank/headlines; load/isolation tests |
| **2** | `screen_stocks` + full Factor IC market/ranking + deeper market slices | Screener whitelist; Factor IC market grounding |
| **3** | Eval, richer safety, citations, observability, staged rollout | CI golden set incl. Factor IC interpretation + conflict cases |

### Release gates and dependency DAG

```text
Gate A — Production-ready foundation (Phase 0–1)
  models/flags → chat schema/services → CLAW Factor IC snapshot query
  → chat tools (company/market/Factor IC + gated AnySearch) → orchestrator
  → REST/SSE → dual gunicorn/nginx isolation → frontend → load/security/dogfood gate

Gate B — Discovery expansion (Phase 2)
  Gate A → allowlisted screener + get_factor_ic_market expansion
  → deeper market slices → latency/grounding gate

Gate C — Product hardening (Phase 3)
  Gates A+B → multilingual golden eval (incl. Factor IC + K24 views)
  → injection/safety suite → dashboards/alerts → staged rollout and rollback drill
```

There is **no Gate for TradingAgents handoff**. Gate B may ship after Gate A independently; Gate C is the final product ship gate for this chatbot scope.

**Cross-product blocking checks for every gate:** existing TradingAgents analysis tests remain green; a chat stream **never** enqueues Celery or takes analysis Redis locks; chat uses only `chat:*` keys and chat DB tables; disabling chat does not change TradingAgents behavior; chat tools import only stable CLAW/pure helpers (K25)—never graph/runtime/`create_analysis_run`.

### Rollback

`AI_CHAT_ENABLED=false`; keep tables.

---

## Performance targets (quantified)

| Metric | Free | Premium |
|--------|------|---------|
| TTFB stream (warm, buffering off) | ≤ 5s | ≤ 3s |
| Short answer (1 tool, keyword path) | ≤ 12s p95 | ≤ 8s p95 |
| 3 tools | ≤ 25s p95 | ≤ 15s p95 |
| Per-tenant concurrent streams | 1 | 2 |
| Global in-flight | ≤ `AI_CHAT_GLOBAL_INFLIGHT` | same |

---

## Deferred decisions (non-blocking for Phase 0–4)

1. **WebSocket later:** adopt only if production evidence shows AbortController + SSE cannot meet cancellation/backchannel needs.
2. **CLAW label localization:** prefer explicit `label_en` when present for English; otherwise retain the canonical Vietnamese label and do not ask the model to translate identifiers.
3. **Native tool mode:** remains off per profile until the exact model/version passes the probe matrix; hybrid is a complete production path, not a temporary failure state.
4. **R2 fallback:** Redis is required in production. PostgreSQL advisory fallback may ship for resilience only after its race tests pass; lack of R2 does not block release when fail-closed `CHAT_BUSY` behavior is implemented.

---

## Risks

| Risk | Severity | Mitigation |
|------|----------|------------|
| Sync SSE starves 3 API workers | **Critical** | Dedicated chat workers + global inflight + CHAT_BUSY (K6/K16) |
| Nginx buffers SSE | **High** | `proxy_buffering off` + `X-Accel-Buffering: no` |
| Free models no native tools / invent numbers | **High** | Hybrid forced tools; keyword shortcuts; grounding rules |
| Free empty content / reasoning-only stream | **High** | Extract both fields; fallback; metrics |
| Multi-turn loses tool facts | **High** | Last-K tool inject (K17) |
| Market moneyflow misread as ticker flow | **High** | Rename tool + prompt + FE copy |
| Guest cost abuse | **High** | Guest quotas + rate limits |
| Health tool latency | **Medium** | Slim; short cache; budget |
| Scope creep | **Medium** | Phase gates |
| Chat vs TA decision confusion | **Medium** | Separate panels; **no handoff** between products; copy: chat = interactive grounded Q&A/views; TA = multi-agent deep report |
| Ungrounded buy/sell from weak free models | **High** | Hybrid forced tools incl. Factor IC; grounding rules; post-check when zero evidence; golden eval (K24/K26) |
| Misread Factor IC as expected return | **High** | K28 interpretation hints in payload + system prompt + golden negatives |
| Factor IC stale / non-VN100 silent fill | **High** | K29 soft-fail payload; never invent score; golden out-of-universe path |
| User thinks chat “broken” on non-VN100 | **Medium** | Explicit coverage copy + continue other pillars; FE chip not hard-block |
| Chat vs periodic `compute_factor_ic` load | **Medium** | Chat is read-only on materialized tables; no in-request recompute |
| Search every turn / spam AnySearch | **High** | K30 intent gate + max 1/turn + hard negatives for pure metrics |
| Invented news / uncited headlines | **High** | Cite only search slim rows; empty/error → say so; golden negatives |
| Search used to fake Factor IC | **High** | Gate forbids OUT_OF_UNIVERSE→search substitution; tests |
| AnySearch latency blows p95 | **Medium** | Timeout fail-open; cache; do not block structured path start |

---

## Testing strategy

1. **Unit:** schemas, slim (health via builder), quota math, **tenant-wide concurrent race (two sessions)**, footer strings, hard-refuse classes (guarantee/suitability/execution), date window mapping to `get_ai_ohlcv(start,end)`.
2. **PR3 tools:** **mock-first for CI** (no VPS tunnel required); optional integration mark for tunnel.
3. **PR4:** hybrid golden fixtures; **K24/K26/K29/K30 cases**: “nên mua VNM?” → four structured + **0 search** unless news language; “tin mới VNM?” → **1 search** (+ optional company tools); pure “PE VNM?” → **0 search**; out-of-VN100 IC soft-fail without search-as-IC; bare “guaranteed 50% return” → hard refuse; moneyflow “buy volume” → **not** refused.
4. **PR5:** SSE event order; disconnect → `cancelled`; CHAT_BUSY; headers present.
5. **Security contracts:** capabilities/session/message/SSE serializers omit backend URLs, raw provider ids, keys, config snapshots, prompts, traces and paths; redaction preserves benign `title_key`; production media route is absent; built bundle contains no representative secrets.
6. **Isolation contracts:** import-boundary test (`chat_*` ↛ TradingAgents graph/runtime/services.create_analysis_run); distinct Redis `chat:*` namespaces; chat **never** enqueues Celery; existing TradingAgents suite stays green; Factor IC tools only call pure `factor_ic_queries` (no FactorEngine in request path).
7. **FE:** market mode + ticker mode; free DeepSeek + entitled Grok/GPT; fetch headers; AbortController; TICKER_REQUIRED; Factor IC chip for in-universe vs **ngoài VN100** (non-blocking); **no** handoff CTA.
8. **Gate C:** golden Q&A numeric bands + Factor IC interpretation negatives, multilingual safety/injection cases, staged rollout and rollback drill.

---

## PR Plan

### PR0 — Feature flag + capabilities stub + FE shell (market + ticker)

- **Title:** `feat(ai-chat): flag, capabilities.chat, FE market and ticker shells`
- **Files:** `settings.py` keys; `AiCapabilitiesView` additive `chat`; `AiToolsPage` pass `ticker`; `AiChatPanel` shells (no stream yet); i18n
- **Depends on:** none
- **Description:** Phase 0; `enabled:false`. **Chat on `/ai` is not blocked**—show market-mode shell + symbol helper. Ticker mode when `/ai/:ticker`. Picker renders the one free DeepSeek profile plus entitled Grok/GPT safe metadata; add negative contract tests proving provider URL/model ids/config are absent.

### PR1 — Chat data model & migrations

- **Title:** `feat(aiagents): ChatSession/Message/ToolCall/Usage models`
- **Files:** `models.py`, `0004_*.py`, admin
- **Depends on:** none (parallel PR0)
- **Description:** `tenant_key` Char(64); **`ticker` nullable** for market sessions; archive + streaming status.

### PR2 — Chat services, ownership, quotas, concurrent locks

- **Title:** `feat(aiagents): chat session services, quotas, in-flight locks`
- **Files:** `chat_services.py`, `chat_quotas.py`, settings, unit tests
- **Depends on:** PR1
- **Description:** Daily/monthly/guest limits; **R1 Redis turn counter** (`INCR` admit / `DECR` only in `finally`; no post-setup DECR); optional R2 advisory+DB fallback; global inflight; setup DB txn commits before LLM. All keys use `chat:*`; no analysis lock/cache names are reused. **Blocking race tests:** two sessions, same tenant, limit 1 → one 429; assert no tenant DECR until finalize.

### PR3 — Phase-1 tools (company + market + Factor IC + AnySearch gate; mock-first CI)

- **Title:** `feat(aiagents): Phase-1 chat tools (CLAW, Factor IC, gated AnySearch)`
- **Files:** `chat_tools.py`, `chat_factor_ic.py`, `chat_search.py`, `clawdata/factor_ic_queries.py` (`fetch_factor_ic_stock_snapshot`), slim helpers, tests with **mocks** of `ai_services` / health / market / Factor IC / `search_anysearch`
- **Depends on:** PR1
- **Description:** Company/market/Factor IC tools + **`search_web_news`** wrapper; K28/K29 IC contracts; **K30** intent gate helpers + query builder + slim (no free/premium search quota); unit tests: in/out VN100, search on/off by intent, fail-open. K25: CLAW + `anysearch_client` only — no `news_cache`/graph.

### PR4 — LLM client + hybrid orchestrator + safety + empty-content metrics

- **Title:** `feat(aiagents): chat orchestrator (hybrid default free) + httpx client`
- **Files:** `chat_llm.py`, `chat_orchestrator.py`, `chat_safety.py`, usage writes, logging counters
- **Depends on:** PR2, PR3
- **Description:** Structured tools first; **K30 search gate after structured** (max 1); view intent forces IC+3 pillars; last-K inject; K24 footers; system prompt covers IC + news cite rules; golden tests for search gate matrix; empty-content retry (K21); tool-calling probe checklist.

### PR5 — Chat REST + SSE stream API

- **Title:** `feat(aiagents): chat REST and SSE stream endpoints`
- **Files:** `chat_views.py`, serializers, urls, lifecycle tests
- **Depends on:** PR4
- **Description:** Stream lifecycle; headers; disconnect handling; capabilities enabled path; per-event allowlists and generic provider errors. Serializer/SSE tests prove private config, provider URLs, raw model ids, secrets, prompts and local artifact paths cannot escape.

### PR5b — Deploy isolation: dual gunicorn Option A (required for prod)

- **Title:** `ops(ai-chat): dual gunicorn chat workers + nginx non-buffering`
- **Files:** `deploy/direct/nginx.tradingweb.conf`, `infra/nginx/nginx.prod.conf`, `tradingweb-chat.service` (new), `.env.*.example`, deploy scripts
- **Depends on:** PR5 (or parallel once path known)
- **Description:** **K22 final:** production ships Option A only. Entire `/api/v1/ai/chat/` → chat upstream; `proxy_buffering off`. Option B not primary. Verify `/media/aiagents/` is not public, chat load does not starve main API/Celery, and gate `AI_CHAT_ENABLED=true` on these checks.

### PR6 — Frontend streaming panel

- **Title:** `feat(frontend): AiChatPanel streaming (market + ticker) with fetch auth`
- **Files:** `AiChatPanel`, `aiChat.ts`, hooks, i18n; quota from API
- **Depends on:** PR5
- **Description:** Market mode on `/ai` + ticker mode on `/ai/:ticker`; DeepSeek free choice and entitled Grok/GPT choices from safe capabilities metadata; fetch+Bearer+credentials; no EventSource; TICKER_REQUIRED UX; non-blocking Factor IC coverage chip (`VN100` / `ngoài VN100` / unavailable) when tool metadata present.

### PR7 — Chat cost rollups & admin (light)

- **Title:** `feat(aiagents): chat usage admin rollups`
- **Files:** costing helpers, admin
- **Depends on:** PR5
- **Description:** Extend aggregates; heavy empty-content metrics already in PR4.

### PR8 — Phase 2 screener + Factor IC market expansion

- **Title:** `feat(aiagents): screen_stocks and Factor IC market chat tools`
- **Files:** `chat_tools.py`, `chat_factor_ic.py`, `factor_ic_queries` market overview helper, prompts, tests
- **Depends on:** PR5
- **Description:** Whitelist screener; full **`get_factor_ic_market`**; optional screener×quintile join; market tools already in Phase 1—do not re-add. No fake ticker moneyflow; no AnalysisRun.

### PR9 — Gate C eval, safety, observability, rollout

- **Title:** `test(aiagents): chat golden eval and safety regressions`
- **Files:** eval fixtures, CI optional, runbooks/alerts
- **Depends on:** PR6+
- **Description:** Numeric bands; Factor IC negatives; **K29** out-of-VN100; **K30** search gate matrix (news→1 search, PE→0 search, no invent headlines); injection; hard-refuse; K24 grounded views; isolation suite; staged rollout. Closes Gate C / full standalone chatbot ship scope.

---

## Appendix A — Profiles vs marketing UI

| UI marketing copy | Backend reality |
|-------------------|-----------------|
| DeepSeek V4 Flash | Sole active free profile `free-1`; quick/deep use the same model id |
| ChatGPT 5.5, Grok 4.5 | Separate premium picker profiles; selected Grok uses Grok for quick/deep, selected GPT uses GPT for quick/deep |
| Premium “10 runs/day, 300/month” analysis | Seed often **20/300**; chat UI must use API numbers; fix analysis copy in separate PR |
| Chat limits | From `/ai/chat/quota/` + settings—not analysis run limits |

Chat model picker is built from safe `available_profiles` metadata (K21). Free/guest sees DeepSeek V4 Flash; premium sees DeepSeek plus entitled Grok/GPT choices. The server resolves the selected profile and retries only that model; no provider URL or raw model id is sent to the browser.

## Appendix B — System prompt skeleton

```text
You are TRADINGWEB's VN equities research assistant.
Use tool results and the provided prior tool evidence for all factual claims.
If data is missing, say so — do not invent PE, prices, events, Factor IC ranks, or other numbers.

When the user asks for a view (buy / sell / hold / wait, "nên mua không", etc.):
- Prefer tools first. For a ticker view, call Factor IC snapshot + fundamentals + health + OHLCV.
- If Factor IC returns coverage OUT_OF_UNIVERSE or NOT_IN_UNIVERSE: say the ticker is outside the
  VN100 Factor IC board for that as_of; do NOT invent rank/quintile/ic_score; answer from the other
  pillars and state lower certainty without IC. Do not treat web search as a substitute IC rank.
- If Factor IC is IN_UNIVERSE: cite rank, quintile (5=strongest fifth, 1=weakest), as_of, and
  quality warnings on drivers (CRITICAL_DECAY / DIRECTION_FLIP).
- If search_web_news results are present: you may cite only those titles/dates/urls/snippets.
  If search is empty or errored, say news is unavailable — never invent headlines.
- Separate clearly: CLAW/Factor numbers vs web/news context.
- Answer with: (1) key facts with period/as-of, (2) reasoning across pillars, (3) directional lean
  proportional to evidence, (4) risks / conflicts / coverage gaps.
- Factor IC P20 is cross-sectional within VN100 (~100 names, ~20 sessions) — not expected return,
  win probability, or price target. Never treat composite IC score as automatic BUY/SELL.
- Peer universe reference lists (top/bottom VN100) are market context only, never a score for the
  queried out-of-board ticker.
- Do not give a directional lean with zero tool evidence.
- Do not guarantee returns, claim certainty, or give personal financial-planning / suitability advice.
- You are not a broker and cannot place orders. You do not start TradingAgents analysis runs.

Respond in {language_name}. Be concise.
When citing numbers, include period/as-of from the tool payload.
```

## Appendix C — Health slim example (matches `build_health_score_response` fields)

```json
{
  "available": true,
  "industry": {
    "id": "3573",
    "name": "Thực phẩm",
    "name_en": "Food Products"
  },
  "current": {
    "year": 2025,
    "period": 4,
    "health_score": 3.8,
    "pillars": {
      "profitability": 4.1,
      "growth": 3.2,
      "leverage": 4.0,
      "efficiency": 3.9,
      "valuation": 3.5
    }
  },
  "previous": {
    "year": 2025,
    "period": 3,
    "health_score": 3.6
  },
  "delta_vs_previous": 0.2,
  "industry_rank": { "rank": 12, "total": 40 }
}
```

## Appendix D — AnySearch call matrix (K30)

| User intent (examples) | Structured tools | Search? | Notes |
|------------------------|------------------|---------|--------|
| “PE VNM bao nhiêu?” | fundamentals | **No** | Pure metric |
| “Nên mua HPG không?” | IC+fund+health+OHLCV | **No** (default) | Add search only if also news/catalyst language |
| “Nên mua HPG không? Có tin gì mới?” | IC+fund+health+OHLCV | **Yes (1)** | View + news |
| “Tin mới về VNM” | optional profile/events | **Yes (1)** | News-first |
| “Vì sao giá tăng hôm nay?” | OHLCV (+fund) | **Yes (1)** | Catalyst |
| “Mã AAA (ngoài VN100) nên mua?” | IC soft-fail + fund+health+OHLCV | **No** unless news asked | Do not search to fake IC |
| “Thuế / nghị định mới ảnh hưởng CK?” | market_context if any | **Yes (1)** | Outside CLAW pack |
| Follow-up “giải thích lại số PE” | last-K inject only | **No** | |

Free and premium: **same matrix** — no tier column.

## Appendix E — Factor IC coverage matrix & answer expectations

| Scenario | Snapshot tool | Other pillars | Answer must |
|----------|---------------|---------------|-------------|
| Ticker in VN100 board (e.g. HPG, VNM, VIC) | `ok:true`, `coverage:IN_UNIVERSE` | fund/health/OHLCV | Cite rank/quintile/as_of; flag DECAY/FLIP drivers; IC is one pillar |
| Ticker listed but **not** in 100 (most mid/small caps) | `ok:false`, `FACTOR_IC_NOT_IN_UNIVERSE` | fund/health/OHLCV if CLAW has data | State ngoài VN100 Factor IC; **no invented rank**; lean only from non-IC facts |
| Ticker unknown to CLAW company data | IC out-of-universe **and** profile/fund `TICKER_NOT_FOUND` | may all fail | Say data missing; no recommendation |
| Board empty / pipeline down | `FACTOR_IC_UNAVAILABLE` | fund/health/OHLCV | Say IC unavailable; continue non-IC |
| Market-mode “factor nào mạnh?” | N/A stock tool | `get_factor_ic_market` | Board-level only; no single-name fake score |

**User-facing copy seeds (i18n keys):**

| Key | vi (seed) |
|-----|-----------|
| `factor_ic.not_in_universe` | Mã này không nằm trong bảng Factor IC VN100 (100 mã) tại ngày dữ liệu {as_of}. Không có rank/điểm IC cho mã; phân tích dựa trên dữ liệu cơ bản/sức khỏe/giá. |
| `factor_ic.unavailable` | Dữ liệu Factor IC tạm thời không sẵn sàng. |
| `factor_ic.in_universe_chip` | Factor IC · VN100 |
| `factor_ic.out_universe_chip` | Factor IC · ngoài VN100 |

**Percentile helper (in-universe only):** `percentile_approx = round(100 * (universe_size - rank + 1) / universe_size)` with rank 1 → ~100th percentile strength within board — document in slim payload; never compute for out-of-universe.

Note (health slim, Appendix C): full health API also has `pillar_details` (metric lists)—**omitted in chat slim**.

## Appendix F — Example tool JSON Schema (registry)

```json
{
  "name": "get_ohlcv_summary",
  "parameters": {
    "type": "object",
    "properties": {
      "ticker": { "type": "string", "pattern": "^[A-Z0-9]{1,10}$" },
      "lookback_days": { "type": "integer", "minimum": 5, "maximum": 260 },
      "end_date": { "type": "string", "format": "date" }
    },
    "additionalProperties": false
  }
}
```

## Appendix G — Production enable checklist

1. Migrations applied; `AI_CHAT_ENABLED=true` only after PR5b.
2. Nginx chat location: `proxy_buffering off`, timeouts 120s.
3. Dual gunicorn **Option A** verified (prod path): all `/api/v1/ai/chat/*` on chat upstream; concurrent streams must not block `/api/v1/stocks/overview/`.
4. Redis up if used for inflight/rate limit.
5. Capabilities show chat enabled; FE ship matches.
6. Guest limits confirmed; disclaimer version shared.
7. Capabilities, chat REST, SSE and built frontend pass secret/URL/raw-model-id negative scans.
8. `/media/aiagents/` and internal chat artifacts are not public through nginx.
9. TradingAgents regression suite passes; concurrent chat load does not consume Celery slots or analysis Redis locks.
10. Factor IC in/out-of-VN100 paths and K30 AnySearch gate matrix pass; no AnalysisRun handoff in chat.
11. `ANYSEARCH_ENABLED` + API key live if `AI_CHAT_ANYSEARCH_ENABLED=true`; search fail-open verified.

---


## Appendix H — Framework & stack comparison (chat orchestration)

Survey for **AI TOOLS Chatbot** (CLAW-grounded tools, gated AnySearch, Free/Premium LLMs, Django/`aiagents`, SSE).  
**Does not replace** Key Decisions K1–K30; this appendix records options for implementers and future re-eval.

### F.1 What problem each stack solves

| Layer | Problem | Must stay in TRADINGWEB (any stack) |
|-------|---------|--------------------------------------|
| Data truth | Numbers from CLAW | `clawdata` queries / `ai_services` / health builders — **never** LLM-generated SQL |
| Governance | Tenant, Free/Premium, disclaimer, quotas | `identity`, `entitlements`, `quotas`, disclaimer |
| Transport | Stream tokens to React | Django SSE + nginx + dual gunicorn (K22) |
| Batch deep research | Multi-agent report | Vendored **TradingAgents** (separate from chat) |

Agent frameworks only help with **LLM tool loop / orchestration**. They do **not** replace CLAW or `aiagents` governance.

### F.2 Master comparison table

| Framework / approach | What it is | Core capabilities | Strengths | Weaknesses for TRADINGWEB chat | Recommendation |
|----------------------|------------|-------------------|-----------|--------------------------------|----------------|
| **Custom hybrid loop** (`httpx` / OpenAI-compatible client + tool registry) | In-house orchestrator (design default) | Manual messages; tool JSON schema; keyword/router for free tier; force-tool path; re-inject last-K tools; usage write | Full control of quota, hybrid free models, tenant locks, SSE lifecycle; minimal deps; matches Free-tier probe reality | You own retry, schema, guardrails, tests | **Primary — use for Phase 1 MVP** |
| **OpenAI Agents SDK** ([docs](https://openai.github.io/openai-agents-python/)) | Open-source Python/JS agent runtime (evolved from Swarm) | Agent + instructions; **function tools** (auto schema); multi-step tool loop; handoffs; guardrails; tracing; Responses/Chat Completions; some multi-provider | Less boilerplate for native tool-calling agents; handoff multi-agent if needed later | Assumes model can pick tools; free-tier tool-calling unproven; extra dependency; does not implement CLAW/quota/SSE | **Optional later for Premium** if native tools probe green; not MVP default |
| **OpenAI API tools only** (no Agents SDK) | Protocol: `tools` / `tool_calls` on Chat Completions or Responses | One-shot or self-written multi-round function calling | Standard, portable, thin | You still write the loop (≈ custom) | Use as **protocol** under custom or Agents SDK — not a full stack alone |
| **PydanticAI** | Typed Python agents (Pydantic team) | Typed tools/deps; structured I/O; DI; async | Strong validation for tool args/results; good DX | Still needs free-tier hybrid; another framework; team ramp | **Candidate Phase 2+** if type-safe tools outweigh custom cost |
| **LangGraph** | Stateful graph agents (LangChain Inc.) | Nodes/edges; checkpoint; multi-step; HITL | Excellent for long workflows | Already overlap with **TradingAgents** graph role; heavy for short Q&A chat | **Do not use for chat**; keep for batch TradingAgents path only |
| **LangChain** | Broad LLM app toolkit | Chains, tools, retrievers, memory abstractions | Fast prototypes, large ecosystem | Abstraction noise; harder ops/debug for controlled financial tools | Prototyping only; avoid as chat production core |
| **LlamaIndex** | Data/RAG + agents | Indexes, retrieval, query engines, agents | Best when RAG over docs is primary | CLAW is structured DB tools, not docs-first | Use **only** if later FAQ/policy RAG; not for OHLCV/fundamentals |
| **CrewAI** | Role-based multi-agent crews | Agents, tasks, crews, sequential/hierarchical | Multi-specialist demos | Overkill for single-user Q&A; cost/latency | **Avoid** for chat |
| **Semantic Kernel** / **AutoGen** / **Google ADK** | Enterprise/multi-agent kits | Planners, multi-agent dialog, cloud glue | Strong in .NET/Azure or research multi-agent | Stack mismatch with Django+CLAW focus | **Out of scope** unless platform strategy changes |
| **smolagents** | Code-first agents (HF) | LLM writes/runs Python | Flexible code tools | Dangerous near DB; hard to sandbox | **Avoid** |
| **Haystack** | NLP/RAG pipelines | Pipelines, retrievers, generators | Document QA pipelines | Not a CLAW tool registry | Optional doc search only |
| **LiteLLM** | Multi-provider LLM proxy | Unified OpenAI-compatible API, routing, fallback | One client for Free+Premium providers | Not an agent framework | **Optional gateway** in front of models |
| **MCP (Model Context Protocol)** | Tool server protocol | Standard tool discovery/call across clients | Future multi-client tools | Extra surface; not needed for one web panel | **Defer**; wrap CLAW tools only if external clients appear |
| **Django SSE / StreamingHttpResponse** | Server→client stream | Chunked HTTP, SSE events | Fits one-way chat tokens; simpler than WS | WSGI worker hold; needs isolation | **Required transport** (with dual gunicorn) |
| **Django Channels + WebSocket** | Bidirectional realtime | WS, groups, abort easier | Better cancel/backchannel | Ops heavier; not required for MVP | Later if SSE abort UX insufficient |
| **Vercel AI SDK / assistant-ui (FE)** | React chat + stream helpers | `useChat`, UI primitives | Faster FE stream UX | Backend still Django; coupling | Optional FE acceleration; not backend choice |
| **TradingAgents (vendored)** | Multi-agent financial graph | Analysts, debate, manager, trader; Celery | Deep research job already integrated | Minutes-scale; wrong for interactive chat | **Keep for TRADING AGENTS panel only** — **no** chat handoff (K3) |

### F.3 Capability matrix (chat-relevant)

| Capability | Custom hybrid | OpenAI Agents SDK | PydanticAI | LangGraph | LlamaIndex | CrewAI |
|------------|:-------------:|:-----------------:|:----------:|:---------:|:----------:|:------:|
| Whitelist tools over CLAW | Yes | Yes | Yes | Yes | Partial | Partial |
| Hybrid free tier (router / force tools) | Easy | Harder | Medium | Medium | Medium | Poor |
| Native multi-round tool loop | DIY | Built-in | Built-in | Built-in | Built-in | Built-in |
| Typed tool args | DIY / Pydantic | Yes | Strong | DIY | DIY | DIY |
| Multi-agent handoff | DIY | Built-in | Limited | Strong | Limited | Strong |
| Checkpoints / long graph | No | Limited | Limited | Strong | Limited | Limited |
| Built-in RAG | No | No | No | Via LC | Strong | No |
| Django/tenant/quota fit | Native | External | External | External | External | External |
| Dependency weight | Low | Medium | Medium | High | High | Med–High |
| Overlap with TradingAgents | None | Low | Low | **High** | Low | Medium |

### F.4 Stack packages (recommended compositions)

| Package | Composition | When |
|---------|-------------|------|
| **A — Thin custom (recommended MVP)** | Custom hybrid orchestrator + OpenAI-compatible `tools` protocol + `clawdata` tools + Django SSE + Redis R1 concurrent + React `fetch` stream | Phase 0–1 ship; free-tier hybrid; max control |
| **B — Typed agents** | PydanticAI (or Agents SDK) for tool loop + same CLAW tools + same governance/SSE | After free models prove native tools **or** Premium-only agent path |
| **C — Graph-heavy chat** | LangGraph chat + tools | **Not recommended**; duplicates TradingAgents complexity for Q&A |
| **D — RAG-first** | LlamaIndex/Haystack + vectors | Only for policy/docs FAQ; **never** as sole price/fundamentals path |

### F.5 Recommendation summary (why)

1. **Use custom hybrid (Package A) for chatbot MVP**
   - Free models: tool-calling not validated (`FREE_TIER_LLM_BACKEND_ANALYSIS.md`).
   - Need forced tools, last-K inject, tenant Redis R1, SSE lifecycle, chat quotas separate from analysis.
   - Aligns with K1, K7, K16–K17, K22.

2. **Use OpenAI Agents SDK only if**
   - Premium (or free after probe) reliably returns valid `tool_calls`.
   - Want built-in handoffs/guardrails/tracing without writing the loop.
   - Still wrap CLAW as function tools; still keep Django governance outside the SDK.

3. **Do not use LangGraph/CrewAI for the CHATBOT panel**
   - TradingAgents already owns multi-agent batch research.
   - Chat needs seconds-scale Q&A, not multi-minute graphs.

4. **Do not use text-to-SQL or smolagents code-exec**
   - Security and CLAW schema risk; FinAI-style parameterized tools are the right pattern.

5. **Optional later**
   - **LiteLLM**: multi-provider routing.
   - **LlamaIndex/RAG**: policy/help docs.
   - **MCP**: external tool consumers.
   - **Channels/WebSocket**: if SSE product limits appear.

6. **TradingAgents remains**
   - TRADING AGENTS panel only — **not** the chat engine and **not** linked from chat tools (K2–K3).

### F.6 Decision guide (one-liner)

| If you need… | Prefer… |
|--------------|---------|
| Ship Phase 1 with free hybrid + CLAW tools | **Custom hybrid** |
| Less loop code + strong native tools (Premium) | **OpenAI Agents SDK** or **PydanticAI** |
| Deep multi-step research report | **TradingAgents** (existing) |
| Doc/FAQ semantic search | **LlamaIndex** / RAG (add-on) |
| Multi-provider model failover | **LiteLLM** (gateway) |
| Bidirectional realtime beyond SSE | **Channels** (later) |

### F.7 OpenAI Agents SDK — what it uses (detail)

| Piece | Role |
|-------|------|
| Package | `openai-agents` (Python) / Agents SDK for JS |
| Under the hood | Calls **Responses API** (default for OpenAI) and/or **Chat Completions** with **function/tool calling** |
| Not a hosted product | Not ChatGPT UI; not a managed multi-tenant “Agents cloud” for your Django app |
| You still provide | Python tools (e.g. CLAW wrappers), model/provider config, app auth/quota/DB |
| Evolution | Production successor of experimental **Swarm** (handoffs + tools loop) |

Agents SDK = orchestration library; CLAW tools + `aiagents` governance remain TRADINGWEB-owned.

---


## References

- `ARCHITECTURE.md`
- `TRADINGAGENTS_INTEGRATION_CONTEXT.md`
- `docs/FREE_TIER_LLM_BACKEND_ANALYSIS.md` (§7 SSE, §9 extract; **no tool-calling coverage**)
- `backend/aiagents/models.py`, `services.py`, `identity.py`, `entitlements.py`, `quotas.py`, `costing.py`, `data_pack.py`, `pack_cache.py`, `serializers.py` (`AnalysisCreateSerializer` defaults)
- `backend/clawdata/ai_services.py`, `health_scoring.py` (`build_health_score_response`), `queries.py`
- `deploy/direct/tradingweb-backend.service`, `deploy/direct/nginx.tradingweb.conf`, `.env.prod.example` (`GUNICORN_WORKERS=3`)
- `frontend/src/pages/AiToolsPage.tsx`, `AiChatbotComingSoon.tsx`, `CompanyAiAnalysisSection.tsx`
- `frontend/src/lib/api/aiAnalysis.ts`
