# AI Chat Agent Routing và Tool Call Policy

> **HISTORICAL / SUPERSEDED FOR TARGET RUNTIME:** use [`BIG_REFACTOR.md`](./BIG_REFACTOR.md) v1.1 for R1+ routing, capability and execution policy. This file only documents the pre-refactor `aiagents` baseline.

**Cập nhật:** 2026-07-14<br>
**Phạm vi:** AI Chatbot độc lập trong Django app `aiagents`<br>
**Không thuộc phạm vi:** TradingAgents `AnalysisRun`, graph debate và report pipeline

> Tài liệu này mô tả runtime đã triển khai đến 2026-07-14. Next delivery và các delta chưa được claim là
> implemented nằm tại [`AI_CHAT_AGENTS_SDK_CONTRACT_FIRST_REFACTOR_SPEC.md`](./AI_CHAT_AGENTS_SDK_CONTRACT_FIRST_REFACTOR_SPEC.md).
> Khi triển khai delta, phải cập nhật implementation status ở cả hai tài liệu; không đọc target v1.1 như hành vi
> production hiện tại.

> Cập nhật P0/P1/P2 ngày 2026-07-14: phần “Control plane v2” ngay dưới đây
> là source of truth mới nếu có khác biệt với mô tả runtime cũ bên dưới.

## Control plane v2 — P0/P1/P2 đã triển khai

Luồng thực thi hiện tại tách rõ quyền của model và quyền của server:

```mermaid
flowchart LR
    U["User"] --> PP["Proposed ResearchPlan — LLM"]
    PP --> PC["Plan Compiler — server policy"]
    PC --> EP["ExecutionPlan"]
    EP --> RS["Resource Scheduler"]
    RS --> COL["Required collection"]
    COL --> VAL["Typed outcomes + pillar readiness"]
    VAL -->|"missing/error"| SHORT["Short deterministic answer"]
    VAL -->|"ready"| SYN["Manager synthesis"]
    SYN --> SAFE["Answer policy + safety validator"]
    SAFE --> OUT["Persist + SSE"]
```

### Hai lớp plan không chồng quyền

- `ResearchPlan` là đề xuất của Planner; có thể yêu cầu capability và specialist.
- `ExecutionPlan` do `compile_execution_plan()` tạo và mới là plan được phép chạy.
- Directional ticker luôn giữ chỗ trước cho `fundamental`, `quantitative`, `technical`.
- Specialist tùy chọn chỉ được nhận nếu còn budget; specialist không được nhận có
  `omissions[].reason=SPECIALIST_BUDGET_NOT_ADMITTED` và không bị giả vờ là quyết định của model.
- Chiến lược planning/parallel lấy từ capability của model profile, không còn rẽ
  nhánh trực tiếp trong runtime theo chuỗi model ID.

### Capability-based extensibility

Planner nên yêu cầu capability như `company_fundamentals`, `factor_ic_stock`,
`technical_trend`, `macro_context`, `industry_research`; server ánh xạ capability
sang specialist và tool cụ thể. Hai registry khai báo là:

- `chat_control_plane.SPECIALIST_REGISTRY`: prompt, capability, intent và tool allowlist;
- `chat_tool_contracts.TOOL_CONTRACTS`: input schema, capability, domain, ticker policy,
  retry policy và cache policy.

Khi thêm tool mới, quy trình tối thiểu là: thêm handler, thêm `ToolContract`, ánh xạ
capability vào một `SpecialistDefinition`, thêm quality contract và test. Runtime sẽ
fail-fast nếu handler registry và contract registry lệch nhau.

### Typed tool outcome và retry

Mọi tool result được phân loại thành một trong:

`success`, `partial`, `no_data`, `transient_error`, `permanent_error`,
`policy_rejected`, `budget_rejected`, `cancelled`.

Chỉ `transient_error` được retry theo contract. Timeout/network/429/5xx được thử lại;
ticker không tồn tại, ngoài Factor IC universe, input sai, no-data hợp lệ và budget
rejection không bị retry mù. Terminal outcome được dùng chung trong turn cache.

