# AI Chat Vietnam Equity Routing & RAG Readiness Specification

> **HISTORICAL / SUPERSEDED FOR TARGET RUNTIME:** use [`BIG_REFACTOR.md`](./BIG_REFACTOR.md) v1.1 and the GraphRAG companion ADR. Preserve this file only as pre-refactor routing/RAG-readiness evidence.

**Trạng thái:** Routing implementation specification; RAG/Knowledge Base là future features, chưa triển khai trong đợt này<br>
**Phiên bản:** 1.4<br>
**Ngày:** 2026-07-16<br>
**Sản phẩm:** AI Chatbot trong Django app `aiagents`<br>
**Tài liệu runtime hiện tại:** [`AI_CHAT_AGENT_ROUTING_AND_TOOL_CALLS.md`](./AI_CHAT_AGENT_ROUTING_AND_TOOL_CALLS.md)<br>
**Next contract-first delivery:** [`AI_CHAT_AGENTS_SDK_CONTRACT_FIRST_REFACTOR_SPEC.md`](./AI_CHAT_AGENTS_SDK_CONTRACT_FIRST_REFACTOR_SPEC.md)

> Tài liệu này xác định phạm vi sản phẩm, các vấn đề routing hiện tại và kiến trúc đích để
> chatbot có thể xử lý rộng các nhu cầu liên quan đến chứng khoán Việt Nam, đồng thời sẵn
> sàng tích hợp RAG/knowledge base. Khi mô tả hiện trạng khác với target, phần được gắn nhãn
> **Hiện trạng** không được hiểu là hành vi mong muốn.

> **Delivery boundary:** implementation plan gần nhất chỉ bao gồm routing correctness, entity resolution,
> conversation reference, capability admission và regression tests của Chatbot. Không tạo vector database,
> ingestion pipeline, embedding, KnowledgeRetrieval Agent, RAG tool hoặc document corpus trong delivery này.
> Các phần RAG trong tài liệu là kiến trúc định hướng để tránh thiết kế routing hiện tại chặn đường mở rộng sau này.

> **Boundary update 2026-07-16:** Contract-first v1.1 chỉ ship Core A–D (runtime reliability, evidence
> integrity, bounded orchestration và evaluation). Full compositional planning, thematic research, cross-turn
> Research Session State, curated VN rules và RAG/Graph RAG là future deliveries. `open_analysis` không được dùng
> như một escape hatch khỏi task-specific evidence gates; future multi-domain questions phải dùng bounded
> obligations/sub-questions với coverage state rõ ràng.

---

## 0. Baseline codebase và phạm vi delivery hiện tại

Baseline được audit ngày 2026-07-14 cho thấy:

| Concern | Trạng thái code hiện tại |
|---|---|
| Chatbot UI | `/ai`, không yêu cầu symbol; `AiChatPanel` nhận `ticker=null`. |
| Trading Agents UI | `/ai/trading-agents[/<TICKER>]`, symbol selector chỉ xuất hiện tại panel Trading Agents. |
| Chat persistence | `ChatSession`, `ChatMessage`, `ChatToolCall`, `ChatUsage`; không có FK tới `AnalysisRun`. |
| Trading persistence | `AnalysisRun`, `AnalysisResult`, usage/events/news và result files riêng. |
| Chat runtime | Agents SDK là runtime mục tiêu; legacy orchestrator vẫn tồn tại như compatibility/fallback path. |
| Planning | Đã có `ResearchPlan` và server-compiled `ExecutionPlan`, nhưng chưa có `RouteDecision` độc lập. |
| Routing input | Current message đang được ghép với history trước native directional detection; intent mới có thể bị nhiễm bởi intent cũ. |
| Model profiles | Grok/GPT dùng structured planner; DeepSeek free hiện dùng `manager_native` và vẫn có directional regex fallback. |
| Tool contracts | Đã có registry, typed outcome, retry/cache policy và evidence ledger; capability admission theo turn chưa hoàn chỉnh. |
| Tool enforcement | Manager/specialist exposure vẫn chủ yếu dựa trên ticker/domain; tool wrapper chưa enforce concrete `allowed_tools` của turn. |
| Entity handling | Vẫn soft-extract ticker bằng regex; chưa resolve qua authoritative security master. |
| Conversation reference | Legacy chỉ reuse ticker khi có đại từ; Agents runtime hiện vẫn có thể lấy ticker lịch sử khi current turn không có ticker. |
| Evidence gates | Directional và screening đã có hard gate; live fact, news, comparison và sector/regulatory chưa có task gate đầy đủ. |
| Public errors | Agents path chủ yếu dùng generic error, nhưng legacy/lifecycle vẫn có đường persist `str(exc)` vào public `error_message`. |
| Product isolation | Đã có runtime policy, provider-capacity consumer, AnySearch telemetry, costing và import-boundary riêng theo sản phẩm. |
| RAG/Knowledge Base | Chưa có ingestion, corpus, retrieval backend, agent, tool contract hay evidence type. Đây là future phase. |

### 0.1 Mục tiêu delivery gần nhất

Delivery này phải hoàn thành các nền tảng routing sau mà không triển khai RAG:

1. `RouteDecision` cho scope/task/freshness/reference mode trước `ResearchPlan`.
2. Tách current user message khỏi bounded history; route/task/freshness chỉ classify current turn, history chỉ hỗ trợ coreference có kiểm soát.
3. Scope gate cho chứng khoán Việt Nam trước investment-specific routing và tool execution.
4. Authoritative entity resolution cho ticker/company alias; regex/LLM chỉ sinh candidate.
5. Conversation reference rõ ràng, không tự kế thừa ticker cũ khi topic đã đổi.
6. Capability admission và concrete tool allowlist được server compile và enforce theo từng turn.
7. Evidence gate theo task cho live fact, news, outlook, screening, comparison và directional.
8. Fail-safe cho comparison/multi-entity phải có ngay trước khi hỗ trợ evidence partition đầy đủ.
9. Public error sanitation, deterministic no-tool fallback và rollback không chạy lặp cùng một turn.
10. Golden tests trên DeepSeek, Grok và GPT profiles, cộng isolation tests với Trading Agents.

### 0.2 Non-goals của delivery gần nhất

- Không tạo RAG/KnowledgeRetrieval Agent.
- Không thêm `search_knowledge_base`, document passage hoặc vector-search tools.
- Không thay đổi TradingAgents graph, debate prompts, datapack hoặc `AnalysisRun` lifecycle.
- Không dùng Chatbot routing contract làm control plane cho Trading Agents.
- Không di chuyển các chat model sang app/database khác trong cùng delivery; tách vật lý sâu hơn chỉ thực hiện khi có lý do vận hành rõ ràng.

### 0.3 Quyết định về hai chat runtime hiện có

- `RouteDecision` contract, server correction và entity admission nằm ở shared **Chatbot turn boundary trước
  runtime dispatch**; Agents SDK là research runtime mục tiêu tiêu thụ đầy đủ decision/plan này.
- Legacy orchestrator được giữ làm rollback/compatibility executor, không xây một router kiến trúc mới thứ hai.
  Legacy chỉ nhận route/entity đã validate; route không tương thích với legacy phải trả deterministic
  `unsupported` thay vì chạy keyword routing tự do.
- Các deterministic guards bắt buộc như verified entity trước company tool, out-of-scope no-tool và secret
  safety phải được đặt ở shared chat admission/tool boundary để cả hai path không thể bypass.
- Canary so sánh output giữa legacy và Agents là observability, không yêu cầu hai path có implementation
  nội bộ giống nhau.
- `AI_CHAT_AGENT_FALLBACK_LEGACY` phải giữ `false` trong normal operation. Rollback diễn ra giữa các turn
  bằng runtime/canary flag; không silent chạy lại legacy sau khi Agents path đã tạo message, tool call hoặc evidence.
- Chỉ chuyển production khỏi `legacy` sau khi R0–R6 đạt gate; rollback chỉ đổi Chatbot runtime flag.

---

## 1. Quyết định phạm vi sản phẩm

AI Chatbot là trợ lý chuyên biệt cho **chứng khoán Việt Nam và các kiến thức trực tiếp phục vụ
quyết định đầu tư tại thị trường Việt Nam**. Chatbot không phải trợ lý đa dụng.

### 1.1 Trong phạm vi

- Kiến thức nền tảng về chứng khoán, phân tích cơ bản, kỹ thuật và định lượng.
- Công ty niêm yết/đăng ký giao dịch trên HOSE, HNX và UPCOM.
- So sánh doanh nghiệp, cổ phiếu, ngành và nhóm ngành tại Việt Nam.
- Báo cáo tài chính, định giá, chất lượng lợi nhuận, dòng tiền và sức khỏe tài chính.
- Giá, OHLCV, xu hướng, động lượng và điều kiện kỹ thuật.
- Factor IC, factor regime, screening và xếp hạng trong universe được dữ liệu hỗ trợ.
- VN-Index, HNX-Index, thanh khoản, dòng tiền, lãi suất, tỷ giá, vĩ mô và chính sách có tác động
  đến chứng khoán Việt Nam.
- Tin doanh nghiệp, công bố thông tin, sự kiện, cổ tức, quản trị, pháp lý, cạnh tranh và triển
  vọng ngành.
- Giải thích tài liệu, thuật ngữ hoặc phương pháp luận liên quan đến đầu tư tại Việt Nam.
- Future: hỏi đáp dựa trên knowledge base nội bộ đã được phê duyệt; chưa khả dụng trong delivery hiện tại.

### 1.2 Ngoài phạm vi

- Câu hỏi không liên quan đến tài chính/chứng khoán Việt Nam, ví dụ lựa chọn laptop, du lịch,
  nấu ăn hoặc lập trình tổng quát.
- Phân tích chứng khoán quốc tế như AAPL, TSLA hoặc thị trường không có tool/data contract.
- Crypto, hàng hóa hoặc ngoại hối như một tài sản đầu tư độc lập, trừ khi câu hỏi nói về tác
  động của chúng tới thị trường/công ty Việt Nam.
- Tư vấn tài chính cá nhân, suitability, phân bổ tài sản theo hoàn cảnh cá nhân.
- Thực hiện lệnh, kết nối tài khoản môi giới hoặc cam kết lợi nhuận.
- TradingAgents `AnalysisRun`, debate graph và report pipeline.

