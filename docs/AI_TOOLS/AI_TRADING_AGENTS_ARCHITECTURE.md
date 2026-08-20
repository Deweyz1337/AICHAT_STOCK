# AI Trading Agents Architecture

Tài liệu này mô tả kiến trúc hiện tại của công cụ AI Trading Agents trong TRADINGWEB, dựa trên codebase. Trading Agents là luồng phân tích cổ phiếu VN chạy async: frontend tạo một `AnalysisRun`, backend snapshot model/config/quota, Celery worker gọi vendored TradingAgents graph, rồi lưu timeline, partial result và final report.

## Cách đọc nhanh

- Nếu cần hiểu tổng quan: đọc mục 1-8 và sequence diagram ở mục 18.
- Nếu cần tích hợp frontend/backend: đọc mục 19, 20, 26 và 27.
- Nếu cần debug worker/runtime: đọc mục 6, 7, 21, 22 và 30.
- Nếu cần kiểm tra data/news quality: đọc mục 9, 23, 24 và 25.
- Nếu cần sửa graph/topology/model tier: đọc mục 8, 21 và 28.
- Nếu cần kiểm soát cost/quota/security: đọc mục 4, 12, 29 và 31.

## Mục lục

1. Phạm vi
2. Entry Points
3. Data Model
4. Access, Disclaimer và Quota
5. Run Creation Flow
6. Worker Flow
7. Runtime Bridge
8. Vendored TradingAgents Graph
9. Data Layer
10. Partial Results và Timeline
11. Final Result Mapping
12. Cost và Usage
13. Frontend State Flow
14. Settings Chính
15. Error Handling Contract
16. Deployment Shape
17. Source Map
18. High-Level Sequence
19. API Contract Chi Tiết
20. Database Schema Deep Dive
21. Run State Machine
22. Runtime Config Snapshot Deep Dive
23. Data Pack Pipeline
24. News Pipeline
25. Partial Result Pipeline
26. Frontend Polling and UI State
27. Phase Event Contract
28. Graph Variant and Model Profile Matrix
29. Usage, Cost and Pricing
30. Operational Runbook
31. Security and Privacy Boundaries
32. Testing Surface
33. Extension Points
34. Key Architecture Decisions

## 1. Phạm vi

Trading Agents phục vụ phân tích AI cho một mã cổ phiếu Việt Nam:

- Chỉ chạy khi có ticker, ví dụ `/ai/VNM`.
- Người dùng phải accept risk disclaimer.
- Hỗ trợ guest/low và user premium theo entitlement.
- Tạo run async để tránh giữ HTTP request lâu.
- Hiển thị timeline, progress, partial analyst sections và final decision.
- Dùng CLAW làm nguồn dữ liệu chính cho market/fundamental/news/VN pack.

Khác với AI Chatbot:

- Trading Agents không stream token realtime qua SSE.
- Trading Agents không dùng `ChatSession`/`ChatMessage`.
- Trading Agents chạy Celery task và ghi `AnalysisRun`/`AnalysisEvent`/`AnalysisResult`.
- Trading Agents gọi vendored package `backend/vendor/tradingagents`.

## 2. Entry Points

Frontend:

- `frontend/src/pages/AiToolsPage.tsx`: tab `trading_agents`; yêu cầu ticker.
- `frontend/src/pages/company/CompanyAiAnalysisSection.tsx`: UI chạy analysis, chọn model, accept disclaimer, timeline, partial/final report.
- `frontend/src/pages/company/CompanyAiAnalysisComparison.tsx`: so sánh các kết quả đã hoàn tất.
- `frontend/src/lib/api/aiAnalysis.ts`: API client và types.
- `frontend/src/lib/hooks/useAiAnalysis.ts`: React Query hooks cho capabilities, disclaimer, runs, events, result, comparison.

Backend routing:

- `backend/config/urls.py`: mount `aiagents.urls` dưới `/api/v1/ai/`.
- `backend/aiagents/urls.py`: endpoints `analyses`, `events`, `result`, `compare`, `capabilities`, `disclaimer`.
- `backend/aiagents/views.py`: DRF views cho run lifecycle và read model.
- `backend/aiagents/services.py`: tạo run, check disclaimer/quota, snapshot config.
- `backend/aiagents/tasks.py`: Celery task chạy analysis.
- `backend/aiagents/runtime.py`: bridge từ TRADINGWEB sang vendored TradingAgents.

Public endpoints:

- `GET /api/v1/ai/capabilities/`
- `GET /api/v1/ai/disclaimer/`
- `POST /api/v1/ai/disclaimer/accept/`
- `GET /api/v1/ai/analyses/?ticker=<TICKER>`
- `POST /api/v1/ai/analyses/`
- `GET /api/v1/ai/analyses/<run_id>/`
- `GET /api/v1/ai/analyses/<run_id>/events/`
- `GET /api/v1/ai/analyses/<run_id>/result/`
- `GET /api/v1/ai/analyses/compare/?ticker=<TICKER>&limit=5`

## 3. Data Model

Các model chính nằm trong `backend/aiagents/models.py`.

`AnalysisRun`

- Bảng: `ai_analysis_runs`.
- Là record trung tâm của mỗi lần phân tích.
- Field chính: `id`, `tenant_key`, `user`, `ticker`, `market`, `model_profile_key`, `model_tier`, `analysis_date`, `status`, `task_id`, `output_language`, `config_snapshot`, `data_sources`, `market_rules_snapshot`, `estimated_cost_usd`, `disclaimer_version`, `error_code`, `started_at`, `completed_at`.
- Status: `queued`, `running`, `completed`, `failed`, `cancelled`.
- `config_snapshot` đóng băng model/config/quota tại thời điểm tạo run để thay đổi entitlement/model sau đó không ảnh hưởng job đã queue.

`AnalysisEvent`

- Bảng: `ai_analysis_events`.
- Timeline event theo run.
- Field chính: `event_type`, `message`, `progress`, `payload`, `created_at`.
- Dùng cho UI progress/timeline và partial-section notifications.

`AnalysisResult`

- Bảng: `ai_analysis_results`.
- One-to-one với `AnalysisRun`.
- Field chính: `final_decision`, `decision_label`, `confidence`, `summary_markdown`, `full_report_markdown`, `report_sections`, `final_state`, `data_sources`.
- Có thể được upsert trong lúc run đang chạy để trả partial sections.

`AnalysisUsage`

- Bảng: `ai_analysis_usage`.
- Token/cost/latency theo provider/model/agent.
- Ghi bởi callback runtime và được tổng hợp để cập nhật `AnalysisRun.estimated_cost_usd`.

`AnalysisNewsItem`

- Bảng: `ai_analysis_news_items`.
- News prefetched/normalized cho một run.
- Lưu title/source/url/published_at/summary/relevance/stale flags/raw payload.

`AnalysisDisclaimerAcceptance`

- Bảng: `ai_disclaimer_acceptances`.
- Dùng chung cả Chatbot và Trading Agents.
- Unique theo `tenant_key` + `version`.

`AgentMemoryEntry`

- Bảng: `ai_agent_memory_entries`.
- Lưu memory/feedback sau quyết định, có thể resolve return sau một holding period.

Model profile và entitlement:

- `AiModelProfile`: low/premium profile, provider, backend URL, quick/deep model, debate/risk rounds, quota.
- `AiModelEntitlement`: quyền premium của user.
- `AiEntitlementAuditEvent`: audit grant/update/revoke/expire.
- `LlmModelPrice`: pricing token để tính cost.

