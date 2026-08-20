# AI Chatbot Architecture

> **HISTORICAL INVENTORY (RETIRED):** this file describes the pre-refactor `aiagents` Chat v1 codebase, which was removed during R1.8. It is not executable documentation. Use [`BIG_REFACTOR.md`](./BIG_REFACTOR.md) and [`refactor/R1_IMPLEMENTATION_PLAN.md`](./refactor/R1_IMPLEMENTATION_PLAN.md) for the active Chat v2 architecture; Trading Agents remains in `aiagents`.

Tài liệu này mô tả kiến trúc hiện tại của công cụ AI Chatbot trong TRADINGWEB, dựa trên codebase tại thời điểm đọc repo. Chatbot là một tool độc lập trong Django app `aiagents`, dùng session/message realtime và không tạo hoặc phụ thuộc `AnalysisRun` của Trading Agents.

## Cách đọc nhanh

- Nếu cần hiểu tổng quan: đọc mục 0-8 và sequence diagram ở mục 16.
- Nếu cần tích hợp frontend/backend: đọc mục 17, 20 và 26.
- Nếu cần debug production: đọc mục 7, 19, 27, 28 và 29.
- Nếu cần sửa orchestrator legacy: đọc mục 21, 23, 24 và 25.
- Nếu cần bật hoặc sửa Agents SDK runtime: đọc mục 22, 23, 30 và 31.
- Nếu cần kiểm tra data/privacy boundary: đọc mục 3, 18 và 28.

## 0. Tổng quan kiến trúc hiện tại

### 0.1 Runtime architecture

Nguyên tắc vận hành hiện tại là **một conversational authority và một logical publication authority**, nhưng dùng execution policy theo từng obligation. LLM không tự cấp quyền, tự mở rộng scope hay tự publish draft chưa qua evidence gate.

```mermaid
flowchart TB
    USER["Người dùng"] --> UI["AI Chat UI\nKhông bắt buộc nhập symbol"]
    UI --> API["Chat REST API + SSE stream"]

    subgraph ENTRY["1. Admission và phạm vi"]
        API --> AUTH["Authentication / tenant / entitlement"]
        AUTH --> QUOTA["Redis admission\nquota + concurrent limit"]
        QUOTA --> SESSION["ChatSession + conversation context"]
    end

    subgraph CONTROL["2. Control plane — single logical writer"]
        SESSION --> INTERPRET["Interpretation proposal"]
        INTERPRET --> ROUTER["Deterministic route correction"]
        ROUTER --> COMPILER["ExecutionPlan compiler"]
        COMPILER --> OBLIGATIONS["Atomic obligations\nentity × metric × period"]
        OBLIGATIONS --> POLICY{"Execution policy\nper obligation"}
    end

    subgraph EXECUTION["3. Execution plane — minimum sufficient autonomy"]
        POLICY -->|"Structured fact / comparison / screen"| DIRECT["Generic direct structured executor"]
        POLICY -->|"Market regime"| REGIME["Deterministic market-regime executor"]
        POLICY -->|"News / outlook / directional"| RESEARCH["Bounded research scheduler"]

        DIRECT --> TOOLS["Typed tool registry"]
        REGIME --> TOOLS
        RESEARCH --> TOOLS
        DIRECT --> RENDER["Deterministic renderer"]
        REGIME --> RENDER

        TOOLS --> DBTOOLS["CLAW data tools\nfinancials · OHLCV · Factor IC\nmarket · macro"]
        TOOLS --> SEARCH["AnySearch\nnews · policy · industry"]

        DBTOOLS --> PG["PostgreSQL\nprimary structured source"]
        SEARCH --> WEB["Trusted web sources"]

        RESEARCH --> REQUIRED["Collect required evidence first"]
        REQUIRED --> PRE_GATE{"Pre-synthesis\nevidence gate"}
        PRE_GATE -->|"Structured evidence đủ"| MANAGER["Research Manager\nclosed-evidence synthesis"]
        PRE_GATE -->|"Cần research prose"| SPECIALISTS["Bounded specialists\nFundamental · Quant · Technical\nMacro · News"]
        PRE_GATE -->|"Thiếu / lỗi evidence"| DEGRADE["Insufficient / partial response"]

        SPECIALISTS --> CONTRACT["Pydantic SpecialistReport\n1 bounded repair nếu schema lỗi"]
        CONTRACT --> MANAGER
    end

    subgraph TRUST["4. Evidence, validation và publication"]
        DBTOOLS --> LEDGER["Evidence ledger\nreceipts · freshness · provenance"]
        SEARCH --> LEDGER
        DIRECT --> LEDGER
        REGIME --> LEDGER
        CONTRACT --> LEDGER

        MANAGER --> FINAL_GATE{"Final evidence gate"}
        FINAL_GATE -->|"Premium directional / risk cao"| VERIFIER["Evidence-bound verifier"]
        VERIFIER --> FINALIZER["Closed-evidence finalizer"]
        FINAL_GATE -->|"Không cần verifier"| FINALIZER
        FINAL_GATE -->|"Evidence insufficient"| DEGRADE

        FINALIZER --> ANSWER_STATE{"Answer state"}
        ANSWER_STATE -->|"full"| FULL["Full answer"]
        ANSWER_STATE -->|"conditional"| CONDITIONAL["Conditional / watchlist"]
        DEGRADE --> INSUFFICIENT["Insufficient evidence"]
        RENDER --> SSE["Final SSE response"]
        FULL --> SSE["Final SSE response"]
        CONDITIONAL --> SSE
        INSUFFICIENT --> SSE
    end

    subgraph CROSS["Cross-cutting controls"]
        BUDGET["Token · tool-call · search budget"]
        TIMEOUT["Deadline · cancellation · retry policy"]
        CAPACITY["Shared LLM provider capacity"]
        TRACE["Usage · tool trace · execution timeline"]
    end

    BUDGET -.-> POLICY
    TIMEOUT -.-> RESEARCH
    CAPACITY -.-> MANAGER
    SSE --> TRACE

    subgraph SEPARATION["Product boundaries"]
        TA["Trading Agents\nAnalysisRun · Celery · debate graph"]
        RAG["RAG / Knowledge Base\nFuture — chưa active"]
    end

    TA -.->|"chỉ share provider capacity\nvà market data"| PG
    RAG -.->|"future typed retrieval tool"| TOOLS
    TA -.- NO_SHARE["Không dùng ChatSession,\nchat plan hay chatbot Manager"]
```

Các route quan trọng:

| Request type | Execution path | Publish policy |
| --- | --- | --- |
| Financial fact, comparison, screener | Direct structured executor → database | Deterministic renderer khi coverage đủ |
| Market regime | Market data → deterministic rule | 0 LLM token; nêu rõ giới hạn snapshot |
| News, catalyst, policy | AnySearch coverage loop → evidence → Manager | Chỉ dùng source đã được kiểm tra policy |
| Directional ticker view | Fundamental + Factor IC + Technical bắt buộc → Manager | Thiếu pillar: không publish buy/sell view |
| Macro/sector outlook | Macro DB primary + research source | DB thiếu required series: safe degradation |

### 0.2 Tech stack architecture

```mermaid
flowchart TB
    subgraph CLIENT["Browser client"]
        BROWSER["Browser"]
        FE["React 19 + TypeScript 5.9"]
        VITE["Vite 7"]
        UIKIT["Radix UI + Tailwind CSS"]
        STATE["TanStack Query + Zustand"]
        SSE_CLIENT["fetch POST + ReadableStream\nSSE parser + AbortController"]

        BROWSER --> FE
        VITE --> FE
        FE --> UIKIT
        FE --> STATE
        STATE --> SSE_CLIENT
    end

    subgraph BACKEND["Python backend"]
        DJANGO["Django 6"]
        DRF["Django REST Framework 3.16"]
        JWT["SimpleJWT / tenant ownership"]
        CHAT_API["Chat REST + SSE views"]
        RUNTIME["Custom control plane\nchat runtime / policy / gates"]
        PYDANTIC["Pydantic contracts"]

        DJANGO --> DRF
        DRF --> JWT
        JWT --> CHAT_API
        CHAT_API --> RUNTIME
        PYDANTIC -.-> RUNTIME
    end

    SSE_CLIENT -->|"authenticated POST + SSE"| CHAT_API

    subgraph AGENTS["LLM runtime"]
        SDK["OpenAI Agents SDK 0.18.1"]
        RUNNER["Runner.run\nManager + bounded specialists"]
        ADAPTER["OpenAIChatCompletionsModel"]
        OPENAI["OpenAI Python SDK\nAsyncOpenAI"]
        PROFILE["AiModelProfile\nmodel tier + entitlement"]

        SDK --> RUNNER
        RUNNER --> ADAPTER
        PROFILE --> ADAPTER
        ADAPTER --> OPENAI
    end

    RUNTIME --> SDK
    OPENAI -->|"Chat Completions API"| LLM["OpenAI-compatible LLM endpoint"]

    subgraph DATA["Data and external services"]
        POSTGRES["PostgreSQL\npsycopg 3"]
        CHAT_DATA["ChatSession · ChatMessage\nChatToolCall · ChatUsage"]
        CLAW["CLAW financial / market / IC data"]
        REDIS["Redis + django-redis"]
        ANYSEARCH["AnySearch API"]
        SOURCES["Trusted public sources"]

        POSTGRES --> CHAT_DATA
        POSTGRES --> CLAW
        ANYSEARCH --> SOURCES
    end

    RUNTIME --> CHAT_DATA
    RUNTIME --> CLAW
    RUNTIME --> REDIS
    RUNTIME --> ANYSEARCH

    subgraph OPS["Operations and quality"]
        LOGS["Django structured logs"]
        READINESS["Production readiness command"]
        E2E["Live E2E evaluator"]
        TESTS["Django regression + Playwright"]

        RUNTIME --> LOGS
        READINESS --> REDIS
        READINESS --> POSTGRES
        E2E --> RUNTIME
        TESTS --> FE
        TESTS --> RUNTIME
    end

    subgraph OUTSIDE["Not the chatbot request executor"]
        CELERY["Celery + Redis"]
        TRADING["Trading Agents\nAnalysisRun / debate jobs"]
        FUTURE_RAG["Graph RAG / KB\nFuture only"]

        CELERY --> TRADING
        TRADING --> POSTGRES
    end

    REDIS -.->|"shared capacity isolation"| CELERY
    FUTURE_RAG -.->|"not active"| RUNTIME
```