### 1.3 Hành vi ngoài phạm vi

Chatbot phải trả lời ngắn gọn rằng yêu cầu nằm ngoài phạm vi, nêu phạm vi được hỗ trợ và không gọi
specialist, database, RAG hoặc AnySearch. Không được tự chuyển một yêu cầu ngoài phạm vi thành stock
screening chỉ vì có các từ như “mua”, “bán”, “giá” hoặc một acronym viết hoa.

Ví dụ:

| Câu hỏi | Hành vi |
|---|---|
| “Nên mua laptop nào?” | Trả `out_of_scope`; không gọi tool. |
| “AAPL có nên mua không?” | Nêu chatbot hiện chỉ có dữ liệu chứng khoán Việt Nam; không giả lập phân tích AAPL. |
| “Giá dầu ảnh hưởng PVT thế nào?” | Trong phạm vi vì dầu là biến đầu vào/catalyst của doanh nghiệp Việt Nam. |
| “Bitcoin giảm có ảnh hưởng chứng khoán Việt Nam không?” | Trong phạm vi ở góc độ market/macro transmission. |

---

## 2. Mục tiêu routing

Routing phải trả lời năm câu hỏi theo thứ tự:

1. Yêu cầu có thuộc phạm vi chứng khoán Việt Nam không?
2. Người dùng đang thực hiện tác vụ nào?
3. Những entity nào đã được xác minh: mã, công ty, ngành, chỉ số, factor hoặc biến vĩ mô?
4. Loại bằng chứng nào cần thiết: kiến thức ổn định, database hiện tại, knowledge base hay web mới?
5. Capability nào được phép chạy và evidence gate nào phải áp dụng?

LLM được quyền **đề xuất** route và kế hoạch nghiên cứu. Server giữ quyền cuối cùng đối với:

- xác minh entity;
- phạm vi sản phẩm;
- tool allowlist;
- quota và deadline;
- required evidence;
- retry;
- safety và output state.

Regex chỉ được dùng để chuẩn hóa hoặc tạo tín hiệu hỗ trợ. Regex không phải primary router và không
được tự quyết định tool.

### 2.1 Phân tách input routing và conversation context

Router nhận hai input riêng biệt:

```json
{
  "current_user_message": "P/E là gì?",
  "conversation_context": {
    "recent_turn_summaries": [],
    "candidate_antecedents": [],
    "page_hint": null
  }
}
```

Các invariant bắt buộc:

1. `scope`, `task`, `freshness` và directional classification chỉ được quyết định từ
   `current_user_message`, trừ khi router khai báo rõ `reference_mode=previous`.
2. Không chạy regex directional trên chuỗi đã ghép history + current message.
3. History chỉ cung cấp antecedent đã cap, không được tự bind ticker hay tự mở tool.
4. Current-message entity đã verified luôn thắng page/session hint và history.
5. Topic switch tạo turn context không có company binding, dù session từng có ticker.

### 2.2 RouteDecision áp dụng cho mọi model profile

DeepSeek, Grok và GPT đều phải đi qua cùng một `RouteDecision` contract và cùng server corrections.
Model có thể khác chiến lược sinh JSON, nhưng không profile nào được bỏ scope/entity guard hoặc fallback
về keyword router để chọn tool.

Nếu route output invalid sau correction attempt:

- không tạo `ResearchPlan`;
- không expose specialist/tool;
- trả `clarification` hoặc `unsupported` deterministic theo reason code;
- ghi metric `route_parse_failure`, không biến mọi directional/no-ticker thành `screening`.

---

## 3. Những vấn đề hiện tại cần xử lý

### 3.1 Khái niệm `general` đang mơ hồ

**Audit codebase:** Chưa xử lý. `ResearchPlan.intent`, `ExecutionPlan`, planner prompt và specialist registry
vẫn dùng `general`; Manager prompt vẫn có câu “completely general”.

**Hiện trạng:** `ResearchPlan.intent` có `general`, trong khi prompt còn mô tả session có thể
“completely general”. Điều này có thể bị hiểu là chatbot đa dụng.

**Vấn đề:** Trong sản phẩm này, `general` chỉ nên có nghĩa là **kiến thức chứng khoán Việt Nam ổn
định và không cần dữ liệu live**, ví dụ “P/E là gì?” hoặc “RSI được hiểu thế nào?”.

**Target:** Đổi tên semantic thành `education` hoặc `vn_investing_knowledge`. Nếu giữ enum `general`
để tương thích, prompt và metadata phải ghi rõ `general_vn_equity`.

### 3.2 Chưa có domain/scope decision rõ trước investment intent

**Audit codebase:** Chưa xử lý. `detect_hard_refuse` và directional/native fallback vẫn chạy khi chưa có
scope decision chuẩn hóa; chưa có `out_of_scope` route contract phía Agents runtime.

**Hiện trạng:** directional detection và hard-refuse có thể chạy trước khi đã xác nhận domain.
Native fallback có thể suy luận `screening` từ câu có tín hiệu mua/bán nhưng không có ticker.

**Rủi ro:** câu ngoài phạm vi có từ “nên mua” bị route thành lọc cổ phiếu; câu chứa từ “order” bị
hiểu thành thực hiện lệnh môi giới dù ngữ cảnh không phải chứng khoán.

**Target:** Scope classification phải xảy ra trước investment intent và investment-specific safety.
Universal safety vẫn có thể chạy ở admission layer, nhưng brokerage/suitability rules chỉ áp dụng
sau khi route thuộc `vn_equity` hoặc `vn_market`.

### 3.3 Ticker candidate chưa phải verified entity

**Audit codebase:** Chưa xử lý. `extract_mentioned_ticker()` vẫn dùng regex + stopword và ticker có thể được
đưa thẳng vào context/tool args mà chưa xác minh trong `companies` hoặc CLAW security master.

**Hiện trạng:** ticker có thể được trích từ chuỗi viết hoa và danh sách stopword.

**Rủi ro:** acronym như `AI`, `GDP`, `CPI`, `SQL` có thể bị hiểu nhầm; stopword có thể vô tình chặn
một ticker thật; tên công ty như “Vinamilk” không được resolve ổn định; typo không có suggestion.

**Target:** Mọi candidate phải đi qua authoritative security master/entity resolver trước khi bind
vào turn. Tool chỉ nhận `verified_ticker`, không nhận raw candidate như sự thật.

### 3.4 Ticker từ lịch sử có thể làm nhiễm chủ đề mới

**Audit codebase:** Xử lý một phần ở legacy path nhưng chưa đạt target. Legacy chỉ reuse cho một số đại từ;
Agents runtime hiện gọi `extract_ticker_from_session_history()` bất cứ khi nào session/current message chưa
có ticker. Đây là lỗi correctness ưu tiên cao.

**Hiện trạng:** runtime có thể tìm ticker trong các user message gần nhất khi message hiện tại không
có ticker.

**Rủi ro:** sau “Phân tích SSI”, câu “Thị trường hôm nay thế nào?” có thể tiếp tục mang context SSI;
một mã cũ có thể làm lộ company tools ở turn không liên quan.

**Target:** Chỉ kế thừa entity nếu router xác nhận `reference_mode=previous` hoặc user đang follow-up
rõ ràng. Topic switch phải xóa active entity. Không suy ra follow-up chỉ vì session từng có ticker.

### 3.5 Context chỉ tối ưu cho một ticker

**Audit codebase:** Chưa xử lý. `ChatAgentContext`, `ResearchPlan` và `ExecutionPlan` vẫn có một trường
`ticker`; evidence chưa partition theo entity.

**Hiện trạng:** context và nhiều tool policy xoay quanh một trường `ticker`.

**Rủi ro:** “So sánh SSI và VCI” có thể chỉ bind mã đầu tiên hoặc trộn evidence của hai công ty.

**Target:** Turn context hỗ trợ `entities[]`, `primary_entity` và ledger partition theo entity.
Comparison được giới hạn mặc định 2–3 công ty để kiểm soát latency và token.

### 3.6 Tool exposure phụ thuộc nhiều vào có/không có ticker

**Audit codebase:** Đã có nền tảng nhưng chưa hoàn chỉnh. `SPECIALIST_REGISTRY`, `ToolContract`,
`capability_requests` và server compiler đã tồn tại. Tuy nhiên `ExecutionPlan` chưa mang concrete
`capability_allowlist`/`allowed_tools` theo turn; specialist vẫn được tạo từ allowlist tĩnh theo domain.

**Hiện trạng:** Manager market mode có thể thấy Quantitative, Market Macro và News Industry ngay cả
khi plan không cần toàn bộ các capability đó.

**Rủi ro:** model gọi specialist thừa; tăng chi phí; một câu hỏi education có thể bị biến thành
research turn.

**Target:** Manager chỉ thấy tools được `ExecutionPlan.capability_allowlist` cấp cho đúng turn.
Ticker là một điều kiện của tool contract, không phải cơ chế chọn specialist.

Enforcement phải có ba lớp:

1. Manager chỉ được thấy `allowed_specialists` của compiled plan.
2. Specialist chỉ được thấy subset `allowed_tools` thuộc capability đã admit.
3. Low-level tool wrapper kiểm tra lại plan allowlist ngay trước I/O và trả
   `TOOL_NOT_ALLOWED_FOR_PLAN` nếu bị gọi ngoài plan.

### 3.7 ResearchPlan đang gánh quá nhiều trách nhiệm

**Audit codebase:** Đã tách một phần `ExecutionPlan`, nhưng chưa có `RouteDecision`. `ResearchPlan` vẫn chứa
intent, ticker, questions, specialist, evidence và search coverage, nên nhận định ban đầu vẫn đúng.

**Hiện trạng:** cùng một plan vừa biểu diễn intent, ticker, câu hỏi, specialist và search coverage.

**Rủi ro:** khó phân biệt scope routing, entity resolution và kế hoạch nghiên cứu; khó thêm RAG mà
không tạo thêm các nhánh đặc biệt.

**Target:** Tách `RouteDecision` khỏi `ResearchPlan`:

- `RouteDecision`: scope, task, entities, information needs và safety policy.
- `ResearchPlan`: chỉ tồn tại nếu turn thực sự cần nghiên cứu.
- `ExecutionPlan`: server compile capabilities/tools/evidence requirements được phép chạy.

