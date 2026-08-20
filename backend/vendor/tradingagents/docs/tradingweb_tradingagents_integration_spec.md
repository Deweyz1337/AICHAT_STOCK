# TradingWeb x TradingAgents Integration Spec

Date: 2026-07-07
Status: Draft for review
Owner: TradingWeb / TradingAgents integration

## 1. Purpose

This spec defines the production boundary between TradingWeb and TradingAgents so TradingWeb customers can request AI-assisted stock analysis without blocking web requests, leaking user state, mixing market-data vendors, or producing untraceable LLM costs.

The production target is Vietnam-listed equities backed by the CLAW/PostgreSQL data source. US equities, crypto, and international instruments are out of scope for this integration.

## 2. Goals

- Run each customer analysis as a background job, never inside a synchronous Django request.
- Persist every analysis request, progress event, result, failure, and cost attribution in PostgreSQL.
- Use CLAW as the source of truth for VN market data, fundamentals, statements, verified price snapshots, and realized-return calculations.
- Isolate tenants/users across Celery workers, LangGraph checkpoints, memory, result files, logs, and LLM usage records.
- Provide a small stable API contract for React: create analysis, poll status, fetch result, list history.
- Keep the first full customer release operationally simple: Celery + Redis + PostgreSQL + polling.
- Use PostgreSQL-backed usage and pricing records from the first integration phase so every customer-facing run has model, latency, token, and cost attribution without paid observability services.
- Develop locally, then deploy TradingWeb through GitHub Actions to the direct VPS at `ubuntu@23.142.84.61`; production PostgreSQL lives on the VPS and remains the source of truth.
- TradingWeb vendors the integration-specific TradingAgents package under `backend/vendor/tradingagents`. GitHub Actions deploys that folder as part of the TradingWeb repository; production must not depend on a separate `/opt/tradingagents` checkout.
- Leave room for production upgrades: PostgresSaver, SSE, RAG, and more VN-specific agents.

## 3. Non-Goals

- No automatic order execution.
- No personal financial advice, suitability analysis, or regulated investment recommendation.
- No Dify/Flowise/n8n UI layer for the first full customer release.
- No MCP server for CLAW in the first full customer release.
- No WebSocket requirement for progress updates.
- No direct customer access to raw TradingAgents filesystem artifacts.
- No US equities, crypto, or international-market fallback behavior.
- No implicit yfinance, FRED, or Polymarket fallback for VN customer runs.

## 4. Architecture Decision

Use TradingWeb as the customer-facing product and orchestration layer:

- TradingWeb Django REST API authenticates users, validates quota, creates `analysis_runs`, and dispatches Celery jobs.
- Celery workers run TradingAgents in prefork worker processes.
- Redis is the Celery broker.
- PostgreSQL stores application state, result summaries, progress events, usage/cost records, memory records, and optional LangGraph checkpoints.
- GitHub Actions deploys the TradingWeb repo, including `backend/vendor/tradingagents`, to `/opt/tradingweb` on the VPS over SSH, then runs the direct VPS deploy script. Production secrets stay in `/etc/tradingweb/backend.env` on the VPS, not in the GitHub workflow.
- React polls TradingWeb APIs every 3-5 seconds until the run reaches a terminal state.

Required first-release stack:

| Concern | First Release Choice | Later Upgrade |
|---|---|---|
| Background execution | Celery prefork + Redis | Dedicated AI queue, autoscaling workers |
| Progress delivery | Polling | SSE via `django-eventstream` |
| Persistence | TradingWeb PostgreSQL app tables | Add PostgresSaver for resumable LangGraph checkpointing |
| Data source | Custom `claw` vendor adapter with VN news, financials, events, indicators, and market rules | Add deeper RAG/regulatory filings and source-quality scoring |
| Observability | Structured DB logs + usage rows + internal LLM callback records + model pricing table | Admin dashboards, anomaly alerts, and optional offline eval workflows |
| UI | Native TradingWeb React page | Same UI with richer history/comparison |

## 5. System Boundary

TradingWeb owns:

- Authentication, tenant/user authorization, plan limits, billing eligibility.
- API request validation and result access control.
- Persistent `analysis_runs`, `analysis_events`, `analysis_results`, and usage records.
- VN news ingestion, source normalization, relevance scoring, stale-date filtering, and `AnalysisNewsItem` persistence.
- A stable `clawdata.ai_services` boundary for AI-facing CLAW queries. Vendored TradingAgents must call this boundary instead of reaching into many CLAW query modules directly.
- Customer UX, disclaimers, and history views.

TradingAgents owns:

- Agent graph orchestration.
- Analyst/research/trader/risk/portfolio prompts and logic.
- Dataflow vendor routing.
- LLM client selection and callbacks.
- Signal processing and rendering prefetched TradingWeb news rows into analyst tool output.

The integration layer owns:

- Converting a TradingWeb `analysis_run_id` into a fully isolated TradingAgents config.
- Providing CLAW-backed vendor implementations.
- Injecting `vn_news.prefetched_rows` from TradingWeb into the vendored TradingAgents runtime.
- Emitting progress events.
- Capturing final state, final decision, reports, usage, and errors into TradingWeb tables.
- Enforcing the vendor boundary contract: no separate `.env`, no direct news fetching, no direct customer result writes inside `backend/vendor/tradingagents`, and no default result output under the package directory.

## 6. Key Assumptions and Required Coverage