| Layer | Công nghệ đang dùng |
| --- | --- |
| Frontend | React 19, TypeScript 5.9, Vite 7, TanStack Query, Zustand, Radix UI, Tailwind CSS |
| Stream transport | `fetch` POST, `ReadableStream`, SSE parser, `AbortController` |
| Backend API | Python, Django 6, Django REST Framework 3.16, SimpleJWT |
| Agent / model integration | OpenAI Agents SDK 0.18.1, OpenAI Python SDK `AsyncOpenAI`, OpenAI-compatible Chat Completions API |
| Contracts | Pydantic schemas for plan, tool args/results, specialist report và final claims |
| Persistence | PostgreSQL qua psycopg 3; ChatSession/Message/ToolCall/Usage tách AnalysisRun |
| Cache / capacity | Redis qua `django-redis`; admission, quota và provider-capacity isolation |
| Research | CLAW structured data services, AnySearch và trusted-source policy |
| Background processing | Celery + Redis thuộc Trading Agents; không phải Chatbot request executor chính |
| Future | RAG/Knowledge Base chưa active và sẽ vào qua typed retrieval tools |

## Mục lục

0. Tổng quan kiến trúc hiện tại
1. Phạm vi
2. Entry Points
3. Data Model
4. Request Identity và Access Control
5. Session Lifecycle
6. Streaming Turn Lifecycle
7. Quota và Inflight Control
8. Orchestrator Modes
9. Tool Layer
10. LLM Layer
11. Frontend State Flow
12. Settings Chính
13. Error Handling Contract
14. Observability và Persistence
15. Source Map
16. High-Level Sequence
17. API Contract Chi Tiết
18. Database Schema Deep Dive
19. Server-Side Turn State Machine
20. SSE Protocol Deep Dive
21. Legacy Hybrid Orchestrator Deep Dive
22. Agents SDK Runtime Deep Dive
23. Tool Registry Detail
24. Safety Architecture
25. LLM Client Detail
26. Frontend Hook State Machine
27. Configuration Matrix
28. Security and Privacy Boundaries
29. Operational Runbook
30. Testing Surface
31. Extension Points
32. Key Architecture Decisions

## 1. Phạm vi

AI Chatbot phục vụ hội thoại trực tiếp trên trang AI TOOLS:

- Chat theo ngữ cảnh thị trường VN khi không có ticker.
- Chat theo ngữ cảnh một mã cổ phiếu khi người dùng vào `/ai/<TICKER>`.
- Stream câu trả lời qua Server-Sent Events bằng `fetch` POST, không dùng bare `EventSource`.
- Có thể gọi dữ liệu nội bộ CLAW, Factor IC, screener và web/news search có gate.
- Dùng chung model profile, entitlement và disclaimer với AI tools, nhưng lưu lịch sử chat bằng bảng riêng.

Các boundary quan trọng:

- Không enqueue Celery job.
- Không gọi `TradingAgentsGraph`.
- Không ghi `AnalysisRun`, `AnalysisResult`, `AnalysisEvent`.
- Không expose API key, `backend_url`, raw provider model id hoặc raw provider payload cho frontend.

## 2. Entry Points

Frontend:

- `frontend/src/pages/AiToolsPage.tsx`: màn hình AI TOOLS, tab `chatbot` và `trading_agents`.
- `frontend/src/pages/company/AiChatPanel.tsx`: UI chat, model selector, quota badge, accept risk notice, input composer, stop stream.
- `frontend/src/lib/api/aiChat.ts`: API client cho session CRUD, message history, quota và SSE stream.
- `frontend/src/lib/hooks/useAiChat.ts`: state machine phía client cho session, local optimistic messages, stream token, tool chips, abort/cancel.

Backend routing:

- `backend/config/urls.py`: mount `aiagents.urls` dưới `/api/v1/ai/`.
- `backend/aiagents/urls.py`: mount chatbot dưới `/api/v1/ai/chat/`.
- `backend/aiagents/chat_views.py`: REST + SSE views cho chatbot.

Public endpoints:

- `GET /api/v1/ai/capabilities/`: trả `model_access` và block `chat`.
- `GET /api/v1/ai/disclaimer/`
- `POST /api/v1/ai/disclaimer/accept/`
- `GET /api/v1/ai/chat/sessions/`
- `POST /api/v1/ai/chat/sessions/`
- `GET /api/v1/ai/chat/sessions/<session_id>/`
- `PATCH /api/v1/ai/chat/sessions/<session_id>/`
- `DELETE /api/v1/ai/chat/sessions/<session_id>/`
- `GET /api/v1/ai/chat/sessions/<session_id>/messages/`
- `POST /api/v1/ai/chat/sessions/<session_id>/messages/stream`
- `GET /api/v1/ai/chat/quota/`

## 3. Data Model

Các bảng chatbot nằm trong `backend/aiagents/models.py`, phần `AI TOOLS Chatbot`.

`ChatSession`

- Bảng: `ai_chat_sessions`.
- Đại diện một thread chat của tenant.
- Field chính: `tenant_key`, `user`, `ticker`, `market`, `title`, `status`, `model_profile_key`, `model_tier`, `output_language`, `config_snapshot`, `disclaimer_version`.
- `ticker = null/blank` nghĩa là market-mode session.
- `status = active | archived`; delete endpoint là soft archive.

`ChatMessage`

- Bảng: `ai_chat_messages`.
- Lưu user/assistant/system message.
- Assistant message được tạo trước với `status=streaming`, sau đó finalize thành `completed`, `failed`, hoặc `cancelled`.
- Field chính: `role`, `content`, `status`, `model_profile_key`, `error_code`, `error_message`, `metadata`.

`ChatToolCall`

- Bảng: `ai_chat_tool_calls`.
- Lưu slim args/result cho tool đã chạy.
- Không lưu secret/raw payload.
- Field chính: `tool_name`, `args_slim`, `result_slim`, `ok`, `error_code`, `latency_ms`.

`ChatUsage`

- Bảng: `ai_chat_usage`.
- Lưu token/cost/latency theo session/message/agent.
- `agent_name` gồm các bucket như `router`, `answer`, `tool_loop`, `search`; Agents SDK runtime cũng ghi usage theo agent/specialist.

Các bảng dùng chung với Trading Agents:

- `AiModelProfile`: model tier, provider, model ids, quota limit.
- `AiModelEntitlement`: entitlement premium theo user.
- `AnalysisDisclaimerAcceptance`: risk disclaimer theo `tenant_key` và version.
- `LlmModelPrice`: pricing để tính cost khi có usage.

## 4. Request Identity và Access Control

Identity được resolve bằng `backend/aiagents/identity.py`:

- Authenticated user: `tenant_key = user:<id>`.
- Guest: session-scoped tenant key, ví dụ `guest:<...>`.

Model access dùng `backend/aiagents/entitlements.py`:

- Guest chỉ dùng default low profile.
- User thường dùng low profile.
- Premium cần `AiModelEntitlement` hiện hành và, nếu profile yêu cầu, email đã verify.
- Frontend chỉ gửi `model_profile_key`; backend tự resolve thành provider/model/backend URL.

Chat session ownership luôn filter theo `tenant_key`; nếu có `user`, filter thêm `user`, nếu guest thì `user__isnull=True`.

## 5. Session Lifecycle

Code chính: `backend/aiagents/chat_services.py`.

Luồng tạo/resume session:

1. Frontend gọi `ensureAiChatSession()` trong `aiChat.ts`.
2. Client list session active theo ticker hoặc market mode.
3. Nếu có session active, reuse; nếu model profile thay đổi, PATCH session.
4. Nếu chưa có, POST `/ai/chat/sessions/`.
5. Backend resolve language, model profile, access và tạo `ChatSession`.

`config_snapshot` của chat session lưu metadata an toàn:

- market, output language, model profile key/tier.
- model access summary.
- ticker và session mode.
- Không lưu API key, authorization material, raw backend URL.

## 6. Streaming Turn Lifecycle

Endpoint chính: `ChatMessageStreamView.post()` trong `backend/aiagents/chat_views.py`.

Pre-stream guard:

1. Check `AI_CHAT_ENABLED`; nếu false trả JSON `CHAT_DISABLED`.
2. Resolve identity.
3. Check risk disclaimer; nếu chưa accept trả `DISCLAIMER_REQUIRED`.
4. Check session ownership và archived state.
5. Validate request body bằng `ChatStreamRequestSerializer`.
6. Validate message length bằng `validate_content_length()`.
7. Optional update language/model profile trên session.
8. Admit quota/inflight qua Redis trước khi mở SSE.
9. Tạo user message completed và assistant message streaming.

SSE event contract:

- `meta`: trả `user_message_id`, `assistant_message_id`, `session_id`, `model_profile_key`.
- `tool_start`: chỉ expose `tool_name`.
- `tool_end`: chỉ expose `tool_name`, `ok`, và riêng Factor IC có safe `coverage`.
- `token`: text chunk của assistant.
- `error`: safe error code/message.
- `done`: finish reason và final status.