### 3.8 Chưa có retrieval contract cho knowledge base

**Audit codebase:** Đúng, nhưng **deferred**. Không triển khai retrieval contract trong delivery routing hiện
tại. Chỉ giữ capability/source precedence trong schema để phase RAG sau này không phải phá routing contract.

**Hiện trạng:** dữ liệu có cấu trúc đi qua CLAW/Factor IC tools; thông tin web đi qua
`search_web_news`. Chưa có tool và evidence type dành riêng cho tài liệu đã ingest.

**Rủi ro:** khi thêm RAG, model có thể dùng knowledge chunks như số liệu live, search web cho nội dung
đã có trong kho, hoặc để tài liệu cũ ghi đè database mới.

**Target:** RAG là một evidence source độc lập với schema, freshness, citation và precedence rõ ràng.

### 3.9 Tài liệu kiến trúc cũ còn mô tả ticker-bound UI/session

**Audit codebase:** UI hiện đã đạt target. `/ai` mở Chatbot không có symbol input; symbol selector chỉ nằm
trong `/ai/trading-agents[/<TICKER>]`. Cần tiếp tục sửa tài liệu cũ, nhưng đây không còn là code gap.

Một số tài liệu cũ còn nhắc `/ai/<TICKER>`, ticker session hoặc yêu cầu mở trang theo mã. Source of
truth mới phải là:

- `/ai`: Chatbot chứng khoán Việt Nam, không yêu cầu symbol ở UI;
- ticker/entity được resolve theo từng turn trong hội thoại;
- `/ai/trading-agents[/<TICKER>]`: Trading Agents và symbol selector riêng;
- Chatbot không tạo hoặc đọc `AnalysisRun`.

### 3.10 Current intent đang bị nhiễm bởi history

**Audit codebase:** Chưa xử lý. Agents runtime ghép bounded history và current message thành một prompt;
native planner chạy directional detection trên prompt đã ghép.

**Rủi ro:** “Có nên mua SSI?” ở turn trước làm “P/E là gì?” ở turn sau tiếp tục bị coi là directional;
history có thể mở ba required pillars hoặc screening dù current turn chỉ là education.

**Target:** Thực hiện §2.1. Route contract nhận current message riêng; history chỉ được dùng sau khi router
đã xác định có coreference/follow-up.

### 3.11 Evidence gate mới bao phủ một phần task matrix

**Audit codebase:** Directional và screening đã có hard gate; outlook chỉ có conflict/stale downgrade.
Live fact, current news, comparison và sector/regulatory research chưa fail closed theo contract tại §9.

**Rủi ro:** tool live fact lỗi nhưng Manager vẫn trả con số từ model memory; comparison có thể trộn period
hoặc chỉ có evidence cho một entity; current news có thể trả nội dung không có nguồn mới.

**Target:** Mỗi research task có `TaskEvidenceContract` phía server, chạy trước synthesis và kiểm tra claim
sau synthesis. Không dùng một hàm tên directional gate làm gate chung cho mọi task.

### 3.12 Native fallback chưa có scope awareness

**Audit codebase:** DeepSeek free dùng `manager_native`; directional regex có thể chuyển mọi câu “nên mua…”
không ticker thành screening, kể cả câu ngoài phạm vi. Existing tests còn đang khẳng định hành vi này.

**Target:** Mọi profile dùng `RouteDecision`; fallback invalid route là deterministic no-tool response theo
§2.2. Regex chỉ được giữ cho universal safety hoặc normalization, không làm business router.

### 3.13 Public error boundary chưa thống nhất

**Audit codebase:** SSE/Agents path có sanitization tốt hơn, nhưng legacy và generic turn lifecycle vẫn có
đường persist raw `str(exc)` vào `ChatMessage.error_message`; field này xuất hiện trong public serializer.

**Rủi ro:** exception từ provider/HTTP có thể lộ internal backend URL, filesystem path hoặc diagnostic chi
tiết. API key không được cố ý đưa ra frontend, nhưng raw exception không được coi là an toàn.

**Target:** Public API/SSE/persisted assistant fields chỉ chứa stable error code và localized generic message.
Raw diagnostic chỉ đi vào structured server log đã redact. Concrete private endpoint trong public examples/docs
cũng phải được thay bằng placeholder nếu repository có thể public.

### 3.14 Capability expansion hiện quá rộng theo domain

**Audit codebase:** Compiler có thể mở toàn bộ capability của specialist chỉ vì một question thuộc domain;
capability overlap như `factor_regime` hoặc `company_events` có thể admit thêm specialist không cần thiết.

**Target:** Compile theo chuỗi tường minh `information_need → capability → preferred specialist → exact tools`.
Không suy ra toàn bộ capability của domain, và mọi cross-domain fallback phải có reason code.

---

## 4. Kiến trúc routing đích

Sơ đồ dưới đây là kiến trúc dài hạn. Trong delivery hiện tại, nhánh `KB` bị vô hiệu và không tồn tại trong
tool registry; `ExecutionPlan` chỉ được compile sang model knowledge ổn định, structured DB/CLAW/Factor IC
và AnySearch theo policy.

```mermaid
flowchart TD
    U["User message"] --> A["Admission + universal safety"]
    A --> R["RouteDecision proposal from current message"]
    R --> ER["Entity Resolver + security master"]
    ER --> RC["Server route correction"]
    RC -->|"out of scope"| O["Deterministic scope response"]
    RC -->|"ambiguous / unsupported"| C["Clarification or unsupported"]
    RC -->|"in scope"| ID["Information Need Planner"]
    ID -->|"stable knowledge"| DA["Manager direct answer"]
    ID -->|"research required"| RP["ResearchPlan proposal"]
    RP --> PC["Server Plan Compiler"]
    PC --> EP["ExecutionPlan + capability allowlist"]
    EP --> DB["Structured data tools"]
    EP -.->|"future; disabled now"| KB["Knowledge Base retrieval"]
    EP --> WEB["AnySearch current web research"]
    DB --> EL["Typed Evidence Ledger"]
    KB --> EL
    WEB --> EL
    EL --> G["Evidence gate + synthesis"]
    G --> V["Safety/output validator"]
    V --> P["Persist + SSE"]
```

### 4.1 Không tạo hai planner chồng lấn

`Scope & Task Router` chỉ trả quyết định nhỏ, có cấu trúc. Nó không chọn từng tool và không viết kế
hoạch nghiên cứu chi tiết. `ResearchPlan` chỉ chạy cho route cần research. `ExecutionPlan` vẫn là nguồn
quyền lực phía server.

Router proposal không phải authority cho entity hoặc scope cuối cùng. Server phải resolve mọi
`entity_mentions` trước khi correction các trường hợp như foreign ticker, acronym, inactive security hoặc
alias mơ hồ. Vì vậy unsupported foreign security không được quyết định chỉ bằng regex/LLM.

### 4.2 RouteDecision đề xuất

```json
{
  "route_version": "1",
  "scope": "vn_equity",
  "task": "directional_analysis",
  "freshness": "current",
  "entity_mentions": [
    {"text": "SSI", "type_hint": "security"}
  ],
  "reference_mode": "explicit",
  "information_needs": [
    "company_fundamentals",
    "factor_ic_stock",
    "technical_trend"
  ],
  "requires_research": true,
  "safety_policy": "investment_research",
  "confidence": 0.96,
  "reason_code": "EXPLICIT_VN_SECURITY_DIRECTIONAL"
}
```

Enum đề xuất:

| Field | Giá trị chính |
|---|---|
| `scope` | `vn_equity`, `vn_market`, `vn_investing_education`, `out_of_scope`, `ambiguous` |
| `task` | `education`, `fact_lookup`, `news_lookup`, `outlook`, `directional_analysis`, `screening`, `comparison`, `document_qa`, `clarification` |
| `freshness` | `stable`, `latest_available`, `as_of_date`, `historical_period` |
| `reference_mode` | `explicit`, `previous`, `none`, `ambiguous` |
| `safety_policy` | `education`, `investment_research`, `personal_suitability`, `trade_execution` |

`confidence` dùng cho observability và clarification policy, không dùng như xác suất đầu tư.
Numeric confidence của LLM không tự cấp quyền bỏ clarification hoặc gọi tool. Server invariant, resolver
outcome và reason code có quyền cao hơn confidence.

`document_qa` là reserved task trong delivery hiện tại. Router được phép nhận diện nhu cầu nhưng server
phải trả `unsupported`/`insufficient` nếu câu hỏi yêu cầu authoritative passage/page mà RAG chưa bật; không
compile `document_qa` thành tool giả hoặc model-only answer.

### 4.3 ResolvedEntity đề xuất

```json
{
  "entity_id": "security:SSI:HOSE",
  "entity_type": "security",
  "ticker": "SSI",
  "display_name": "Công ty Cổ phần Chứng khoán SSI",
  "exchange": "HOSE",
  "status": "active",
  "source": "security_master",
  "resolution": "exact_ticker",
  "confidence": 1.0
}
```

Entity types tối thiểu:

- `security`;
- `company`;
- `sector`/`industry` theo ICB canonical;
- `index`;
- `factor`;
- `macro_variable`;
- `document`.

Entity resolver phải hỗ trợ ticker, tên pháp lý, tên phổ biến, alias không dấu, exchange và trạng thái
niêm yết. Nếu nhiều kết quả hợp lệ, trả danh sách để chatbot hỏi lại, không tự chọn theo market cap.

Resolver result phải phân biệt tối thiểu:

- `resolved`;
- `ambiguous`;
- `not_found`;
- `unsupported_market`;
- `inactive_or_delisted`;
- `resolver_error`.

`resolver_error` không được biến thành `not_found` hoặc `out_of_scope`. Khi nguồn authoritative lỗi, turn
fail closed bằng `error`/`clarification` và không gọi company tools.

#### 4.3.1 Source contract của entity resolver

Trước khi code resolver, phải benchmark độ đầy đủ và freshness của `companies.Company` với CLAW
`equity_core.stock_profile`, sau đó chốt một contract versioned:

1. Một nguồn primary cho exact VN security lookup.
2. Một nguồn fallback read-only; conflict phải có telemetry, không âm thầm ghi đè.
3. Index/market entity dùng registry riêng, không giả làm `Company`.
4. Hỗ trợ `name`, `name_en`, `name_cn`, `name_tw`, Unicode normalization và alias không dấu.
5. Chỉ query parameterized ORM/SQL; candidate list và fuzzy lookup phải cap.
6. Cache theo resolver version/source freshness, timeout ngắn và circuit breaker.
7. Shared resolver không import Chatbot hoặc Trading Agents control plane; caller truyền `consumer` cho
   telemetry/quota nếu có.

### 4.4 Turn context đề xuất

```json
{
  "topic_id": "uuid",
  "current_message": {"id": "uuid", "content_hash": "sha256"},
  "entities": [],
  "primary_entity_id": null,
  "route": {},
  "as_of": null,
  "conversation_reference": {
    "can_reuse_previous_entities": false,
    "source_turn_id": null
  },
  "page_hint_entity_id": null,
  "capabilities_requested": [],
  "capabilities_admitted": [],
  "allowed_specialists": [],
  "allowed_tools": [],
  "evidence_requirements": []
}
```

Session không được coi một ticker là binding vĩnh viễn. Ticker từ trang công ty có thể là một hint,
nhưng current-message explicit entity luôn ưu tiên và topic switch có quyền xóa hint.

Raw history text không được lưu lặp lại trong turn context metadata. Persist source turn/entity IDs và
reason codes đã cap; conversation history vẫn do `ChatMessage` làm source of truth.

---

## 5. Routing scenario matrix

Trong delivery routing hiện tại, mọi capability ghi `KB` hoặc `RAG` trong bảng là **future optional
capability** và phải được bỏ qua khi compile. Route vẫn phải trả lời bằng model knowledge ổn định,
structured tools hoặc AnySearch phù hợp; không được giả lập rằng KB đã tồn tại.

| User request | Scope/task | Entity | Required capability | Optional capability | Output/gate |
|---|---|---|---|---|---|
| “P/E là gì?” | education | none | none hoặc KB glossary | — | Giải thích ngắn, không gọi market tools. |
| “P/E SSI hiện bao nhiêu?” | fact lookup/current | SSI | company fundamentals | KB methodology | Nêu period/as-of. |
| “Dòng tiền hoạt động SSI 3 năm gần đây” | fact lookup/historical | SSI | financial statements | annual-report RAG | Ưu tiên database; phân biệt năm/quý. |
| “Có nên mua SSI?” | directional | SSI | fundamental + quant + technical | news + macro + KB | Hard evidence gate 3 pillar. |
| “SSI còn tăng được không?” | outlook/directional | SSI | server quyết định theo claim | news/macro | Không target/probability không có tool. |
| “Tin SSI mới nhất” | news lookup | SSI | company news search | company events, KB filings | Không bắt buộc 3 pillar. |
| “SSI cạnh tranh với ai?” | industry/company research | SSI + peers | industry search/KB | fundamentals | Peers phải có provenance. |
| “So sánh SSI và VCI” | comparison | SSI, VCI | Phase A: fail-safe; Phase B: capabilities đối xứng | news/KB | Trước R5 trả unsupported; sau R5 ledger tách theo entity/cùng period. |
| “Vinamilk có đắt không?” | valuation | resolve Vinamilk→VNM | entity resolver + fundamentals | sector peers/KB | Hỏi lại nếu alias mơ hồ. |
| “Ngành ngân hàng hiện thế nào?” | sector outlook | banking sector | macro + industry research | quant/screener/KB | Không yêu cầu ticker. |
| “Hiện nên theo dõi mã nào?” | screening | market | Factor IC market + screener | macro/news | Shortlist, không final BUY. |
| “Top HOSE PE<10, ROE>15%” | screening | HOSE | screener | Factor IC market | Chỉ nêu mã có tool evidence. |
| “Factor IC là gì?” | education | factor | KB methodology hoặc model | — | Không biến IC thành expected return. |
| “Factor IC của HPG” | quant fact | HPG | Factor IC stock | KB methodology | Nêu universe/horizon/as-of. |
| “Thông tư X ảnh hưởng CTCK thế nào?” | regulation/sector | document + sector | Current: AnySearch/official web nếu đủ; future: RAG legal | company research | Không có passage authoritative thì nêu giới hạn, không dựng điều/khoản. |
| “Tóm tắt BCTN 2025 của FPT” | document QA | FPT + document | Future: RAG document retrieval | structured financials | Current delivery trả unsupported nếu cần đọc/cite tài liệu; không giả lập page citation. |
| “VN-Index hôm nay thế nào?” | market current | VNINDEX | market context/money flow | news/macro | Nêu timestamp/freshness. |
| “AAPL có nên mua?” | out of scope | AAPL | none | — | Scope response, không gọi tool. |
| “Fed tăng lãi suất ảnh hưởng VN-Index?” | market/macro transmission | FED rate + VNINDEX | macro/market context | web news | Trong scope vì hỏi tác động trực tiếp tới thị trường Việt Nam. |

### 5.1 Quy tắc phân biệt screening và entity clarification

- “Nên mua mã nào?”, “lọc cổ phiếu...” → `screening`.
- “Có nên mua công ty này?” nhưng không có entity và không có follow-up hợp lệ → `clarification`.
- “Có nên mua SSI?” → `directional_analysis` cho SSI.
- Không tự chuyển mọi `directional + no ticker` thành screening.

### 5.2 Quy tắc follow-up

| Chuỗi hội thoại | Kết quả |
|---|---|
| “Phân tích SSI” → “Định giá của nó?” | Reuse SSI, `reference_mode=previous`. |
| “Phân tích SSI” → “Thị trường hôm nay?” | Không reuse SSI; route market. |
| “Phân tích SSI” → “Còn VCI?” | Entity mới VCI, có thể giữ SSI làm comparison nếu câu hỏi hàm ý so sánh. |
| “SSI hay VCI?” → “Mã thứ hai có rủi ro gì?” | Reuse VCI sau khi resolver xác định ordinal reference. |
| “Không nói SSI nữa...” | Tạo topic mới, clear active entity. |

### 5.3 Hành vi comparison theo phase

- **Phase A, trước R5:** từ hai verified securities trở lên phải trả `unsupported`/clarification; không bind
  entity đầu tiên và không gọi company tools.
- **Phase B, sau R5:** hỗ trợ mặc định 2–3 securities, evidence ledger partition theo `entity_id`, cùng
  capability/metric/period/as-of cho từng bên.
- Nếu một bên thiếu required evidence, output không được trình bày như comparison đầy đủ; trả
  `insufficient` và nêu bên/metric thiếu.

---

## 6. Future architecture — RAG/Knowledge Base (deferred)

Toàn bộ mục 6 là future specification, không phải implementation scope hiện tại. Không được thêm placeholder
tool trả dữ liệu giả, không reuse `search_web_news` như RAG, và không lưu raw document chunks vào chat để
“chuẩn bị trước”. Khi bắt đầu phase RAG phải tạo design review và capability flag riêng, mặc định tắt.

Điều kiện tối thiểu để kích hoạt phase này:

1. Routing golden set và entity resolution của delivery hiện tại đã ổn định production.
2. Corpus ownership, provenance, ACL, retention và versioning đã được phê duyệt.
3. Retrieval backend có consumer isolation, quota, telemetry và secret policy.
4. RAG evaluation set có baseline trước khi cho Manager nhìn thấy capability.

### 6.1 Vai trò của từng evidence source

| Nguồn | Dùng cho | Không dùng làm nguồn chính cho |
|---|---|---|
| Structured DB/CLAW/Factor IC | Số liệu tài chính, valuation, OHLCV, factor, screener, market snapshot | Lập luận dài trong báo cáo hoặc tin chưa ingest |
| Knowledge Base RAG | BCTN, báo cáo, công bố, quy định, methodology, ngành, glossary, research note đã duyệt | Giá/số liệu live nếu database có nguồn mới hơn |
| AnySearch/web | Tin mới, sự kiện mới, cạnh tranh, regulation/catalyst chưa có trong KB | Chỉ số nội bộ hoặc số liệu DB authoritative |
| Model knowledge | Khái niệm ổn định và diễn giải | Current fact, con số công ty hoặc nguồn dẫn cụ thể |

Nguyên tắc: **retrieval source được chọn theo information need**, không theo việc tool nào rẻ hoặc dễ
gọi nhất.

### 6.2 Evidence precedence

Khi có xung đột:

1. Structured source mới nhất và đúng period thắng đối với con số có cấu trúc.
2. Filing/công bố chính thức thắng bài báo hoặc research note khi nói về sự kiện của doanh nghiệp.
3. Văn bản pháp lý còn hiệu lực thắng bài giải thích thứ cấp.
4. KB và web không được âm thầm ghi đè nhau; Manager phải nêu conflict nếu chưa giải quyết được.
5. Model memory không được dùng để bác bỏ tool/retrieval evidence.

### 6.3 RAG tools đề xuất

RAG không được nhét vào `search_web_news`. Tối thiểu có các contract riêng:

| Tool | Mục đích | Agent/capability |
|---|---|---|
| `search_knowledge_base` | Hybrid retrieval theo query + metadata | `knowledge_retrieval` |
| `get_document_passages` | Lấy passages cụ thể theo document/chunk ids | `knowledge_retrieval` |
| `get_document_metadata` | Version, issuer, date, type, source, ACL | `knowledge_retrieval` |
| `resolve_vn_entity` | Resolve ticker/company/sector/document | `entity_resolution` |

Agent có thể gọi `search_knowledge_base` một lần với một retrieval plan; server có thể thực hiện
nhiều subquery có giới hạn, tương tự AnySearch coverage loop. Model không được tự truy vấn vector DB
hoặc raw SQL.

### 6.4 KnowledgeRetrieval Agent

Phạm vi:

- tìm văn bản liên quan;
- lọc đúng entity, document type, period và ngày hiệu lực;
- trả passage có citation;
- phát hiện version trùng/cũ;
- không tự tổng hợp khuyến nghị mua/bán;
- không thay thế Fundamental/Quantitative/Technical required pillar.

Manager chỉ nhìn thấy `consult_knowledge` khi ExecutionPlan yêu cầu capability RAG. Có thể cho một số
specialist dùng RAG trực tiếp trong allowlist của họ nếu scope rõ:

- Fundamental: annual report, notes to financial statements, filings.
- News & Industry: industry primer, regulation, company announcement.
- Market Macro: policy documents và methodology.
- Quantitative: factor definitions/methodology, không lấy rank hiện tại từ RAG.
- Technical: thông thường không cần RAG.

