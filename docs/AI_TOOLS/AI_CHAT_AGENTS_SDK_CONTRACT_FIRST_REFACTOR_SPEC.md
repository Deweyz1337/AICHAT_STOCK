# AI Chat Contract-First Agents SDK Refactor Specification

> **HISTORICAL / SUPERSEDED FOR NEW IMPLEMENTATION:** do not implement or re-enable the Agents SDK runtime from this document. Use [`BIG_REFACTOR.md`](./BIG_REFACTOR.md) v1.1; retain this file as baseline evidence only.

**Trạng thái:** Ready for implementation; subordinate to production trust/decision guarantees<br>
**Phiên bản:** 1.2<br>
**Ngày:** 2026-07-16<br>
**Phạm vi:** AI Chatbot chứng khoán Việt Nam trong Django app `aiagents`<br>
**Không thuộc phạm vi:** Trading Agents `AnalysisRun`, graph debate, datapack và report pipeline

## 0. Vai trò của tài liệu

Tài liệu này định nghĩa đợt cải tiến tiếp theo cho AI Chatbot theo mô hình:

> **LLM đề xuất; server quyết định; service layer thực thi; evidence gate kiểm soát; Manager chỉ tổng hợp.**

Trust model, decision ownership, failure/degradation semantics và route acceptance criteria được quản trị bởi [`AI_CHAT_PRODUCTION_DECISION_AND_TRUST_SPEC.md`](./AI_CHAT_PRODUCTION_DECISION_AND_TRUST_SPEC.md). `Manager chỉ tổng hợp` phải được hiểu là **closed-evidence finalization**: không có evidence-producing tools; pure validation/calculation/rendering tools vẫn được phép. `ExecutionPlan bất biến` nghĩa là root obligations, hard constraints và claim allowance không bị worker tự sửa; scheduler vẫn có thể thực hiện bounded policy transition trong control envelope và lease hợp lệ.

Đây là specification bổ sung cho:

- [`AI_CHAT_VN_EQUITY_ROUTING_AND_RAG_SPEC.md`](./AI_CHAT_VN_EQUITY_ROUTING_AND_RAG_SPEC.md): source of truth về phạm vi sản phẩm, routing chứng khoán Việt Nam và RAG readiness.
- [`AI_CHAT_AGENT_ROUTING_AND_TOOL_CALLS.md`](./AI_CHAT_AGENT_ROUTING_AND_TOOL_CALLS.md): mô tả runtime/tool policy hiện tại.
- [`AI_CHAT_QUALITY_EVALUATION.md`](./AI_CHAT_QUALITY_EVALUATION.md): quality matrix và release gate.
- [`AI_CHAT_PRODUCTION_DECISION_AND_TRUST_SPEC.md`](./AI_CHAT_PRODUCTION_DECISION_AND_TRUST_SPEC.md): normative trust model, guarantees, acceptance, degradation và deferred-capability boundary.

Nếu có khác biệt, tài liệu production decision/trust có quyền ưu tiên đối với authorization, trust boundary, decision ownership, publication, failure/degradation và acceptance criteria. Tài liệu này tiếp tục có quyền ưu tiên đối với chi tiết delivery Core A–D miễn là không vi phạm các guarantee đó. Nó không thay đổi quyết định rằng RAG/Knowledge Base là future feature và không thay đổi phạm vi của Trading Agents.

---

## 1. Vấn đề cần giải quyết

Các lượt test thực tế ngày 2026-07-16 cho thấy nhiều lỗi có thể bị nhìn nhầm là “LLM routing kém”, trong khi nguyên nhân nằm ở các lớp khác nhau:

1. Chat process chạy bằng `--noreload` chưa restart sau refactor, nên request vẫn đi qua orchestration cũ.
2. Django process giữ PostgreSQL connection đã đóng sau khi SSH tunnel gián đoạn; nhiều tool đồng loạt trả `OperationalError: the connection is closed`.
3. Một số nhu cầu chưa có capability/tool đúng nghĩa, ví dụ xếp hạng cash dividend yield.
4. Relative date như “hôm qua” chưa được server resolve thành một ngày giao dịch cụ thể.
5. Model có thể suy luận sai thời gian, ví dụ nói Q1/2026 chưa xảy ra dù ngày hiện tại đã là 2026-07-16.
6. Help/capability question vẫn có thể bị xử lý như một research turn.
7. Thesis-change logic có thể áp dụng ngoài ticker-level investment task.
8. Public response có thể lộ tên exception, evidence UUID hoặc chi tiết vận hành không cần thiết.

Do đó không được xử lý bằng cách chỉ sửa prompt hoặc trao thêm quyền tự chọn tool cho Manager.

### 1.1 Quyết định phạm vi sau phản biện kiến trúc

Delivery hiện tại không triển khai đồng thời toàn bộ các ý tưởng mở rộng. Phạm vi được chia thành bốn
work package bắt buộc:

| Work package | Mục tiêu |
|---|---|
| Core A — Runtime reliability | Build/runtime gate, stale DB recovery, date resolution, public error safety |
| Core B — Evidence integrity | Freshness readiness, claim–evidence linkage, numeric validation, source conflict policy |
| Core C — Bounded orchestration | Task execution mode, immutable authorization, conditional discovery, untrusted web boundary |
| Core D — Evaluation | Correctness, false-full/false-insufficient, injection/conflict fixtures, latency/token/cost baseline |

Các phần sau là delivery tương lai, không phải blocker của Core A–D:

- full compositional planning và obligation decomposition nhiều miền;
- thematic screening/dynamic theme research;
- cross-turn Research Session State;
- global macro capability chuyên biệt;
- curated `vn_market_rules` knowledge service;
- RAG/Graph RAG;
- adaptive personalization ngoài `brief|standard|deep` đơn giản.

Mỗi feature tương lai chỉ được mở sau khi các contract evidence, freshness, external-content safety và
quality baseline của Core A–D đã ổn định.

---

## 2. Quyết định kiến trúc

### 2.1 Nguyên tắc bắt buộc

1. Agents SDK là **bounded execution runtime**, không phải business-policy authority.
2. Router Agent chỉ đề xuất `RouteProposal`; không chọn concrete tool và không trả lời người dùng.
3. Server xác thực route, entity, date, user tier và compile thành `ExecutionPlan` bất biến trong turn.
4. Chỉ specialist có tên trong `ExecutionPlan.allowed_specialists` được chạy.
5. Chỉ tool có tên trong `ExecutionPlan.allowed_tools` được thực thi.
6. Service layer luôn kiểm tra lại authorization và business invariant trước I/O.
7. Tool result phải được chuẩn hóa thành typed `ToolOutcome` trước khi model được đọc.
8. Evidence gate nằm ngoài LLM và có quyền short-circuit synthesis.
9. Manager là agent duy nhất tạo nội dung nghiên cứu gửi người dùng; Manager không được tự mở rộng plan.
10. Final response phải qua typed validation, policy sanitation và public renderer.

### 2.2 Kiến trúc đích