## 4. Access, Disclaimer và Quota

Identity:

- Authenticated user: `tenant_key = user:<id>`.
- Guest: guest tenant key, chỉ low/default profile.

Disclaimer:

- `GET /ai/disclaimer/` trả version và accepted flag.
- `POST /ai/disclaimer/accept/` tạo `AnalysisDisclaimerAcceptance`.
- `AnalysisListCreateView.post()` từ chối run nếu chưa accept: `DISCLAIMER_REQUIRED`.

Entitlement:

- `resolve_model_profile_for_user()` trong `backend/aiagents/entitlements.py` chọn allowed profile.
- User premium cần active entitlement, profile active, và email verified nếu profile yêu cầu.
- Frontend chỉ gửi `model_profile_key`; backend resolve raw provider settings.

Quota:

- `backend/aiagents/quotas.py` tính theo `AnalysisRun` cùng `tenant_key` và `model_tier`.
- Daily/monthly count dựa trên `created_at`.
- Concurrent count gồm status `queued` và `running`.
- Limit lấy từ `AiModelProfile`: `daily_run_limit`, `monthly_run_limit`, `concurrent_run_limit`.
- Quota snapshot được lưu vào `config_snapshot.quota_snapshot`.

## 5. Run Creation Flow

Code chính: `create_analysis_run()` trong `backend/aiagents/services.py`.

Luồng:

1. Frontend gọi `createAiAnalysis()` với `ticker`, `market=VN`, `analysts`, `model_profile_key`.
2. `AnalysisListCreateView.post()` check disclaimer.
3. Serializer validate ticker/date/analysts.
4. Backend resolve identity và model profile.
5. Enforce quota theo tenant/tier.
6. Build `market_rules` cho VN: T+2, VND, biên độ HOSE/HNX/UPCOM, trading sessions, ATO/ATC, foreign ownership limit.
7. Build `config_snapshot` gồm:
   - market, analysis date, analysts.
   - output language theo user preference.
   - VN financials rules.
   - VN news policy.
   - data vendor map.
   - model access summary.
   - raw model execution config server-side: provider, backend URL, quick/deep model, temperature, debate/risk rounds, recur limit.
   - graph variant.
   - checkpoint flag.
   - quota snapshot.
8. Create `AnalysisRun(status=queued)`.
9. Emit `run.queued`.
10. Enqueue Celery `run_analysis_task.delay(run.id)` inside `transaction.on_commit`.

API response trả `202 Accepted` với serialized run.

## 6. Worker Flow

Code chính: `backend/aiagents/tasks.py`.

`run_analysis_task(run_id)`:

1. Lock `AnalysisRun` bằng `select_for_update()`.
2. Nếu run đã terminal thì return.
3. Set status `running`, lưu Celery `task_id`, set `started_at`.
4. Emit `run.running`.
5. Gọi `run_tradingagents_analysis(run)`.
6. Nếu thành công:
   - Upsert `AnalysisResult` bằng payload từ runtime.
   - Set run `completed`, `completed_at`, `data_sources`.
   - `refresh_run_cost(run)`.
   - Emit `run.completed`.
7. Nếu lỗi:
   - Log exception.
   - Set status `failed`, `error_code=INTERNAL_ERROR`, safe error message.
   - Emit `run.failed`.
   - Re-raise để Celery ghi nhận failure.

Task limits:

- `AI_TASK_SOFT_TIME_LIMIT`, default trong settings.
- `AI_TASK_TIME_LIMIT`, default trong settings.
- Queue route theo `AI_CELERY_QUEUE`, mặc định `aiagents`.

## 7. Runtime Bridge

Code chính: `backend/aiagents/runtime.py`.

`ensure_tradingagents_importable()`:

- Thêm `TRADINGAGENTS_PACKAGE_PATH` vào `sys.path`.
- Vendored package nằm tại `backend/vendor/tradingagents`.

`build_tradingagents_config(run, prefetched_news_rows, data_pack)` tạo config cho vendored graph:

- `market=VN`
- `benchmark_ticker=VNINDEX`
- `llm_provider`, `backend_url`, `quick_think_llm`, `deep_think_llm`
- `output_language`
- `temperature`
- `max_debate_rounds`, `max_risk_discuss_rounds`, `max_recur_limit`
- `checkpoint_enabled`
- `data_cache_dir`, `results_dir` dưới `AI_RESULTS_DIR/<run_id>/`
- data/tool vendors: CLAW cho stock data, indicators, fundamentals, statements, news.
- VN market rules và VN financial/news config từ snapshot.
- `graph_variant`
- `vn_data_pack` từ `data_pack_for_run()`.

`run_tradingagents_analysis(run)`:

1. Import `TradingAgentsGraph` từ vendored package.
2. Emit `phase.prefetch.started`.
3. Prefetch news bằng `prefetch_news_rows_for_run(run)`.
4. Build data pack bằng `data_pack_for_run(run)`.
5. Emit `phase.prefetch.completed` với data quality/news/OHLCV/AnySearch metadata.
6. Build TradingAgents config.
7. Tạo `DbUsageCallbackHandler(run.id)` để ghi usage.
8. Emit phase started cho selected analysts: market/news/fundamentals.
9. Instantiate `TradingAgentsGraph(selected_analysts=..., config=..., callbacks=...)`.
10. Call `graph.propagate(ticker, analysis_date, asset_type="stock", on_state_update=...)`.
11. `on_state_update()` extract partial sections và upsert partial result.
12. Emit observability summary khi graph kết thúc hoặc finally.
13. Upsert final partial sections nếu stream flush bị miss.
14. Summarize final graph state thành payload lưu DB.

## 8. Vendored TradingAgents Graph

Vendored source:

- `backend/vendor/tradingagents/tradingagents/graph/trading_graph.py`
- `backend/vendor/tradingagents/tradingagents/graph/setup.py`
- `backend/vendor/tradingagents/tradingagents/agents/...`
- `backend/vendor/tradingagents/tradingagents/dataflows/...`

Graph variants trong vendored `setup.py`:

- `legacy`
- `brief_debate`
- `full`
- `slim`

Default normalize về `brief_debate`.

Topology notes từ code:

- `brief_debate`: analysts -> briefing -> bull/bear -> manager -> trader -> risk -> PM.
- `full`: cùng topology với `brief_debate`, độ sâu khác qua model và round limits.
- `slim`: dùng briefing nhưng bỏ debate/risk.
- `legacy`: dùng path cũ không briefing như variant mới.

Selected analysts mặc định ở app là `['market', 'news', 'fundamentals']` từ frontend `CompanyAiAnalysisSection`.

## 9. Data Layer

Nguồn dữ liệu chính là CLAW:

- `clawdata.ai_services`: profile, OHLCV, fundamentals, financial statements, corporate events, market context, moneyflow.
- `aiagents.data_pack`: VN data pack, indicator/fundamental/macro markdown, verified snapshot, cache.
- `aiagents.news_cache`: prefetch/normalize news rows từ corporate events, VN RSS và AnySearch khi enabled.
- `aiagents.anysearch_client`: external search client cho coverage/news freshness khi configured.

News policy trong snapshot:

- Required component.
- Language `vi`, region `VN`.
- Max age default 14 days.
- Categories: stock market, business, macro, banking, real estate.
- Require source URL.
- Google/news fallback allowed theo config.

## 10. Partial Results và Timeline

Partial result path:

- `runtime.on_state_update()` nhận state từ graph.
- `aiagents.partial_results.extract_report_sections_from_state()` lấy sections.
- `upsert_partial_result()` ghi vào `AnalysisResult.report_sections`.
- Có thể emit events khi section mới xuất hiện.

`AnalysisResultView.get()`:

- Nếu run completed: trả full result.
- Nếu run chưa completed nhưng có `report_sections` non-empty: trả partial result với `is_partial=true` và `run_status`.
- Nếu chưa có section: trả 409 `RESULT_NOT_READY`.

Frontend polling:

- `useAiAnalysisRun()` poll run status.
- `useAiAnalysisEvents()` poll timeline.
- `useAiAnalysisResult()` poll result ngay khi có run id; 409 được map thành `null`.
- Khi event có completed/debate/briefing/portfolio/section payload, UI invalidate result query để lấy partial sections nhanh hơn.

UI mở auto các section mới theo `SECTION_ORDER`:

- market
- technical
- news
- fundamentals
- financials
- market_rules
- brief
- research_debate
- risk_debate
- investment_plan
- final

## 11. Final Result Mapping

`runtime.summarize_final_state(final_state)` map graph state sang DB result:

- `final_decision`: từ `final_trade_decision`.
- `decision_label`: parse `BUY`, `HOLD`, `SELL`, `NO_DATA`; hỗ trợ parse markdown rating.
- `confidence`: map `low | medium | high` sang `0.33 | 0.66 | 1.00`.
- `report_sections`: metadata, market, technical, fundamentals, financials, news, market_rules, brief, research_debate, risk_debate, final.
- `full_report_markdown`: nối các section theo order.
- `final_state`: sanitize JSON để loại object LangChain không serializable.
- `data_sources`: market_data, market, news_data, graph_variant, partial_streaming, AnySearch quality, data pack quality.

## 12. Cost và Usage

Runtime callback:

- `DbUsageCallbackHandler` trong `backend/aiagents/callbacks.py` ghi provider/model/agent tokens vào `AnalysisUsage`.

Cost:

- `backend/aiagents/costing.py` dùng `LlmModelPrice`.
- `refresh_run_cost(run)` aggregate usage rows và cập nhật `AnalysisRun.estimated_cost_usd`.
- Nếu không có exact price, code có thể dùng snapshot/source fallback theo costing implementation.

## 13. Frontend State Flow

`CompanyAiAnalysisSection`:

1. Query capabilities, disclaimer, existing analyses for ticker.
2. Nếu chưa accept disclaimer, hiển thị risk notice.
3. Load `model_access.available_profiles` và chọn default/profile hiện hành.
4. User click Run analysis.
5. Mutation POST `/ai/analyses/`.
6. Current run id = newly created run hoặc latest existing run.
7. Poll run/events/result.
8. Timeline hiển thị `AnalysisEvent`.
9. Result panel hiển thị partial sections khi có.
10. Khi completed, final result và full report available.
11. Comparison panel list các completed reports gần nhất cho ticker.

Model tier UX:

- Free vs Premium compare table lấy feature metadata từ `available_profiles`.
- Nếu user bị downgrade do guest/email not verified, UI hiển thị message theo `downgrade_reason`.
- Raw provider IDs không hiện trên UI; chỉ profile name/tier/features.

## 14. Settings Chính

Runtime/Celery:

- `AI_CELERY_QUEUE`
- `AI_TASK_SOFT_TIME_LIMIT`
- `AI_TASK_TIME_LIMIT`
- Redis/Celery broker settings trong Django/Celery config.

Vendored package/results:

- `TRADINGAGENTS_PACKAGE_PATH`
- `AI_RESULTS_DIR`

LLM:

- `AI_LLM_PROVIDER`
- `AI_LLM_BACKEND_URL`
- `OPENAI_COMPATIBLE_API_KEY`
- `AI_QUICK_THINK_LLM`
- `AI_DEEP_THINK_LLM`
- `AI_TEMPERATURE`

Graph:

- `AI_GRAPH_VARIANT`
- `AI_MAX_DEBATE_ROUNDS`
- `AI_MAX_RISK_DISCUSS_ROUNDS`
- `AI_MAX_RECUR_LIMIT`
- `AI_CHECKPOINT_ENABLED`

Model profile seed:

- `backend/aiagents/management/commands/seed_ai_model_profiles.py`
- Deploy script chạy seed để tạo low/premium profiles từ env.

## 15. Error Handling Contract

Run creation errors:

- `DISCLAIMER_REQUIRED`: chưa accept risk notice.
- `MODEL_PROFILE_FORBIDDEN`: profile không thuộc allowed profiles.
- `AI_CONCURRENT_LIMIT_EXCEEDED`: đã có queued/running vượt cap.
- `AI_QUOTA_EXCEEDED`: hết daily/monthly quota.

Run execution errors:

- Worker set `AnalysisRun.status=failed`.
- `error_code=INTERNAL_ERROR`.
- `error_message="Unable to complete AI analysis."`.
- Timeline có `run.failed`.
- Nếu partial sections đã lưu trước khi lỗi, result endpoint vẫn có thể trả partial result.

## 16. Deployment Shape

Theo repo deploy files:

- Backend Django service phục vụ API.
- Celery AI worker riêng, queue `aiagents`.
- Redis cần sẵn sàng cho Celery và các feature liên quan.
- Vendored TradingAgents nằm trong repo, không cần checkout riêng ngoài repo.
- Env production cần cấu hình LLM backend/key/model ids và `AI_RESULTS_DIR`.

Relevant deploy artifacts:

- `deploy/direct/tradingweb-backend.service`
- `deploy/direct/tradingweb-celery-ai.service`
- `scripts/deploy_direct.sh`
- `TRADINGAGENTS_INTEGRATION_CONTEXT.md`

## 17. Source Map

Backend TRADINGWEB integration:

- `backend/aiagents/views.py`: API views.
- `backend/aiagents/services.py`: create run, disclaimer, enqueue, memory resolver.
- `backend/aiagents/tasks.py`: Celery task.
- `backend/aiagents/runtime.py`: TradingAgents bridge/config/final mapping.
- `backend/aiagents/models.py`: run/event/result/usage/news/profile models.
- `backend/aiagents/serializers.py`: API serializers.
- `backend/aiagents/entitlements.py`: model access.
- `backend/aiagents/quotas.py`: run quota.
- `backend/aiagents/data_pack.py`: VN data pack.
- `backend/aiagents/news_cache.py`: news prefetch/cache.
- `backend/aiagents/partial_results.py`: partial section persistence.
- `backend/aiagents/phase_events.py`: timeline events.
- `backend/aiagents/callbacks.py`: usage callback.
- `backend/aiagents/costing.py`: cost calculation.

Vendored TradingAgents:

- `backend/vendor/tradingagents/tradingagents/graph/trading_graph.py`
- `backend/vendor/tradingagents/tradingagents/graph/setup.py`
- `backend/vendor/tradingagents/tradingagents/agents/analysts/*`
- `backend/vendor/tradingagents/tradingagents/agents/researchers/*`
- `backend/vendor/tradingagents/tradingagents/agents/risk_mgmt/*`
- `backend/vendor/tradingagents/tradingagents/agents/trader/trader.py`
- `backend/vendor/tradingagents/tradingagents/dataflows/*`

Frontend:

- `frontend/src/pages/AiToolsPage.tsx`
- `frontend/src/pages/company/CompanyAiAnalysisSection.tsx`
- `frontend/src/pages/company/CompanyAiAnalysisComparison.tsx`
- `frontend/src/lib/api/aiAnalysis.ts`
- `frontend/src/lib/hooks/useAiAnalysis.ts`

## 18. High-Level Sequence

```mermaid
sequenceDiagram
    participant U as User
    participant FE as CompanyAiAnalysisSection
    participant API as AnalysisListCreateView
    participant DB as ai_analysis_* tables
    participant Celery as run_analysis_task
    participant RT as aiagents.runtime
    participant CLAW as CLAW/Data Pack/News
    participant Graph as TradingAgentsGraph

    U->>FE: Click Run analysis
    FE->>API: POST /api/v1/ai/analyses/
    API->>API: Check disclaimer, entitlement, quota
    API->>DB: Create AnalysisRun queued + run.queued
    API->>Celery: enqueue on commit
    API-->>FE: 202 AnalysisRun
    FE->>API: Poll run/events/result
    Celery->>DB: Mark running + run.running
    Celery->>RT: run_tradingagents_analysis(run)
    RT->>CLAW: Prefetch news + build VN data pack
    RT->>DB: phase.prefetch events
    RT->>Graph: propagate(ticker, date, on_state_update)
    Graph-->>RT: state updates
    RT->>DB: Upsert partial AnalysisResult + phase events
    Graph-->>RT: final_state
    RT-->>Celery: final payload
    Celery->>DB: Upsert final AnalysisResult, mark completed, refresh cost
    FE->>API: Poll result
    API-->>FE: Partial/final report sections
```

## 19. API Contract Chi Tiết

Public serializers nằm trong `backend/aiagents/serializers.py`. Contract được thiết kế để frontend poll run/event/result mà không lộ secret hoặc raw execution config.

### 19.1 `GET /api/v1/ai/capabilities/`

View: `AiCapabilitiesView` trong `backend/aiagents/views.py`.

Response dùng chung với Chatbot:

```json
{
  "authenticated": true,
  "tenant_key_type": "user",
  "model_access": {
    "tier": "low",
    "profile_key": "free-1",
    "profile_name": "DeepSeek V4 Flash",
    "can_use_premium": false,
    "entitlement_expires_at": null,
    "downgrade_reason": null,
    "available_profiles": [
      {
        "key": "free-1",
        "name": "DeepSeek V4 Flash",
        "tier": "low",
        "graph_variant": "brief_debate",
        "has_multi_agent_debate": true,
        "has_risk_debate": true,
        "has_briefing": true,
        "max_debate_rounds": 1,
        "max_risk_discuss_rounds": 1,
        "news_sources": ["claw_events", "rss", "google_news"],
        "feature_keys": [],
        "expected_duration_hint_sec": 600,
        "daily_run_limit": 5,
        "monthly_run_limit": 50
      }
    ]
  },
  "chat": {}
}
```

Notes:

- `available_profiles` được build từ `entitlements._profile_option()`.
- Feature metadata lấy từ `graph_variant_features()`.
- Không trả `backend_url`, `quick_think_llm`, `deep_think_llm` hoặc API key.

### 19.2 `GET /api/v1/ai/disclaimer/`

Response:

```json
{
  "version": "2026-...",
  "accepted": true
}
```

Acceptance keyed by:

- `tenant_key`
- disclaimer `version`

### 19.3 `POST /api/v1/ai/disclaimer/accept/`

Creates or reuses `AnalysisDisclaimerAcceptance`.

Response:

```json
{
  "version": "2026-...",
  "accepted": true
}
```

This acceptance gates both Trading Agents and Chatbot.

### 19.4 `POST /api/v1/ai/analyses/`

Serializer: `AnalysisCreateSerializer`.

Request:

```json
{
  "ticker": "VNM",
  "market": "VN",
  "analysis_date": "2026-07-13",
  "analysts": ["market", "news", "fundamentals"],
  "model_profile_key": "free-1"
}
```

Validation:

- `ticker`: uppercase, regex `^[A-Z0-9]{1,10}$`.
- `market`: only `VN`.
- `analysis_date`: optional, defaults to `timezone.localdate()`.
- `analysts`: optional, non-empty list, choices `market`, `news`, `fundamentals`.
- `model_profile_key`: optional slug; access checked server-side.

Success response:

- HTTP `202 Accepted`.
- Body: `AnalysisRunSerializer`.

```json
{
  "id": "uuid",
  "status": "queued",
  "ticker": "VNM",
  "market": "VN",
  "model_profile_key": "free-1",
  "model_tier": "low",
  "analysis_date": "2026-07-13",
  "estimated_cost_usd": null,
  "error_code": "",
  "error_message": "",
  "created_at": "...",
  "updated_at": "...",
  "poll_url": "/api/v1/ai/analyses/<uuid>/"
}
```

Failure responses:

- `DISCLAIMER_REQUIRED`, HTTP 403.
- `MODEL_PROFILE_FORBIDDEN`, HTTP 403.
- `AI_CONCURRENT_LIMIT_EXCEEDED`, HTTP 429.
- `AI_QUOTA_EXCEEDED`, HTTP 429.
- DRF validation errors for ticker/market/analysts/date.

### 19.5 `GET /api/v1/ai/analyses/?ticker=VNM`

Returns latest runs for current tenant, max 20.

Filtering:

- Always by `tenant_key`.
- Auth user rows must also match `user`.
- Guest rows require `user__isnull=True`.
- Optional ticker filter uppercase.

### 19.6 `GET /api/v1/ai/analyses/<run_id>/`

Returns safe run state using `AnalysisRunSerializer`.

Frontend uses this for:

- status.
- error code/message.
- model tier/profile.
- estimated cost.
- updated timestamps.

### 19.7 `GET /api/v1/ai/analyses/<run_id>/events/`

Returns chronological `AnalysisEventSerializer` rows:

```json
[
  {
    "id": 123,
    "event_type": "phase.market.completed",
    "message": "Market analysis completed.",
    "progress": 35,
    "payload": {
      "phase": "market",
      "title_key": "aiAnalysis.phase.marketDone",
      "section_key": "market",
      "summary": "..."
    },
    "created_at": "..."
  }
]
```

Redaction:

- `AnalysisEventSerializer.get_payload()` calls `redact_sensitive_payload()`.
- Sensitive key markers include: `api_key`, `apikey`, `authorization`, `backend_url`, `client_secret`, `key`, `password`, `secret`, `token`.
- Matching values are replaced with `[redacted]`.

### 19.8 `GET /api/v1/ai/analyses/<run_id>/result/`

Result behavior:

- Completed run: returns full `AnalysisResultSerializer`.
- Running/failed/cancelled run: returns partial result if `report_sections` has any non-empty string.
- Otherwise returns HTTP 409:

```json
{
  "error": {
    "code": "RESULT_NOT_READY",
    "message": "Analysis result is not ready."
  }
}
```

Successful response adds view-level fields:

```json
{
  "run": {},
  "final_decision": "...",
  "decision_label": "HOLD",
  "confidence": "0.66",
  "summary_markdown": "...",
  "full_report_markdown": "...",
  "report_sections": {},
  "data_sources": {},
  "created_at": "...",
  "is_partial": true,
  "run_status": "running"
}
```

### 19.9 `GET /api/v1/ai/analyses/compare/?ticker=VNM&limit=5`

Returns completed results for current tenant/ticker.

Constraints:

- `limit` min 1, max 10, default 5.
- Only `AnalysisRun.status=completed`.
- Ordered by analysis date desc then result created desc.

Response item:

```json
{
  "analysis_run_id": "uuid",
  "ticker": "VNM",
  "analysis_date": "2026-07-13",
  "decision_label": "HOLD",
  "summary_markdown": "...",
  "report_sections": {},
  "data_sources": {},
  "estimated_cost_usd": "0.012345",
  "created_at": "..."
}
```

## 20. Database Schema Deep Dive

### 20.1 `ai_analysis_runs`

Purpose: durable job/request record.

Fields:

- `id`: UUID primary key.
- `tenant_key`: auth/quota partition.
- `user`: nullable FK. Null for guest.
- `ticker`: VN symbol.
- `market`: currently `VN`.
- `model_profile_key`: chosen profile key at creation time.
- `model_tier`: low/premium at creation time.
- `analysis_date`: as-of date.
- `status`: queued/running/completed/failed/cancelled.
- `task_id`: Celery task id.
- `output_language`: TradingAgents output language, e.g. Vietnamese.
- `config_snapshot`: frozen run config.
- `data_sources`: final source summary.
- `market_rules_snapshot`: VN rules frozen at creation.
- `estimated_cost_usd`.
- `disclaimer_version`.
- `error_code`, `error_message`.
- `started_at`, `completed_at`.
- timestamps.

Indexes:

- `tenant_key, ticker, -created_at`.
- `user, status, -created_at`.
- `status, created_at`.

Invariants:

- `config_snapshot` should be enough to reproduce model/runtime config for this run.
- Later edits to `AiModelProfile` or entitlement should not mutate queued/running run behavior.
- User-facing errors are safe and generic.
- Terminal statuses should not be re-run by task if task is retried.

### 20.2 `ai_analysis_events`

Purpose: timeline/progress UI and observability breadcrumbs.

Fields:

- `analysis_run`: FK.
- `event_type`.
- `message`.
- `progress`: 0-100.
- `payload`: JSON.
- `created_at`.

Ordering:

- model ordering: `created_at`, `id`.

Payload conventions:

- `phase`: normalized phase.
- `title_key`: i18n key.
- `section_key`: when event maps to a report section.
- `summary`: optional truncated section text.
- `partial`: true when event was emitted by partial result write.

### 20.3 `ai_analysis_results`

Purpose: partial and final report store.

Fields:

- `analysis_run`: OneToOne.
- `final_decision`.
- `decision_label`.
- `confidence`.
- `summary_markdown`.
- `full_report_markdown`.
- `report_sections`.
- `final_state`.
- `data_sources`.
- `created_at`.

Partial behavior:

- Partial writes may create an `AnalysisResult` before run is completed.
- `decision_label` can be `PENDING`.
- `final_state` can be `{}` until final graph returns.
- Final task upsert overwrites/finishes result.

### 20.4 `ai_analysis_usage`

Purpose: LLM usage and cost.

Fields:

- `analysis_run`.
- `provider`, `model`, `agent_name`.
- `input_tokens`, `output_tokens`.
- `latency_ms`.
- `cost_usd`.
- `source`: provider/callback/estimated/manual.
- `pricing_snapshot`.
- `raw_usage_payload`.
- `created_at`.

Indexes:

- `analysis_run, created_at`.
- `provider, model, created_at`.

### 20.5 `ai_analysis_news_items`

Purpose: persisted prefetch news for a run.

Fields:

- `analysis_run`
- `ticker`
- `title`
- `source_name`
- `url`
- `published_at`
- `language`
- `summary`
- `matched_terms`
- `relevance_score`
- `source_quality`
- `is_stale`
- `stale_reason`
- `raw_payload`

Indexes:

- `analysis_run, published_at`.
- `ticker, published_at`.

### 20.6 Shared Model Tables

`ai_model_profiles`:

- Defines low/premium model choices.
- Stores provider, backend URL, quick/deep model id, temperature, graph depth limits and quota.
- Public API exposes only safe profile feature metadata.

`ai_model_entitlements`:

- Grants active profile/tier access to user.
- Can expire.
- Can require verified email indirectly through profile.

`ai_llm_model_prices`:

- Effective-dated model pricing.
- Unique by provider/model/effective_from.

`ai_disclaimer_acceptances`:

- Shared disclaimer gate.
- Unique by `tenant_key`, `version`.

`ai_agent_memory_entries`:

- Post-run memory/reflection table for user/ticker/trade date.
- Can resolve raw/alpha returns after holding period.

## 21. Run State Machine

Trading Agents is async by design. The HTTP request only creates a run; a worker performs expensive analysis.

State transitions:

```text
queued -> running -> completed
queued -> running -> failed
queued/running -> cancelled (model supports status, cancellation API is not implemented in current public views)
```

Creation transaction:

1. Validate request.
2. Check disclaimer.
3. Resolve model profile and entitlement.
4. Enforce quota.
5. Create `AnalysisRun(status=queued)`.
6. Emit `run.queued`.
7. Register `transaction.on_commit(lambda: run_analysis_task.delay(run.id))`.

Worker transaction:

1. Lock run row.
2. Ignore if terminal.
3. Set `running`, `task_id`, `started_at`.
4. Emit `run.running`.
5. Run runtime.
6. Upsert result.
7. Mark completed and refresh cost.

Failure transaction:

1. Lock run row.
2. Set `failed`, `INTERNAL_ERROR`, safe message.
3. Set `completed_at`.
4. Emit `run.failed`.
5. Re-raise for Celery failure accounting.

Idempotency:

- Worker checks terminal status before doing work.
- Final result is `update_or_create`, so partial rows are promoted to final rows safely.

## 22. Runtime Config Snapshot Deep Dive

`create_analysis_run()` constructs `config_snapshot`. This is the most important boundary between web request and worker.

Snapshot groups:

Market:

- `market = VN`
- `analysis_date`
- `analysts`
- `market_rules`

Language:

- `output_language`
- `output_language_source`

VN financials:

- currency VND.
- default unit million VND.
- required statement types KQKD, CDKT, LCTT, CSTC.
- use CLAW ratios without rederiving.

VN news:

- required true.
- language vi.
- region VN.
- max age days 14.
- categories: stock market, business, macro, banking, real estate.
- max per source 30.
- minimum web news rows 2.
- Google fallback allowed.
- require source URL.

Data vendors:

- core stock APIs: claw.
- technical indicators: claw.
- fundamental data: claw.
- news: claw events and VN RSS.
- macro: claw.
- prediction markets: claw.

Model:

- `model_access`: safe entitlement summary.
- `model_profile_key`
- `model_tier`
- `llm_provider`
- `backend_url`
- `quick_think_llm`
- `deep_think_llm`
- `temperature`
- debate/risk/recur limits.

Graph:

- `graph_variant`
- `checkpoint_enabled`

Quota:

- `quota_snapshot`: daily/monthly/concurrent usage at admission.

Market rules snapshot:

- Also copied to `AnalysisRun.market_rules_snapshot` for direct access and audit.

## 23. Data Pack Pipeline

File: `backend/aiagents/data_pack.py`.

Purpose:

- Build deterministic CLAW data pack before graph execution.
- Give TradingAgents one consistent source of truth for market/fundamental/macro context.
- Avoid repeated or inconsistent indicator computation inside graph agents.

### 23.1 Pack Inputs

`build_data_pack(ticker, analysis_date, model_tier, lookback_days=260, max_quarters=None)`.

Tier behavior:

- low: default max quarters 4.
- premium: default max quarters 8.
- annual cashflow limit: low 3, premium 5.
- peer limit: low 2, premium 5.

### 23.2 Pack Sections

Profile:

- `get_ai_company_profile()`.
- Quality key: `profile`.

Peers:

- `get_ai_company_peers()`.
- Quality key: `peers`.

OHLCV:

- `get_ai_ohlcv(ticker, start_date, analysis_date)`.
- 260 calendar-day lookback by default.
- Quality key: `ohlcv`.

Indicators:

- Computed once from OHLCV via stockstats.
- Fixed indicators:
  - `close_10_ema`
  - `close_50_sma`
  - `close_200_sma`
  - `macd`
  - `macdh`
  - `rsi`
  - `boll`
  - `boll_ub`
  - `boll_lb`
  - `atr`
  - `vwma`
- Stored in `verified_snapshot`.
- Short series tail includes date, close, key moving averages, RSI, MACD.
- Quality key: `indicators`.

Fundamentals:

- `get_ai_fundamentals()`.
- Slim ratio/industry series by max periods.
- Quality key: `fundamentals`.

Statements:

- Income: `KQKD`, quarterly.
- Balance: `CDKT`, quarterly.
- Cashflow: `LCTT`, quarterly and annual.
- Slim statement reports keep fields matching key hints: revenue, profit, equity, CFO, cash, margin, debt, asset and Vietnamese equivalents.
- If no hints match, first 12 fields are kept to avoid empty quarter.

Cashflow summary:

- Tracks `cfa18`, `cfa26`, `cfa34`, `cfa35`, `cfa38`.
- Definitions distinguish period flow and point-in-time ending cash.
- Policy: prefer latest quarter; annual as completeness fallback.

Macro/market context:

- `get_ai_market_context()`.
- Quality key: `macro`.

Markdown packs:

- `market_markdown`
- `fundamentals_markdown`
- `macro_markdown`

These are injected into TradingAgents config as part of `vn_data_pack`.

### 23.3 DB Safety

Each CLAW call uses `safe_db_call_ex()`:

- A schema/query failure in one section should not abort the outer transaction.
- Prevents PostgreSQL `InFailedSqlTransaction` cascading into later pack sections.
- Quality marks section as `error` rather than crashing the entire pack build when possible.

### 23.4 Pack Cache

File: `backend/aiagents/pack_cache.py`.

Cache key:

- Versioned by `DATA_PACK_VERSION = v2`.
- Includes ticker, analysis_date and model_tier.
- Hash prefix: `aiagents:datapack:<digest>`.

Storage:

- Primary: Django cache.
- Fallback: JSON file under `AI_RESULTS_DIR/cache/packs`.
- File cache uses envelope `{expires_at, pack, data_pack_version}`.
- Legacy bare file packs are rejected to avoid immortal cache.

Cacheability:

- No top-level `error`.
- No `data_quality` value equal to `error`.
- OHLCV must be `ok` or `partial`.
- `verified_snapshot` must be non-empty.

TTL:

- `AI_DATA_PACK_CACHE_TTL_SEC`, default 6 hours.

Runtime wrapper:

- `data_pack_for_run(run)` checks cache, marks quality `cache=hit` on hit, builds and writes cache on miss.

## 24. News Pipeline

File: `backend/aiagents/news_cache.py`.

Purpose:

- Collect, dedupe, persist and serialize news rows before graph execution.
- Ensure news is a required analysis component, not an optional later fetch.

### 24.1 Company Name

`get_company_name_for_run(run)`:

- Uses CLAW company profile.
- Extracts `company_name`, `name`, `short_name`, `organ_name`, or `ticker_name`.
- Returns blank on import/query failure.

### 24.2 Sources and Precedence

`collect_news_rows_from_sources()` merges:

1. CLAW corporate events/dividends.
2. VN RSS rows.
3. AnySearch rows.
4. Google-like fallback rows from RSS collector.

Precedence is preserved during dedupe.

Corporate events:

- Source: `get_ai_corporate_events()`.
- Lookback: max(`vn_news.max_age_days`, 30).
- If no URL, creates stable synthetic `claw://corporate-event/<ticker>/<event_id>`.
- `source_quality = claw_events`.

VN RSS and Google fallback:

- Source: `aiagents.news_sources.collect_vn_news_rows()`.
- Uses categories, max age, max per source, min web rows and fallback flag from snapshot.

AnySearch:

- Source: `aiagents.anysearch_client.fetch_anysearch_rows_for_run()`.
- Enriched with industry name and peer tickers from CLAW.
- Peer limit is tier-aware.
- Quality metadata: `ok`, `partial`, `missing`, `disabled`, or `error`.
- AnySearch errors are non-fatal.

### 24.3 Dedupe

Dedupe key:

- URL if present.
- Otherwise title.
- Lowercased.

Rows are merged in precedence order, so higher-quality duplicate wins.

### 24.4 Persistence

`replace_run_news_items(run, rows)`:

- Deletes existing news rows for run.
- Builds `AnalysisNewsItem` objects.
- Skips rows missing title or source.
- Bulk creates.
- Returns rows ordered by `-published_at`, `id`.

`prefetch_news_rows_for_run(run)`:

- Gets company name.
- Collects rows and metadata.
- Persists rows.
- Returns serialized rows plus meta.

## 25. Partial Result Pipeline

File: `backend/aiagents/partial_results.py`.

Purpose:

- Persist customer-facing report sections while LangGraph is still running.
- Let frontend show useful output before final portfolio decision.

### 25.1 State Extraction

`extract_report_sections_from_state(state)` maps graph state fields:

- `market_report` -> `market`.
- `technical_report` -> `technical`.
- `fundamentals_report` -> `fundamentals`.
- `financials_report` -> `financials`.
- `news_report` -> `news`.
- `market_rules_report` -> `market_rules`.
- `compiled_brief` -> `brief`.
- `investment_debate_state.history` -> `research_debate`.
- `risk_debate_state.history` -> `risk_debate`.
- `final_trade_decision` -> `final`.
- `investment_plan` or `trader_investment_plan` -> `investment_plan`.

Only non-empty strings are included.

### 25.2 Upsert Behavior

`upsert_partial_result(run, sections)`:

- Locks existing `AnalysisResult` if present.
- Merges incoming sections over existing.
- Rebuilds `full_report_markdown`.
- If `final` appears, updates `final_decision`, `decision_label`, `summary_markdown`.
- If no final, sets summary to latest non-empty market/news/fundamentals/brief.
- Creates `AnalysisResult` with `decision_label=PENDING` if needed.
- Marks `data_sources.partial=true`.

### 25.3 Partial Events

Newly seen sections emit phase events:

- `market` -> `phase.market.completed`.
- `news` -> `phase.news.completed`.
- `fundamentals` -> `phase.fundamentals.completed`.
- `brief` -> `phase.briefing.completed`.
- `research_debate` -> `phase.debate.bull` and `phase.debate.bear`.
- `final` -> `phase.portfolio`.
- `investment_plan` -> `phase.manager` and `phase.trader`.

Summaries are truncated to 160-240 characters depending on section.

## 26. Frontend Polling and UI State

Files:

- `frontend/src/pages/company/CompanyAiAnalysisSection.tsx`
- `frontend/src/lib/hooks/useAiAnalysis.ts`
- `frontend/src/lib/api/aiAnalysis.ts`

### 26.1 Queries

Main hooks:

- `useAiCapabilities()`
- `useAiDisclaimer()`
- `useAiAnalyses(ticker)`
- `useCreateAiAnalysis()`
- `useAiAnalysisRun(runId)`
- `useAiAnalysisEvents(runId)`
- `useAiAnalysisResult(runId, enabled, options)`
- `useAiAnalysisComparison(ticker)`

Current run id:

- Prefer newly created mutation result id.
- Fallback to latest existing analysis for ticker.

Result polling:

- Result query starts as soon as run id exists.
- 409 `RESULT_NOT_READY` is treated as `null`, not fatal.
- While run is queued/running, result polling continues.
- Events that indicate section progress invalidate result query immediately.

### 26.2 UI Sections

`SECTION_ORDER`:

- market
- technical
- news
- fundamentals
- financials
- market_rules
- brief
- research_debate
- risk_debate
- investment_plan
- final

Auto-open behavior:

- When a new section key appears, UI opens it by default.
- Users can collapse sections individually.

### 26.3 Run Controls

`canStart` requires:

- disclaimer accepted.
- no pending create mutation.
- no active current run.
- selected model profile exists.

Run request:

- `ticker`
- `market=VN`
- `analysts=['market', 'news', 'fundamentals']`
- `model_profile_key=selectedProfile.key`

### 26.4 Tier UI

Model options:

- Derived from `capabilities.model_access.available_profiles`.
- Free vs premium comparison uses profile feature metadata.
- `downgrade_reason` maps to guest/email verification messaging.

Status UI:

- Shows status label.
- Shows progress bar based on latest event progress.
- Shows estimated cost from run.
- Shows partial marker while active and sections exist.

## 27. Phase Event Contract

File: `backend/aiagents/phase_events.py`.

Progress guide:

| Event | Progress |
| --- | ---: |
| `run.queued` | 5 |
| `run.running` | 10 |
| `phase.prefetch.started` | 12 |
| `phase.prefetch.completed` | 18 |
| `phase.market.started` | 20 |
| `phase.market.completed` | 35 |
| `phase.news.started` | 38 |
| `phase.news.completed` | 50 |
| `phase.fundamentals.started` | 52 |
| `phase.fundamentals.completed` | 70 |
| `phase.briefing.completed` | 72 |
| `phase.debate.bull` | 75 |
| `phase.debate.bear` | 80 |
| `phase.risk.aggressive` | 82 |
| `phase.risk.conservative` | 85 |
| `phase.risk.neutral` | 88 |
| `phase.manager` | 90 |
| `phase.trader` | 94 |
| `phase.portfolio` | 97 |
| `run.completed` | 100 |
| `run.failed` | 100 |

`emit_phase_event()`:

- clamps progress to 0-100.
- injects `phase`.
- injects `title_key`.
- optionally injects `section_key`.
- optionally injects `summary`.

Frontend maps `title_key` through i18n and falls back to event message/type.

## 28. Graph Variant and Model Profile Matrix

Files:

- `backend/aiagents/graph_variant.py`
- `backend/vendor/tradingagents/tradingagents/graph/setup.py`
- `backend/aiagents/management/commands/seed_ai_model_profiles.py`

### 28.1 Variant Resolution

`resolve_graph_variant_for_profile(profile)`:

1. If `AI_GRAPH_VARIANT` is set to valid value, force it for all profiles.
2. If no profile: `brief_debate`.
3. Premium profile: `full`.
4. Low profile: `brief_debate`.

Valid variants:

- `legacy`
- `brief_debate`
- `full`
- `slim`

### 28.2 Vendored Topologies

`legacy`:

- analysts -> bull/bear -> research manager -> trader -> risk -> portfolio manager.
- No briefing node.

`brief_debate`:

- analysts -> briefing -> bull/bear -> research manager -> trader -> risk -> portfolio manager.

`full`:

- Same topology as `brief_debate`.
- Depth differs through model profile round limits and model choice.

`slim`:

- analysts -> briefing -> research manager -> trader -> portfolio manager.
- Skips bull/bear and risk debate.

Important nuance:

- `full` does not add extra nodes versus `brief_debate`; it usually has stronger model/deeper rounds.
- Free `brief_debate` still runs risk loop if profile rounds allow it.
- Use `AI_GRAPH_VARIANT=slim` if free latency/timeouts need risk/debate skipped.

### 28.3 Profile Seeding

`seed_ai_model_profiles.py`:

Default low:

- key `free-1`.
- model from `AI_FREE_MODEL_1`, default `oc/deepseek-v4-flash-free`.
- name from `AI_FREE_MODEL_1_NAME`.
- daily 5, monthly 50, concurrent 1.
- default active low profile.

Premium:

- `premium-grok-4-5`, model from `AI_PREMIUM_GROK_LLM` or `AI_PREMIUM_QUICK_LLM`.
- `premium-gpt-5-5`, model from `AI_PREMIUM_GPT_LLM` or `AI_PREMIUM_DEEP_LLM`.
- daily 20, monthly 300, concurrent 2.
- requires verified email.
- debate/risk rounds from `AI_PREMIUM_DEBATE_ROUNDS`, `AI_PREMIUM_RISK_ROUNDS`.

Old active profiles not seeded in current command run are deactivated.

## 29. Usage, Cost and Pricing

Files:

- `backend/aiagents/callbacks.py`
- `backend/aiagents/costing.py`
- `backend/aiagents/management/commands/seed_llm_prices.py`

### 29.1 Usage Callback

`DbUsageCallbackHandler` hooks LangChain callbacks:

- `on_llm_start`: records start time and agent name from metadata/tags.
- `on_tool_start`: increments tool call counters.
- `on_llm_end`: extracts token usage and model metadata, calculates cost, writes `AnalysisUsage`.

Agent name source priority:

- `metadata.langgraph_node`
- `metadata.agent_name`
- tag `agent:<name>`
- callback default.

Usage extraction:

- `llm_output.token_usage`
- `llm_output.usage`
- message `usage_metadata`
- message `response_metadata.model_name/model`

Tool request counters:

- Counts LLM requested tool calls from final message tool calls.
- Used in observability summary.

### 29.2 Cost Calculation

`calculate_llm_cost(provider, model, input_tokens, output_tokens, as_of_date)`:

- If tokens missing: cost null, snapshot `missing_tokens`.
- Finds active `LlmModelPrice` effective for date.
- If price missing: cost null, snapshot `missing_price`.
- Computes input and output token cost per 1M tokens.
- Quantizes to 6 decimal places.

`refresh_run_cost(run)`:

- Sums non-null `AnalysisUsage.cost_usd`.
- Writes `AnalysisRun.estimated_cost_usd`.
- Defaults to `0.000000` when no priced usage rows.

### 29.3 Price Seeding

`seed_llm_prices <path>`:

- JSON file must be a list.
- Required fields:
  - `provider`
  - `model`
  - `input_usd_per_1m_tokens`
  - `output_usd_per_1m_tokens`
  - `effective_from`
- Optional:
  - `effective_to`
  - `currency`
  - `source_note`
  - `is_active`

Uniqueness is provider/model/effective_from.

## 30. Operational Runbook

### 30.1 Minimum Local/Prod Env

```env
AI_CELERY_QUEUE=aiagents
TRADINGAGENTS_PACKAGE_PATH=C:\Users\WE\Projects\TRADINGWEB\backend\vendor\tradingagents
AI_RESULTS_DIR=C:\Users\WE\Projects\TRADINGWEB\backend\media\aiagents
AI_LLM_PROVIDER=openai_compatible
AI_LLM_BACKEND_URL=https://example/v1
OPENAI_COMPATIBLE_API_KEY=...
AI_QUICK_THINK_LLM=...
AI_DEEP_THINK_LLM=...
```