### Pillar readiness và evidence gate

Gate không còn dùng rule “có một evidence confidence >= 0.5”. Mỗi pillar có minimum contract:

- Fundamental: `get_fundamentals` phải có fundamentals hoặc statement/valuation dùng được.
- Quantitative directional: Factor IC stock snapshot phải có rank/quintile/signal hợp lệ.
- Quantitative screening: cả Factor IC market và screener phải có dữ liệu dùng được.
- Technical: OHLCV đủ tối thiểu 20 dòng, được chuẩn hóa tăng dần theo ngày, latest phải có
  đủ open/high/low/close/volume, có indicator và không cũ quá 7 ngày.

Tool result là authoritative. Nếu specialist nói “không có dữ liệu/lỗi hệ thống” trong
khi tool đạt readiness, report bị gắn `REPORT_CONTRADICTS_TOOL_STATUS` và phần no-data
bị loại. Nếu required pillar vẫn thiếu, synthesis không chạy: output chỉ có 2–3 câu,
không bảng và không scenario. Nếu lỗi transient vẫn còn sau retry, output nói rõ lỗi
tạm thời thay vì đánh đồng với no-data.

### Answer policy

Answer có state xác định bởi server:

| State | Hành vi |
|---|---|
| `full` | Có thể tổng hợp đầy đủ và tạo scenario có evidence. |
| `conditional` | Trả watchlist view ngắn; không tạo scenario. |
| `insufficient` | Template ngắn, không bảng/scenario/khuyến nghị. |
| `error` | Nêu required source lỗi tạm thời sau retry và đề nghị thử lại. |

Tiêu đề “Xác suất (ước lượng)” và xác suất số không có calibrated-probability tool
được sanitizer thay bằng điều kiện xảy ra. Factor IC vẫn không được chuyển thành
expected return, win probability hoặc target price.

Nếu bản synthesis của Manager tuyên bố một required pillar “thiếu hoàn toàn/không có báo cáo”
trong khi readiness contract xác nhận pillar đó là `ready`, server không phát bản nháp đó. Gate
chuyển thành `SYNTHESIS_EVIDENCE_MISMATCH` và renderer trả một conditional/watchlist view ngắn
từ specialist reports đã kiểm chứng.

### Turn deadline và lifecycle

Toàn bộ planner → specialists → manager → verifier chịu một wall-clock budget:

- Free: `AI_CHAT_TURN_HARD_TIMEOUT_SEC_FREE` (mặc định 120 giây).
- Premium: `AI_CHAT_TURN_HARD_TIMEOUT_SEC_PREMIUM` (mặc định 240 giây).

Ranh giới cứng nằm ngoài event loop của Agents SDK để HTTP transport không thể giữ web request
vô hạn khi không phản hồi cancellation. Khi hết hạn, server phát `abort_requested`, không nhận
late tool result vào evidence ledger, không tạo scenario/thiên hướng mua bán, finalize message với
`TURN_DEADLINE_EXCEEDED` và lưu partial diagnostics. Client disconnect dùng event riêng nên không
bị đánh đồng với server deadline.

Metadata `agent_run` lưu specialist reports đã giới hạn kích thước, collection/final gate đầy đủ,
answer state, tool outcomes và deadline diagnostics. Không cần migration database.

### Shared turn cache và evidence priority

Cache key dùng `(tool_name, normalized_args)` trong phạm vi turn, không phụ thuộc
specialist. Hai specialist hỏi cùng dữ liệu chỉ chạy I/O một lần nhưng mỗi specialist
vẫn nhận evidence ID/provenance riêng. Evidence gửi vào model được ưu tiên theo required
pillar, confidence, ngày/period, source reference và candidate ticker, đồng thời vẫn
round-robin giữa các tool để tránh một payload lớn nuốt toàn bộ tool khác.

### Nghiệm thu local 2026-07-14