Các event name bị allowlist bởi `SSE_EVENT_TYPES`; event không hợp lệ bị suppress thành `error`.

Disconnect/cancel:

- Client abort dùng `AbortController` trong `useAiChat.ts`.
- Backend phát hiện `request.closed`, `GeneratorExit` hoặc cancel event.
- Assistant message được finalize `cancelled`.
- Redis inflight counter luôn release trong `finally`.

## 7. Quota và Inflight Control

Code chính: `backend/aiagents/chat_quotas.py`.

Quota theo message count:

- Guest: `AI_CHAT_DAILY_MESSAGE_LIMIT_GUEST`, `AI_CHAT_MONTHLY_MESSAGE_LIMIT_GUEST`.
- Free/low: `AI_CHAT_DAILY_MESSAGE_LIMIT_FREE`, `AI_CHAT_MONTHLY_MESSAGE_LIMIT_FREE`.
- Premium: `AI_CHAT_DAILY_MESSAGE_LIMIT_PREMIUM`, `AI_CHAT_MONTHLY_MESSAGE_LIMIT_PREMIUM`.

Concurrent admission:

- Redis key global: `chat:global_inflight`.
- Redis key tenant: `chat:tenant_inflight:<tenant_key>`.
- Global cap: `AI_CHAT_GLOBAL_INFLIGHT`.
- Tenant cap: `AI_CHAT_CONCURRENT_FREE` hoặc `AI_CHAT_CONCURRENT_PREMIUM`.
- TTL = soft timeout + 30s.
- Release dùng Lua/best-effort `DECR` với floor tại 0 để tránh counter âm.

Nếu Redis unavailable, chat fail-closed với `CHAT_BUSY`.

## 8. Orchestrator Modes

Dispatcher nằm ở `backend/aiagents/chat_orchestrator.py`:

- `AI_CHAT_ORCHESTRATOR_MODE=legacy`: dùng hybrid deterministic/router path.
- `AI_CHAT_ORCHESTRATOR_MODE=agents`: dùng Agents SDK manager/specialist runtime.
- `AI_CHAT_ORCHESTRATOR_MODE=canary`: stable hash theo tenant để chọn Agents runtime theo `AI_CHAT_AGENT_CANARY_PERCENT`.
- `AI_CHAT_AGENT_FALLBACK_LEGACY=true`: nếu Agents runtime lỗi thì fallback legacy.

> **Runtime posture:** hai diagram ở mục 0 mô tả Agents SDK route đầy đủ. Mode thực thi là deployment-controlled: `legacy`, `agents` hoặc `canary`. Legacy là rollback-compatible path; không được suy ra mode đang chạy chỉ từ default trong `settings.py` hay một file `.env` template. Kiểm tra `/api/v1/ai/capabilities/` hoặc `check_chat_production_readiness` trên environment đang chạy trước khi kết luận.

### Legacy Hybrid Path

Code chính: `run_legacy_chat_turn()`.

Luồng:

1. Xác định language và ticker từ session, message hiện tại hoặc history gần nhất.
2. Hard-refuse trước tool nếu user yêu cầu nội dung bị cấm như guarantee/suitability/execution.
3. Nếu câu hỏi cần ticker nhưng session/message không có ticker, short-circuit `TICKER_REQUIRED`.
4. Load chat history và prior tool evidence.
5. Chọn structured tools bằng keyword; nếu keyword miss thì gọi router LLM trả JSON allowlist-only.
6. Execute tools theo cap `AI_CHAT_MAX_TOOLS_PER_TURN`.
7. Gated web/news search bằng `need_search()` và per-turn search budget.
8. Build answer prompt gồm history, prior evidence, tool results, search results.
9. Gọi answer LLM, empty-retry/fallback nếu cần.
10. Post-check safety và append safety footer.
11. Persist tool calls và usage.

Legacy path có tính deterministic cao, phù hợp free/default vì tool selection được kiểm soát chặt.

### Agents SDK Path

Code chính:

- `backend/aiagents/chat_agent_runtime.py`
- `backend/aiagents/chat_manager.py`
- `backend/aiagents/chat_specialists.py`
- `backend/aiagents/chat_agent_tools.py`
- `backend/aiagents/chat_agent_context.py`
- `backend/aiagents/chat_tool_policy.py`
- `backend/aiagents/chat_tool_contracts.py`
- `backend/aiagents/chat_execution_policy.py`

Luồng Agents runtime:

1. Reuse legacy short-circuit cho hard-refuse và ticker-required.
2. Build `ChatAgentContext` với tenant/session/ticker/tier/language/tool budget/cancel event và `EvidenceLedger`.
3. Planner/native plan tạo `ResearchPlan`; compiler biến plan thành server-validated `ExecutionPlan` và atomic obligations.
4. Required deterministic evidence chạy trước. Tool contract quyết định capability nào được direct structured executor xử lý.
5. Pre-synthesis gate dừng ngay khi required evidence thiếu, stale hoặc gặp lỗi không thể recover.
6. Structured-only branch bỏ specialist LLM; evidence được chuyển cho một Manager. Research branch mới chạy bounded specialists/pre-consult khi policy cho phép.
7. Specialist output phải qua Pydantic `SpecialistReport`; sai schema chỉ có một repair attempt, sau đó fallback từ accepted ledger evidence.
8. Manager chỉ tổng hợp closed evidence; verifier chỉ chạy cho directional Premium hoặc route có policy/risk yêu cầu.
9. Final gate có thể hạ output thành conditional/watchlist hoặc insufficient; không publish draft chưa qua gate.
10. Persist `ChatToolCall`, `ChatUsage`, compact evidence/agent metadata và thesis snapshot rồi mới emit final SSE content.

Budget trong Agents path:

- `ToolBudget` giới hạn total tool calls, search calls, duplicate arg fingerprint.
- Non-search tool được gọi một lần mỗi specialist.
- Search có budget riêng và coverage loop cho ticker news.
- Dynamic policy vẫn server-side; model-visible schema ổn định để tránh provider behavior lỗi khi tool biến mất giữa turn.

Specialist domains:

- fundamental: company profile, fundamentals, health score, company events.
- quantitative: Factor IC stock/market, screener.
- market_macro: market context, moneyflow, Factor IC market.
- technical: OHLCV summary.
- news_industry: company profile, company events, search.

## 9. Tool Layer

Tool registry nằm ở `backend/aiagents/chat_tools.py`.

Registered tools:

- `get_company_profile`: CLAW company profile.
- `get_ohlcv_summary`: OHLCV tail và indicators.
- `get_fundamentals`: fundamentals và financial statements slim.
- `get_financial_facts`: factual financial metrics theo entity × metric × period.
- `get_health_score`: health score.
- `get_company_events`: corporate events/dividends.
- `get_market_context`: market/macro context.
- `get_macro_series`: released macro series từ database primary.
- `get_market_moneyflow`: market-level moneyflow.
- `get_market_daily_summary`: VN-Index, breadth và turnover snapshot.
- `rank_cash_dividend_yield`: ranking cash-dividend yield từ structured data.
- `get_factor_ic_stock_snapshot`: Factor IC cho mã thuộc VN100.
- `get_factor_ic_market`: Factor IC market board.
- `screen_stocks`: whitelist screener trên stock overview.
- `search_web_news`: intent-gated web/news search.

Safety controls:

- Tool payload có `_safe_cap()` để giới hạn kích thước.
- `screen_stocks` chỉ nhận whitelist filter keys và limit tối đa 50.
- Ticker-bound tool trả `TICKER_REQUIRED` nếu thiếu ticker.
- `search_web_news` không được chọn bằng keyword/router free-form; chỉ chạy qua search gate hoặc Agents policy.
- Tool result gửi qua SSE là slim metadata, không gửi raw payload.

## 10. LLM Layer

Legacy path gọi:

- `backend/aiagents/chat_llm.py`: chat completion, empty retry, chain-of-thought filter.
- Model profile lấy từ `AiModelProfile` qua session `model_profile_key`.

Agents path gọi:

- `backend/aiagents/chat_agent_model.py`: build model handle cho OpenAI-compatible backend.
- OpenAI Agents SDK `Runner` trong `chat_agent_runtime.py`.

Toàn bộ secret/provider config nằm server-side trong settings/model profile. Frontend không nhận raw model id hoặc backend URL.

## 11. Frontend State Flow

`AiChatPanel`:

1. Query capabilities và disclaimer.
2. Nếu `chat.enabled=false`, chỉ hiển thị disabled shell.
3. Nếu chưa accept disclaimer, hiển thị risk notice.
4. Khi ready, hook `useAiChat()` resume/create session.
5. User gửi message; hook tạo local message, gọi `streamMessage()`.
6. `streamMessage()` parse SSE incrementally bằng `consumeSseBuffer()`.
7. Token append vào assistant message đang streaming.
8. Tool events hiển thị active tool chips và Factor IC chip.
9. `done` finalize UI; quota query invalidated.
10. Stop button abort stream; backend finalize cancelled.

Auth:

- `streamMessage()` dùng `credentials: include`.
- Nếu có access token thì thêm Bearer.
- Nếu 401, refresh token một lần rồi retry.

## 12. Settings Chính

Settings nằm trong `backend/config/settings.py` và `.env.example`.

Core:

- `AI_CHAT_ENABLED`
- `AI_CHAT_STREAMING=sse`
- `AI_CHAT_MAX_TOOLS_PER_TURN`
- `AI_CHAT_HISTORY_MESSAGES`
- `AI_CHAT_MAX_CONTENT_CHARS`

Tool/search flags:

- `AI_CHAT_FACTOR_IC_ENABLED`
- `AI_CHAT_SCREENER_ENABLED`
- `AI_CHAT_ANYSEARCH_ENABLED`
- `AI_CHAT_ANYSEARCH_MAX_PER_TURN`
- `AI_CHAT_ANYSEARCH_MAX_RESULTS`
- `AI_CHAT_ANYSEARCH_TIMEOUT_SEC`
- `AI_CHAT_ANYSEARCH_CACHE_TTL_SEC`

Quota/concurrency:

- `AI_CHAT_GLOBAL_INFLIGHT`
- `AI_CHAT_CONCURRENT_FREE`
- `AI_CHAT_CONCURRENT_PREMIUM`
- `AI_CHAT_DAILY_MESSAGE_LIMIT_*`
- `AI_CHAT_MONTHLY_MESSAGE_LIMIT_*`
- `AI_CHAT_TURN_SOFT_TIMEOUT_SEC_FREE`
- `AI_CHAT_TURN_SOFT_TIMEOUT_SEC_PREMIUM`

Agents runtime:

- `AI_CHAT_ORCHESTRATOR_MODE`
- `AI_CHAT_AGENT_FALLBACK_LEGACY`
- `AI_CHAT_AGENT_CANARY_PERCENT`
- `AI_CHAT_AGENT_MAX_TURNS_FREE`
- `AI_CHAT_AGENT_MAX_TURNS_PREMIUM`
- `AI_CHAT_AGENT_MAX_SPECIALISTS_FREE`
- `AI_CHAT_AGENT_MAX_SPECIALISTS_PREMIUM`
- `AI_CHAT_AGENT_MAX_SPECIALIST_TURNS_FREE`
- `AI_CHAT_AGENT_MAX_SPECIALIST_TURNS_PREMIUM`
- `AI_CHAT_AGENT_SEARCH_CALLS_FREE`
- `AI_CHAT_AGENT_SEARCH_CALLS_PREMIUM`
- `AI_CHAT_AGENT_PARALLEL_SPECIALISTS`

## 13. Error Handling Contract

Common JSON errors before stream:

- `CHAT_DISABLED`
- `DISCLAIMER_REQUIRED`
- `MODEL_PROFILE_FORBIDDEN`
- `SESSION_ARCHIVED`
- `AI_CHAT_CONTENT_EMPTY`
- `AI_CHAT_CONTENT_TOO_LONG`
- `AI_CHAT_QUOTA_EXCEEDED`
- `CHAT_BUSY`
- `AI_CONCURRENT_CHAT_LIMIT`

SSE errors during stream:

- `TURN_ERROR`
- `AGENT_TURN_ERROR`
- tool-specific safe codes.

Frontend maps these errors in `AiChatPanel.mapChatError()`.

## 14. Observability và Persistence

Chat metrics are emitted through `backend/aiagents/chat_metrics.py` from orchestrator/runtime paths.

Persisted audit surfaces:

- Message history: `ChatMessage`.
- Tool audit: `ChatToolCall`.
- Token/cost: `ChatUsage`.
- Agent metadata: assistant message `metadata.agent_run`.
- Thesis snapshot: assistant message metadata key from `chat_thesis_snapshot.py`.

## 15. Source Map

Backend:

- `backend/aiagents/chat_views.py`: REST/SSE endpoints.
- `backend/aiagents/chat_services.py`: session and turn lifecycle.
- `backend/aiagents/chat_quotas.py`: message quota and Redis inflight.
- `backend/aiagents/chat_orchestrator.py`: legacy hybrid dispatcher and public `run_chat_turn()`.
- `backend/aiagents/chat_tools.py`: structured tool registry.
- `backend/aiagents/chat_search.py`, `chat_search_research.py`: gated search.
- `backend/aiagents/chat_agent_runtime.py`: Agents SDK runtime.
- `backend/aiagents/chat_agent_tools.py`: Agents SDK FunctionTool adapters.
- `backend/aiagents/chat_agent_context.py`: tool budget, evidence ledger context.
- `backend/aiagents/chat_tool_policy.py`: domain tool policy.
- `backend/aiagents/chat_safety.py`: refusal/footer/post-check.
- `backend/aiagents/chat_llm.py`: LLM completion wrapper.
- `backend/aiagents/models.py`: chat tables and shared model profile tables.

Frontend:

- `frontend/src/pages/AiToolsPage.tsx`
- `frontend/src/pages/company/AiChatPanel.tsx`
- `frontend/src/lib/api/aiChat.ts`
- `frontend/src/lib/hooks/useAiChat.ts`
- `frontend/src/lib/api/aiAnalysis.ts` for shared capabilities/disclaimer types.
- `frontend/src/lib/hooks/useAiAnalysis.ts` for shared capabilities/disclaimer queries.

## 16. High-Level Sequence

```mermaid
sequenceDiagram
    participant U as User
    participant FE as AiChatPanel/useAiChat
    participant API as ChatMessageStreamView
    participant Redis as Redis inflight
    participant DB as ai_chat_* tables
    participant OR as Chat Orchestrator
    participant Tool as CLAW/Search Tools
    participant LLM as LLM/Agents SDK

    U->>FE: Send message
    FE->>API: POST /ai/chat/sessions/{id}/messages/stream
    API->>API: Check enabled, disclaimer, session, length
    API->>Redis: Admit global + tenant inflight
    API->>DB: Insert user completed + assistant streaming
    API-->>FE: SSE meta
    API->>OR: run_chat_turn(session, content)
    OR->>Tool: Execute selected/gated tools
    Tool-->>OR: Slim results
    OR->>LLM: Generate or agent-run answer
    LLM-->>OR: Final content + usage
    OR->>DB: Persist tool calls/usage/metadata
    API-->>FE: tool_start/tool_end/token/done
    API->>DB: Finalize assistant message
    API->>Redis: Release inflight
```

## 17. API Contract Chi Tiết

Phần này ghi contract public mà frontend đang phụ thuộc. Các serializer nằm trong `backend/aiagents/chat_serializers.py`. Nguyên tắc chung: public response chỉ chứa field allowlist; không trả `tenant_key`, `user`, `config_snapshot`, `metadata`, prompt, trace, backend URL, API key, raw model id hoặc raw provider payload.

### 17.1 `GET /api/v1/ai/capabilities/`

View: `AiCapabilitiesView` trong `backend/aiagents/views.py`.

Response shape:

```json
{
  "authenticated": true,
  "tenant_key_type": "user",
  "model_access": {
    "tier": "low",
    "profile_key": "low",
    "profile_name": "Standard",
    "can_use_premium": false,
    "entitlement_expires_at": null,
    "downgrade_reason": null,
    "available_profiles": []
  },
  "chat": {
    "enabled": true,
    "streaming": "sse",
    "stream_client": "fetch",
    "phases": {
      "mvp_tools": true,
      "market_context": true,
      "factor_ic": true,
      "anysearch": true,
      "screener": true
    },
    "max_structured_tools_per_turn": 4,
    "max_search_per_turn": 1,
    "anysearch_product_unlimited": true,
    "hybrid_default_free": true
  }
}
```

Notes:

- `model_access` là shared contract với Trading Agents.
- `chat.enabled` chỉ phản ánh feature flag `AI_CHAT_ENABLED`.
- `chat.phases.anysearch` chỉ true nếu `AI_CHAT_ANYSEARCH_ENABLED` và AnySearch client ready.
- `available_profiles` chỉ expose key/name/tier/features; không expose raw execution model id.

### 17.2 `POST /api/v1/ai/chat/sessions/`

Serializer: `ChatSessionCreateSerializer`.

Request:

```json
{
  "ticker": "VNM",
  "market": "VN",
  "title": "Optional title",
  "language": "vi",
  "model_profile_key": "low"
}
```

Validation:

- `ticker`: optional, normalized uppercase, regex `^[A-Z0-9]{1,10}$`.
- blank/null ticker means market session.
- `market`: only `VN`.
- `language`: one of `vi`, `en`, `cn`, `tw`.
- `model_profile_key`: optional slug, resolved server-side by entitlement.

Response: `ChatSessionSerializer`.

```json
{
  "id": "uuid",
  "status": "active",
  "ticker": "VNM",
  "market": "VN",
  "title": "",
  "model_profile_key": "low",
  "model_tier": "low",
  "output_language": "vi",
  "disclaimer_version": "2026-...",
  "session_mode": "ticker",
  "created_at": "...",
  "updated_at": "..."
}
```

Failure modes:

- `MODEL_PROFILE_FORBIDDEN`: requested profile is not allowed for tenant.
- `CHAT_DISABLED`: feature flag off.
- DRF validation error for invalid ticker/market/language.

### 17.3 `GET /api/v1/ai/chat/sessions/`

Query behavior:

- No query params: active sessions for tenant, latest first.
- `?ticker=VNM`: active ticker sessions for VNM.
- `?mode=market`: market-mode sessions where ticker is null/blank.
- Limit applied by view: first 50 rows.

Ownership:

- Auth user: `tenant_key` and `user` must match.
- Guest: `tenant_key` must match and `user__isnull=True`.

### 17.4 `PATCH /api/v1/ai/chat/sessions/<id>/`

Serializer: `ChatSessionUpdateSerializer`.

Mutable public fields:

- `title`
- `language`
- `model_profile_key`

Constraints:

- Archived session cannot be updated: `SESSION_ARCHIVED`.
- Changing model profile re-runs entitlement check.
- Changing language updates `output_language`.

### 17.5 `DELETE /api/v1/ai/chat/sessions/<id>/`

Soft delete only:

- Calls `archive_session()`.
- Sets `ChatSession.status = archived`.
- Messages/tool calls/usage remain in DB for audit/history.

### 17.6 `GET /api/v1/ai/chat/sessions/<id>/messages/`