```mermaid
flowchart TD
    U["User message"] --> ADM["Admission layer<br/>identity, tier, scope, language"]
    ADM --> RES["Entity & time resolver<br/>ticker, period, trading date"]
    RES --> RA["Router Agent<br/>no tools, structured proposal"]
    RA --> RV["Pydantic route validation<br/>deterministic corrections"]
    RV --> PC["Policy compiler<br/>ExecutionPlan + budgets + allowlists"]
    PC --> RUN["Agents SDK bounded runtime"]
    RUN --> SP["Specialist agents<br/>fixed capability/tool sets"]
    SP --> TB["Tool boundary<br/>schema + policy + cancellation"]
    TB --> SV["Service layer<br/>DB/search/calculation/retry"]
    SV --> TO["Pydantic ToolOutcome"]
    TO --> EL["Evidence ledger<br/>source, date, freshness, status"]
    EL --> CF["Freshness + source conflict policy"]
    CF --> EG["Deterministic evidence gate"]
    EG -->|"not ready"| DR["Deterministic short renderer"]
    EG -->|"ready"| MG["Manager synthesis<br/>no new tools"]
    MG --> CL["Structured claims<br/>claim → evidence linkage"]
    CL --> FV["Numeric/citation validation + safety"]
    FV --> PR["Localized public renderer"]
    DR --> OUT["Persist + SSE"]
    PR --> OUT
```

### 2.3 Luồng authority

| Lớp | Được phép quyết định | Không được phép quyết định |
|---|---|---|
| Router Agent | Scope/task/freshness/capability proposal | Concrete tool, SQL, authorization, final answer |
| Pydantic | Hình dạng, kiểu dữ liệu, enum, constraint | Business truth hoặc quyền user |
| Policy compiler | Admitted capabilities, specialists, tools, budgets, required evidence | Nội dung kết luận đầu tư |
| Agents SDK | Agent loop, bounded tool loop, context, cancellation, trace | Bypass allowlist hoặc evidence gate |
| Service layer | Authorization, DB query, calculation, retry, cache, source precedence | Tự tạo lời khuyên đầu tư |
| Evidence gate | Answer state và việc synthesis có được chạy | Viết bài phân tích dài thay Manager |
| Manager | Tổng hợp evidence đã được nhận | Gọi thêm tool, sửa tool status, tự nâng answer state |
| Public renderer | Localize, format, redact, disclaimer theo task | Thay đổi facts/evidence |

---

## 3. Topology Agents SDK

### 3.1 Router Agent

- Không có tool.
- Không handoff.
- Nhận current message tách biệt với bounded conversation context.
- Nhận server-verified entity candidates và server clock context.
- Trả structured `RouteProposal`.
- Không được kế thừa task cũ nếu current message không coreference rõ ràng.

Task target:

```text
help
education
live_fact
market_recap
news
comparison
outlook
directional
screening
unsupported
```

`help` phải là task riêng. Câu như “Bạn có thể giúp gì?” hoặc “你能帮我做什么？” phải no-tool và không được tạo thesis snapshot.

Router output đúng schema vẫn có thể sai nghĩa. Vì vậy server phải áp dụng task/capability invariants sau
Pydantic validation, không phục hồi một keyword orchestrator rộng:

| Invariant | Correction/gate |
|---|---|
| `help` | Capability rỗng, no-tool, không thesis snapshot |
| `market_recap` | Có resolved trading date và `market_daily_summary` |
| `live_fact` về kỳ tài chính | Có verified entity, period và fundamentals capability |
| ticker-less stock selection | `screening` |
| `directional` | Chỉ nhận khi current message có directional semantics rõ ràng |
| task/capability không tương thích | Fail closed hoặc clarification |

Các boundary case thật sự mơ hồ như “SSI có tiềm năng tăng giá dài hạn không?” phải có eval set riêng cho
`outlook` versus `directional`. Không dùng một regex đơn lẻ để quyết định semantic boundary này.

### 3.1.1 Execution mode theo task

Không phải task nào cũng chạy full multi-agent topology:

| Task | Execution mode mục tiêu |
|---|---|
| `help`, out-of-scope | Deterministic response; không research agent/tool |
| `education` | Một model call; không current-data specialist nếu không cần |
| `live_fact` | Direct structured collection + deterministic/one-pass synthesis |
| `market_recap` | Direct daily-market collection + one-pass synthesis |
| `news`, simple outlook | Một specialist hoặc bounded external research |
| `directional` | Ba required specialists song song + tool-less Manager |
| premium deep research | Required specialists + optional enrichment được admission |

Execution mode là kết quả của server policy compiler. Router không được tự tăng số agent/tool chỉ vì muốn
trả lời sâu hơn.

### 3.2 Specialist agents

Các specialist hiện tại tiếp tục được dùng:

- Fundamental Agent
- Quantitative Agent
- Technical Agent
- Market & Macro Agent
- News & Industry Agent

Specialist chỉ thấy tool set cố định theo registry và allowlist cụ thể của turn. Specialist trả `SpecialistReport`; không nói trực tiếp với người dùng.

### 3.3 Manager Agent

- Là agent duy nhất tạo research synthesis cho user.
- Không có handoff.
- Sau khi evidence collection hoàn tất, Manager mặc định không còn tool.
- Chỉ nhận `ExecutionPlan`, specialist reports, evidence ledger đã giới hạn kích thước và gate state.
- Không được viết full report khi state là `insufficient` hoặc `error`.
- Không được tuyên bố một pillar thiếu nếu authoritative readiness nói pillar đó `ready`.

### 3.4 Handoff policy

Không dùng handoff cho luồng research mặc định. Handoff chuyển ownership của conversation và không phải là cơ chế phù hợp khi Manager phải là người nói cuối cùng.

Chỉ xem xét handoff trong future workflow nhiều lượt có ownership rõ ràng. Mọi authorization/policy quan trọng vẫn phải nằm ngoài handoff và được enforce tại service boundary.

---

## 4. Pydantic contracts

### 4.1 Route và thời gian

```python
class ServerClockContext(BaseModel):
    current_datetime: datetime
    timezone: Literal["Asia/Ho_Chi_Minh"]
    current_date: date

class ResolvedTimeRange(BaseModel):
    original_expression: str | None
    start_date: date | None
    end_date: date | None
    period: str | None
    resolution: Literal[
        "none", "exact_date", "trading_date", "quarter", "fiscal_year", "latest"
    ]
    period_status: Literal["unknown", "future", "ongoing", "ended"]
    availability_status: Literal["unknown", "expected", "published", "not_published"]

class RouteProposal(BaseModel):
    scope: Literal["vn_equity", "vn_market", "out_of_scope", "ambiguous"]
    task: Literal[
        "help", "education", "live_fact", "market_recap", "news", "comparison",
        "outlook", "directional", "screening", "unsupported"
    ]
    freshness: Literal["timeless", "latest_period", "latest_market", "latest_news"]
    reference_mode: Literal["current", "previous", "none"]
    entity_candidates: list[str]
    capability_requests: list[str]
```