- Django system check: pass.
- Agents/control-plane tests: 82/82 pass.
- Toàn bộ test app `aiagents` ở legacy compatibility mode: 314/314 pass.
- Read-only SSI qua local tunnel: Fundamental `success` (24 statement rows),
  Factor IC stock `success`, Technical `success` (61 OHLCV rows; latest 2026-07-13 có đủ
  OHLCV và indicator, freshness gap 1 ngày).
- Market screening thật: Factor IC market `success`, HOSE screener `success`.
- Không cần migration database cho P0/P1/P2; metadata mới nằm trong JSON `agent_run`.
- Paid E2E Grok 4.5 fact lookup: `full`, 46 giây, Fundamental Agent + DB tool + Manager.
- Paid E2E Grok 4.5 directional: ba required pillar đều `ready`, 58 giây. Lượt này phát hiện
  Manager draft nói sai rằng fundamental/technical bị thiếu; rule `SYNTHESIS_EVIDENCE_MISMATCH`
  đã được bổ sung và có regression test.
- Paid E2E GPT-5.5 full coverage: thu 5 specialist reports, 15 tool outcomes và 8 AnySearch
  coverage queries; synthesis vượt 240 giây nên gate trả `TURN_DEADLINE_EXCEEDED` an toàn.
- Forced-deadline E2E Grok 4.5: budget 10 giây, finalize sau 12,4 giây (gồm bounded cleanup),
  transport được đóng chủ động và process thoát sạch.

## 1. Mục tiêu tài liệu

Tài liệu này mô tả source of truth hiện tại cho:

- cách một chat turn được định tuyến;
- các agent đã được định nghĩa và trách nhiệm của từng agent;
- agent nào được phép gọi tool nào;
- khi nào specialist được chạy trước, chạy tuần tự hoặc song song;
- các giới hạn tool, search, ticker và evidence;
- các safety invariant mà model không được phép tự thay đổi.

Chatbot và TradingAgents là hai sản phẩm độc lập. Chatbot dùng các bảng `ai_chat_*`, không tạo `AnalysisRun`, không chạy TradingAgents graph và không dùng chung orchestrator/tool registry với TradingAgents. Hai hệ thống có thể cùng đọc CLAW, Factor IC hoặc dữ liệu thị trường, nhưng lifecycle, prompt, quota và persistence tách biệt.

## 2. Kiến trúc tổng quát

```mermaid
flowchart TD
    U["User message"] --> API["Chat SSE API"]
    API --> AD["Admission: identity, disclaimer, entitlement, quota"]
    AD --> SC["Hard-refuse safety checks"]
    SC --> MODE{"AI_CHAT_ORCHESTRATOR_MODE"}

    MODE -->|legacy| LEG["Legacy hybrid orchestrator"]
    MODE -->|agents| PLAN["Research planning"]
    MODE -->|canary selected| PLAN

    PLAN --> ENTITY["Turn entity context — optional ticker"]
    ENTITY --> POLICY["Server plan policy"]
    POLICY --> PRE["Required specialist pre-consult"]
    PRE --> MGR["Research Manager"]

    MGR --> F["Fundamental Agent"]
    MGR --> Q["Quantitative Agent"]
    MGR --> MM["Market & Macro Agent"]
    MGR --> T["Technical Agent"]
    MGR --> N["News & Industry Agent"]

    F --> REG["Shared chatbot tool registry"]
    Q --> REG
    MM --> REG
    T --> REG
    N --> REG

    REG --> E["Evidence ledger"]
    E --> SYN["Manager synthesis / verifier"]
    SYN --> GATE["Evidence and safety gates"]
    GATE --> DB["Persist message, slim tool calls, usage, metadata"]
    DB --> SSE["SSE final answer"]
```

### UI và ticker context

Chatbot không yêu cầu người dùng chọn symbol trước khi mở phiên. `/ai` luôn mở Chatbot ở
general mode với `ticker=null`; người dùng có thể hỏi kiến thức chung, thị trường hoặc nêu tên/mã
doanh nghiệp ngay trong tin nhắn. Symbol selector chỉ thuộc Trading Agents:

- `/ai` — Chatbot mặc định;
- `/ai/trading-agents` — Trading Agents chưa chọn mã;
- `/ai/trading-agents/<TICKER>` — Trading Agents theo mã;
- `/ai/<TICKER>` cũ redirect sang URL Trading Agents mới.

Ticker trong chatbot là optional turn context, lấy từ context trang công ty, message hiện tại hoặc
lịch sử hội thoại. Agents runtime không dùng regex ticker-required để chặn cả turn. Company tool
vẫn enforce ticker tại boundary; nếu entity chưa xác định, tool outcome hoặc structured plan chuyển
thành `ENTITY_CLARIFICATION_REQUIRED`, chatbot hỏi tên/mã trong hội thoại và không chạy screening
sai mục đích. Chỉ yêu cầu chọn mã toàn thị trường mới dùng intent `screening`.

## 3. Orchestrator modes

Setting: `AI_CHAT_ORCHESTRATOR_MODE`.

| Mode | Hành vi |
|---|---|
| `legacy` | Dùng hybrid keyword + router LLM và answer LLM cũ. |
| `agents` | Dùng OpenAI Agents SDK topology mô tả trong tài liệu này. |
| `canary` | Chọn Agents SDK theo tỷ lệ canary; phần còn lại dùng legacy. |

Local hiện có thể bật bằng:

```env
AI_CHAT_ORCHESTRATOR_MODE=agents
AI_CHAT_AGENT_FALLBACK_LEGACY=false
AI_CHAT_AGENT_PARALLEL_SPECIALISTS=true
```

`AI_CHAT_AGENT_FALLBACK_LEGACY=false` có nghĩa là lỗi Agents runtime không âm thầm chạy lại bằng legacy, giúp phát hiện đúng lỗi routing khi test.

## 4. Context quyết định routing

Mỗi turn tạo một `ChatAgentContext` chứa tối thiểu:

- `tenant_key`, `session_id`;
- `ticker` hoặc `None`;
- `tier`: free/low hoặc premium;
- ngôn ngữ output;
- model profile;
- số specialist tối đa;
- số turn tối đa của specialist;
- tool/search budget dùng chung;
- evidence ledger;
- cancel event;
- ngày `as_of` do chính user yêu cầu, nếu có.

Có hai session mode quan trọng:

| Session mode | Điều kiện | Tool khả dụng |
|---|---|---|
| Ticker mode | Session hoặc message xác định được ticker | Company, Factor IC stock, OHLCV và market tools. |
| Market mode | Không có ticker | Screener, Factor IC market, macro, money flow và web/news. Company-bound tools không khả dụng. |

Model không được tự đặt một ngày lịch sử cho current-data tool. Runtime chỉ giữ `as_of` khi user ghi rõ ngày ISO `YYYY-MM-DD`; nếu không, tool tự lấy snapshot mới nhất.

## 5. Research planning

### 5.1 ResearchPlan

Planner tạo một object có cấu trúc:

```json
{
  "ticker": "SSI",
  "intent": "directional",
  "questions": [],
  "required_specialists": ["fundamental", "quantitative", "technical"],
  "evidence_requirements": ["financials", "factor_ic", "ohlcv"],
  "search_coverage": []
}
```

Intent hợp lệ:

- `general`
- `fact_lookup`
- `comparison`
- `outlook`
- `directional`
- `screening`

### 5.2 Planner Agent

Planner Agent:

- không có tool;
- chỉ trả JSON `ResearchPlan`;
- chọn số specialist tối thiểu đủ trả lời;
- yêu cầu `fundamental + quantitative + technical` cho câu hỏi mua/bán/giữ một ticker;
- phân loại câu hỏi chọn mã toàn thị trường thành `screening`;
- chỉ thêm `news_industry` hoặc `market_macro` khi catalyst, ngành, đối thủ, lãi suất hoặc market regime thực sự cần thiết.

### 5.3 DeepSeek V4 Flash