Returns `ChatMessageSerializer` only:

```json
[
  {
    "id": "uuid",
    "role": "user",
    "content": "PE của VNM?",
    "status": "completed",
    "model_profile_key": "low",
    "error_code": "",
    "error_message": "",
    "created_at": "...",
    "updated_at": "..."
  }
]
```

Limit behavior:

- Query param `limit`.
- Minimum 1, maximum 100, default 50.
- Implementation fetches latest N ids, then reorders chronological.

### 17.7 `POST /api/v1/ai/chat/sessions/<id>/messages/stream`

Serializer: `ChatStreamRequestSerializer`.

Request:

```json
{
  "content": "VNM hiện tại định giá thế nào?",
  "language": "vi",
  "model_profile_key": "low"
}
```

Headers expected from frontend:

- `Content-Type: application/json`
- `Accept: text/event-stream`
- `Accept-Language`: from local language store.
- `Authorization: Bearer <access>` if available.
- `credentials: include` for cookies.

Why fetch and not EventSource:

- The stream is a POST body, not GET.
- Needs auth headers and cookies.
- Needs AbortController cancel from UI.

Pre-stream responses are JSON, not SSE:

- `CHAT_DISABLED`
- `DISCLAIMER_REQUIRED`
- `SESSION_ARCHIVED`
- `MODEL_PROFILE_FORBIDDEN`
- `AI_CHAT_CONTENT_EMPTY`
- `AI_CHAT_CONTENT_TOO_LONG`
- `AI_CHAT_QUOTA_EXCEEDED`
- `CHAT_BUSY`
- `AI_CONCURRENT_CHAT_LIMIT`

Once SSE starts, failures are emitted as `event: error` followed by `event: done`.

### 17.8 `GET /api/v1/ai/chat/quota/`

Returns `ChatQuotaSnapshot.as_dict()`.

```json
{
  "daily_limit": 30,
  "monthly_limit": 300,
  "concurrent_limit": 1,
  "daily_used": 4,
  "monthly_used": 18,
  "concurrent_used": 0,
  "global_inflight_limit": 2,
  "global_inflight_used": 0,
  "tier": "free",
  "is_guest": false,
  "daily_remaining": 26,
  "monthly_remaining": 282
}
```

The endpoint accepts `model_tier`, but normalizes invalid values to `low`; `free` is treated as `low`.

## 18. Database Schema Deep Dive

### 18.1 `ai_chat_sessions`

Purpose: one conversational container. This is the durable object the UI resumes.

Important fields:

- `id`: UUID primary key.
- `tenant_key`: authorization and quota partition.
- `user`: nullable FK. Null for guest sessions.
- `ticker`: nullable symbol context. Null/blank means market mode.
- `market`: currently `VN`.
- `title`: user-facing label, optional.
- `status`: `active` or `archived`.
- `model_profile_key`: selected profile key at session level.
- `model_tier`: denormalized tier for quota/runtime.
- `output_language`: one of `vi/en/cn/tw`.
- `config_snapshot`: internal safe snapshot; not serialized publicly.
- `disclaimer_version`: version active at session creation.
- `created_at`, `updated_at`.

Indexes:

- `tenant_key, status, -updated_at`: session list.
- `tenant_key, ticker, status`: ticker session lookup.

Invariants:

- A session belongs to exactly one tenant.
- Guest session rows must have `user_id = null`.
- Archived sessions are readable but cannot receive new messages or profile/language updates.
- `config_snapshot` must never store secrets.

### 18.2 `ai_chat_messages`

Purpose: durable message log and stream status.

Important fields:

- `session`: FK.
- `role`: `user`, `assistant`, `system`.
- `content`: full message text. During streaming it may be blank or partial on cancel.
- `status`: `completed`, `streaming`, `failed`, `cancelled`.
- `model_profile_key`: profile used for this message.
- `error_code`, `error_message`: safe user/debug state.
- `metadata`: internal. Public serializer intentionally omits it.

Indexes:

- `session, created_at`: chronological history.
- `session, status`: streaming/stuck-state lookup.

Lifecycle:

1. `begin_chat_turn()` creates a user message with `completed`.
2. It also creates an assistant message with `streaming`.
3. `iter_chat_sse_events()` writes final content/status through `finalize_chat_turn()`.
4. On exception, assistant becomes `failed`.
5. On client abort, assistant becomes `cancelled`.

### 18.3 `ai_chat_tool_calls`

Purpose: audit trail and prior evidence injection.

Important fields:

- `session`: FK.
- `message`: nullable FK to assistant message.
- `tool_name`: server tool identifier.
- `args_slim`: sanitized/truncated args.
- `result_slim`: sanitized/truncated result.
- `ok`: boolean result.
- `error_code`, `error_message`: safe failure details.
- `latency_ms`.

Indexes:

- `session, created_at`
- `message, created_at`
- `tool_name, created_at`

Invariants:

- No API keys, auth headers, backend URL, raw provider payload.
- Result should be slim enough to reuse as grounding evidence.
- Factor IC soft failures such as out-of-universe still count as useful evidence.

### 18.4 `ai_chat_usage`

Purpose: usage and cost tracking per chat message/agent.

Important fields:

- `provider`
- `model`
- `agent_name`
- `input_tokens`
- `output_tokens`
- `latency_ms`
- `cost_usd`
- `source`: `provider`, `callback`, `estimated`, `manual`.
- `pricing_snapshot`
- `raw_usage_payload`

Agent name buckets:

- `router`
- `answer`
- `tool_loop`
- `search`
- Agents SDK may write specific manager/specialist names.

## 19. Server-Side Turn State Machine

The core design choice is: quota and DB stubs are created before opening a streaming response. That makes admission errors normal JSON responses and prevents half-open streams that already consumed quota.

State sequence:

1. Validate request.
2. Resolve identity/session.
3. Check disclaimer.
4. Resolve model override if present.
5. Enforce message length.
6. Enforce daily/monthly message quota.
7. Admit Redis global and tenant inflight.
8. Insert user and assistant message stubs in one DB transaction.
9. Return SSE stream.
10. Run orchestrator.
11. Emit safe SSE events.
12. Finalize assistant message.
13. Release Redis inflight in `finally`.

Failure handling by phase:

- Before step 9: JSON response and no SSE.
- After step 9: SSE `error` and `done`.
- If DB stub creation fails after Redis admission: release Redis immediately.
- If client disconnects after stubs: assistant status becomes `cancelled`.
- If orchestrator raises: assistant status becomes `failed`.
- If finalize itself errors: final safety path attempts release anyway.

## 20. SSE Protocol Deep Dive

Backend helper: `format_sse(event, data)` in `chat_views.py`.

Wire format:

```text
event: token
data: {"content":"..."}

```

Allowed event names:

- `meta`
- `token`
- `tool_start`
- `tool_end`
- `done`
- `error`

Heartbeat:

- `format_sse_ping()` emits `: ping`.
- Current MVP can emit ping between heavy orchestrator work and token fan-out.
- True interleaving heartbeat during blocking legacy LLM/tool work would require worker thread or native token stream.

Public event payload rules:

- `tool_start`: `{ "tool_name": "<safe name>" }`
- `tool_end`: `{ "tool_name": "<safe name>", "ok": true }`
- Factor IC `tool_end` may include normalized `coverage`.
- Search results are not streamed raw; only a tool ran/ended indicator is public.
- `done` carries IDs/status/finish reason.
- `error` carries safe code and generic message.

Frontend parser:

- `parseSseBlock()` ignores comment lines beginning with `:`.
- `consumeSseBuffer()` supports incremental chunk boundaries.
- Unknown SSE fields are ignored.
- Abort always rejects as `AbortError`, so UI does not treat stop as success.

## 21. Legacy Hybrid Orchestrator Deep Dive

File: `backend/aiagents/chat_orchestrator.py`.

The legacy path is currently the deterministic default. It is optimized for reliability and bounded tool usage.

### 21.1 Language and Ticker Binding

Language:

- `session.output_language` is used.
- Allowed values are `vi`, `en`, `cn`, `tw`.
- System prompt maps them to human language names.

Ticker source priority:

1. `session.ticker`.
2. Explicit ticker in current user message via `extract_mentioned_ticker()`.
3. Recent user history if the current question uses pronoun-like wording.

Ticker extraction avoids common false positives:

- Requires 2-4 Latin letters.
- Requires uppercase.
- Ignores stopwords: `PE`, `PB`, `ROE`, `HOSE`, `VN`, `ETF`, etc.
- Works near CJK text where `\b` boundaries are unreliable.

### 21.2 Hard Refuse Before Tools

`detect_hard_refuse()` in `chat_safety.py` checks narrow categories:

- Guarantee/return certainty.
- Personal suitability/risk planning.
- Trade execution/order placement.

Bare buy/sell style research questions are not hard-refused. They may be answered if grounded by tools and safety footer.

### 21.3 Ticker Required Short-Circuit

If the user asks company-specific live metrics without a ticker, backend returns a localized instruction:

- Ask user to open `/ai/TICKER`.
- Or provide a symbol on AI TOOLS before asking PE, health, price, stock Factor IC, etc.

Not short-circuited:

- Market context.
- Market moneyflow.
- Screener.
- Factor IC market board.
- View intent without ticker, which uses market tools.

### 21.4 Tool Selection

There are two selection layers:

1. Deterministic keyword selection.
2. Router LLM fallback when keyword selection misses.

Keyword mappings include:

- Screener/filter language -> `screen_stocks`.
- Health score language -> `get_health_score`.
- PE/PB/ROE/financial statements -> `get_fundamentals`.
- Price/OHLCV/RSI/MACD/trend -> `get_ohlcv_summary`.
- Events/dividend -> `get_company_events`.
- Company profile/listing/ICB -> `get_company_profile`.
- Moneyflow/foreign net/proprietary -> `get_market_moneyflow`.
- Macro/market heatmap -> `get_market_context`.
- Factor/IC/rank/quintile -> stock or market Factor IC.