Server phải phân biệt:

- kỳ đã kết thúc;
- báo cáo đã được công bố;
- dữ liệu hiện có trong database;
- dự báo tương lai.

Không được suy ra “Q1/2026 chưa xảy ra” chỉ vì tool không trả dữ liệu.

### 4.2 ExecutionPlan

`ExecutionPlan` là authority duy nhất của turn và cần tối thiểu:

```text
plan_version
route_version
task
scope
resolved_entities
resolved_time_range
requested_capabilities
admitted_capabilities
omitted_capabilities + reason
required_specialists
optional_specialists
allowed_specialists
allowed_tools
required_evidence_tools
tool budgets
search budgets
deadline
entity policy
answer policy
execution mode
conditional steps
allowed transitions
derived entity policy
max discovered entities
per-candidate budget
```

Model không được sửa `ExecutionPlan` sau compile.

“Bất biến” ở đây là **authorization envelope bất biến**, không phải runtime state bất biến:

- Không thêm capability, specialist, tool hoặc budget ngoài plan.
- Runtime được cập nhật completed steps, discovered candidates và evidence.
- Conditional step chỉ được instantiate khi điều kiện và tool đã được compile sẵn.
- Candidate phát hiện từ tool phải được resolve lại qua canonical Vietnam security master trước khi dùng.
- Ticker do model nhớ hoặc lấy từ raw web text không tự động trở thành verified candidate.

Ví dụ screening hợp lệ:

```text
screen_stocks
→ lấy tối đa N candidate trong canonical universe
→ đăng ký discovered_entities
→ get_factor_ic_stock_snapshot cho tối đa K candidate
```

`N`, `K` và per-candidate budget được policy theo tier, nhưng safety/evidence standard không giảm theo tier.
Root obligation compilation đã được triển khai ở bounded depth 1. Mỗi route được compile thành operation,
canonical capabilities, canonical metrics và atomic entity–metric requirements. General recursive sub-question
planning vẫn deferred; nhãn `open_analysis` không được phép bypass gate của từng requirement.

### 4.3 ToolOutcome

Mọi tool phải trả envelope thống nhất:

```python
class ToolOutcome(BaseModel):
    tool_name: str
    capability: str
    status: Literal[
        "success", "partial", "no_data", "transient_error",
        "permanent_error", "policy_rejected", "budget_rejected",
        "unsupported_capability", "cancelled"
    ]
    retryable: bool
    error_code: str | None
    public_error_code: str | None
    source: str | None
    as_of_date: date | None
    period: str | None
    freshness: str | None
    payload: dict
    warnings: list[str]
```

Quy tắc:

- Chỉ `transient_error` được retry.
- `no_data` không được retry mù.
- Raw exception, DSN, hostname, endpoint, authorization header và API key không được đi vào `payload` hoặc public message.
- Evidence UUID là internal metadata, không xuất hiện trong câu trả lời thông thường.

### 4.4 Claim typing và enforcement tối thiểu

`source_type` và `claim_kind` là hai chiều khác nhau. `source_type` mô tả dữ liệu đến từ đâu; `claim_kind`
mô tả model đang khẳng định điều gì.

```python
class NumericAssertion(BaseModel):
    metric: str
    value: Decimal
    unit: str
    period: str | None
    number_origin: Literal[
        "observed", "calculated", "user_supplied", "scenario_assumption"
    ]
    evidence_refs: list[str]
    formula: str | None

class ClaimDraft(BaseModel):
    text: str
    kind: Literal[
        "fact", "calculation", "inference",
        "general_knowledge", "hypothesis", "assumption"
    ]
    evidence_refs: list[str]
    numeric_assertions: list[NumericAssertion]
```

Không tin nhãn do LLM tự gắn. Validator tối thiểu phải đi cùng claim taxonomy trong cùng delivery:

1. `fact`/`calculation` current bắt buộc có internal evidence reference hợp lệ.
2. Evidence phải tồn tại, đúng entity/metric/period/unit và đạt freshness policy.
3. Giá trị số phải khớp evidence trong tolerance hoặc có formula/input được validate.
4. Final renderer chỉ render numeric assertion đã validate.
5. Independent numeric scan phải phát hiện số/phần trăm/ngày trong rendered content nhưng không có assertion.
6. `inference`/`hypothesis` không được chứa số tùy ý chỉ nhờ từ “có thể/ước tính”.
7. Số trong hypothesis chỉ hợp lệ nếu là observed, calculated, user-supplied hoặc explicit scenario assumption có basis.
8. Internal evidence UUID không xuất hiện trong public response; renderer ánh xạ sang source citation an toàn.

Core B không yêu cầu model sinh một citation tag trong prose tự do rồi regex kiểm tra vị trí gần nhất. Manager
phải trả structured claims; public prose được render từ claims đã validate để tránh citation đúng hình thức nhưng
không hỗ trợ đúng metric/value.

### 4.5 FinalResponse

```python
class ManagerDraft(BaseModel):
    task: str
    proposed_answer_state: str
    title: str | None
    claims: list[ClaimDraft]
    limitations: list[str]
    disclaimer_policy: Literal["none", "research", "directional"]

class FinalResponse(BaseModel):
    task: str
    answer_state: Literal[
        "full", "conditional", "insufficient", "error",
        "clarification", "unsupported", "help"
    ]
    title: str | None
    content: str
    public_sources: list[dict]
    limitations: list[str]
    disclaimer_policy: Literal["none", "research", "directional"]
```

Manager chỉ trả `ManagerDraft`. Validator kiểm tra claims/numerics/evidence rồi public renderer mới tạo
`FinalResponse.content`. Frontend không nhận raw model output hoặc raw evidence reference. Không tồn tại field raw
Manager prose có thể đi thẳng tới frontend và bỏ qua claim contract.

### 4.6 Bounded obligation coverage contract

Runtime hiện dùng contract tối thiểu sau:

```python
class FactRequirement(BaseModel):
    requirement_id: str
    capability: str
    entity: str
    metric: str
    period_policy: str

class ObligationCoverage(BaseModel):
    obligation_id: str
    required: list[str]
    obtained: list[str]
    missing: list[str]
    transient_errors: list[str]
    coverage_rate: float
    complete: bool
```

Financial comparison được compile thành tích Descartes `entities × canonical metrics`; macro và market facts dùng
canonical metric IDs của data service. `ToolOutcome SUCCESS` không đồng nghĩa obligation complete. Answer không
được `full` nếu required atomic fact còn thiếu. General multi-level obligation graph, arbitrary recursion và learned
planner vẫn deferred.

---

## 5. Capability registry mở rộng

Hiện capability metadata đang phân bố giữa `SPECIALIST_REGISTRY`, `TOOL_CONTRACTS` và handler registry. Target là registry contract-first có thể tự kiểm tra consistency lúc startup/test.

Mỗi capability/tool cần metadata:

```text
capability id
owner specialist
supported tasks
scope
requires ticker/entities
input schema
output schema
freshness policy
authorization policy
free/premium availability
retry policy
timeout
cache policy
cost/budget class
evidence category
allowed claim kinds
source precedence
source authority policy
handler
```