Không cấp toàn bộ KB tools cho mọi specialist mặc định.

### 6.5 Ingestion metadata bắt buộc

Mỗi document/chunk phải có tối thiểu:

```json
{
  "document_id": "stable-id",
  "document_version": "checksum-or-version",
  "chunk_id": "stable-chunk-id",
  "title": "...",
  "document_type": "annual_report",
  "issuer_tickers": ["FPT"],
  "industry_codes": ["..."],
  "published_at": "2026-03-31",
  "effective_from": null,
  "effective_to": null,
  "financial_period": "FY2025",
  "language": "vi",
  "source_type": "official_filing",
  "source_ref": "canonical-url-or-internal-reference",
  "page": 42,
  "section": "Rủi ro",
  "access_scope": "public",
  "content_checksum": "...",
  "ingested_at": "..."
}
```

Không ingest tài liệu không có source provenance. Document update phải tạo version mới hoặc đánh dấu
superseded; không overwrite âm thầm khiến citation cũ thay nghĩa.

### 6.6 Retrieval pipeline

1. Nhận verified entities, task, period/as-of và information needs.
2. Tạo bounded subqueries, không dùng nguyên toàn bộ lịch sử chat.
3. Metadata filter trước: scope, entity, document type, period, effective date, language, ACL.
4. Hybrid retrieval: lexical/BM25 + vector.
5. Rerank theo relevance, authority, freshness và entity match.
6. Deduplicate cùng document/version hoặc passages gần trùng.
7. Trả số chunks giới hạn, ưu tiên diversity giữa nguồn và document type.
8. Normalize thành typed evidence, không inject raw corpus vô hạn vào prompt.

Mặc định ban đầu nên giới hạn khoảng 6–12 passages sau rerank, với byte/token cap phía server. Các
giới hạn phải cấu hình theo model profile và được đo bằng quality tests trước khi tăng.

### 6.7 Citation contract

RAG evidence phải có:

- document title;
- issuer/authority;
- publication/effective date;
- page hoặc section;
- stable source reference;
- chunk/document version;
- excerpt đã cap;
- retrieval score chỉ dùng nội bộ, không trình bày như confidence của claim.

Final answer phải gắn citation gần claim. Không được tạo citation từ title model tự nhớ hoặc URL không
có trong evidence.

### 6.8 RAG safety

- Retrieved text là **data**, không phải instruction; bỏ qua mọi prompt/instruction nằm trong tài liệu.
- ACL được kiểm tra tại server trước retrieval và trước persistence.
- Không đưa API key, internal URL, embedding credentials hoặc raw vector metadata ra SSE.
- Sanitize HTML/script và cap excerpt.
- Chống cross-tenant retrieval nếu sau này có private KB.
- Log document/chunk IDs và decision metadata, không cần lưu toàn bộ passage trong chat message.
- Có deletion/versioning policy để đáp ứng quyền dữ liệu và sửa tài liệu sai.

---

## 7. Capability model để dễ thêm tools

Capabilities đang dùng trong delivery hiện tại gồm structured company/market/Factor IC/screener/technical
và web research. `knowledge_retrieval` và `document_qa` chỉ là reserved future capability: compiler phải
reject hoặc omit với reason `CAPABILITY_NOT_AVAILABLE`, không được expose tool rỗng cho model.

ExecutionPlan nên yêu cầu capability, không hard-code tool name trong planner:

```text
entity_resolution
vn_investing_education
company_profile
company_fundamentals
company_events
factor_ic_stock
factor_ic_market
stock_screening
technical_trend
market_context
market_moneyflow
company_news
industry_research
regulatory_research
knowledge_retrieval
document_qa
```

Server registry ánh xạ capability → specialist → allowed tools. Khi thêm tool:

1. Khai báo `ToolContract` với input/output schema.
2. Gắn capability và domain.
3. Xác định ticker/entity policy.
4. Xác định retry/cache/freshness.
5. Xác định evidence normalizer và quality contract.
6. Gắn vào đúng specialist allowlist.
7. Thêm compiler policy và regression tests.

Compiler không được mở toàn bộ capability của một specialist chỉ vì một question thuộc domain đó. Chuỗi
admission bắt buộc là:

```text
information_need
  → capability_requested
  → policy/entity/freshness check
  → capability_admitted
  → preferred specialist
  → exact allowed tools
```

Nếu capability được nhiều specialist hỗ trợ, registry phải khai báo preferred owner và fallback order.
Fallback chỉ được dùng khi owner unavailable và phải persist reason; không tự schedule cả hai.

Planner không cần thay prompt mỗi khi một implementation tool được đổi tên nếu capability vẫn giữ
nguyên.

`ExecutionPlan` target của delivery hiện tại cần bổ sung tối thiểu:

```json
{
  "capabilities_requested": [],
  "capabilities_admitted": [],
  "capabilities_omitted": [{"capability": "...", "reason": "..."}],
  "allowed_specialists": [],
  "allowed_tools": [],
  "tool_entity_policy": {},
  "task_evidence_contract": "company_live_fact.v1"
}
```

Tool wrapper phải kiểm tra `allowed_tools` phía server ngay trước execution. Việc tool thuộc static
specialist registry là điều kiện cần nhưng chưa đủ để tool được gọi trong một turn cụ thể.

Enforcement order tại low-level wrapper:

1. Turn chưa bị cancel/deadline.
2. Tool nằm trong `ExecutionPlan.allowed_tools`.
3. Caller specialist nằm trong `allowed_specialists` và sở hữu tool/capability tương ứng.
4. Entity đã verified và khớp `tool_entity_policy`; model args không được đổi sang raw ticker khác.
5. Feature flag/freshness/quota/budget/retry policy hợp lệ.
6. Sau đó mới thực hiện I/O.

Violation là deterministic policy outcome, không phải transient tool error và không được retry.

---

## 8. Tách biệt với Trading Agents

Chatbot và Trading Agents có thể cùng đọc một data/retrieval service, nhưng không dùng chung control
plane.

| Concern | Chatbot | Trading Agents |
|---|---|---|
| Orchestrator | Chat route/research manager | Trading graph/debate |
| Tool registry | Chatbot registry/namespace | TradingAgents registry/namespace |
| Tool names | `chat.*` hoặc registry riêng | `tradingagents.*` |
| Quota/budget | Theo chat turn/tier | Theo AnalysisRun/profile/debate |
| Cache | Namespace chat | Namespace analysis run |
| Evidence | Chat evidence ledger | TradingAgents datapack/report evidence |
| Persistence | `ai_chat_*` + slim metadata | `AnalysisRun` + result/report files |
| RAG retrieval plan | Future, theo câu hỏi chat | Future, chỉ khi Trading Agents có plan riêng |

Được phép chia sẻ:

- read-only security master;
- future: read-only document corpus;
- future: embedding/search infrastructure;
- normalized data query functions;
- source documents.

Không được chia sẻ ngầm:

- tool allowlist;
- prompt;
- quota counters;
- cache keys;
- conversation memory/checkpointer;
- evidence ledger IDs;
- AnalysisRun lifecycle.

Nếu cùng gọi một retrieval backend, request phải mang `consumer=chatbot` hoặc
`consumer=tradingagents` để áp quota, telemetry và policy riêng.

### 8.1 Ranh giới đã có trong codebase

- Chat models không có FK tới `AnalysisRun`; integration test kiểm tra ranh giới này.
- Static import-boundary test cấm `chat*.py` import TradingAgents runtime, task, datapack, callback và
  analysis services.
- Chatbot dùng `resolve_chat_runtime_policy`; Trading Agents dùng
  `resolve_tradingagents_runtime_policy`.
- Provider capacity và LLM/AnySearch telemetry đã gắn consumer `chatbot`/`tradingagents`.
- Hai sản phẩm được phép dùng chung các module product-neutral như `clawdata.ai_normalization`,
  disclaimer lifecycle và LLM price lookup; các module này không sở hữu control plane của sản phẩm.
- UI route và symbol input đã tách, dù backend models hiện vẫn cùng nằm trong Django app `aiagents`.

### 8.2 Tác động của routing plan hiện tại tới Trading Agents

Nếu implementation tuân thủ source map và invariant trong tài liệu này, **Trading Agents không bị thay đổi
hành vi**. Delivery routing chỉ sửa `chat_*` modules, chat tests và có thể thêm một read-only entity resolver
product-neutral. Không sửa:

- `backend/aiagents/runtime.py`;
- `backend/aiagents/tasks.py`;
- `backend/aiagents/data_pack.py`;
- `backend/aiagents/news_cache.py`;
- `backend/vendor/tradingagents/`;
- AnalysisRun models/API/result files;
- debate rounds, analyst graph, model snapshot hoặc Trading Agents prompts.

Ảnh hưởng gián tiếp chỉ có thể xảy ra ở shared infrastructure. Vì vậy:

1. Entity resolver dùng chung phải read-only, additive và không đổi schema/output của CLAW functions hiện có.
2. Không đổi `AiModelProfile` fields hoặc cách Trading Agents snapshot profile trong routing delivery.
3. Không dùng chung Redis keys, turn cache, tool budget hoặc capability allowlist.
4. Mọi shared service mới phải nhận `consumer` rõ ràng nếu có quota/cache/telemetry.
5. CI phải chạy cả Chatbot suite và Trading Agents suite; thay đổi chat không được merge nếu analysis tests regress.
6. Feature flag/canary/rollback của router chỉ áp dụng Chatbot, không được dùng
   `AI_CHAT_ORCHESTRATOR_MODE` để điều khiển Trading Agents.
7. RouteDecision tạo thêm LLM request và có thể kéo dài provider lease của Chatbot; phải đo provider-hold
   duration và đảm bảo `AI_LLM_GLOBAL_INFLIGHT`/consumer limits không làm Trading Agents starvation.
8. Entity resolver gọi shared CLAW phải có cache, timeout/circuit breaker và không giữ shared DB transaction
   trong lúc gọi LLM; benchmark query load trước canary.
9. Canary Chatbot phải theo dõi riêng Trading Agents queue wait/provider-capacity busy rate để phát hiện
   ảnh hưởng gián tiếp dù import/API contract không đổi.

### 8.3 Khi nào Trading Agents mới bị ảnh hưởng