View intent tool queue:

- With ticker: Factor IC stock, fundamentals, health, OHLCV.
- Without ticker: market context, market moneyflow, Factor IC market.

Allowlist:

- Ticker mode allows company tools and market tools.
- Market mode allows market context, moneyflow, Factor IC market, screener.
- Feature flags can remove Factor IC or screener from allowlist.
- `search_web_news` is never admitted by keyword/router free-form.

Router LLM:

- Prompt asks for JSON only: `{"tools": ["..."]}`.
- Output is parsed defensively, tolerating fenced JSON.
- Names are validated against allowlist.
- Forbidden search tool is dropped.
- Cap defaults to `AI_CHAT_MAX_TOOLS_PER_TURN`.

### 21.5 Tool Execution

`execute_structured_tools_for_turn()` executes selected tools with:

- `session_ticker`
- `language`
- `model_tier`
- `user_message`
- structured call count

Tool execution records:

- Success/failure.
- latency.
- slim result.
- soft evidence errors.

Soft evidence errors are intentionally useful:

- `FACTOR_IC_NOT_IN_UNIVERSE`
- `FACTOR_IC_UNAVAILABLE`
- `TICKER_REQUIRED`

### 21.6 Search Gate

Legacy search is not general retrieval. It is gated by `need_search()` in `chat_search.py`.

Search allowed when:

- User explicitly asks for news/search/headlines/catalysts.
- User asks why price moved in a way requiring external news.
- Structured events/news intent has empty internal evidence.

Search not allowed when:

- Pure PE/PB/ROE/health/Factor IC metric question.
- View intent alone without news language.
- Factor IC out-of-universe alone.
- `AI_CHAT_ANYSEARCH_ENABLED=false`.
- AnySearch client not configured.

Search budget:

- `SearchTurnBudget`.
- Legacy default max is `AI_CHAT_ANYSEARCH_MAX_PER_TURN`, default 1.
- Cache key hashes `query|language`.
- Cached result still consumes a search slot atomically.

Search result slimming:

- title max 300 chars.
- url max 1000 chars.
- source max 160 chars.
- published_at max 40 chars.
- snippet max 400 chars.
- max results from `AI_CHAT_ANYSEARCH_MAX_RESULTS`.

### 21.7 Answer Prompt and Generation

Answer messages include:

- System prompt `SYSTEM_PROMPT_TEMPLATE`.
- Recent conversation history.
- Prior tool evidence.
- Current turn tool results.
- Search results if any.
- User content.

System prompt rules:

- General knowledge is allowed without tools for definitions/company identity/how-to.
- Live quantitative claims should prefer tools.
- Missing live number should be disclosed, not invented.
- Factor IC P20 is cross-sectional VN100 context, not expected return or target.
- Search citations must use returned titles/dates/urls only.
- Directional views must be evidence-proportional and not broker advice.

LLM call:

- `generate_answer_content()` calls `chat_completion_with_empty_retry()`.
- Empty content retry stays within the same profile/model.
- Chain-of-thought-looking content is suppressed.
- Reasoning-only content can be promoted if short and user-facing.
- If LLM still returns empty content, deterministic tool-result fallback is used.

Post-check:

- Guarantee claims are replaced with hard-refuse message.
- Factor IC misread is replaced with explanatory correction.
- Directional answer without tool/prior evidence is replaced with ungrounded-view warning.
- Safety footer is always appended.

## 22. Agents SDK Runtime Deep Dive

Files:

- `backend/aiagents/chat_agent_runtime.py`
- `backend/aiagents/chat_manager.py`
- `backend/aiagents/chat_specialists.py`
- `backend/aiagents/chat_agent_tools.py`
- `backend/aiagents/chat_agent_context.py`
- `backend/aiagents/chat_research_plan.py`
- `backend/aiagents/chat_synthesis.py`
- `backend/aiagents/chat_verifier.py`

Agents runtime is behind `AI_CHAT_ORCHESTRATOR_MODE`. It preserves the same outer contract as legacy: it returns `ChatTurnResult` and persists `ChatToolCall`/`ChatUsage`.

### 22.1 Dispatch

`run_chat_turn()` decides:

- `legacy`: `run_legacy_chat_turn()`.
- `agents`: `run_agent_turn()`.
- `canary`: stable tenant bucket decides.

Canary selection:

- SHA-256 of `tenant_key`.
- `mod 100 < AI_CHAT_AGENT_CANARY_PERCENT`.
- Avoids Python randomized `hash()`.

Fallback:

- If Agents runtime errors and `AI_CHAT_AGENT_FALLBACK_LEGACY=true`, run legacy.
- Agents-only streaming controls are stripped before fallback.

### 22.2 ChatAgentContext

`ChatAgentContext` carries:

- tenant key.
- session id.
- ticker.
- tier.
- language.
- model profile key.
- assistant message id.
- specialist caps.
- `ToolBudget`.
- `EvidenceLedger`.
- called specialists.
- event sink.
- cancel event.
- usage by agent.
- tool records.
- requested as-of date.
- planner fallback flag.
- coverage state.

Explicit date rule:

- `_explicit_iso_date()` accepts only ISO dates written by user, e.g. `2026-07-10`.
- If user did not provide ISO date, model-invented dates are removed from tool args.
- This prevents LLM from choosing arbitrary current-data as-of dates.

### 22.3 Planner

Planner:

- Built by `build_research_planner()`.
- Prompt from `PLANNER_PROMPT`.
- Must return JSON matching `ResearchPlan`.

Validation flow:

1. Run planner.
2. Parse `ResearchPlan`.
3. If invalid, retry with correction prompt.
4. If still invalid, fallback to `_native_manager_plan()`.

DeepSeek V4 Flash path:

- If model id contains `deepseek-v4-flash`, runtime skips costly planner retry and uses native manager plan because manager tool calling is considered reliable.

Planner fallback:

- Sets `context.planner_fallback = True`.
- Emits metrics.
- Uses deterministic directional intent only as safety/evidence gate, not keyword routing.

### 22.4 Manager and Specialists

Manager:

- Built by `build_research_manager()`.
- Prompt from `MANAGER_PROMPT`.
- Receives server-validated `ResearchPlan`.
- Receives current ticker, tier and language.
- Tools are `consult_<specialist>` wrappers.

Specialists:

- `fundamental`
- `quantitative`
- `market_macro`
- `technical`
- `news_industry`

Each specialist is an Agent with bounded tool list and model settings.

Specialist report extraction:

- `extract_specialist_output()` tries to parse JSON into `SpecialistReport`.
- It normalizes confidence strings such as `low/medium/high`.
- Invalid schema becomes a safe report with low confidence and warning.
- Evidence IDs from `EvidenceLedger` are attached.

Specialist guard:

- `register_specialist()` prevents repeated specialist calls beyond cap.
- If manager repeats a specialist, wrapper returns existing report if available.
- Tool schema remains visible to model; guard happens in invoke path to avoid SDK/provider behavior errors.

### 22.5 Parallel Pre-Consult

When `select_execution_mode()` returns parallel mode:

- Required specialists may run concurrently before manager.
- Successful reports are injected into manager prompt.
- Failed/timeout specialists add missing evidence placeholders.
- Failed pre-consult unregisters the specialist so manager can retry it later.
- Per-specialist timeout is derived from premium soft timeout fraction, with minimum 10s.

### 22.6 Tool Budget in Agents Runtime

`ToolBudget` enforces:

- global max tool calls.
- max search calls.
- duplicate arg fingerprint.
- one non-search tool per specialist.

Fingerprint:

- Secrets are removed before hashing: `api_key`, `authorization`, `backend_url`, `headers`.
- Non-search tools are scoped by specialist.
- Search is global by query.

Budget failure payload:

```json
{
  "ok": false,
  "error": "TOOL_BUDGET_EXHAUSTED",
  "instruction": "Use existing evidence and finish without repeating this call."
}
```

### 22.7 Agents SDK FunctionTool Adapters

`chat_agent_tools.py` wraps the same `TOOL_REGISTRY` as strict JSON FunctionTools.

Schemas:

- `ticker`: string, pattern `^[A-Za-z0-9]{1,20}$`.
- date fields: string, pattern `^20[0-9]{2}-[0-9]{2}-[0-9]{2}$`.
- `screen_stocks`: strict object with exchange/icb/PE/PB/limit/ordering.
- `search_web_news`: strict object requiring `query`.

Policy:

- Provider-visible schema is stable.
- Cancel and budget are checked at invoke time.
- Ticker-bound tools auto-fill `context.ticker` if model omits ticker.
- Search with ticker is owned by deterministic coverage loop.
- Search slots are reserved once; `AlreadyReservedSearchBudget` prevents double counting.

### 22.8 Verification, Evidence Gate, Scenarios, Thesis Snapshot

After manager content:

- `should_verify()` may run verifier.
- `apply_evidence_gate_to_content()` can downgrade/annotate unsupported output.
- `material_conflicts()` can flag conflicting evidence.
- `build_scenario_set()` chỉ có ý nghĩa cho ticker-level directional view; ticker-less market/macro outlook không nhận company scenario.
- `build_thesis_snapshot()` stores a compact thesis snapshot.
- `compare_thesis_snapshots()` detects material change from prior session evidence.
- `thesis_change_note()` can append a localized change note.

Public token stream:

- Agents runtime consumes provider stream internally.
- It emits only the final post-verifier/post-gate answer via `_emit_final_content()`.
- This avoids streaming draft text that later gets changed by verifier/safety gates.