- TradingWeb uses Django REST Framework, PostgreSQL, Redis, and React/Vite.
- Celery workers run in the same deploy environment as TradingWeb and can import TradingWeb settings and CLAW query helpers. If this is not true, the CLAW adapter must use a read-only PostgreSQL connection instead of Django ORM/query imports.
- Local development may read VPS data through a tunnel, but schema migrations for new TradingWeb-owned tables must be applied to production only by the controlled deploy path after a database backup.
- The production database role used for normal web/API/worker runtime must be able to write TradingWeb-owned app tables such as `ai_analysis_runs`, `ai_analysis_usage`, `ai_analysis_news_items`, and memory tables, while retaining read-only access to canonical CLAW market schemas. A pure `claw_readonly` role is not sufficient for this integration.
- The migration role used by GitHub Actions/VPS deploy must be allowed to create and alter Django app tables. If the runtime role is intentionally lower-privilege, deploy must temporarily use a separate migrator role for `manage.py migrate`.
- `TRADINGAGENTS_PACKAGE_PATH` is optional and defaults to the vendored package path inside TradingWeb. If set in production, it must point to `/opt/tradingweb/backend/vendor/tradingagents`; local Windows paths and separate `/opt/tradingagents` checkouts must never be used in production env files.
- Redis must be installed or otherwise reachable on the VPS before enabling the AI queue. The deploy path must restart both `tradingweb-backend` and the AI Celery worker after code or dependency changes.
- CLAW data is authoritative for VN OHLCV, company identity, fundamentals, financial statements, and corporate events.
- VN news is part of the required integration scope. The first complete customer release must provide a TradingWeb-owned VN news ingestion module that combines CLAW corporate events, available CLAW news-like data, and adapted Vietnamese RSS source code from `C:\Users\WE\PyCharmMiscProject\news_bot\` into `backend/aiagents/news_sources.py` with source URLs, dates, language/region filters, caching, and stale-date guards. Existing international TradingAgents vendors must not be used as implicit fallback for VN customer runs.
- VN macro and market-context inputs are part of the required integration scope. They may come from CLAW macro tables, TradingWeb market snapshot/money-flow endpoints, or explicitly configured VN-focused sources, but the adapter must label every source and must not fabricate missing macro values.
- VN technical indicators are part of the required integration scope and must be calculated from CLAW OHLCV with the same indicator names exposed by the current TradingAgents `get_indicators` tool.
- VN financial-statement enrichment is part of the required integration scope. The adapter must render KQKD, CDKT, LCTT, and CSTC data where CLAW has them, including schema type, frequency, fiscal period, units, and scale.
- VN market rules are part of the required integration scope. Agent prompts must know settlement, exchange-specific price limits, trading sessions, ATO/ATC mechanics, currency, and foreign-room constraints.
- User-facing result language is chosen per user. TradingWeb stores `preferred_language` as `vi`, `en`, `cn`, or `tw`; the integration must map these codes to TradingAgents prompt language names before setting `output_language`.
- Customer-facing analysis accepts VN equities only.
- Multi-user correctness must be proven by tests that run two different TradingAgents configs in the same Python process and assert no ticker, language, news, vendor, result path, or tenant state leaks from the first run into the second.
- VN customer runs must be protected by tests that fail if yfinance, FRED, Polymarket, Google Finance, or default international TradingAgents vendors are called in VN mode.

## 7. Domain Model

### 7.1 AnalysisRun

One row per customer-triggered analysis.

Required fields:

| Field | Type | Notes |
|---|---|---|
| `id` | UUID | Primary key. Also used as the idempotency key. |
| `tenant_id` | UUID | Required for multi-tenant isolation. |
| `user_id` | UUID | Owner of the run. |
| `ticker` | varchar(20) | Normalized uppercase symbol, e.g. `VNM`. |
| `market` | varchar(20) | Must be `VN`. |
| `analysis_date` | date | Date used by the agent; must not be in the future relative to configured market calendar. |
| `status` | varchar(30) | See status enum below. |
| `celery_task_id` | varchar(255) | Set after dispatch. |
| `selected_analysts` | jsonb | Example: `["market","news","fundamentals"]`. |
| `output_language` | varchar(40) | Effective TradingAgents language name, mapped from user preference. |
| `config_snapshot` | jsonb | Sanitized effective config without secrets. |
| `market_rules_snapshot` | jsonb | VN market rules injected into the run prompt. |
| `error_code` | varchar(80) | Set on failure. |
| `error_message` | text | Safe user-facing failure text. |
| `created_at` | timestamptz | Server time. |
| `started_at` | timestamptz | Set by worker. |
| `finished_at` | timestamptz | Set on terminal state. |

Status enum:

- `queued`
- `running`
- `completed`
- `failed`
- `cancelled`
- `expired`

### 7.2 AnalysisEvent

Append-only progress stream for polling and audit.

| Field | Type | Notes |
|---|---|---|
| `id` | bigserial | Primary key. |
| `analysis_run_id` | UUID | FK to `analysis_runs`. |
| `event_type` | varchar(60) | Stage identifier. |
| `message` | text | Short user-facing UI message in the user's selected language when available. |
| `percent` | integer | 0-100, best effort. |
| `metadata` | jsonb | Non-secret debug data. |
| `created_at` | timestamptz | Event time. |

Event types:

- `queued`
- `worker_started`
- `config_prepared`
- `market_data_loading`
- `market_analysis`
- `fundamental_analysis`
- `news_analysis`
- `research_debate`
- `risk_debate`
- `portfolio_decision`
- `persisting_result`
- `completed`
- `failed`

### 7.3 AnalysisResult

One row per completed run.

| Field | Type | Notes |
|---|---|---|
| `analysis_run_id` | UUID | Primary key and FK. |
| `final_decision` | text | Raw final decision from TradingAgents. |
| `decision_label` | varchar(30) | Parsed label, e.g. `BUY`, `HOLD`, `SELL`, `NO_DATA`. |
| `confidence` | numeric | Optional parsed value if available; null otherwise. |
| `summary_markdown` | text | Customer-facing summary. |
| `full_report_markdown` | text | Full report assembled from final state. |
| `report_sections` | jsonb | Structured report sections for UI comparison and export. |
| `final_state` | jsonb | Sanitized final graph state. |
| `data_sources` | jsonb | Vendors and query ranges actually used. |
| `created_at` | timestamptz | Result persistence time. |

### 7.4 AnalysisUsage

Tracks LLM usage and cost attribution.

| Field | Type | Notes |
|---|---|---|
| `id` | bigserial | Primary key. |
| `analysis_run_id` | UUID | FK. |
| `provider` | varchar(40) | `openai`, `anthropic`, `google`, etc. |
| `model` | varchar(120) | Effective model id. |
| `agent_name` | varchar(80) | Analyst/debater/manager when known. |
| `input_tokens` | integer | Null if provider did not report. |
| `output_tokens` | integer | Null if provider did not report. |
| `cost_usd` | numeric | Estimated or exact. |
| `source` | varchar(30) | `provider`, `callback`, `estimated`, `manual`. |
| `pricing_snapshot` | jsonb | Provider/model pricing used for this calculation. |
| `raw_usage_payload` | jsonb | Sanitized provider callback payload used for audit/debug. Must not contain API keys, prompts, or response text. |
| `created_at` | timestamptz | Usage capture time. |

### 7.5 LlmModelPrice

Stores model pricing controlled by TradingWeb. This table is the source of truth for usage cost calculation.

| Field | Type | Notes |
|---|---|---|
| `id` | bigserial | Primary key. |
| `provider` | varchar(40) | `openai`, `anthropic`, `google`, etc. |
| `model` | varchar(120) | Effective model id. |
| `input_usd_per_1m_tokens` | numeric | Prompt/input pricing. |
| `output_usd_per_1m_tokens` | numeric | Completion/output pricing. |
| `effective_from` | date | First date this price applies. |
| `effective_to` | date nullable | Last date this price applies. Null means still current. |
| `currency` | varchar(8) | Default `USD`. |
| `source_note` | varchar(255) | Operator note or source URL/date for the price row. |
| `is_active` | boolean | Active price row used by default. |
| `created_at` | timestamptz | Insert time. |

Unique constraint:

```sql
unique(provider, model, effective_from)
```

### 7.6 AnalysisNewsItem

Persists the exact news rows supplied to a customer analysis run. This makes news attribution, stale-date checks, and customer-facing source audits database-backed instead of prompt-only.

| Field | Type | Notes |
|---|---|---|
| `id` | bigserial | Primary key. |
| `analysis_run_id` | UUID | FK. |
| `ticker` | varchar(20) | VN ticker for the run. |
| `title` | varchar(500) | Normalized news title. |
| `source_name` | varchar(160) | Example: `CafeF`, `VietStock`, `VnExpress`, `CLAW`. |
| `url` | varchar(1000) | Required for web/news rows; may be empty only for structured CLAW corporate events. |
| `published_at` | timestamptz | Parsed publish time when available. |
| `language` | varchar(16) | `vi` by default. |
| `summary` | text | RSS description or source-provided summary. |
| `matched_terms` | jsonb | Ticker/company aliases that made the article relevant. |
| `relevance_score` | numeric | Deterministic relevance score from `0.0` to `1.0`. |
| `source_quality` | varchar(40) | `claw_event`, `primary`, `financial_media`, or `aggregator`. |
| `is_stale` | boolean | True when outside the configured lookback window and retained only for audit/debug. |
| `stale_reason` | varchar(255) | Reason a row is stale or empty when `is_stale=True`. |
| `raw_payload` | jsonb | Raw normalized source row, including aliases and relevance evidence. |
| `created_at` | timestamptz | Insert time. |

### 7.7 AgentMemoryEntry

Replaces the markdown memory log for customer-facing runs.

| Field | Type | Notes |
|---|---|---|
| `id` | bigserial | Primary key. |
| `tenant_id` | UUID | Tenant isolation. |
| `user_id` | UUID | User-specific memory by default. |
| `ticker` | varchar(20) | Symbol. |
| `trade_date` | date | Analysis date. |
| `rating` | varchar(30) | Parsed decision rating. |
| `decision` | text | Final decision text. |
| `status` | varchar(20) | `pending` or `resolved`. |
| `raw_return` | numeric | Realized return when available. |
| `alpha_return` | numeric | Return vs configured benchmark. |
| `holding_days` | integer | Realized holding period. |
| `reflection` | text | Generated reflection. |
| `created_at` | timestamptz | Insert time. |
| `resolved_at` | timestamptz | Resolution time. |

Unique constraint:

```sql
UNIQUE (tenant_id, user_id, ticker, trade_date)
```

## 8. API Contract

All endpoints require authentication. Every read must verify `tenant_id` and `user_id` ownership unless the requester has an admin role.

### 8.1 Create Analysis

`POST /api/v1/ai/analyses/`

Request:

```json
{
  "ticker": "VNM",
  "market": "VN",
  "analysis_date": "2026-07-07",
  "analysts": ["market", "news", "fundamentals"],
  "depth": "standard"
}
```

Response `202 Accepted`:

```json
{
  "analysis_run_id": "7a8a1e5a-8a4d-46f1-b13a-1d55a512f3c8",
  "task_id": "celery-task-id",
  "status": "queued",
  "poll_url": "/api/v1/ai/analyses/7a8a1e5a-8a4d-46f1-b13a-1d55a512f3c8/"
}
```

Validation rules:

- `ticker` must be uppercase-normalized and pass a safe symbol regex: `^[A-Z0-9._-]{1,20}$`.
- `market` must be `VN`; any other market returns `INVALID_MARKET`.
- `analysis_date` must be a valid date and must not be after the latest allowed market date.
- User must have accepted the investment-disclaimer version currently active.
- User quota must be available before dispatch.

### 8.2 Get Analysis Status

`GET /api/v1/ai/analyses/{analysis_run_id}/`

Response while running:

```json
{
  "analysis_run_id": "7a8a1e5a-8a4d-46f1-b13a-1d55a512f3c8",
  "ticker": "VNM",
  "market": "VN",
  "analysis_date": "2026-07-07",
  "status": "running",
  "progress": {
    "event_type": "fundamental_analysis",
    "message": "Đang phân tích báo cáo tài chính",
    "percent": 45
  },
  "created_at": "2026-07-07T07:40:00Z",
  "started_at": "2026-07-07T07:40:05Z",
  "finished_at": null
}
```

Response when completed:

```json
{
  "analysis_run_id": "7a8a1e5a-8a4d-46f1-b13a-1d55a512f3c8",
  "status": "completed",
  "result_url": "/api/v1/ai/analyses/7a8a1e5a-8a4d-46f1-b13a-1d55a512f3c8/result/"
}
```

### 8.3 Get Result

`GET /api/v1/ai/analyses/{analysis_run_id}/result/`

Response:

```json
{
  "analysis_run_id": "7a8a1e5a-8a4d-46f1-b13a-1d55a512f3c8",
  "ticker": "VNM",
  "decision_label": "HOLD",
  "summary_markdown": "VNM đang ở trạng thái quan sát. Dữ liệu CLAW cho thấy xu hướng giá và nền tảng cơ bản chưa đủ tạo tín hiệu mua mới.",
  "full_report_markdown": "# Phân tích VNM\n\nBáo cáo đầy đủ gồm phân tích thị trường, cơ bản, tin tức, tranh luận bull/bear, rủi ro và quyết định cuối cùng.",
  "data_sources": {
    "core_stock_apis": "claw",
    "technical_indicators": "claw",
    "fundamental_data": "claw",
    "news_data": "claw_events_and_vn_rss"
  },
  "usage": {
    "estimated_cost_usd": 0.42,
    "models": ["gpt-5.4-mini", "gpt-5.5"]
  }
}
```

### 8.4 List History

`GET /api/v1/ai/analyses/?ticker=VNM&status=completed`

Returns a paginated list of the current user's runs.

### 8.5 Compare History

`GET /api/v1/ai/analyses/compare/?ticker=VNM&limit=5`

Returns the latest completed runs for the ticker with normalized report sections, final decisions, model/cost metadata, data-source metadata, and deltas that the frontend can render side by side.

Required comparison fields:

- `analysis_run_id`
- `analysis_date`
- `decision_label`
- `summary_markdown`
- `report_sections`
- `estimated_cost_usd`
- `models`
- `data_sources`
- `created_at`

## 9. Celery Task Contract

Task signature:

```python
run_tradingagents_analysis(analysis_run_id: str) -> dict
```

The task receives only `analysis_run_id`. It must load all user, tenant, ticker, plan, and config context from PostgreSQL. This prevents forged task arguments from bypassing API validation.

Required Celery behavior:

- Use a dedicated queue: `ai_analysis`.
- Use prefork pool.
- Use `acks_late=True` and `task_reject_on_worker_lost=True`.
- Use `worker_prefetch_multiplier=1` for long-running LLM jobs.
- Use a soft time limit and a hard time limit. Initial recommendation: soft 12 minutes, hard 15 minutes.
- Use `max_tasks_per_child` to limit memory growth from repeated LLM/graph runs.
- Task must be idempotent because late acknowledgements can redeliver work.

Idempotency rules:

- If `analysis_runs.status = completed`, return existing result metadata.
- If `analysis_runs.status = failed` and the retry is explicit, create a new run instead of mutating the old terminal run.
- Worker must acquire a row-level lock on `analysis_runs.id` before changing `queued -> running`.
- A duplicate worker that cannot acquire the transition must stop without running LLM calls.

## 10. TradingAgents Runtime Config

Every Celery task must build a fresh config from `DEFAULT_CONFIG` and never reuse mutated global config from a previous task.

Required effective config for VN full-scope customer runs:

```python
{
    "market": "VN",
    "data_vendors": {
        "core_stock_apis": "claw",
        "technical_indicators": "claw",
        "fundamental_data": "claw",
        "news_data": "claw",
        "macro_data": "claw",
        "prediction_markets": "claw"
    },
    "tool_vendors": {
        "get_verified_market_snapshot": "claw"
    },
    "output_language": "{mapped_user_language_name}",
    "output_language_source": "{user.preferred_language}",
    "market_rules": {
        "settlement_cycle": "T+2",
        "currency": "VND",
        "price_limits": {
            "HOSE": 7.0,
            "HNX": 10.0,
            "UPCOM": 15.0
        },
        "trading_sessions": [
            "09:00-11:30",
            "13:00-14:45",
            "14:45-15:00 ATC"
        ],
        "opening_auction": "ATO on HOSE for eligible instruments",
        "closing_auction": "ATC",
        "foreign_ownership_limit_required": True
    },
    "vn_financials": {
        "currency": "VND",
        "default_unit": "million VND",
        "use_claw_ratios_without_rederiving": True,
        "required_statement_types": ["KQKD", "CDKT", "LCTT", "CSTC"]
    },
    "vn_news": {
        "required": True,
        "sources": ["claw_corporate_events", "claw_news_if_available", "vietnamese_web_news"],
        "language": "vi",
        "region": "VN",
        "max_age_days": 14,
        "require_source_url": True,
        "prefetched_rows": [
            {
                "title": "Example attributed article title",
                "summary": "Short normalized summary",
                "url": "https://example.vn/article",
                "source": "CafeF",
                "published_at": "2026-07-07T02:00:00+00:00",
                "language": "vi",
                "matched_terms": ["VNM", "Vinamilk"],
                "relevance_score": 0.82,
                "source_quality": "financial_media",
                "is_stale": False,
                "stale_reason": ""
            }
        ]
    },
    "checkpoint_enabled": False,
    "benchmark_ticker": "VNINDEX",
    "results_dir": "/data/tradingagents/runs/{analysis_run_id}/results",
    "data_cache_dir": "/data/tradingagents/runs/{analysis_run_id}/cache",
    "memory_backend": "postgres",
    "analysis_run_id": "{analysis_run_id}",
    "tenant_key": "user:{user_id}",
    "tenant_id": "{tenant_id}",
    "user_id": "{user_id}"
}
```

Runtime config rules:

- `reset_config()` must replace nested dictionaries, not merge stale nested values from an earlier task.
- `results_dir` and `data_cache_dir` must be outside `backend/vendor/tradingagents`; production uses `/var/lib/tradingweb/aiagents/{analysis_run_id}/...`.
- `analysis_run_id`, `tenant_key`, `ticker`, `analysis_date`, `output_language`, and `vn_news.prefetched_rows` are required per-run values.
- The vendored package must not read a separate `.env` or infer the current user, tenant, language, date, or news source.

Initial deployment may keep `checkpoint_enabled=False` to reduce migration risk, but this does not reduce required data coverage. When PostgresSaver is enabled, thread id must include `analysis_run_id`:

```text
analysis:{analysis_run_id}:sig:{run_signature_hash}
```

Language mapping:

```python
TRADINGWEB_TO_TRADINGAGENTS_LANGUAGE = {
    "vi": "Vietnamese",
    "en": "English",
    "cn": "Simplified Chinese",
    "tw": "Traditional Chinese",
}
```

The integration must not pass raw TradingWeb language codes directly to TradingAgents prompts. The comment in `default_config.py` that says internal debate stays in English is not the current implementation contract; current agents append `get_language_instruction()` to analysts, researchers, debaters, managers, trader, and portfolio manager. If English-only internal debate is desired later, it must be implemented as a separate `internal_reasoning_language` feature.

## 11. CLAW Data Adapter Contract

The CLAW adapter must provide two layers:

1. TradingWeb-owned `backend/clawdata/ai_services.py` functions that adapt existing CLAW query modules into a stable AI-facing contract.
2. Vendored TradingAgents structured/tool-rendering functions that call `clawdata.ai_services`, not many lower-level CLAW modules directly.

### 11.1 Structured Functions

Required structured functions:

```python
get_ai_ohlcv(symbol: str, start_date: str, end_date: str) -> list[dict]
get_ai_company_profile(symbol: str) -> dict
get_ai_fundamentals(symbol: str, curr_date: str) -> dict
get_ai_financial_statements(symbol: str, statement_type: str, frequency: str, curr_date: str) -> list[dict]
get_ai_corporate_events(symbol: str, curr_date: str, lookback_days: int) -> list[dict]
get_ai_money_flow(symbol: str, curr_date: str, lookback_days: int) -> dict
get_ai_market_context(curr_date: str) -> dict
get_ai_benchmark(symbol: str, benchmark_code: str, start_date: str, end_date: str) -> list[dict]
```

OHLCV DataFrame must contain:

```text
Date, Open, High, Low, Close, Volume
```

Rules:

- `Date` must be timezone-normalized to date-level values.
- Rows after the requested analysis date must be excluded.
- If no usable data exists, raise `NoMarketDataError`.
- If data is stale beyond the configured VN market tolerance, raise `NoMarketDataError`.
- Adapter must never fabricate missing values.
- Financial statements must preserve CLAW-provided units, labels, statement schema, frequency, year, period, and field codes.
- CLAW-provided P/E, P/B, ROE, ROA, margins, and growth ratios must not be re-derived unless the report explicitly labels the derivation and formula.
- News rows must include `title`, `published_at`, `source`, `url`, `language`, `summary`, `matched_terms`, `relevance_score`, `source_quality`, `is_stale`, and `stale_reason` when available.
- News rows must be filtered to Vietnamese/VN-focused sources unless an operator explicitly configures an additional source.

### 11.2 Tool Rendering Functions

Register these functions in `VENDOR_METHODS`:

```python
get_claw_stock_data(symbol, start_date, end_date) -> str
get_claw_indicators(symbol, indicator, curr_date, look_back_days=30) -> str
get_claw_fundamentals(ticker, curr_date) -> str
get_claw_balance_sheet(ticker, freq="quarterly", curr_date=None) -> str
get_claw_cashflow(ticker, freq="quarterly", curr_date=None) -> str
get_claw_income_statement(ticker, freq="quarterly", curr_date=None) -> str
get_claw_insider_transactions(ticker, curr_date) -> str
get_claw_news(ticker, curr_date) -> str
get_claw_global_news(curr_date) -> str
get_claw_macro_indicators(indicator, curr_date) -> str
get_claw_prediction_markets(curr_date) -> str
```

Rendered output must be Markdown and must include:

- Symbol and company name when available.
- Data source: `CLAW`.
- Date range or fiscal periods used.
- A clear `NO_DATA_AVAILABLE` message when data is absent.
- Units for financial numbers.
- Statement type and frequency.
- Financial currency, unit, and scale, especially VND and million/billion VND.
- P/E and P/B methodology from CLAW when available.
- VN market-rule reminder when rendering market, risk, or final-decision context.
- News source URLs and publish dates.
- For unavailable prediction-market data, return an explicit `DATA_UNAVAILABLE` sentinel that tells the agent prediction markets are outside VN equities scope. VN news must not be treated as out of scope.

### 11.3 VN News and Market Context

The news adapter is required. It must combine these sources in order:

1. CLAW corporate events and dividend/events feeds.
2. CLAW news-like tables if available.
3. TradingWeb-owned adapted Vietnamese RSS sources in `backend/aiagents/news_sources.py`, ported from `C:\Users\WE\PyCharmMiscProject\news_bot\`: VnExpress business RSS, CafeF stock/business/macro RSS, and VietStock stock/business/macro RSS.
4. Optional Google News RSS/search with `hl=vi`, `gl=VN`, VN ticker/company query terms, URL attribution, date parsing, caching, and stale-date guards when the dedicated Vietnamese RSS sources do not return enough attributed rows.

The `news_bot` repository is a source-code donor, not a runtime service dependency. Port these parts into TradingWeb, not into a separate deployed service:

- `config.py` category/feed registry for `stock_market`, `business`, `macro`, `banking`, `real_estate`, `insider`, and `ipo_listing`, ported into `backend/aiagents/news_sources.py`.
- `sources/vnexpress.py`, `sources/cafef.py`, `sources/vietstock.py`, and the request/header/date-parsing patterns, ported into `backend/aiagents/news_sources.py`.
- Pure filtering concepts from `services/filters.py`: keyword allowlist, blacklist, URL blacklist, time filter, and cross-source title deduplication, implemented in `backend/aiagents/news_normalization.py` before rows are saved.
- Event-clustering ideas from `services/event_clusterer.py` for market-context grouping, after ticker relevance has already been established.
- `services/article_extractor.py` only as an optional full-text enrichment path. It must not block the main analysis if extraction fails.

Do not reuse these parts directly in TradingWeb customer runs:

- `services/ai_client.py`, `services/summarizer.py`, and `services/event_scorer.py` as-is, because they are Gemini/Chinese-digest oriented and bypass TradingWeb database usage/cost accounting.
- `storage/db.py`, because TradingWeb persists news cache/audit rows in PostgreSQL via `AnalysisNewsItem`.
- `services/telegram_sender.py`, YouTube modules, Flask/Cloud Run entrypoints, and scheduler code, because customer analysis is invoked by TradingWeb/Celery.
- `news_bot` `.env`, handoff, and cloud operation files, because they include deployment-specific secrets/settings and must not become application dependencies.

Rules:

- Do not use yfinance news for VN customer runs.
- Do not use generic global news unless it is explicitly labeled as market context.
- Do not import `news_bot` directly at runtime; port the relevant source/feed/filter code into TradingWeb modules with explicit settings.
- Do not let the vendored TradingAgents package fetch external RSS/news on its own. It must render the exact `vn_news.prefetched_rows` supplied by TradingWeb.
- If only corporate events exist, render them as event-driven news and state that external news coverage was unavailable.
- Persist the exact normalized rows used by each run into `AnalysisNewsItem`; the prompt, report, and UI source list must come from the same row set.
- The `news` analyst remains part of the default analyst set.
- The agent prompt must explicitly say not to infer unreported news or invent catalysts.

Module split:

- `backend/aiagents/news_sources.py`: fetch raw attributed source rows from CLAW events/news-like tables and Vietnamese RSS/search sources.
- `backend/aiagents/news_normalization.py`: clean text, parse dates, score relevance, set `source_quality`, detect stale rows, and deduplicate.
- `backend/aiagents/news_cache.py`: persist and serialize the exact `AnalysisNewsItem` rows used by a run.
- `backend/vendor/tradingagents/tradingagents/dataflows/vn_news_adapter.py`: render already-prefetched rows only.

### 11.4 VN Financial Data Enrichment

The financial adapter is required. It must render:

- KQKD income statement.
- CDKT balance sheet.
- LCTT cash-flow statement when CLAW has verified rows.
- CSTC ratios.
- Fundamental summary and sector/industry comparison from existing CLAW fundamental endpoints.

Rules:

- Every rendered table must show currency and unit.
- All VN financial values must be labeled as VND unless CLAW explicitly labels another unit.
- Common CLAW units such as `million VND` and `billion VND` must be preserved in report text.
- Fiscal year, quarter, frequency, report schema, field label, field code, and source table must be included in machine-readable metadata or markdown footnotes.
- Agents must use CLAW-provided P/E and P/B methodology and must not recalculate them from raw market cap/book value unless explicitly requested.

### 11.5 VN Market Rules Prompting

Every VN run must inject a market-rules context into analyst, trader, risk, and manager prompts:

```text
You are analyzing Vietnam-listed equities.
- Settlement is T+2 for listed equities.
- Daily price limits are generally +/-7% on HOSE, +/-10% on HNX, and +/-15% on UPCoM.
- Opening and closing auctions use ATO/ATC mechanisms where applicable.
- Prices and financial statements are in VND unless explicitly labeled otherwise.
- Foreign ownership limits and remaining foreign room can affect whether foreign investors can buy.
- Do not recommend strategies that require same-day round trips in newly purchased shares.
- Do not describe a next-day move beyond the applicable exchange price limit unless discussing multi-day risk.
```

### 11.6 Required Non-Router Fixes

The current TradingAgents code has deterministic paths that bypass `VENDOR_METHODS`. These must be made vendor-aware before customer release:

- Verified market snapshot must use CLAW OHLCV for VN symbols.
- Instrument identity must use CLAW company metadata for VN symbols.
- Realized return and alpha calculation must use CLAW OHLCV and VN benchmark for VN symbols.
- Benchmark resolution must support VNINDEX or another configured VN benchmark.

## 12. Checkpoint, Memory, and Result Persistence

### Required Persistence

- LangGraph checkpointing may be disabled for the first deployment, but this is an operational choice only and must not reduce data coverage.
- Persist final result in TradingWeb `analysis_results`.
- Persist progress in `analysis_events`.
- Persist memory in `agent_memory_entries`.
- Keep filesystem `results_dir` and `data_cache_dir` under a per-run directory as a temporary implementation detail.
- Create a pending `agent_memory_entries` row for every completed run.
- Resolve pending memory entries with a scheduled job after the configured holding period has elapsed.
- Realized return and alpha calculation for memory resolution must use CLAW OHLCV and the configured VN benchmark.
- Resolution must update `raw_return`, `alpha_return`, `holding_days`, `reflection`, `status`, and `resolved_at`.

### Checkpoint Upgrade

- Use `langgraph-checkpoint-postgres`.
- Use a dedicated schema or table prefix for LangGraph checkpoint tables.
- Call `.setup()` during deployment or worker startup, not on every task if avoidable.
- Use a connection with `autocommit=True` and `row_factory=dict_row`.
- Set strict msgpack deserialization or an explicit allowed module list.
- Use `thread_id = analysis:{analysis_run_id}:sig:{run_signature_hash}`.

## 13. Progress Events

Progress events are best effort, not a precise execution trace. The UI must treat them as hints.

Recommended percent mapping:

| Event | Percent |
|---|---:|
| `queued` | 0 |
| `worker_started` | 5 |
| `config_prepared` | 10 |
| `market_data_loading` | 20 |
| `market_analysis` | 30 |
| `fundamental_analysis` | 45 |
| `news_analysis` | 55 |
| `research_debate` | 70 |
| `risk_debate` | 82 |
| `portfolio_decision` | 92 |
| `persisting_result` | 97 |
| `completed` | 100 |

If fine-grained graph callbacks are not available in the initial worker, the worker may emit coarse events around major calls and still satisfy this contract, as long as all required analysts and data adapters run.

## 14. Error Handling

User-facing errors must be stable and non-secret.

Error codes:

| Code | Meaning | User Message |
|---|---|---|
| `INVALID_TICKER` | Ticker validation failed | Mã chứng khoán không hợp lệ. |
| `NO_MARKET_DATA` | CLAW has no usable data | Chưa có đủ dữ liệu thị trường cho mã này. |
| `DATA_STALE` | Latest data is too old | Dữ liệu mới nhất chưa đủ cập nhật để phân tích. |
| `QUOTA_EXCEEDED` | User or tenant quota reached | Bạn đã dùng hết lượt phân tích trong gói hiện tại. |
| `LLM_RATE_LIMITED` | Provider throttled requests | Hệ thống AI đang quá tải, vui lòng thử lại sau. |
| `LLM_FAILED` | Provider/API failure | Không thể hoàn tất phân tích AI lúc này. |
| `TASK_TIMEOUT` | Celery task exceeded time limit | Phiên phân tích mất quá nhiều thời gian và đã dừng. |
| `INTERNAL_ERROR` | Unexpected failure | Có lỗi hệ thống khi phân tích. |

Every failure must:

- Set `analysis_runs.status = failed`.
- Persist one `failed` event.
- Store internal traceback in server logs only.
- Store safe `error_code` and `error_message` in PostgreSQL.
- Avoid charging user quota if the run failed before the first LLM call.

## 15. Quota, Cost, and Abuse Control

Required quota controls:

- Per-user daily analysis limit.
- Per-tenant daily analysis limit.
- Per-run maximum debate depth.
- Per-run maximum selected analysts.
- Dedicated Celery concurrency cap for AI queue.

Cost controls:

- Store config snapshot with selected models.
- Track estimated or provider-reported cost per run in PostgreSQL using `analysis_usage` and `llm_model_prices`.
- Store sanitized raw usage payloads and the exact pricing snapshot/effective date used for each cost calculation.
- Deny new runs when monthly tenant budget is exceeded.
- Use smaller `quick_think_llm` for analysts where acceptable.

BYOK is deferred. If added later, customer API keys must be encrypted at rest, scoped per provider, never returned through APIs, and never written to logs or config snapshots.

## 16. Security and Compliance

Required controls:

- All API endpoints require authentication.
- Object-level authorization must enforce tenant/user ownership.
- CLAW database role used by agents should be read-only.
- Ticker input must be sanitized before any filesystem path or query use.
- Per-run filesystem paths must include `analysis_run_id`, not raw user input.
- Config snapshots must exclude secrets, API keys, connection strings, and provider credentials.
- LLM prompts and outputs may contain user-visible analysis data; store them only in approved tables/log systems.
- UI must show an investment disclaimer before the first run and record accepted disclaimer version.

Required disclaimer behavior:

- User must accept before `POST /api/v1/ai/analyses/`.
- Acceptance is versioned.
- If disclaimer text changes, user must accept again.

## 17. Frontend UX Contract

Primary states:

- Empty state: no previous AI analysis for current ticker.
- Disclaimer required: prompt user before first run.
- Queued/running: progress step, spinner, cancel disabled in the initial release.
- Completed: summary, final decision label, full report, source/cost metadata.
- Failed: safe error message and retry action.
- History: list previous analyses by ticker/date/status.
- Comparison: side-by-side comparison of recent completed analyses for the same ticker.

Required report sections:

- Metadata header: ticker, company name, analysis date, language, model/provider, cost, data sources.
- Market analysis.
- Technical indicators and verified market snapshot.
- Fundamental analysis.
- Financial statements and ratio methodology.
- News and corporate events.
- VN market rules and constraints.
- Bull/bear research debate.
- Risk debate.
- Final decision and caveats.

Polling behavior:

- Poll status every 3-5 seconds while `queued` or `running`.
- Stop polling on terminal state.
- If the browser disconnects, user can reopen the analysis page and continue from server state.

## 18. Observability

Required:

- Structured application logs include `analysis_run_id`, `tenant_id`, `user_id`, `ticker`, and `task_id`.
- `analysis_events` provide customer-visible progress.
- `analysis_usage` stores estimated or provider-reported token/cost data.
- `llm_model_prices` stores the active pricing table used by the internal cost calculator.
- A lightweight LangChain callback captures provider, model, agent name, input tokens, output tokens, latency, sanitized raw usage payload, and errors into PostgreSQL.
- If a provider does not return token usage, store null token counts and set `source = estimated` only when deterministic token estimation is available.

Production:

- Add admin dashboards for per-user cost, per-tenant monthly cost, per-model cost, failed-run rate, and run duration percentiles.
- Add anomaly alerts for sudden cost spikes, repeated provider failures, and stale data failures.
- Keep prompt evaluation workflows offline until there is a clear production need.

Paid tracing products are intentionally outside the integration scope. The first production version must be operable with TradingWeb, PostgreSQL, Redis, Celery, and the configured LLM providers only.

## 19. Testing Plan

### Unit Tests

- `claw_adapter` returns normalized OHLCV DataFrame with required columns.
- `claw_adapter` excludes rows after `analysis_date`.
- `claw_adapter` raises `NoMarketDataError` for missing/stale data.
- `claw_adapter` computes technical indicators from CLAW OHLCV.
- `claw_adapter` renders KQKD, CDKT, LCTT, and CSTC with VND unit/scale metadata.
- VN news adapter returns source URL, publish date, source name, and stale-date status.
- Vendor router accepts `claw` and respects explicit vendor chains.
- Verified market snapshot uses CLAW data for VN mode.
- Realized return calculation uses CLAW prices and VN benchmark.
- Runtime config maps TradingWeb `preferred_language` codes to TradingAgents language names.
- VN market rules are injected into analyst, trader, risk, and manager prompts.
- Config builder resets from `DEFAULT_CONFIG` for each task.
- Same-process config isolation test proves a second run cannot see ticker, language, vendor, result paths, tenant, or prefetched news from the first run.
- VN no-fallback tests prove yfinance, FRED, Polymarket, Google Finance, and default international TradingAgents vendors are not called in VN mode.
- Thread id includes `analysis_run_id` when checkpointing is enabled.
- Memory backend enforces tenant/user isolation.
- Memory resolution job updates pending entries after the holding period.

### API Tests

- Unauthenticated users cannot create/read analyses.
- User cannot read another user's result.
- Invalid ticker is rejected.
- Quota exceeded returns stable `QUOTA_EXCEEDED`.
- Create endpoint writes `analysis_runs` and dispatches one Celery task.
- Status endpoint returns latest event.
- Result endpoint returns only completed results.
- Compare endpoint returns normalized recent report sections for the current user's ticker.

### Celery Tests

- Duplicate task execution does not duplicate LLM calls after terminal status.
- Worker transition `queued -> running` is row-lock protected.
- Task timeout marks run as `failed`.
- Failure stores safe error details and a failed event.

### Integration Tests

- End-to-end mock LLM run for `VNM` completes and persists result.
- End-to-end no-data run returns `NO_MARKET_DATA`.
- Customer refresh during running state resumes polling correctly.
- Full report contains CLAW source markers for VN market data, technical indicators, financial statements, corporate events, and VN news.
- Full report contains VN market-rule caveats.
- Full report language follows the user's `preferred_language`.

### Manual Verification

- Compare CLAW OHLCV values in the report against database rows.
- Compare CLAW financial statement values and units in the report against `fetch_financial_reports`.
- Confirm VN news links open and published dates are inside the configured lookback window.
- Confirm `AnalysisNewsItem` rows for the run match the news rows rendered to the prompt/report, including source name, URL, publish date, stale flag, and raw relevance evidence.
- Confirm report sections can be compared side by side in the frontend.
- Confirm pending memory entries become resolved after the configured holding period.
- Confirm no future rows appear in analysis for historical dates.
- Confirm cost/usage rows exist after a completed run.
- Confirm server logs include `analysis_run_id`.
- Confirm disclaimer gate blocks first run until accepted.

## 20. Implementation Plan

All items in this section are required before customer release. Milestones describe implementation order only; they do not define optional scope.

Milestone 1: Contract, persistence, and async execution

- Add TradingWeb models, API endpoints, compare endpoint, and disclaimer acceptance.
- Add Celery queue and idempotent task shell.
- Store progress, result sections, failures, memory entries, and usage/cost rows.
- Add internal usage/cost tables and a lightweight LLM usage callback.

Milestone 2: Full CLAW/VN adapter

- Vendor TradingAgents under `backend/vendor/tradingagents` inside the TradingWeb repository.
- Add `backend/clawdata/ai_services.py` as the only supported CLAW service boundary for AI adapters.
- Add `claw` vendor to the vendored TradingAgents package.
- Implement structured CLAW OHLCV, indicators, identity, fundamentals, financial statements, events, prefetched TradingWeb news rendering, macro/market context, money-flow, and benchmark functions.
- Implement tool-rendering functions for every current TradingAgents data tool.
- Make verified snapshot, identity, benchmark, and realized returns vendor-aware.

Milestone 3: Runtime, language, rules, and report assembly

- Run TradingAgents from Celery with fresh per-run config.
- Map user `preferred_language` into TradingAgents `output_language`.
- Inject VN market rules and financial-unit guidance into prompts.
- Persist final state, structured report sections, full markdown report, customer summary, source metadata, and exact `AnalysisNewsItem` rows used by each run.
- Add usage/cost capture with seeded prices for the configured providers.

Milestone 4: Frontend workspace

- Add native TradingWeb AI analysis tab.
- Add run creation, polling, result view, source/cost metadata, and history comparison.
- Add disclaimer acceptance flow.

Milestone 5: Hardening and operations

- Add quotas, timeouts, retry policy, and admin monitoring.
- Add load tests for Celery concurrency.
- Add data quality checks for stale/missing CLAW data, financial units, stale news, and missing source URLs.
- Add no-international-fallback tests for VN mode and config-leak tests for same-process multi-user runs.
- Add vendor upgrade protocol for refreshing `backend/vendor/tradingagents` from the donor source.
- Add memory resolution scheduled job.
- Enable PostgresSaver if resume-after-crash is required.
- Add internal admin dashboards for usage, cost, reliability, and latency.

## 21. Acceptance Criteria

The integration is ready for limited customer beta when:

- A logged-in user can request a VN ticker analysis and receive a `202` response within 1 second.
- The analysis runs outside the web request in Celery.
- The user can refresh the page and continue polling the same run.
- Completed runs persist final decision, full report, source metadata, and usage estimate.
- Completed runs persist structured report sections for comparison.
- Two same-process runs with different tickers, languages, tenants, result paths, and prefetched news cannot observe each other's config values.
- Failed runs persist stable error codes and safe messages.
- A user cannot access another user's run or result.
- VN market data, technical indicators, financial statements, corporate events, news, verified snapshot, benchmark, and realized returns come from CLAW or explicitly configured VN sources.
- VN customer runs never call yfinance, FRED, Polymarket, Google Finance, or default international TradingAgents data vendors.
- VN news output includes source URLs, source names, publish dates, and matching `AnalysisNewsItem` audit rows.
- VN financial output includes VND unit/scale and CLAW ratio methodology.
- VN market rules appear in prompt context and customer-facing caveats.
- User-facing language follows the user's stored preference.
- Memory entries resolve after the configured holding period.
- No API keys, DB URLs, or provider secrets appear in API responses, config snapshots, or customer-visible errors.
- Unit and integration tests cover adapter, news, financial rendering, market rules, API, Celery idempotency, memory resolution, language mapping, comparison, and authorization.

## 22. Implementation Notes for Existing TradingAgents Code

Known code paths that need attention:

- `tradingagents.dataflows.config` currently stores mutable global config. The Celery integration must reset or isolate config per task.
- `tradingagents.dataflows.interface` already supports pluggable vendors and should be extended with `claw`.
- `tradingagents.dataflows.market_data_validator` currently uses `load_ohlcv`; this must become vendor-aware for VN.
- `TradingAgentsGraph._fetch_returns` currently uses yfinance; this must use CLAW in VN mode.
- `TradingAgentsGraph.resolve_instrument_context` currently relies on yfinance identity; this must use CLAW identity in VN mode.
- `TradingMemoryLog` currently uses a markdown file; customer-facing runs should use PostgreSQL memory.
- `_log_state` currently writes JSON files; customer-facing runs should persist sanitized state to `analysis_results`.

## 23. Vendored TradingAgents Upgrade Protocol

When refreshing from the local TradingAgents donor source:

1. Copy the donor source into a temporary directory, not directly over `backend/vendor/tradingagents`.
2. Diff the temporary source against `backend/vendor/tradingagents`.
3. Preserve TradingWeb-owned adapter files, config reset behavior, VN no-fallback protections, and prefetched-news rendering.
4. Run vendored TradingAgents tests from `backend/vendor/tradingagents`.
5. Run TradingWeb backend tests for `clawdata` and `aiagents`.
6. Confirm imports resolve from `/opt/tradingweb/backend/vendor/tradingagents` in production.
7. Confirm no separate `/opt/tradingagents` checkout is required.

## 24. Open Product Choices

These choices do not block the first full customer release, but should be decided before broad rollout:

- Whether memory should be per-user only or shared at tenant level for admin/team accounts.
- Whether customer-facing reports should include full debate transcripts or only summarized analyst sections.
- Whether failed LLM runs consume quota when partial paid tokens were used.
- Whether VN news should later move from lightweight attributed web/news ingestion into a first-party CLAW/news pipeline with richer deduplication and source-quality scoring.
- Whether customers can choose model/depth, or whether plans map to fixed model/depth profiles.