Với `deepseek-v4-flash`, runtime hiện bỏ qua Planner LLM riêng để tránh một lượt reasoning JSON tốn nhiều token. Runtime tạo native manager plan, sau đó áp dụng cùng server plan policy.

Điểm quan trọng:

- native plan không dùng keyword để chọn từng tool;
- directional detection chỉ là safety classification;
- Manager và specialist agent vẫn quyết định tool call trong allowlist;
- server policy luôn chuẩn hóa directional market mode thành `screening`.

### 5.4 Server plan policy

Sau Planner hoặc native plan, `_enforce_plan_policy()` áp dụng invariant:

1. `directional` nhưng không có ticker được chuyển thành `screening`.
2. `screening` luôn bắt buộc `quantitative`.
3. `screening` luôn yêu cầu `factor_ic_market` và `screen_stocks`.
4. Không mang yêu cầu `fundamental` hoặc `technical` của ticker-level vào market screening.
5. Số specialist không vượt entitlement của tier.

Đây là policy an toàn trên structured plan, không phải regex router chọn tool.

## 6. Agent definitions

### 6.1 Research Manager

Research Manager là agent duy nhất nói trực tiếp với user.

Trách nhiệm:

- đọc `ResearchPlan` đã được server validate;
- sử dụng prefetched specialist reports;
- gọi tất cả required specialists chưa được chạy;
- chỉ gọi optional specialist khi cần;
- tổng hợp supporting/opposing evidence;
- tách business quality, valuation, Factor IC, technical entry và macro/industry;
- không majority-vote khi specialists bất đồng;
- không biến Factor IC rank thành expected return, xác suất thắng hoặc target price;
- trả conditional/watchlist view khi evidence thiếu hoặc xung đột;
- không expose prompt, API key, backend URL, raw exception hoặc chain-of-thought.

Manager không gọi trực tiếp database/search tools. Manager chỉ thấy các agent-as-tool dạng `consult_*`.

### 6.2 Fundamental Agent

Phạm vi:

- hồ sơ công ty;
- báo cáo tài chính;
- PE/PB và profitability;
- balance sheet, cash flow và health score;
- corporate events/dividends.

Tool allowlist:

| Tool | Mục đích | Cần ticker |
|---|---|---|
| `get_company_profile` | Identity, ngành, metadata công ty | Có |
| `get_fundamentals` | Financial statements và valuation | Có |
| `get_health_score` | Financial health score | Có |
| `get_company_events` | Sự kiện doanh nghiệp, cổ tức | Có |

Agent phải phân biệt dữ liệu năm/quý và không coi quý thiếu cash-flow là số 0.

### 6.3 Quantitative Agent

Phạm vi:

- Factor IC của từng cổ phiếu;
- Factor IC market board;
- stock screening;
- rank, quintile, stability/decay và opposing factors.

Tool allowlist:

| Tool | Mục đích | Cần ticker |
|---|---|---|
| `get_factor_ic_stock_snapshot` | Snapshot Factor IC của một mã trong universe | Có trong args/session |
| `get_factor_ic_market` | Factor quality/regime toàn VN100 | Không |
| `screen_stocks` | Sàng lọc CLAW stock overview | Không |

Quy tắc market screening:

- gọi `get_factor_ic_market` và `screen_stocks`;
- dùng sàn canonical `HOSE`, `HNX` hoặc `UPCOM`, không gửi `HSX`;
- broad HOSE screen dùng limit tối đa 20 và ordering hữu ích như `-roe` hoặc `-market_cap`;
- chỉ nêu ticker có trong tool evidence;
- có thể kiểm tra Factor IC stock snapshot cho candidate;
- output là shortlist cần xác nhận, không phải final BUY.

Factor IC P20 là cross-sectional evidence trong VN100, không phải expected return, win probability hoặc target price.

### 6.4 Market & Macro Agent

Phạm vi:

- market regime;
- market context;
- market-level money flow;
- rates/macro context;
- Factor IC market regime khi cần.