## 23. Tool Registry Detail

All tools use `execute_tool()` in `backend/aiagents/chat_tools.py`, which adds latency and catches exceptions.

| Tool | Requires ticker | Source | Main payload | Notes |
| --- | --- | --- | --- | --- |
| `get_company_profile` | yes | `clawdata.ai_services.get_ai_company_profile` | profile fields, exchange, ICB, listing, shares | Slim key allowlist, 4KB cap |
| `get_ohlcv_summary` | yes | `get_ai_ohlcv`, `compute_indicators_from_ohlcv_for_chat` | latest indicators, OHLCV tail | lookback 1-260 days, tail max 20 rows |
| `get_fundamentals` | yes | `get_ai_fundamentals`, statements APIs | fundamentals, KQKD/CDKT/LCTT slim statements | low default 4 quarters, premium 8, cap 12 |
| `get_financial_facts` | yes | CLAW financial fact service | requested financial metric cells | direct executor; atomic entity × metric × period coverage |
| `get_health_score` | yes | `clawdata.health_scoring` | health score, pillars, industry rank | omits heavy pillar_details |
| `get_company_events` | yes | `get_ai_corporate_events` | event title/date/type | lookback 1-90 days, returns first 30 |
| `get_market_context` | no | `get_ai_market_context` | moneyflow overview, macro | market-level, not issuer-specific |
| `get_macro_series` | no | CLAW macro fact service | released macro observations | database primary; web is not silently promoted to numeric fact |
| `get_market_moneyflow` | no | `get_ai_money_flow` | overview, foreign, proprietary | uses `VNINDEX` if no ticker echo |
| `get_market_daily_summary` | no | CLAW daily market service | VN-Index, breadth, turnover | direct market-regime renderer uses transparent rule |
| `rank_cash_dividend_yield` | no | CLAW structured ranking | top cash-dividend-yield stocks | direct executor; bounded limit 30 |
| `get_factor_ic_stock_snapshot` | yes | `chat_factor_ic` | stock Factor IC P20 snapshot | VN100 context; may return out-of-universe |
| `get_factor_ic_market` | no | `chat_factor_ic` | market factor board | top/bottom/caution lists |
| `screen_stocks` | no | `clawdata.queries.fetch_stock_overview` | slim stock rows | strict filters, hard row cap 50, payload cap 8KB |
| `search_web_news` | no | `chat_search.run_search_web_news` | slim web/news results | gated and budgeted |

Payload caps:

- `_safe_cap()` truncates list fields to keep prompt payload bounded.
- `screen_stocks` additionally budgets row count before final return.
- `count` is kept aligned with returned rows after truncation.

`screen_stocks` allowed filter keys:

- `exchange`, `exchanges`, `exchange__in`
- `icb`, `icb_code`, `industry_code`, `industry__code`, `industry__code__in`
- `pe_min`, `pe_max`, `pe_ratio_min`, `pe_ratio_max`
- `pb_min`, `pb_max`, `pb_ratio_min`, `pb_ratio_max`
- `limit`, `ordering`, nested `filters`

Invalid filters fail hard with `INVALID_FILTERS`, not silent drop.

## 24. Safety Architecture

Safety is deliberately layered, not left to model prompt only.

Layer 1: request-level hard refuse.

- Detects guarantee, suitability and execution requests.
- Runs before tools and LLM.
- Returns localized safe refusal plus footer.

Layer 2: prompt rules.

- System prompt disallows invented metrics, raw search hallucination, Factor IC misread, personal advice framing.

Layer 3: post-check.

- `post_check_assistant()` scans final answer.
- Guarantee language becomes hard refuse.
- Factor IC as expected return/win probability/price target becomes correction.
- Directional output without tool evidence becomes ungrounded warning.

Layer 4: serialization and streaming allowlists.

- Public serializers omit internal fields.
- SSE only allows fixed event names and slim tool metadata.
- Tool results stored slim; frontend never sees raw provider payload.

Layer 5: tool argument policy.

- Strict tool registry and schemas.
- Screener whitelist.
- Search gate and budget.
- Date anti-hallucination in Agents runtime.

## 25. LLM Client Detail

File: `backend/aiagents/chat_llm.py`.

Provider:

- OpenAI-compatible `/chat/completions`.
- Backend URL from profile first, then `AI_LLM_BACKEND_URL`.
- API key from env/settings candidates:
  - `OPENAI_COMPATIBLE_API_KEY`
  - `OPENAI_API_KEY`
  - `AI_LLM_API_KEY`

Model selection:

- `resolve_model_id(profile, prefer_deep=False)` uses `quick_think_llm`.
- If prefer deep, uses `deep_think_llm` fallback quick.
- Settings fallback is `AI_QUICK_THINK_LLM`.

Completion modes:

- `chat_completion()`: non-streaming.
- `chat_completion_stream()`: reads provider SSE-like stream.
- `chat_completion_stream_collect()`: collect stream to `LlmResult`.
- Chatbot legacy answer path defaults to non-streaming with empty retry.

`LlmResult`:

- `content`
- `reasoning`
- `model`
- `usage`
- `latency_ms`
- `empty_retried`
- `raw_finish_reason`

Empty response handling:

- Promote short user-facing reasoning to content.
- Reject chain-of-thought-looking content/reasoning.
- Retry once with same model and higher max tokens.
- Never switches free profile as a hidden fallback.
- If still empty, deterministic tool fallback produces a grounded response.

Logging:

- Logs status/type/latency/model.
- Does not log secrets or full prompts.

## 26. Frontend Hook State Machine

Files:

- `frontend/src/lib/api/aiChat.ts`
- `frontend/src/lib/hooks/useAiChat.ts`
- `frontend/src/pages/company/AiChatPanel.tsx`

Session bootstrap:

1. `AiChatPanel` reads capabilities and disclaimer.
2. `sessionReady = chatEnabled && disclaimerAccepted`.
3. `useAiChat({ enabled, ticker, language, modelProfileKey })` starts.
4. It calls `ensureAiChatSession()`.
5. It loads message history via `listAiChatMessages()`.
6. It maps API messages to UI messages.

Send message:

1. User presses Enter or Send.
2. Hook adds optimistic local user message.
3. Hook adds local assistant streaming placeholder.
4. Calls `streamMessage()`.
5. `onMeta` replaces local IDs with server IDs where possible.
6. `onToolStart` adds active tool chip.
7. `onToolEnd` marks tool done and updates Factor IC chip when coverage present.
8. `onToken` appends content.
9. `onDone` finalizes status.
10. Query invalidates quota.

Stop streaming:

1. User clicks Stop.
2. Hook calls `AbortController.abort()`.
3. `streamMessage()` rejects with `AbortError`.
4. UI marks local assistant cancelled.
5. Backend also finalizes assistant `cancelled` if stream iterator closes.

New session:

1. Archive current active session if present.
2. Create new `ChatSession`.
3. Clear local messages/tools/errors.

Model selector:

- Options come from `capabilities.model_access.available_profiles`.
- If profile changes before session exists, new session is created with selected key.
- If profile changes for existing active session, frontend PATCHes session or passes per-turn override.

## 27. Configuration Matrix

### 27.1 Feature Flags

| Setting | Default | Effect |
| --- | --- | --- |
| `AI_CHAT_ENABLED` | false | Master enable for chat endpoints. |
| `AI_CHAT_STREAMING` | `sse` | Advertised stream mode. |
| `AI_CHAT_FREE_HYBRID_ROUTER` | true | Legacy hybrid path enabled. |
| `AI_CHAT_PREMIUM_NATIVE_TOOLS` | false | Native tool loop flag, currently deferred. |
| `AI_CHAT_FACTOR_IC_ENABLED` | true | Enables Factor IC tools and capability flag. |
| `AI_CHAT_SCREENER_ENABLED` | true | Enables `screen_stocks`. |
| `AI_CHAT_ANYSEARCH_ENABLED` | true | Enables chat search gate if AnySearch configured. |

### 27.2 Limits

| Setting | Default | Meaning |
| --- | --- | --- |
| `AI_CHAT_MAX_TOOLS_PER_TURN` | 4 | Legacy structured tool cap. |
| `AI_CHAT_HISTORY_MESSAGES` | 12 | History messages for prompt/Agents adapter. |
| `AI_CHAT_MAX_CONTENT_CHARS` | 2000 | User message length cap. |
| `AI_CHAT_ANYSEARCH_MAX_PER_TURN` | 1 | Legacy search cap per turn. |
| `AI_CHAT_ANYSEARCH_MAX_RESULTS` | 8 | Search rows returned to prompt. |
| `AI_CHAT_ANYSEARCH_TIMEOUT_SEC` | 12 | Search HTTP timeout. |
| `AI_CHAT_ANYSEARCH_CACHE_TTL_SEC` | 600 | Search cache TTL. |

### 27.3 Inflight and Quota