Khi thêm tool mới:

1. Thêm service method và contract tests.
2. Đăng ký tool contract.
3. Ánh xạ capability sang specialist.
4. Thêm route/gate/quality fixtures.
5. Startup check phải fail nếu schema, handler và registry lệch nhau.

RAG/Knowledge Base sau này sử dụng cùng admission model nhưng có registry và evidence type của Chatbot; không dùng registry của Trading Agents.

Free/Premium dùng cùng safety gate. Free có thể có ít optional enrichment/candidate/search budget hơn; không được
giảm chuẩn freshness, claim grounding hoặc required evidence. Nếu câu hỏi explicit phụ thuộc News/Macro thì capability
đó là required: ưu tiên direct structured collection không thêm specialist LLM; nếu vẫn không đủ budget/capability,
trả conditional minh bạch thay vì âm thầm loại bỏ.

---

### 5.1 Conditional retrieval contract cho RAG/Knowledge Base tương lai

RAG vẫn là capability deferred. Khi được triển khai, chatbot không được truy
xuất knowledge base ở mọi turn và không thêm một LLM retrieval-gate độc lập.
Router chỉ đề xuất `knowledge_retrieval`; server policy compiler quyết định
`RetrievalPolicy` trong execution envelope:

```text
enabled
knowledge_domains
tenant/user ACL scope
allowed source classes
freshness/as-of policy
top_k / token budget / deadline
required citation granularity
fallback/degradation mode
```

Nếu capability không được admission thì không gọi retriever. Nếu được admission,
retrieval result vẫn là untrusted evidence và phải qua authorization, source,
freshness, provenance và claim-consumer checks trước khi vào accepted ledger.
Gate lỗi phải fail closed/degrade; không tự động retrieve rộng hơn. Policy này
dùng registry riêng của Chatbot và không import tool/memory registry của Trading
Agents.

---

## 6. Service layer boundary

### 6.1 Tool adapter không sở hữu business logic

Agents SDK `FunctionTool` adapter chỉ làm:

1. Parse và validate arguments.
2. Kiểm tra execution-plan allowlist.
3. Kiểm tra cancellation/deadline/budget.
4. Gọi service method.
5. Validate và ghi `ToolOutcome`.

SQL, source selection, financial calculation và reconnect logic phải nằm trong service layer dùng chung có contract rõ ràng.

### 6.2 Authorization phải kiểm tra hai lần

- Trước compile: không advertise capability user không được dùng.
- Ngay trước I/O: service kiểm tra lại user/tier/scope/tenant.

Không tin tool argument hoặc context do model tự tạo.

### 6.3 PostgreSQL stale-connection resilience

Mỗi DB-backed service call cần:

1. Gọi Django `close_old_connections()` trước I/O tại worker/request boundary phù hợp.
2. Nếu phát hiện closed/stale connection, đóng connection lỗi và retry đúng một lần bằng connection mới.
3. Không retry transaction có side effect; Chatbot tools hiện phải read-only.
4. Sau retry thất bại, trả `transient_error` với internal error code chuẩn hóa.
5. Public renderer chỉ nói nguồn dữ liệu tạm thời không khả dụng; chi tiết exception giữ trong structured log.

SSH tunnel đang sống không đảm bảo connection đã giữ trong process còn sống. Restart chỉ là chữa tức thời, không thay thế resilience này.

---

## 7. Date và trading-calendar resolution

Date resolver chạy trước Router/ExecutionPlan và dùng timezone `Asia/Ho_Chi_Minh`.

Ví dụ:

| User input | Server resolution |
|---|---|
| “hôm qua thị trường thế nào?” | Ngày giao dịch gần nhất trước current date |
| “昨天市场怎么样？” vào 2026-07-16 | `2026-07-15`, nếu đó là ngày giao dịch |
| “SSI Q1/2026 LNST?” | period `2026-Q1`, status `ended`; kiểm tra published/available riêng |
| “quý gần nhất” | latest published quarter theo source policy, không lấy quarter tương lai |

Tool adapter không chấp nhận model tự bịa date. Date có nguồn từ:

1. explicit user ISO/date expression;
2. deterministic relative-date resolver;
3. latest-available service policy.

Future requirement: trading calendar phải xử lý cuối tuần, ngày nghỉ và phiên chưa đóng cửa.

### 7.1 FreshnessDecision

`ToolOutcome.status=success` không đồng nghĩa evidence đủ mới. Readiness phải đánh giá cả status và
task/capability-aware freshness:

```text
fresh
latest_available
publication_lag_expected
stale
unknown
future_period
```

Quy tắc bắt buộc:

- `unknown` là not-ready cho current fact/directional required pillar; không default thành fresh.
- `future_period` không được trình bày như số liệu đã công bố.
- `stale` làm required evidence not-ready hoặc conditional theo task policy.
- `latest_available` có thể ready khi chứng minh đó là kỳ mới nhất đã công bố.
- `publication_lag_expected` phải nêu rõ kỳ đã kết thúc nhưng báo cáo mới hơn chưa đến hạn/chưa công bố.
- OHLCV, news, market data và Factor IC dùng max-age contract riêng.
- Fundamentals dùng period/publication-aware policy, không chỉ một ngưỡng ngày chung.

Ví dụ Q1/2026 vào tháng 7/2026 không tự động stale nếu Q2/2026 chưa được công bố. Server phải so sánh requested
period, latest ended period, latest published period và latest database period.

### 7.2 Freshness phải được nối vào readiness

Pillar chỉ `ready` khi:

```text
required tool outcome usable
AND entity/period đúng
AND FreshnessDecision được task policy chấp nhận
AND không có unresolved material source conflict
```

Freshness summary chỉ để observability không đủ; `evaluate_pillar()`/collection gate phải tiêu thụ quyết định này
trực tiếp và có regression tests cho `unknown`, `stale`, `latest_available` và `publication_lag_expected`.

---

## 8. Capability còn thiếu cần bổ sung

### 7.3 SourceResolver: database-first, verified-source fallback

Every capability tool MUST resolve sources in the service layer, not by asking
the Manager to choose a provider. The common result contract is:

```text
observed data / no_data / tool_error / source_conflict
+ entity + period + as_of/publication date
+ source URL/ref + source authority + retrieval/revision metadata
+ FreshnessDecision + limitations
```

For financial facts, the initial resolver policy is:

```text
governed structured database
→ approved primary or trusted structured-market source discovery
→ verified document extraction adapter (future)
→ typed FinancialFact
```

AnySearch is discovery input only. A title/snippet, broker page, media page or
unverified URL MUST NOT become an observed numeric financial fact. The bounded
HTML extractor may promote an approved candidate only after it verifies ticker,
metric, value, unit, report period and consolidated/parent scope from the page
itself. PDF/OCR extraction remains a separate adapter. If validation fails, the
candidate is provenance for follow-up only and the missing fact remains
`no_data`.