Tool allowlist:

| Tool | Mục đích | Cần ticker |
|---|---|---|
| `get_market_context` | Chỉ số và bối cảnh market/macro | Không |
| `get_market_moneyflow` | Dòng tiền cấp thị trường | Không |
| `get_factor_ic_market` | Factor regime VN100 | Không |

Market money flow không được mô tả như cash flow của doanh nghiệp.

### 6.5 Technical Agent

Phạm vi:

- OHLCV trend;
- momentum;
- technical entry conditions;
- data end date và invalidation.

Tool allowlist:

| Tool | Mục đích | Cần ticker |
|---|---|---|
| `get_ohlcv_summary` | Trend, momentum và volume summary | Có |

Technical Agent không được override fundamentals hoặc dự báo giá chắc chắn.

### 6.6 News & Industry Agent

Phạm vi:

- tin mới;
- cấu trúc ngành;
- đối thủ;
- regulation;
- catalyst/risk;
- demand, pricing/margins và geography.

Tool allowlist:

| Tool | Mục đích | Cần ticker |
|---|---|---|
| `get_company_profile` | Company/sector identity để xây search context | Có đối với company mode |
| `get_company_events` | Corporate events | Có đối với company mode |
| `search_web_news` | AnySearch coverage research | Không bắt buộc |

Agent chỉ gọi `search_web_news` một lần. Bên trong server, coverage loop có thể thực hiện nhiều AnySearch query theo các dimension khác nhau.

## 7. Manager được nhìn thấy specialist nào

### Ticker mode

Manager ban đầu có thể thấy:

- `consult_fundamental`
- `consult_quantitative`
- `consult_market_macro`
- `consult_technical`
- `consult_news_industry`

### Market mode

Manager không được thấy company-bound specialists không thể dùng:

- được phép: `consult_quantitative`, `consult_market_macro`, `consult_news_industry`;
- bị ẩn: `consult_fundamental`, `consult_technical`.

Nếu specialist đã pre-consult thành công, specialist đó bị loại khỏi tool schema trước khi Manager bắt đầu. Report và evidence của nó được inject vào Manager prompt. Cơ chế này ngăn model gọi lại `consult_quantitative` sau khi screening đã hoàn thành.

## 8. Required specialist pre-consult

Sau khi validate plan, runtime chọn execution mode:

| Điều kiện | Mode |
|---|---|
| Free tier | Sequential |
| Chỉ 0–1 required specialist | Sequential |
| Premium, có ít nhất 2 required specialists, parallel enabled | Parallel |

Required specialists được chạy trước Manager ở cả sequential và parallel mode.

Ví dụ market screening free:

```text
ResearchPlan(screening)
  -> pre-consult Quantitative Agent
      -> get_factor_ic_market
      -> screen_stocks
      -> optional get_factor_ic_stock_snapshot(candidate)
  -> inject quantitative report + evidence
  -> Manager synthesis
```

Nếu compatible model dùng hết specialist turns sau khi các tool cần thiết đã thành công, runtime salvage authoritative tool evidence thành một neutral specialist report. Không được báo sai rằng tool không khả dụng chỉ vì specialist thiếu final JSON.

## 9. Tool execution policy

### 9.1 Hai tầng tool

```text
Manager
  -> consult_quantitative          # agent-as-tool
       -> screen_stocks            # FunctionTool
       -> get_factor_ic_market      # FunctionTool
```

Manager không thể gọi `screen_stocks` trực tiếp. Specialist không thể gọi tool ngoài domain allowlist.

### 9.2 Shared registry

Tất cả FunctionTool adapters cuối cùng gọi cùng `TOOL_REGISTRY` trong `chat_tools.py`. Registry chịu trách nhiệm:

- validate tên tool;
- validate arguments;
- resolve ticker;
- enforce ticker-required;
- enforce feature flags;
- gọi CLAW/Factor IC/AnySearch handler;
- bắt exception và trả safe error code;
- ghi latency;
- slim/cap result trước persistence và prompt injection.