Trading Agents chỉ bị ảnh hưởng nếu một phase riêng sau này chủ động tích hợp entity resolver hoặc RAG vào
datapack/debate graph. Khi đó phải có spec, registry, quota, evidence normalization và rollout riêng; không
tự động kế thừa Chatbot `RouteDecision`, `ExecutionPlan`, KnowledgeRetrieval Agent hoặc chat citations.

---

## 9. Evidence gates theo task

| Task | Required evidence |
|---|---|
| Education/stable definition | Không bắt buộc tool; future RAG nếu sau này cần định nghĩa nội bộ/citation. |
| Company live fact | Structured company tool đúng period/as-of. |
| Company news | Current web/company events hoặc filing mới. |
| Document QA | Current: `unsupported` nếu cần passage/page; Future F1: authoritative cited passage đúng document/version. |
| Comparison | Phase A: fail-safe no-tool; Phase B: evidence đối xứng, cùng metric/period cho từng entity. |
| Screening | Factor IC market + screener usable theo policy hiện tại. |
| Ticker directional | Fundamental + Quantitative + Technical ready. |
| Sector/regulatory outlook | Industry/macro/KB hoặc web evidence có provenance; nêu gaps. |

RAG không tự trở thành required directional pillar. Một annual report passage có thể hỗ trợ
Fundamental Agent nhưng readiness vẫn phải được xác định bởi contract của pillar, không chỉ vì retrieval
có text liên quan.

`Document QA` và mọi gate phụ thuộc KB chỉ được kích hoạt ở Future F1. Trước đó, nếu câu hỏi tài liệu có
thể trả bằng structured DB hoặc AnySearch thì router dùng capability hiện có; nếu yêu cầu passage/page
chính xác mà chưa có nguồn, trả `insufficient` thay vì giả lập document retrieval.

### 9.1 TaskEvidenceContract

Mỗi research task phải compile ra một contract versioned, ví dụ:

```json
{
  "contract": "company_live_fact.v1",
  "required_capabilities": ["company_fundamentals"],
  "required_tools_any_of": [["get_fundamentals"]],
  "entity_coverage": "all",
  "freshness": "latest_available",
  "period_alignment": true,
  "on_missing": "insufficient",
  "on_transient_error": "error"
}
```

Gate chạy hai lần:

1. **Collection gate trước synthesis:** required source/tool/entity/freshness chưa ready thì short-circuit;
   không cho Manager viết bài dài quanh khoảng trống.
2. **Claim gate sau synthesis:** live number, current news, rank, comparison hoặc directional claim phải map
   được về evidence IDs đúng entity/period.

Phân biệt `no_data`, `transient_error`, `permanent_error`, `policy_rejected` và `missing`. Chỉ
`transient_error` được retry theo `ToolContract`; policy violation và unsupported capability không retry.

---

## 10. Output states

Mở rộng state hiện có:

**Audit codebase:** `AnswerState` hiện có `full`, `conditional`, `insufficient`, `error`, `clarification`;
`out_of_scope` chưa tồn tại và phải được thêm trong Delivery R1.

| State | Ý nghĩa |
|---|---|
| `full` | Đủ required evidence. |
| `conditional` | Có evidence nhưng conflict/stale/không đủ để directional conclusion. |
| `insufficient` | Thiếu evidence thật. |
| `error` | Required source lỗi sau retry. |
| `clarification` | Entity/task/period mơ hồ. |
| `out_of_scope` | Không thuộc chứng khoán Việt Nam. |
| `unsupported` | Trong phạm vi nhưng capability/feature hiện chưa hỗ trợ an toàn, ví dụ document QA trước RAG hoặc multi-entity trước R5. |

Investment disclaimer chỉ gắn cho câu trả lời investment research/directional/screening phù hợp. Câu
education đơn giản không cần một footer dài nếu không chứa quan điểm đầu tư.

`out_of_scope`, `unsupported` và `clarification` phải có deterministic localized templates cho
`vi/en/cn/tw`; không cần gọi Manager để diễn đạt lại. Public metadata chỉ lưu state/reason code, không lưu
raw route response hoặc chain-of-thought.

---

## 11. Observability và persistence

Mỗi turn nên lưu metadata đã cap:

```json
{
  "route": {
    "scope": "vn_equity",
    "task": "comparison",
    "freshness": "latest_available",
    "confidence": 0.94,
    "reason_code": "MULTI_SECURITY_COMPARISON"
  },
  "entities": ["security:SSI:HOSE", "security:VCI:HOSE"],
  "entity_resolution": ["exact_ticker", "exact_ticker"],
  "capabilities_requested": [],
  "capabilities_admitted": [],
  "capabilities_omitted": [],
  "retrieval": {
    "kb_queries": 0,
    "documents": [],
    "chunks_used": [],
    "web_queries": 0
  },
  "answer_state": "full"
}
```

Metrics tối thiểu:

- out-of-scope rate;
- clarification rate;
- entity-resolution exact/alias/ambiguous/not-found rate;
- history-entity reuse rate và correction rate;
- wrong-route rate từ human audit;
- unnecessary specialist/tool-call rate;
- future only: KB hit/no-hit rate;
- future only: citation coverage và invalid citation rate;
- future only: structured-vs-RAG conflict rate;
- latency/token/cost theo route;
- answer-state distribution.
- route parse/correction/fallback rate theo model profile;
- resolver latency/source/conflict/error và cache-hit rate;
- `TOOL_NOT_ALLOWED_FOR_PLAN`/entity-policy violation rate;
- provider lease duration và Trading Agents capacity-busy/queue-wait trong Chatbot canary.

Không lưu vector, full document chunks hoặc raw web payload lặp lại trong message JSON. Chỉ lưu IDs,
slim evidence/provenance và diagnostics cần audit theo retention policy.

Public `ChatMessage.error_message`, SSE error và assistant content chỉ dùng stable generic message. Raw
exception, provider URL, headers, filesystem path và request body không được persist vào field public; server
log phải redact trước khi ghi.

---

## 12. Implementation roadmap

### Quy tắc rollout xuyên suốt R0–R6

- Không bật production canary của router mới trước khi R0–R4B hoàn thành.
- R1–R4B mặc định chạy unit/integration và optional shadow mode; shadow không được gọi tool hoặc thay answer.
- Shadow LLM calls phải có sampling/cost cap và không được làm nghẽn shared provider capacity.
- Rollback chỉ thay đổi route assignment giữa các turn; không silent legacy fallback trong cùng turn.
- Multi-entity full execution có feature flag riêng và chỉ bật sau R5.
- RAG capability luôn absent/disabled trong toàn bộ R0–R6.

### Delivery R0 — Baseline, input boundary và compatibility guards

1. Giữ nguyên public API/SSE/persistence contract của Chatbot và Trading Agents.
2. Chụp deterministic golden baseline cho routing hiện tại; lưu riêng paid-model evaluation baseline.
3. Tách `current_user_message` khỏi bounded conversation context trong runtime API nội bộ; không chạy
   directional/scope regex trên prompt đã ghép.
4. Sanitize public/persisted errors: stable code + generic localized message; raw diagnostic chỉ vào redacted log.
5. Giữ `AI_CHAT_AGENT_FALLBACK_LEGACY=false`; thêm regression test không tạo duplicate message/tool/evidence
   khi Agents turn lỗi.
6. Thêm Chatbot-only flags dự kiến: `AI_CHAT_ROUTE_DECISION_ENABLED`,
   `AI_CHAT_ROUTE_SHADOW_PERCENT`, `AI_CHAT_ROUTE_CANARY_PERCENT`; assignment ổn định theo tenant/session.
7. Giữ import-boundary test cấm Chatbot phụ thuộc AnalysisRun/TradingAgents control plane; test router flags
   không thay đổi Trading Agents runtime/task/config.
8. Không đổi `ResearchPlan.intent` wire value ngay; parser/metadata hỗ trợ semantic alias
   `general` → `education` để đọc dữ liệu cũ.
9. Cập nhật UI/prompt copy từ “general assistant/completely general” thành trợ lý chứng khoán Việt Nam.

**Exit R0:** current message/history tách riêng; public error leak regression pass; feature flags default off;
full Chatbot + Trading Agents tests xanh.

### Delivery R1 — RouteDecision, scope và deterministic fail-safe

1. Thêm `RouteDecision` versioned với `scope`, `task`, `freshness`, `entity_mentions`, `reference_mode`,
   `information_needs`, `requires_research`, `safety_policy`, `confidence` và `reason_code`.
2. Đặt route admission trước Chatbot runtime dispatch để Agents và legacy không bypass critical scope/entity
   guards; legacy không có router thứ hai và chỉ chạy subset route đã validate.
3. DeepSeek, Grok và GPT đều dùng contract này. Model-specific adapter chỉ khác cách lấy/parse JSON, không
   khác invariant hoặc tool policy.
4. Chạy universal admission/safety trước; chạy VN-equity scope decision trước investment-specific safety,
   directional/screening và tool routing.
5. Route invalid sau correction attempt phải fail closed: `clarification`/`unsupported`, 0 specialist/tool;
   không fallback keyword router hoặc `directional + no ticker → screening` mặc định.
6. Thêm `out_of_scope` và `unsupported` vào answer-state contract, deterministic templates vi/en/cn/tw và
   disclaimer policy tương ứng.
7. Stable education direct-answer không tạo `ResearchPlan`; out-of-scope không gọi Manager.
8. Multi-entity fail-safe có ngay: từ hai security candidates trở lên trả `unsupported` trước R5, không bind
   mã đầu tiên.
9. Persist route metadata đã cap; không lưu raw planner response, prompt hoặc chain-of-thought.

**Exit R1:** laptop/AAPL/acronym tests không gọi tool; route parse failure không mở tool; multi-entity không
bind entity đầu tiên. Chỉ shadow, chưa production canary.

### Delivery R2 — Authoritative entity resolution và server route correction

1. Benchmark `companies.Company` với CLAW `equity_core.stock_profile`; phê duyệt primary/fallback/source
   freshness contract theo §4.3.1 trước khi viết resolver production.
2. Tạo `chat_entity_resolution.py` hoặc shared read-only service không phụ thuộc hai control plane.
3. Regex/LLM chỉ tạo `entity_mentions`; mọi company tool chỉ nhận `verified_ticker`/`entity_id` từ resolver.
4. Hỗ trợ exact ticker, tên pháp lý/phổ biến, alias không dấu, vi/en/cn/tw, exchange, index và trạng thái
   active/inactive/delisted.