| Setting | Default | Meaning |
| --- | --- | --- |
| `AI_CHAT_GLOBAL_INFLIGHT` | 2 | Global simultaneous stream cap. |
| `AI_CHAT_CONCURRENT_FREE` | 1 | Per-tenant free/guest stream cap. |
| `AI_CHAT_CONCURRENT_PREMIUM` | 2 | Per-tenant premium stream cap. |
| `AI_CHAT_DAILY_MESSAGE_LIMIT_GUEST` | 15 | Guest daily messages. |
| `AI_CHAT_MONTHLY_MESSAGE_LIMIT_GUEST` | 100 | Guest monthly messages. |
| `AI_CHAT_DAILY_MESSAGE_LIMIT_FREE` | 30 | Free daily messages. |
| `AI_CHAT_MONTHLY_MESSAGE_LIMIT_FREE` | 300 | Free monthly messages. |
| `AI_CHAT_DAILY_MESSAGE_LIMIT_PREMIUM` | 200 | Premium daily messages. |
| `AI_CHAT_MONTHLY_MESSAGE_LIMIT_PREMIUM` | 3000 | Premium monthly messages. |
| `AI_CHAT_TURN_SOFT_TIMEOUT_SEC_FREE` | 45 | Free turn TTL base. |
| `AI_CHAT_TURN_SOFT_TIMEOUT_SEC_PREMIUM` | 120 | Premium turn TTL base. |
| `AI_CHAT_TURN_HARD_TIMEOUT_SEC_FREE` | 120 | Free turn hard deadline. |
| `AI_CHAT_TURN_HARD_TIMEOUT_SEC_PREMIUM` | 240 | Premium turn hard deadline. |
| `AI_LLM_GLOBAL_INFLIGHT` | 0 | Cross-product provider limit; production must set non-zero. |
| `AI_LLM_CHAT_INFLIGHT` | 0 | Provider pool reserved for chatbot; production must set non-zero. |
| `AI_LLM_TRADINGAGENTS_INFLIGHT` | 0 | Provider pool reserved for Trading Agents; production must set non-zero. |

### 27.4 Agents Runtime

| Setting | Default | Meaning |
| --- | --- | --- |
| `AI_CHAT_ORCHESTRATOR_MODE` | `legacy` | `legacy`, `agents`, or `canary`. |
| `AI_CHAT_AGENT_FALLBACK_LEGACY` | false | Fall back to legacy on Agents exception. |
| `AI_CHAT_AGENT_CANARY_PERCENT` | 0 | Tenant percentage for canary mode. |
| `AI_CHAT_AGENT_MAX_TURNS_FREE` | 8 | Free manager/tool turn cap. |
| `AI_CHAT_AGENT_MAX_TURNS_PREMIUM` | 12 | Premium manager/tool turn cap. |
| `AI_CHAT_AGENT_MAX_SPECIALISTS_FREE` | 3 | Free specialist cap. |
| `AI_CHAT_AGENT_MAX_SPECIALISTS_PREMIUM` | 5 | Premium specialist cap. |
| `AI_CHAT_AGENT_MAX_SPECIALIST_TURNS_FREE` | 4 | Free per-specialist turns. |
| `AI_CHAT_AGENT_MAX_SPECIALIST_TURNS_PREMIUM` | 6 | Premium per-specialist turns. |
| `AI_CHAT_AGENT_SEARCH_CALLS_FREE` | 3 | Agents search cap free. |
| `AI_CHAT_AGENT_SEARCH_CALLS_PREMIUM` | 12 | Agents search cap premium. |
| `AI_CHAT_AGENT_PARALLEL_SPECIALISTS` | true | Allows parallel specialist execution. |

## 28. Security and Privacy Boundaries

Never expose to frontend:

- API keys.
- `backend_url`.
- raw provider model ids.
- prompt text.
- chain-of-thought/reasoning.
- provider raw response.
- internal `metadata`.
- `config_snapshot`.
- filesystem paths.
- unslimmed CLAW payloads.

Server-side persistence rules:

- `config_snapshot` may keep product-safe config summary, not secrets.
- Tool args/results are slimmed.
- Usage raw payload should contain provider usage metadata only, not prompt content.
- Logs should record status/type/latency/model, not user prompt body or secrets.

Auth boundary:

- Session ownership always checks `tenant_key`.
- Auth rows must match `user`.
- Guest rows must have `user__isnull=True`.
- Frontend model key is untrusted; backend resolves and enforces profile access.

## 29. Operational Runbook

### 29.1 Enable Local Chat

Minimum env:

```env
AI_CHAT_ENABLED=true
AI_CHAT_STREAMING=sse
AI_LLM_PROVIDER=openai_compatible
AI_LLM_BACKEND_URL=https://example/v1
OPENAI_COMPATIBLE_API_KEY=...
AI_QUICK_THINK_LLM=...
```

Redis:

- Required for chat turn admission.
- Without Redis, stream endpoint fails closed with `CHAT_BUSY`.

Model profiles:

- Seed or create `AiModelProfile`.
- Guests/users need at least one active low profile.
- Premium users need `AiModelEntitlement`.

### 29.2 Debug Common Failures

`CHAT_DISABLED`:

- Check `AI_CHAT_ENABLED`.

`DISCLAIMER_REQUIRED`:

- User/guest tenant has not POSTed `/ai/disclaimer/accept/`.

`MODEL_PROFILE_FORBIDDEN`:

- Requested profile not in allowed profiles.
- Premium entitlement missing/expired/inactive.
- Email not verified for profile requiring verification.

`CHAT_BUSY`:

- Redis unavailable.
- Global inflight exceeded.
- Stale counters may expire after soft timeout + 30s.

`AI_CONCURRENT_CHAT_LIMIT`:

- Tenant has active stream at cap.
- Check assistant messages stuck in `streaming`.

Empty answer/fallback:

- Check LLM backend URL/key/model.
- Check `chat_llm_empty_content_total` logs/metrics.
- Free model may be returning reasoning-only or CoT-like output.

Search unavailable:

- Check `AI_CHAT_ANYSEARCH_ENABLED`.
- Check AnySearch credentials/client.
- `capabilities.chat.phases.anysearch` should reveal readiness.

### 29.3 Stuck Streaming Rows

Symptoms:

- `ChatMessage.status=streaming` remains after client disconnect.
- Quota endpoint shows concurrent used.

Expected mitigations:

- Generator `finally` finalizes message and releases Redis.
- Redis TTL expires even if process dies.

Manual investigation:

- Query `ai_chat_messages` by `status='streaming'`.
- Check app logs around `chat stream finalize failed`.
- Compare Redis `chat:tenant_inflight:<tenant>` and DB streaming count.

## 30. Testing Surface

Existing test modules include:

- `backend/aiagents/tests_chat.py`
- `backend/aiagents/tests_chat_api.py`
- `backend/aiagents/tests_chat_agents.py`
- `backend/aiagents/tests_chat_orchestrator.py`
- `backend/aiagents/tests_chat_factor_ic.py`
- `backend/aiagents/tests_chat_gate_b.py`
- `backend/aiagents/tests_chat_golden.py`

Important test themes:

- Session create/list/update/archive.
- Disclaimer required before stream.
- Quota and Redis inflight release.
- SSE event parsing and finalization.
- Client disconnect -> cancelled message.
- Keyword routing and ticker-required short circuit.
- Screener filter validation.
- Factor IC coverage buckets.
- Search gate behavior.
- Agents runtime planner/manager/specialist budget.
- No raw backend URL/model ids in capabilities.
- Public serializers do not expose metadata/config.

Suggested regression cases for future changes:

- A market-mode question with explicit ticker in message should bind ticker for that turn.
- A ticker-mode question should not accidentally use another ticker from history.
- A Factor IC out-of-universe result should not trigger search unless user explicitly asks news.
- A buy/sell view without any tool evidence should be downgraded by post-check.
- Stopping stream mid-token should persist partial content and `cancelled`.
- A repeated Agents specialist/tool call should return reused/budget payload, not crash.
- Search cached response should still respect per-turn budget.

## 31. Extension Points

Add a new structured tool:

1. Implement handler in `chat_tools.py`.
2. Add `ToolSpec` to `TOOL_REGISTRY`.
3. Decide `requires_ticker`.
4. Add keyword mapping in `_KEYWORD_TOOLS` if legacy should auto-select it.
5. Add to ticker/market allowlist.
6. Add strict schema in `chat_agent_tools.py` if Agents runtime can call it.
7. Add specialist domain mapping in `chat_agent_tools.py` and `chat_tool_policy.py`.
8. Add result slimming and payload cap.
9. Add tests for validation, routing, SSE safety and prompt grounding.

Add a new specialist:

1. Add prompt in `chat_prompts.py`.
2. Add Agent factory in `chat_specialists.py`.
3. Add domain tools.
4. Add manager consult tool description.
5. Update `DOMAIN_TOOLS` and `MANAGER_SPECIALIST_TOOLS`.
6. Update `ResearchPlan` schema if planner should request it.
7. Add budget tests and invalid-output tests.

Change streaming behavior:

1. Keep JSON pre-stream errors.
2. Keep SSE event allowlist.
3. Keep assistant finalization in all terminal paths.
4. Keep Redis release in `finally`.
5. Ensure public tokens match persisted final answer if verifier/safety gates can mutate output.

## 32. Key Architecture Decisions

1. Chatbot and Trading Agents share `aiagents` app but are separated by data model and runtime. Chatbot uses `ChatSession`; Trading Agents uses `AnalysisRun`.
2. Frontend never sends raw model ids. It sends profile keys; backend resolves provider/model/backend URL.
3. Streaming uses POST + fetch because auth, body and abort semantics matter.
4. Admission happens before SSE so quota failures are JSON and no half-open stream consumes state.
5. Redis is required for concurrent turn safety; no Redis means fail closed.
6. Legacy path is deterministic-first: keyword/router tools, gated search, bounded payloads.
7. Agents path is behind mode switch and preserves same public contract.
8. Tool results are useful evidence but must be slim, safe and capped.
9. Search is not a general fallback. It is intent-gated to avoid fabricating unavailable internal metrics.
10. Final answer is post-checked server-side; safety is not delegated only to prompts.
11. Agents runtime emits only final post-gate content publicly to avoid stream/persist mismatch.
12. Soft failures such as Factor IC out-of-universe are evidence, not just errors.
13. Public serializers are explicit allowlists.
14. Archived sessions preserve audit history while preventing new turns.
15. All product limits are settings-driven and tier-aware.