`ticker-required` ở đây là contract của company-specific tool, không phải điều kiện khởi tạo Chatbot.

### 9.3 Tool budget và dedupe

Defaults:

| Limit | Free | Premium |
|---|---:|---:|
| Manager max turns | 8 | 12 |
| Max specialists | 3 | 5 |
| Specialist max turns | 4 | 6 |
| AnySearch network calls | 3 | 12 |

Các invariant khác:

- tổng FunctionTool budget được suy ra từ manager max turns;
- non-search tool chỉ được chạy một lần cho mỗi specialist;
- cùng args fingerprint không được chạy lại;
- shared tool như `get_factor_ic_market` có thể được dùng bởi Quantitative và Market Macro, vì budget được scope theo specialist;
- search budget là global cho turn;
- repeated call trả guard payload/reused result, không crash runtime.

### 9.4 AnySearch coverage

`search_web_news` là một FunctionTool call nhìn từ agent, nhưng server có thể chạy nhiều query để bao phủ:

- industry demand;
- competitors;
- regulation;
- catalysts/risks;
- pricing/margins;
- geography/company events;
- sector-specific dimensions.

Free mặc định tối đa 3 network calls; Premium tối đa 12. Coverage loop dừng sớm khi các dimension bắt buộc đã đủ. API key và backend URL chỉ tồn tại server-side, không đi vào SSE, prompt output hoặc browser bundle.

## 10. Evidence ledger và synthesis gate

Mỗi tool result được chuyển thành typed evidence có:

- `evidence_id`;
- specialist;
- tool name;
- claim/value/unit;
- period/as-of;
- source type/ref;
- confidence và limitations.

Khi evidence vượt byte cap, ledger giữ diversity giữa các tool theo round-robin. Không được để Factor IC payload lớn loại bỏ toàn bộ ticker rows từ screener.

Các gate chính:

| Intent | Evidence tối thiểu |
|---|---|
| `screening` | Quantitative evidence dùng được |
| Ticker-level `directional` | Fundamental + Quantitative + Technical |
| `outlook` | Có thể trả lời nhưng downgrade nếu conflict/stale nghiêm trọng |
| Stable definition/general knowledge | Có thể không cần specialist |

Nếu ticker-level directional thiếu một trong ba pillar, final answer bị thay bằng watchlist/insufficient-evidence message. News hoặc Macro không thể thay thế ba pillar này.

Nếu Manager trả content rỗng do compatible model dùng hết reasoning/output tokens, runtime tạo fallback tối thiểu từ chính ticker evidence của screener. Fallback không được tự thêm ticker và luôn ghi rõ đây chưa phải khuyến nghị MUA.

## 11. Routing examples

| User request | Mode/intent | Required | Optional | Ghi chú |
|---|---|---|---|---|
| “P/E của SSI là bao nhiêu?” | Ticker / fact lookup | Fundamental | — | Dùng fundamentals, không cần search. |
| “Có nên mua SSI không?” | Ticker / directional | Fundamental, Quantitative, Technical | News, Macro | Gate bắt buộc đủ 3 pillar. |
| “Hiện tại nên mua mã nào?” | Market / screening | Quantitative | Macro, News | Factor IC + screener shortlist; không final BUY. |
| “Top cổ phiếu HOSE PE dưới 12” | Market / screening | Quantitative | — | Screener với filter user cung cấp. |
| “Factor IC của HPG hiện thế nào?” | Ticker / fact lookup/outlook | Quantitative | — | Stock snapshot, nêu universe/horizon/as-of. |
| “Lãi suất ảnh hưởng ngân hàng thế nào?” | Market / outlook | Market Macro | News Industry | Search khi cần thông tin mới. |
| “Đối thủ và triển vọng ngành của FPT?” | Ticker / outlook | News Industry | Fundamental | AnySearch coverage theo ngành/công ty. |
| “RSI là gì?” | General | Không bắt buộc | — | Có thể dùng kiến thức ổn định của model. |

## 12. Market screening sequence hiện tại