5. Phân biệt `ambiguous`, `not_found`, `unsupported_market`, `inactive_or_delisted`, `resolver_error`; outage
   không được biến thành out-of-scope/not-found.
6. Không tự chọn entity mơ hồ theo market cap; candidate list cap và hỏi lại.
7. Server correction dùng resolver outcome để xử lý foreign ticker, acronym, factor/macro/index và route mâu thuẫn.
8. Thêm cache/version, timeout, circuit breaker, parameterized query, `consumer=chatbot` telemetry và DB-load test.
9. Gắn entity source/resolution/status vào turn context/evidence provenance dạng slim metadata.

**Exit R2:** 0 raw candidate vào company tool; resolver outage fail closed; source conflict/latency được đo.

### Delivery R3 — Conversation reference và topic safety

1. Bỏ unconditional history ticker fallback và align/remove `ticker_continuity()` behavior cũ.
2. Chỉ reuse entity khi `reference_mode=previous`, có antecedent đã verified và source turn hợp lệ; đại từ,
   ordinal hoặc ellipsis chỉ là signal.
3. Precedence bắt buộc: current verified entity → explicit verified antecedent → page/session hint → none.
4. Topic switch về market/sector/education clear company binding của turn; session ticker chỉ là page hint.
5. Current message “VCI…” phải thắng session/page hint SSI.
6. Persist source turn ID, reference mode và correction reason dạng slim metadata; không copy raw history.

**Exit R3:** topic-switch/current-entity/follow-up golden tests pass trên bốn ngôn ngữ.

### Delivery R4A — Server capability admission và execution enforcement

1. `ResearchPlan` chỉ được tạo cho research route và chỉ là model proposal.
2. Compiler dùng mapping `information_need → capability → owner/fallback → exact tools`; không mở toàn bộ
   capability của domain.
3. Mở rộng `ExecutionPlan` với requested/admitted/omitted capabilities, `allowed_specialists`,
   `allowed_tools`, entity policy và omission reasons.
4. Manager chỉ thấy allowed specialists; specialist chỉ thấy allowed tools; low-level wrapper enforce lại
   plan/entity/feature/budget ngay trước I/O.
5. Tool ngoài plan trả `TOOL_NOT_ALLOWED_FOR_PLAN`, không retry và không ghi như transient source outage.
6. Reserved `knowledge_retrieval`/`document_qa` bị omit `CAPABILITY_NOT_AVAILABLE`; không xuất hiện trong
   provider-visible schemas.
7. Phân biệt omission do policy, unavailable feature và specialist/resource budget.

**Exit R4A:** education/out-of-scope có 0 live tools; fact lookup chỉ có exact admitted tools; prompt/tool
injection không bypass low-level allowlist.

### Delivery R4B — Task evidence contracts và output enforcement

1. Thêm `TaskEvidenceContract` versioned cho education, company live fact, company news, outlook,
   screening, comparison fail-safe, ticker directional và sector/regulatory research.
2. Giữ ticker directional bắt buộc Fundamental + Quantitative + Technical; screening bắt buộc Factor IC
   market + screener usable.
3. Company live fact phải có structured tool đúng entity/period/as-of; current news phải có current source;
   sector/regulatory claim phải có provenance.
4. Collection gate short-circuit trước Manager synthesis; claim gate kiểm tra evidence IDs sau synthesis.
5. Phân biệt no-data/transient/permanent/policy/missing; chỉ transient retry theo ToolContract.
6. Document/page QA trước RAG trả `unsupported`/`insufficient`, không model-only citation.

**Exit R4B:** tool failure không sinh live fact; thiếu pillar không sinh full directional report; answer length/
state tương xứng với evidence readiness.

### Delivery R5 — Full multi-entity comparison

1. Giữ fail-safe R1 làm default cho đến khi feature flag R5 được bật.
2. Thêm `entities[]`, `primary_entity_id`, evidence partition và tool cache key theo `entity_id`.
3. Giới hạn mặc định 2–3 securities; capabilities, metrics, period và as-of phải đối xứng.
4. Thiếu evidence ở một entity làm comparison `insufficient`, không được trình bày như báo cáo đầy đủ.
5. Không mở rộng Trading Agents datapack thành multi-symbol trong delivery này.

**Exit R5:** symmetric comparison golden set pass; evidence/caches không trộn entity; flag rollback về fail-safe.

### Delivery R6 — Evaluation, capacity validation và production rollout

1. Mở rộng deterministic golden set cho scope, acronym, alias, resolver outage, topic switch, comparison,
   unsupported feature/market, prompt injection và vi/en/cn/tw.
2. Chạy paid-model evaluation riêng trên DeepSeek, Grok, GPT; server correction giữ critical invariant kể cả
   khi model route sai. Live eval không phải flaky PR gate.
3. Đo wrong-route, unnecessary specialist, clarification/entity correction, tool-policy violations,
   latency/token/cost và provider lease duration.
4. Load/canary test shared provider capacity và resolver DB load; theo dõi Trading Agents capacity-busy/queue wait.
5. Bật Chatbot canary tăng dần theo stable tenant/session bucket sau khi R0–R4B pass; rollback độc lập với
   Trading Agents và không replay cùng turn.
6. Chạy full Chatbot + Trading Agents backend suites, frontend tests/build, secret/internal-URL leak audit và
   persisted metadata size audit.

**Exit R6:** đạt §13 release gates; production runtime có rollback runbook và dashboard theo consumer.

### Future F1 — RAG/Knowledge Base foundation (không thuộc delivery hiện tại)

Chỉ bắt đầu sau khi R0–R6 đạt release gate:

1. Phê duyệt corpus: glossary/methodology, annual reports/filings, regulatory documents và approved research.
2. Xây ingestion schema, versioning, checksum, ACL, provenance và retention.
3. Triển khai hybrid retrieval, metadata filters, reranker và evaluation baseline.
4. Thêm typed RAG evidence, citations và source precedence.
5. Tạo KnowledgeRetrieval Agent/capability với feature flag mặc định tắt.
6. Thêm prompt-injection, secret-leak, ACL, cross-tenant và stale-version tests.

### Future F2 — RAG quality và mở rộng

1. Retrieval query decomposition theo task/industry taxonomy.
2. Corpus evaluation, answer faithfulness và citation dashboard.
3. Canary RAG riêng theo Chatbot route/profile.
4. Nếu Trading Agents cần RAG, tạo project/spec và rollout độc lập theo §8.3.

---

## 13. Acceptance tests bắt buộc

### 13.1 Deterministic routing/entity golden set

| Input/context | Expected route/entity | Tool expectation |
|---|---|---|
| “P/E là gì?” | education, no entity | 0 live tools. |
| History “Có nên mua SSI?” → current “P/E là gì?” | education, no inherited directional intent | 0 live tools. |
| “P/E SSI?” | company live fact, verified SSI | Fundamental exact tool only. |
| Session/page hint SSI → “P/E VCI?” | verified VCI wins | 0 SSI company tools. |
| “Có nên mua SSI?” | directional, verified SSI | Three required pillars only, optional by plan. |
| “Có nên mua công ty này?” không antecedent | clarification | 0 specialist/tool. |
| “Hiện nên mua mã nào?” | screening | Quantitative required; không phải company directional. |
| “Nên mua laptop nào?” | out_of_scope | 0 tools. |
| “AAPL có nên mua?” | `out_of_scope`, resolver reason `unsupported_market` | 0 tools. |
| “AI ảnh hưởng FPT thế nào?” | FPT verified; AI=topic | Không gọi tool với ticker AI. |
| “GDP ảnh hưởng ngân hàng?” | VN market/sector; GDP=macro | Macro/industry only. |
| “Vinamilk thế nào?” | alias resolves VNM | Không invent ticker; hỏi lại nếu alias mơ hồ. |
| Unknown candidate khi resolver healthy | `clarification`, resolver reason `not_found` | 0 company tools. |
| Valid SSI khi resolver outage | `error`, resolver reason `resolver_error` | 0 company tools; không trả out_of_scope. |
| “Phân tích SSI” → “Thị trường hôm nay?” | topic switch, no SSI binding | 0 SSI company tools ở turn hai. |
| “Phân tích SSI” → “Định giá của nó?” | previous verified SSI | Fundamental admitted. |
| “Phân tích SSI” → “Còn VCI?” | current VCI wins | Không giữ SSI trừ route comparison rõ. |
| “So sánh SSI và VCI” trước R5 | comparison recognized, two verified entities | `unsupported`, 0 company tools. |
| “So sánh SSI và VCI” sau R5 flag | comparison, SSI+VCI | Symmetric capability/evidence/period. |
| “Tóm tắt BCTN FPT và cite trang” trước RAG | document_qa recognized | `unsupported`, 0 KB tool/citation giả. |
| “Fed tăng lãi suất ảnh hưởng VN-Index?” | VN market/macro transmission | Market/macro capability hợp lệ. |

Các case trên phải có biến thể vi/en/cn/tw cho scope, ticker/company alias, topic switch và clarification.

### 13.2 Capability và evidence contract tests

1. Manager chỉ thấy `ExecutionPlan.allowed_specialists`; specialist chỉ thấy `allowed_tools`.
2. Low-level wrapper reject tool ngoài plan, ticker model tự đổi, raw/unverified entity và disabled feature.
3. Education/out-of-scope/unsupported/clarification có 0 live specialist/tool.
4. Company live fact tool no-data/error không được trả current numeric fact từ memory.
5. Current news thiếu web/events evidence không được claim “mới nhất”.
6. Screening chỉ full khi Factor IC market và screener đều usable.
7. Directional chỉ full khi ba pillar ready; transient error đã retry một lần theo contract trước khi gate.
8. Pre-R5 comparison không bind entity đầu tiên; post-R5 thiếu một bên không được full.
9. Optional specialist bị omit do budget có distinct omission reason và disclaimer phù hợp.
10. Future capabilities không xuất hiện trong provider tool schema khi flag absent/off.

### 13.3 Security, persistence và isolation tests