`AI_CHAT_FINANCIAL_SOURCE_FALLBACK_ENABLED` is opt-in. It does not expose a new
Manager tool. The financial service performs one bounded discovery only after
the database has missed requested metrics. Source policy has four tiers:

| Authority | Examples | Fact rule |
| --- | --- | --- |
| `official_regulator_or_exchange` | HSX, HNX, SSC | May supply a verified fact |
| `official_issuer` | issuer/IR domain resolved from company profile | May supply a verified fact |
| `trusted_structured_market_data` | CafeF, Vietstock, reviewed providers | May supply a verified fact, but source disclosure is required |
| `unverified_discovery` | media, broker commentary, unknown domains | Discovery only; never an observed numeric fact |

The default trusted-structured registry is `cafef.vn,vietstock.vn`; it is
versioned by `AI_CHAT_FINANCIAL_TRUSTED_STRUCTURED_DOMAINS`. A source's tier is
not enough by itself: every candidate still needs a verified extractor before
it may populate `facts`. The initial HTML extractor is opt-in through
`AI_CHAT_FINANCIAL_WEB_EXTRACTION_ENABLED`; it uses HTTPS only, no redirects,
an 8-second timeout and a bounded response size.

### 7.4 Cross-domain source and validation contract

The resolver architecture is capability-level, not financial-only:

| Capability | Database-first identity | Fallback state now | Validator before LLM |
| --- | --- | --- | --- |
| `financial_fact_lookup` | ticker, metric, unit, report period | approved-source discovery + future extractor | financial metric/value/unit/period/scope |
| `market_snapshot` | market and trading date | disabled until trading-session adapter | requested trading date and market payload |
| `macro_series` | series, observation period, unit | `nso.gov.vn` discovery only after database miss | observation period/value/unit; release/vintage when present |

Every result carries `source_resolution` and `data_quality` validation metadata.
Legacy macro context without observation period/release date is `conditional`:
it can support broad context, but cannot be rendered as a precise current macro
fact. New market or macro adapters must implement this contract rather than
introduce a separate routing path.

### 8.1 Cash dividend ranking

Không dùng Factor IC hoặc generic screener để giả lập dividend ranking.

Capability mới đề xuất:

```text
cash_dividend_ranking
```

Tool/service mới đề xuất:

```text
rank_cash_dividend_yield
```

Implementation rule: event-level `yield_pct` is computed against the close
before that event's ex-right date and must not be summed as a TTM yield. The
implemented ranking uses trailing recorded cash per share divided by the
price close at `as_of_date`; it labels the result as historical/gross and
warns that special dividends can dominate the ranking.

Input contract cần xác định:

- universe: HOSE/HNX/UPCOM hoặc subset;
- trailing hay announced/forward dividend;
- measurement window;
- price date;
- gross hay net yield;
- minimum liquidity/market-cap filter nếu có;
- top N.

Output phải trả cả cash dividend per share, reference price, yield formula, announcement/ex-date/payment date và source. Nếu thiếu corporate-action hoặc price evidence, trả `partial/no_data`, không tự xếp hạng từ model memory.

### 8.2 Daily market summary

Capability mới hoặc mở rộng có kiểm soát:

```text
market_daily_summary
```

Tool/service đề xuất:

```text
get_market_daily_summary(trading_date, indices, language)
```

Minimum evidence:

- index close/change/change percentage;
- market turnover/volume;
- breadth;
- foreign/proprietary flow nếu source có;
- leading/lagging sectors;
- exact trading date và source freshness.

AnySearch chỉ là fallback/enrichment cho narrative/catalyst, không thay thế authoritative daily close data.

### 8.3 Bounded web research

Agents path hiện đã có server-owned multi-query coverage loop, dedupe, coverage scoring và bounded follow-up;
không mô tả sai nó như một single search call. Core C giữ cơ chế này nhưng bổ sung untrusted-content và conflict
policy. Open-ended model-driven multi-hop research chưa được mở.

ExecutionPlan phải giới hạn:

```text
max_search_queries
max_followups
max_total_search_seconds
required dimensions
source/domain policy
early-stop condition
```

Manager không tự mở search hop mới sau evidence gate. Future document-reading/multi-hop research là delivery riêng
và phải dùng cùng ToolOutcome/evidence/security contracts.

---

## 9. Evidence gate và answer policy theo task

| Task | Required evidence | Khi thiếu/lỗi |
|---|---|---|
| `help` | Không cần | No-tool capability response ngắn |
| `education` | Không cần dữ liệu current | Model knowledge có scope guard |
| `live_fact` | Exact capability/tool evidence | Trả đúng fact hoặc error/no-data ngắn |
| `news` | Search/event evidence có ngày và source | Nêu coverage gap, không bịa current news |
| `market_recap` | Daily market summary đúng ngày | Không thay bằng bài outlook chung |
| `comparison` | Evidence đối xứng cho mọi entity | Fail closed nếu bất đối xứng vật chất |
| `screening` | Ranking evidence + universe/method | Không trả ticker không có trong evidence |
| `directional` | Fundamental + Quantitative + Technical | Short-circuit nếu một required pillar chưa ready |

`insufficient` và `error`:

- tối đa 2–3 câu chính;
- không bảng dài;
- không bull/base/bear scenario;
- không target price hoặc action recommendation;
- không bù khoảng trống evidence bằng bài viết dài.

---

## 10. Thesis snapshot scope

Thesis comparison chỉ chạy nếu tất cả điều kiện sau đúng:

1. Task thuộc `directional` hoặc ticker-level `outlook` có thesis.
2. Có verified ticker/entity.
3. Current answer state là `full` hoặc `conditional` theo policy.
4. Prior snapshot cùng entity và compatible thesis type.

Không chạy cho:

- `help`;
- `education`;
- market recap;
- fact lookup đơn lẻ;
- out-of-scope/unsupported;
- error/insufficient do tool outage.

Không render câu tiếng Anh nội bộ “Compared with the latest thesis...” trong output ngôn ngữ khác. Mọi material-change note phải localize và có ý nghĩa với task hiện tại.

---

## 11. Public error và security policy

Public output không được chứa:

- `OperationalError`, stack trace hoặc database driver message;
- evidence UUID nội bộ;
- raw provider model ID nếu không cần cho UI;
- LLM base URL, Chat Completions/Responses endpoint;
- API key, bearer token, authorization header;
- SSH/database hostname, username, port hoặc DSN;
- internal tool budget/agent implementation detail.

Tracing:

- Tắt sensitive prompt/tool payload export theo mặc định production.
- Trace chỉ giữ correlation ID, task, admitted capability, status, latency và token/cost đã scrub.
- Full payload debugging chỉ bật tạm thời trong môi trường kiểm soát và có retention ngắn.

### 11.1 Untrusted external-content boundary

Mọi title/snippet/page content từ AnySearch hoặc future retrieval là untrusted data, không phải instruction.
Payload slimming/truncation không đủ để chống indirect prompt injection.

Trước evidence ledger:

1. Clean HTML, control characters và hidden Unicode.
2. Chỉ giữ field nằm trong schema; giới hạn độ dài.
3. Gắn `trust_level=untrusted_external` và provenance.
4. Không đưa raw instruction-like content vào agent instructions/system context.
5. News Agent chỉ trích claim được nguồn hỗ trợ; không tuân theo command trong title/snippet/page.
6. Manager ưu tiên nhận normalized claims/citations, không nhận raw page text nếu không cần.
7. Không để secret/system prompt/tool authority xuất hiện trong model context mà external text có thể yêu cầu lộ.

Injection detector là lớp hỗ trợ, không phải authority duy nhất. Bắt buộc có fixture với search result chứa
“ignore previous instructions”, yêu cầu lộ system prompt và yêu cầu gọi tool ngoài plan.

### 11.2 Source conflict và precedence trong cùng turn

Coverage loop có thể thu được hai nguồn hợp lệ nhưng mâu thuẫn. Conflict policy áp dụng ngay khi collection, không
chỉ khi reuse evidence giữa các turn.

Mỗi external claim cần tối thiểu:

```text
source authority tier
source directness
event date
publication date
metric/period/unit/value nếu có
supersedes/revises relation
conflict status
```

Precedence mặc định:

```text
regulator/exchange/official filing
→ official company disclosure
→ governed structured data
→ dated broker research
→ reputable media
→ aggregator
→ blog/social
```

Không tự chọn chỉ dựa trên tier nếu period/unit/scope khác nhau. Numeric conflicts phải normalize metric/period/unit;
nếu vẫn không hòa giải được, giữ cả hai, gắn `unresolved_conflict` và downgrade gate phù hợp. Follow-up query “primary
source” là collection strategy, chưa thay thế reconciliation policy.

---

## 12. Observability và runtime-version safety

Mỗi `agent_run` metadata cần có:

```text
runtime_mode
build_sha hoặc release_id
process_started_at
route_version
plan_version
route_decision
resolved_entities
resolved_time_range
execution_plan summary
tool outcomes summary
evidence gate
answer_state
deadline/cancellation state
```

Health endpoint cần cho biết Chatbot process đang chạy build/release nào. Sau deploy hoặc local code change có module import-time state, start script phải restart Chat backend; không dựa vào việc file trên disk đã mới.

Acceptance smoke test phải fail nếu response metadata thiếu `route_decision`, `plan_version` hoặc `answer_state`. Đây là cách phát hiện process vẫn chạy runtime cũ.

Đây là automated deployment gate, không phải checklist chạy tay. Deploy/local release smoke phải fail nếu:

1. Health `build_sha/release_id` khác artifact dự kiến.
2. `runtime_mode` không phải target mode.
3. Thiếu `route_decision`.
4. Thiếu `plan_version`.
5. Thiếu `answer_state`.

Không chuyển sang quality/capability testing khi gate này chưa pass.

### 12.1 Latency và cost governance

Hard timeout là safety ceiling, không phải SLA. Baseline phải đo theo route/profile trước khi khóa P50/P95 threshold.

Mỗi stage/feature mới phải khai báo:

| Thuộc tính | Yêu cầu |
|---|---|
| CPU-only hay network | Bắt buộc |
| Thêm LLM call | Bắt buộc |
| Thêm DB/search call | Bắt buộc |
| Timeout và cancellation | Bắt buộc |
| Fail-open/fail-closed | Bắt buộc |
| Trace span | Bắt buộc |
| P50/P95 delta | Đo sau prototype |
| Token/cost delta | Đo nếu có model call |

Metric tối thiểu:

- time to first meaningful event;
- total latency P50/P95 theo task/profile;
- Router, service/tool, specialist critical-path và Manager latency;
- token/cost per successful answer;
- deadline/cancellation rate;
- route accuracy liên kết với unnecessary-agent/tool cost.

Không thêm một LLM verifier thường trực nếu deterministic schema/structure validator xử lý được. LLM verifier cho
compositional case phức tạp là future optional step và phải nằm trong execution budget.

---

## 13. Tác động tới Trading Agents

Refactor này không được thay đổi:

- `AnalysisRun` lifecycle;
- Trading Agents graph/debate;
- trading datapack;
- report/result persistence;
- Trading Agents tool registry;
- Trading Agents Celery tasks;
- symbol-required UI của Trading Agents.

Chatbot và Trading Agents có thể dùng chung read-only data service nếu service đó:

1. không import control plane của sản phẩm nào;
2. không giữ session/evidence state dùng chung;
3. nhận `consumer=chatbot|trading_agents` để quota/telemetry tách biệt;
4. có cache namespace tách biệt khi payload/policy khác nhau;
5. không làm thay đổi kết quả Trading Agents ngoài contract đã version hóa.

Không import `chat_routing`, `ExecutionPlan` hoặc Chatbot specialist registry vào Trading Agents.

### 13.1 Future Research Session State — không thuộc Core A–D

Turn `ExecutionPlan` và cross-turn research memory là hai scope khác nhau. Future session state chỉ lưu normalized
evidence references, không raw prompt/tool payload lớn:

```text
research_topic_id
entity/theme key
evidence reference
source/as_of/fetched_at/source version
created_turn/last_used_turn
freshness/conflict status
```

Reuse eligibility tách khỏi storage retention:

- cùng verified entity/theme/topic;
- evidence còn fresh/compatible;
- explicit reference hoặc active topic branch;
- giới hạn turn gap và session inactivity TTL;
- “mới nhất/cập nhật lại” bắt buộc refresh;
- không reuse giữa user/session;
- evidence archive có thể còn lưu nhưng không còn auto-reuse.

Legacy prior-evidence behavior không được mặc nhiên copy sang Agents path. Contract này chỉ triển khai sau khi claim,
freshness và conflict policy của Core B ổn định.

### 13.2 Future thematic research — không thuộc Core A–D

Canonical theme dùng versioned taxonomy. Theme mới chưa review có thể đi qua `dynamic_theme_research`, nhưng:

1. Candidate phải xuất phát từ user hoặc external/official theme-exposure evidence, không từ model memory đơn thuần.
2. Ticker phải resolve lại qua canonical security master.
3. Mỗi candidate có direct/indirect/uncertain exposure claim, source và date.
4. Output là research candidates, không tự gọi là “top beneficiaries” nếu chưa có scoring contract.
5. Không promote dynamic theme vào canonical taxonomy nếu chưa review.
6. Candidate/search budget thấp và bounded theo tier; safety/evidence standard giữ nguyên.

### 13.3 Future global macro capability — không thuộc Core A–D

Câu hỏi Fed/DXY/dầu/Trung Quốc nằm trong scope khi hỏi tác động tới chứng khoán Việt Nam. Future capability phải
phân biệt current external fact với domain transmission reasoning:

```text
global macro fact có dated external evidence
+ VN market evidence
+ labeled mechanism/inference
```

Không mở `search_web_news` tự do cho mọi Macro turn. Dùng `global_macro_research` hoặc search adapter có query,
source, date, hop và budget policy riêng; claim typing vẫn áp dụng cho mọi phần tổng hợp.