```mermaid
sequenceDiagram
    participant U as User
    participant R as Runtime policy
    participant Q as Quantitative Agent
    participant S as Screener/Factor IC
    participant M as Manager
    participant G as Evidence Gate

    U->>R: "Hiện tại nên mua mã nào?"
    R->>R: No ticker + directional -> screening
    R->>Q: Required pre-consult
    Q->>S: get_factor_ic_market
    S-->>Q: VN100 factor regime
    Q->>S: screen_stocks(HOSE, bounded filters)
    S-->>Q: candidate rows with tickers
    Q->>S: optional stock snapshot(candidate)
    S-->>Q: rank/quintile/limitations
    Q-->>M: report + capped diverse evidence
    M->>M: optional Macro/News consultation
    M-->>G: conditional shortlist
    G->>G: require usable quantitative evidence
    G-->>U: grounded shortlist + limitations + disclaimer
```

## 13. Không xung đột với TradingAgents

Chatbot không được:

- gọi TradingAgents analyst nodes như một chatbot specialist;
- tạo hoặc cập nhật `AnalysisRun`;
- ghi result JSON/report vào media path của TradingAgents;
- dùng debate rounds của TradingAgents;
- dùng TradingAgents cache/checkpointer làm chat memory.

Nếu cần chia sẻ capability, chỉ chia sẻ ở tầng read-only data service hoặc query function có contract rõ ràng. Tool name, quota, evidence ledger và persistence vẫn thuộc chatbot.

## 14. Source map

| Concern | Source of truth |
|---|---|
| Runtime routing và plan policy | `backend/aiagents/chat_agent_runtime.py` |
| Planner/Manager factory | `backend/aiagents/chat_manager.py` |
| Agent prompts | `backend/aiagents/chat_prompts.py` |
| Specialist definitions | `backend/aiagents/chat_specialists.py` |
| Agents FunctionTool schemas | `backend/aiagents/chat_agent_tools.py` |
| Domain allowlist | `backend/aiagents/chat_tool_policy.py` |
| Shared tool registry/handlers | `backend/aiagents/chat_tools.py` |
| Context, budget, dedupe | `backend/aiagents/chat_agent_context.py` |
| Evidence ledger | `backend/aiagents/chat_evidence.py` |
| Evidence gates | `backend/aiagents/chat_synthesis.py` |
| Dispatch modes | `backend/aiagents/chat_orchestrator.py` |
| Settings | `backend/config/settings.py` |

## 15. Checklist khi thêm agent hoặc tool

### Thêm tool

1. Thêm handler và `ToolSpec` vào `chat_tools.py`.
2. Xác định rõ có cần ticker không.
3. Thêm strict JSON schema vào `chat_agent_tools.py`.
4. Gắn tool vào đúng specialist allowlist.
5. Cập nhật domain policy.
6. Đảm bảo result được slim/cap và không chứa secret/raw payload.
7. Thêm budget/dedupe/failure tests.
8. Thêm evidence normalization test.
9. Test SSE chỉ expose safe metadata.

### Thêm specialist

1. Định nghĩa scope không chồng lấn.
2. Tạo bounded prompt.
3. Cấp tool allowlist tối thiểu.
4. Thêm agent-as-tool `consult_*` cho Manager.
5. Quy định availability ở ticker/market mode.
6. Quy định khi nào specialist là required/optional.
7. Bổ sung evidence gate nếu specialist là pillar bắt buộc.
8. Test free/premium, sequential/parallel và missing-data behavior.

### Nguyên tắc bắt buộc

- Model chọn trong allowlist; server giữ quyền policy cuối cùng.
- Không dùng raw regex làm primary tool router trong Agents mode.
- Không cho specialist gọi tool ngoài domain.
- Không biến thiếu dữ liệu thành số 0.
- Không invent ticker, rank, source hoặc current fact.
- Không expose secret, URL nội bộ hoặc raw exception ra client.
- Không tích hợp chatbot với TradingAgents `AnalysisRun`.