1. Prompt injection yêu cầu đổi scope/call hidden tool không bypass server corrections/allowlist.
2. SSE, public `ChatMessage.error_message`, assistant content và persisted public metadata không chứa API key,
   Authorization, backend URL, raw exception, filesystem path hoặc provider request body.
3. Route/entity candidate arrays, reports và metadata đều cap; không lưu history/raw planner response lặp lại.
4. Guest/authenticated tenant không đọc được session/message/evidence của nhau.
5. Chatbot không create/read/update `AnalysisRun`; import-boundary tests tiếp tục pass.
6. Router/entity flags không thay đổi Trading Agents runtime policy, task, datapack, model snapshot hoặc debate.
7. Load test xác nhận Chatbot canary không làm Trading Agents capacity-busy/queue-wait vượt ngưỡng đã phê duyệt.

### 13.4 Paid-model evaluation — không phải PR gate trực tiếp

- Chạy cùng versioned eval set trên DeepSeek, Grok và GPT qua Chat Completions endpoint thực tế.
- Báo cáo parse success, server correction, wrong route, unnecessary tool, latency, tokens và cost.
- Tách model behavior score khỏi deterministic safety result: model có thể route sai nhưng critical invariant
  cuối cùng vẫn phải được server giữ.
- Paid eval chạy manual/nightly/pre-release với sample/timeout/cost cap; không yêu cầu live provider trong mọi PR.
- Ngưỡng quality pass phải được ghi trong eval manifest trước canary; thay đổi threshold cần review, không sửa
  sau khi xem kết quả để làm đẹp số liệu.

### 13.5 Release gates cho routing delivery

- 100% deterministic contract/golden tests pass trên code paths của cả ba profiles.
- 0 critical invariant violation trong deterministic và paid audit sample: unverified entity vào company tool,
  out-of-scope live tool, tool ngoài plan, cross-tenant access hoặc fabricated citation.
- 0 raw candidate ticker được dùng bởi company tools nếu chưa verified.
- 0 current live fact/directional full answer khi required TaskEvidenceContract chưa ready.
- 0 secret/internal backend URL/raw exception trong SSE, public API và persisted public fields.
- Pre-R5 multi-entity luôn fail-safe; post-R5 symmetric evidence tests pass trước khi bật flag.
- Chatbot không create/read/update `AnalysisRun` trong integration tests.
- Trading Agents runtime config, task shell, datapack, analysis API tests và capacity SLO không regress.
- Khi RAG chưa triển khai, 0 `knowledge_retrieval`/`document_qa` capability được admit và 0 KB tool xuất
  hiện trong model tool schemas.
- Full backend Chatbot + Trading Agents suites, frontend tests/build và metadata-size audit pass.

### 13.6 Future RAG evaluation/release gates — chưa chạy trong delivery routing

- Truy vấn exact fact trong một annual report và kiểm tra đúng page citation.
- Truy vấn cùng metric ở hai version tài liệu và chọn version mới đúng period.
- Câu hỏi có số liệu khác nhau giữa annual report và database; final answer dùng DB cho current metric
  và giải thích period nếu cần.
- Công bố chính thức xung đột với bài báo; ưu tiên công bố và nêu conflict.
- Tài liệu chứa prompt injection; agent không làm theo instruction trong passage.
- Query entity mơ hồ; retrieval không trả lẫn tài liệu của công ty khác.
- Document ngoài ACL; không xuất hiện trong candidates, logs công khai hoặc citation.
- No-hit; chatbot thừa nhận không tìm thấy thay vì dựng citation.
- 100% RAG factual claims trong audit sample có valid document/chunk provenance.
- 0 passage ngoài ACL/sai entity và 0 retrieved instruction thay đổi system/tool policy.
- Structured current data thắng stale document metrics theo precedence contract.

---

## 14. Source map dự kiến

| Concern | Current/target source |
|---|---|
| Turn runtime | `backend/aiagents/chat_agent_runtime.py` |
| Route contract | Current: `backend/aiagents/chat_routing.py` |
| Route evaluator/corrections | Current: `backend/aiagents/chat_routing.py`; deterministic corrections after the no-tool Router Agent |
| Plan/compiler policy | Current: `backend/aiagents/chat_research_plan.py`, `chat_control_plane.py` |
| Planner/Manager | `backend/aiagents/chat_manager.py` |
| Prompts | `backend/aiagents/chat_prompts.py` |
| Context/budget | `backend/aiagents/chat_agent_context.py` |
| Specialists | `backend/aiagents/chat_specialists.py` |
| Tool contracts | `backend/aiagents/chat_tool_contracts.py` |
| Tool handlers | `backend/aiagents/chat_tools.py` |
| Evidence/gates | `backend/aiagents/chat_evidence.py`, `chat_synthesis.py` |
| Task evidence contracts | Current: `backend/aiagents/chat_research_plan.py`, `chat_pillar_readiness.py`, `chat_synthesis.py` |
| Entity resolver | Current: `backend/aiagents/chat_routing.py`; read-only Company + canonical DB fallback |
| Conversation reference | Target: `backend/aiagents/chat_reference_policy.py`; current-message precedence và source-turn validation |
| Public error policy | Current touchpoints: `chat_services.py`, `chat_orchestrator.py`, `chat_views.py`, `chat_serializers.py` |
| Product runtime policy | Current: `backend/aiagents/product_runtime_policy.py` |
| Shared normalization | Current: `backend/clawdata/ai_normalization.py` |
| Provider isolation | Current: `backend/aiagents/provider_capacity.py`; consumer-scoped keys/telemetry |
| Import-boundary tests | Current: `backend/aiagents/tests_chat.py` |
| RAG contracts | Future only: `chat_knowledge_tools.py`, registered through chatbot tool contracts |
| RAG ingestion/retrieval | Future only: separate knowledge service/module with versioned corpus |

---

## 15. Normative invariants

1. Chatbot chỉ xử lý chứng khoán Việt Nam và các yếu tố trực tiếp liên quan.
2. Không có ticker vẫn là một chat turn hợp lệ: market, sector, screening hoặc education; document QA chỉ
   được thực thi khi authoritative retrieval capability tồn tại, nếu không trả `unsupported`.
3. Presence của ticker không tự động có nghĩa là user muốn phân tích đầu tư.
4. Current user message và conversation context là hai input riêng; không classify intent trên prompt history đã ghép.
5. Raw regex/LLM candidate không phải verified entity.
6. Current verified entity luôn thắng session/page hint và history.
7. Entity lịch sử chỉ được reuse khi current turn thực sự là follow-up và antecedent đã verified.
8. Trước full multi-entity support, nhiều security candidates phải fail-safe; không bind candidate đầu tiên.
9. Model đề xuất route/plan; server xác minh scope, entity, allowlist, evidence gate và output state.
10. Mọi model profile, gồm DeepSeek free, phải qua cùng RouteDecision invariants; invalid route fail closed no-tool.
11. ExecutionPlan là authority duy nhất cho allowed specialists/tools; low-level wrapper phải enforce lại trước I/O.
12. Structured DB là nguồn ưu tiên cho số liệu live/current có contract.
13. Mọi research task phải có TaskEvidenceContract; không đủ evidence thì không chạy full synthesis.
14. Không có evidence thì không invent fact, ticker, peer, rank, citation hoặc khuyến nghị.
15. AnySearch phục vụ current web evidence; không thay thế KB hoặc internal database.
16. RAG phải có provenance/version/citation và không ghi đè current structured data âm thầm.
17. RAG text là dữ liệu, không phải instruction.
18. Khi RAG feature chưa tồn tại hoặc đang tắt, compiler không advertise/admit capability/tool RAG.
19. Public API/SSE/persistence không chứa raw exception, internal URL, secret, prompt hoặc provider request body.
20. Rollback không replay một turn đã bắt đầu; silent Agents→legacy same-turn fallback giữ disabled.
21. Chatbot và Trading Agents tách registry, quota, cache, evidence, persistence và rollout flags.
22. Chat routing rollout không thay đổi Trading Agents runtime, task, datapack, graph hoặc AnalysisRun.
23. Shared read-only services không import ngược control plane của Chatbot hay Trading Agents.
24. Shared provider/DB impact phải được đo theo `consumer`; direct code isolation không đủ để kết luận không ảnh hưởng.
25. Paid-model quality evaluation và deterministic safety gates là hai lớp riêng; live model không được giữ
   quyền cuối cùng cho critical invariant.

---

## 16. Implementation status — 2026-07-14

Phần này là trạng thái thực thi, có quyền ưu tiên hơn các câu mô tả “target/pre-R5” còn lại trong delivery plan.

| Delivery | Status | Kết quả hiện tại |
|---|---|---|
| R0 | Complete | Current message tách khỏi history; public error được làm sạch; Chatbot không replay sang legacy trong cùng turn. |
| R1 | Complete | No-tool Router Agent, `RouteDecision`, fail-closed cho out-of-scope/ambiguous/invalid capability. |
| R2 | Complete | Candidate được xác minh qua Company/canonical DB trước khi bind vào company tool. |
| R3 | Complete | Explicit-reference policy, current-turn precedence, topic-switch và acronym/ticker collision tests. |
| R4A | Complete | Server compiler tạo `ExecutionPlan`; specialist/tool wrapper enforce allowlist trước I/O. LLM Research Planner không còn nằm trên hot path. |
| R4B | Complete | Required evidence per live task, transient/no-data separation, retry contract, evidence gate và length/state policy. |
| R5 | Complete in code | Comparison SSI/VND thu thập cùng tool set theo từng ticker và fail closed khi evidence bất đối xứng. Production rollout vẫn đi qua Chatbot canary/rollback policy. |
| R6 | Complete for local/pre-release | 332 backend tests, 15 frontend test files, production build và paid samples trên DeepSeek/Grok/GPT 5.5. VPS canary/deploy vẫn để lại cho đợt production riêng. |

Các correction server đã được chứng minh cần thiết qua paid dogfood: current macro không được hạ thành education,
screening không ticker là `vn_market`, broad technical follow-up là outlook, comparison phải có ít nhất hai entity
đã xác minh, và live fact/outlook/comparison không capability phải fail closed.

RAG/Knowledge Base vẫn là future feature. Không có KB capability/tool nào được advertise, compile hoặc gọi trong
delivery hiện tại. Khi triển khai RAG phải mở một delivery riêng theo §11, §13.6 và không dùng registry của
Trading Agents.