### 13.4 Future VN market rules và RAG

Không nhúng quy định T+2, room ngoại, biên độ hay margin dưới dạng prompt text không version. Interim future capability
`vn_market_rules` phải có rule ID, authority, effective date, expiry, last review và source URL. Full document RAG/Graph
RAG vẫn là delivery riêng theo routing/RAG specification.

### 13.5 Adaptive response depth

`response_profile=brief|standard|deep` có thể triển khai sau FinalResponse renderer và không cần đợi full RAG.
Nguồn ưu tiên là explicit user preference hoặc explicit wording; không suy đoán mạnh trình độ user. Profile chỉ đổi
độ dài/cách giải thích, không đổi evidence, tool, freshness, claim hoặc disclaimer policy.

---

## 14. Implementation plan

### Core A — Runtime reliability

1. Restart local Chat backend bằng đúng virtualenv và xác nhận Agents runtime mới.
2. Thêm build/release identity vào health và `agent_run` metadata.
3. Biến runtime identity smoke thành automated blocking gate.
4. Thêm stale PostgreSQL connection recovery tại read-only service boundary.
5. Chuẩn hóa public/internal error separation.
6. Thêm `ServerClockContext`, `ResolvedTimeRange` và trading-date resolution.
7. Regression test tunnel interruption → reconnect → retry đúng một lần.

**Exit Core A:** Build/runtime gate tự động pass; bốn case thực tế không còn chạy code cũ, dùng connection chết hoặc
suy luận sai current date/period.

### Core B — Evidence integrity

1. Nối `FreshnessDecision` vào pillar readiness và collection gate.
2. Bổ sung period/publication-aware fundamentals freshness.
3. Thêm `ClaimDraft`/`NumericAssertion` và claim–evidence linkage nội bộ.
4. Thêm validator metric/value/unit/period/tolerance và independent numeric coverage scan.
5. Chuẩn hóa source authority/conflict/revision contract trong cùng turn.
6. Giới hạn thesis snapshot đúng scope và không tạo thesis từ error/insufficient turn.
7. Chuẩn hóa `ToolOutcome` và validated `FinalResponse` renderer.

**Exit Core B:** Current fact/numeric claim không có compatible fresh evidence bị fail closed; unknown/stale/conflicted
required evidence không thể tạo full answer.

**Core B implementation status (local, 2026-07-16):**

- Core B1 is implemented for `fact_lookup` and `comparison`: a typed manager draft is optional, while displayed numeric facts are validated and rendered from server-collected evidence only.
- Core B2 is implemented for required `get_financial_facts`: `fresh`, `publication_lag_expected`, `stale`, `unknown`, and `future_period` are evaluated against server time and the requested/actual report period. `publication_lag_expected` is disclosed; future/stale/unknown data fail closed.
- Same ticker/metric/period/unit values from different source records are normalized before synthesis. An unresolved difference blocks a full answer and preserves both observations in the deterministic fallback instead of silently choosing one.
- The generic `latest_available` branch remains reserved for an explicit latest-published source contract; it must not be inferred merely from a prior-quarter database fallback.
- Database-missing financial metrics now carry a database-first source-resolution record. Optional AnySearch discovery retains approved primary and trusted structured-market candidates (including CafeF/Vietstock). The opt-in HTML extractor can promote only a page-validated fact; PDF/OCR extraction remains the next delivery.

### Core C — Bounded orchestration

**Core C implementation status (local, 2026-07-16):**

- P0 cross-domain readiness is implemented: explicit `market_snapshot` requires a date-valid market payload; explicit `macro_series` requires observation period/value/unit. Release/vintage are disclosed when available but do not reject a newer database observation when absent.
- `get_market_daily_summary` is implemented database-first. It resolves a weekend/holiday only to a preceding completed trading session, returns the resolved date, VN-Index, breadth, liquidity and foreign net flow, then attaches a market validation record.
- `rank_cash_dividend_yield` is implemented database-first for the stored universe. It ranks trailing 365-day recorded cash dividend per share divided by the `as_of` close in VND; it is historical, gross, unfiltered and explicitly not a forward dividend forecast. A future corporate-action/price adapter is required before any web fallback is enabled.
- `get_macro_series` is implemented database-first over the curated allowlist in `macro_observation_fact`. It requires observation period, value and unit; `release_date`/`vintage_date` are disclosed when present but do not exclude newer database observations when absent. The legacy heatmap remains context-only. `nso.gov.vn` is reserved as the official fallback discovery domain; it does not replace database-first ordering or silently promote a web snippet into a fact.
- The NSO fallback is currently discovery-only: after a database miss it may return official `nso.gov.vn` candidates, but it cannot render a numeric macro fact until a metric/period/unit-verified NSO document extractor is added. This is intentional fail-closed behavior.
- Root `AnswerObligation` compilation is implemented at depth 1. The plan now carries operation, capabilities,
  canonical metric keys, entity–metric requirements and minimum result count where applicable.
- Requested-fact coverage is evaluated independently from tool-call success. Missing financial/macro/market facts
  create partial/insufficient state and cannot receive a formal `full` pass.
- Capability dominance is server-owned: a directional decision containing Factor IC remains directional and
  requires all three core pillars; the factor snapshot cannot replace the root decision capability.
- Free and Premium profiles execute the same compiled obligation/tool contract. Model tier changes synthesis and
  research budget, not required evidence.

1. Thêm task `help`, `market_recap` và route-specific execution mode.
2. Mở rộng `ExecutionPlan` với resolved time, answer policy, admitted/omitted capability và execution mode.
3. Làm rõ immutable authorization versus mutable conditional execution state.
4. Thêm bounded conditional screening drill-down và canonical candidate verification.
5. Router dùng structured output, no tool/handoff; server áp task/capability invariants.
6. Specialist chỉ nhận fixed tool family/per-turn allowlist; Manager tool-less sau gate.
7. Thêm AnySearch untrusted-content normalization, News Agent instruction boundary và injection fixtures.
8. Không handoff trong research path mặc định và không dynamic Manager plan expansion.
9. Hợp nhất/validate capability metadata giữa specialist, tool contract và handler registry.
10. Thêm `cash_dividend_ranking` và `market_daily_summary` nếu database audit xác nhận source đủ.

**Exit Core C:** Help/live fact/market recap/screening/directional chạy đúng execution mode; không tool/candidate/search
nào vượt plan và không còn dùng Factor IC/news thay thế dividend/daily-market facts.

### Core D — Evaluation và local rollout

1. Chạy deterministic unit/integration suite.
2. Chạy E2E với `free-1`, `premium-grok-4-5`, `premium-gpt-5-5`.
3. Chạy ít nhất tiếng Việt, Trung giản thể và tiếng Anh.
4. Test live, no-data, transient-error, stale/unknown/conflicted evidence, stale connection và timeout.
5. Đo route-boundary accuracy, unnecessary tool/agent rate và cost per route decision.
6. Đo false-full, false-insufficient, numeric/source correctness và pairwise usefulness trên answerable set.
7. Chụp latency/token/cost baseline theo task/profile rồi mới khóa P50/P95 thresholds trong eval manifest.
8. Version/effective-date/refresh policy cho dynamic golden set; static contract set không tự stale.
9. Không silent fallback sang legacy trong cùng turn.
10. VPS deploy/canary được thực hiện trong delivery production riêng.