Optional but important:

```env
AI_GRAPH_VARIANT=
AI_CHECKPOINT_ENABLED=false
AI_DATA_PACK_CACHE_ENABLED=true
AI_DATA_PACK_CACHE_TTL_SEC=21600
```

### 30.2 Required Services

- Django backend.
- Database.
- Celery worker running queue `aiagents`.
- Redis/Celery broker.
- LLM backend reachable from worker.
- CLAW DB/data services reachable from worker.

### 30.3 Bootstrap

Typical setup:

1. Run migrations.
2. Seed model profiles: `python manage.py seed_ai_model_profiles`.
3. Seed price rows if cost tracking is needed: `python manage.py seed_llm_prices prices.json`.
4. Start backend.
5. Start Celery worker with queue `aiagents`.
6. Accept disclaimer in UI.
7. Run a low/free ticker analysis first.

### 30.4 Debug Run Stuck Queued

Check:

- Celery worker is running.
- Worker listens to `AI_CELERY_QUEUE`.
- Broker URL is correct.
- `run.task_id` was set or remains blank.
- App logs around `transaction.on_commit` / Celery dispatch.

### 30.5 Debug Run Failed

Check:

- `AnalysisRun.error_code` and `AnalysisEvent run.failed`.
- Worker logs for original exception.
- LLM backend URL/key/model.
- `TRADINGAGENTS_PACKAGE_PATH` importability.
- CLAW data pack quality errors.
- Missing dependencies for indicator computation: pandas, stockstats.
- Token/model parse errors from OpenAI-compatible backend.

### 30.6 Debug No Partial Sections

Possible causes:

- Graph did not call `on_state_update`.
- State field names changed in vendored TradingAgents.
- `extract_report_sections_from_state()` does not map the new field.
- Graph failed before first analyst completed.
- Frontend is receiving 409 result but not invalidating on section events.

### 30.7 Debug Cost Zero

Possible causes:

- Usage callback did not receive token metadata.
- Provider/model in response metadata does not match `LlmModelPrice`.
- Price row missing or not effective for date.
- Cost rows exist but `cost_usd` is null.

### 30.8 Debug News Weakness

Check:

- `AnalysisNewsItem` rows for run.
- `data_sources.news_items_count`.
- `data_sources.anysearch`.
- AnySearch credentials and feature flag.
- RSS collector categories/max age/min rows.
- Corporate events availability for ticker.

## 31. Security and Privacy Boundaries

Public API must not expose:

- API keys.
- Authorization headers.
- backend URL.
- raw model ids.
- secret/env variables.
- raw full prompts.
- raw callback traces.
- internal filesystem result/cache paths.

Current protections:

- Capabilities expose profile keys/features, not raw model ids.
- Event serializer recursively redacts sensitive payload keys.
- Run serializer omits `config_snapshot`.
- Result serializer omits `final_state`.
- Errors use safe `INTERNAL_ERROR` message on worker failure.

Sensitive caveat:

- `config_snapshot` stores backend URL and raw model ids in DB by design for reproducibility. Treat DB/admin access as privileged.
- `AnalysisNewsItem.raw_payload` may store upstream row payloads; public result API does not expose news item rows directly.
- `AnalysisResult.final_state` is stored for debug/audit but not serialized publicly.

Ownership:

- All read endpoints filter by `tenant_key`.
- Auth users additionally filter by `user`.
- Guest rows require `user__isnull=True`.

## 32. Testing Surface

Existing relevant tests:

- `backend/aiagents/tests.py`
- `backend/aiagents/tests_chat_api.py` only for shared capability/disclaimer adjacency.
- `backend/vendor/tradingagents/tests/*`

Important tested/should-test themes:

- Disclaimer required before run creation.
- Guest low profile only.
- Premium entitlement and email verification.
- Capabilities do not expose backend URL or raw model ids.
- Quota concurrent/daily/monthly.
- Run creation snapshots profile config.
- Celery task moves run running/completed/failed.
- Partial result returns for running/failed when sections exist.
- Data pack quality and cache behavior.
- AnySearch metadata and news rows.
- Usage callback and cost calculation.
- Graph variant resolution.
- Vendored graph topology compatibility.

Suggested regression cases:

- Changing `AiModelProfile` after run creation should not change worker config.
- Failed prefetch section should not poison cache.
- Missing CLAW statement table should not abort full data pack.
- `AnalysisEvent.payload` with secret-like keys should redact recursively.
- `AnalysisResultView` should return 409 if no partial sections.
- A partial `AnalysisResult` should be promoted to final result without duplicate rows.
- Unknown `AI_GRAPH_VARIANT` should default/normalize safely.

## 33. Extension Points

Add a new analyst:

1. Add allowed value to `ALLOWED_ANALYSTS` in serializer.
2. Add analyst factory and tools in vendored TradingAgents if needed.
3. Ensure graph setup knows selected analyst key.
4. Add started/completed phase events.
5. Map state field in `extract_report_sections_from_state()`.
6. Add frontend section key/order/i18n.
7. Add tests for creation, graph state, partial result.

Add a new data pack section:

1. Add CLAW fetch wrapped by `safe_db_call_ex()`.
2. Add `data_quality` key.
3. Add markdown renderer or inject field under `vn_data_pack`.
4. Update cacheability rules if section is critical.
5. Add source metadata to final `data_sources`.

Add a new news source:

1. Add collector in `news_sources` or `news_cache`.
2. Normalize to shared row schema.
3. Decide precedence relative to CLAW/RSS/AnySearch/Google.
4. Add source quality marker.
5. Ensure dedupe key uses URL/title.
6. Add data_sources metadata.

Add a new graph variant:

1. Add to Django `VALID_GRAPH_VARIANTS`.
2. Add to vendored `GRAPH_VARIANTS`.
3. Update `GraphSetup.setup_graph()`.
4. Update `graph_variant_features()`.
5. Update profile/UI expectations and tests.

Add a cancellation endpoint:

1. Add view action with ownership check.
2. Decide Celery revoke behavior and worker cooperative cancellation.
3. Transition queued/running to cancelled.
4. Emit phase event.
5. Ensure partial result remains readable.

## 34. Key Architecture Decisions

1. Trading Agents runs async through Celery; request/response is only job creation.
2. `AnalysisRun.config_snapshot` freezes model, vendor, graph, quota and VN market rules.
3. User-facing model selection is profile-key based; raw model ids stay server-side.
4. News is required and prefetched before graph execution.
5. CLAW data pack is built before graph to reduce inconsistent agent fetches.
6. Partial results are persisted into the same `AnalysisResult` row later used for final output.
7. Timeline events are structured and i18n-keyed.
8. `brief_debate` and `full` have same topology; depth/model profile differentiates them.
9. Cost is usage-row driven and depends on effective-dated price rows.
10. AnySearch failures are non-fatal and represented as source quality metadata.
11. Data pack cache avoids caching error/poison packs.
12. Public serializers omit `config_snapshot` and `final_state`.
13. Worker failure messages are intentionally generic to users.
14. Vendored TradingAgents is an execution engine inside TRADINGWEB, not a separate service checkout.
15. Frontend polling treats 409 result as "not ready", not a fatal error.