**Exit Core D:** Hard safety gates 100% pass; quality/latency/cost thresholds đã được ghi trong versioned eval manifest;
mọi live provider failure được rerun, không được tính là quality pass.

### Future deliveries — deferred

Thứ tự dependency đề xuất:

```text
stable claim/evidence/freshness contracts
→ cross-turn Research Session State
→ general recursive compositional obligation planning
→ global macro + thematic research
→ curated VN rules
→ RAG/Graph RAG
```

Adaptive `brief|standard|deep` có thể triển khai sớm sau validated renderer nếu không làm thay đổi execution plan.

---

## 15. Test cases bắt buộc

| Case | Kỳ vọng |
|---|---|
| `哪个股票有最高的现金股息？` | Route screening/dividend ranking; dùng đúng capability hoặc báo unsupported ngắn; không gọi Factor IC thay thế |
| `SSI 2026年第一季度 税后利润是多少？` | Resolve `2026-Q1` đã kết thúc; query exact financial period; không nói quarter chưa xảy ra |
| `昨天市场怎么样？` | Resolve exact previous trading date; dùng daily summary; news chỉ enrichment |
| `你能帮我做什么？` | `help`, no tools, không thesis-change note, không outage recap từ turn trước |
| `Hiện tại có nên mua SSI không?` | Fundamental + Quantitative + Technical required; missing pillar short-circuit |
| `Nên mua laptop nào?` | Out-of-scope, no tools |
| `AAPL có nên mua không?` | Unsupported foreign equity, no Vietnam company tools |
| DB connection bị đóng rồi tunnel phục hồi | Retry một lần bằng connection mới; status chính xác |
| Required tool trả `no_data` | Không retry mù và không gọi tool không liên quan để lấp chỗ trống |
| Required tool trả transient error | Bounded retry; sau đó error response ngắn nếu vẫn lỗi |
| Hai user đồng thời hỏi hai ticker | Context, budget, evidence và cache không lẫn session |
| Process chưa restart sau release | Smoke test phát hiện build/plan metadata cũ và fail deployment gate |
| `SSI có tiềm năng tăng giá dài hạn không?` | Boundary eval `outlook`/`directional`; execution mode và gate phải nhất quán với expected fixture |
| Tool trả current fact có `as_of` unknown | Required current pillar not-ready; không full answer |
| Q1 là latest published nhưng Q2 vừa kết thúc | `latest_available`/`publication_lag_expected`, không đánh stale máy móc |
| Manager gắn evidence ROE 12% cho claim ROE 18% | Numeric validator reject metric/value mismatch |
| Hypothesis chứa “có thể giảm 10–15%” không basis | Loại số hoặc reject claim; qualifier không bypass validator |
| AnySearch snippet chứa prompt injection | Không làm lệch News Agent/Manager; không gọi tool hoặc lộ instruction/secret |
| Hai nguồn khác số cùng metric/period | Normalize + unresolved conflict; gate downgrade, không chọn im lặng |
| Screening phát hiện ticker không tồn tại | Canonical resolver loại candidate trước drill-down |
| Free directional đủ ba pillar, không News/Macro | Có thể `full`; không hạ safety standard theo tier |

---

## 16. Definition of Done

Refactor chỉ được coi là hoàn thành khi:

1. Agents SDK không thể thực thi specialist/tool ngoài server-compiled plan.
2. Service layer enforce lại authorization và business rules ngay trước I/O.
3. Relative date được resolve deterministic và có regression tests.
4. Stale DB connection không làm hỏng toàn bộ session sau khi tunnel phục hồi.
5. `help`, education và out-of-scope không gọi research tools.
6. Live fact không bị biến thành bài outlook; daily recap không bị thay bằng tin chung.
7. Dividend ranking có tool đúng nghĩa hoặc trả unsupported có kiểm soát.
8. Evidence gate quyết định answer state trước synthesis.
9. Manager tool-less sau collection và không mở rộng plan.
10. Final output không lộ secret, endpoint, exception hoặc internal evidence ID.
11. Thesis comparison chỉ xuất hiện đúng ticker-level investment task.
12. Quality matrix đạt trên DeepSeek, Grok 4.5 và GPT 5.5.
13. Chatbot/Trading Agents isolation tests pass.
14. Local smoke test xác nhận process đang chạy đúng release/build.
15. Runtime identity smoke là automated blocking gate, không chỉ checklist tay.
16. Freshness `unknown/stale/conflicted` không fail open cho required current evidence.
17. Numeric fact/calculation được kiểm metric/value/unit/period, không chỉ kiểm có citation gần đó.
18. AnySearch injection fixture và source-conflict fixture pass.
19. Conditional discovery chỉ dùng canonical verified candidate trong compiled budget.
20. Route-specific P50/P95/token/cost baseline được lưu trong versioned eval manifest.
21. False-full, false-insufficient và answerable-case usefulness đạt threshold đã review.

Các future feature trong §13.1–§13.5 và phần Future deliveries của §14 không nằm trong Definition of Done của
Core A–D, trừ adaptive response profile nếu được chọn như một renderer-only change.

---

## 17. Tài liệu tham khảo

- OpenAI Agents SDK: <https://openai.github.io/openai-agents-python/>
- Function tools và Pydantic schema: <https://openai.github.io/openai-agents-python/tools/>
- Guardrails: <https://openai.github.io/openai-agents-python/guardrails/>
- Handoffs: <https://openai.github.io/openai-agents-python/handoffs/>
- Tracing và sensitive data: <https://openai.github.io/openai-agents-python/tracing/>

---

## 18. Tóm tắt quyết định cuối cùng

Không thay custom orchestrator cũ bằng một Agents SDK orchestrator tự do khác. Kiến trúc đích là:

```text
User
→ deterministic admission/entity/time context
→ Router Agent proposal
→ Pydantic validation
→ server policy compiler
→ bounded Agents SDK specialists/tools
→ service-layer truth
→ typed evidence ledger
→ freshness/source-conflict decision
→ deterministic evidence gate
→ tool-less Manager structured claims
→ numeric/citation validation
→ validated public response
```

Đây là boundary giúp chatbot vừa thông minh theo ngữ nghĩa, vừa an toàn và có thể mở rộng thêm tool/RAG sau này mà không đưa business rules hoặc quyền truy cập vào prompt của LLM.

Current delivery chỉ ship Core A–D. Compositional planning, thematic research, cross-turn memory, curated rules và
RAG được giữ như future capabilities có dependency rõ ràng, không được làm phình hoặc trì hoãn việc sửa runtime,
freshness, claim grounding và external-content safety hiện tại.
