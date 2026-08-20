# AI Chat — kiến trúc quy mô lớn, đa chức năng

> **RESEARCH RECORD:** target package, capability ladder and delivery decisions now live in [`BIG_REFACTOR.md`](./BIG_REFACTOR.md) v1.1.

**Trạng thái:** Architecture research record; normative decisions đã được chốt tại [`AI_CHAT_PRODUCTION_DECISION_AND_TRUST_SPEC.md`](./AI_CHAT_PRODUCTION_DECISION_AND_TRUST_SPEC.md)<br>
**Cập nhật:** 2026-07-16  
**Phạm vi:** AI Chat cho chứng khoán Việt Nam. Không mở rộng phạm vi sang Trading Agents; hai sản phẩm tiếp tục tách độc lập.

> Tài liệu này lưu research ban đầu. Khi có khác biệt về trust model, decision ownership, failure semantics, acceptance criteria hoặc phạm vi triển khai/deferred, spec production mới được ưu tiên.

## 1. Kết luận điều hành

Vấn đề chất lượng hiện tại không chủ yếu đến từ model, OpenAI Agents SDK, hay việc dùng Chat Completions. Nguyên nhân gốc là luồng điều phối đang lấy *specialist/tool* làm đơn vị trung tâm, trong khi sản phẩm cần lấy *nghĩa vụ trả lời của người dùng* (answer obligation) làm đơn vị trung tâm.

Vì vậy, hệ thống có thể gọi tool thành công nhưng vẫn không trả lời đủ một câu hỏi nhiều phần; hoặc có dữ liệu nhưng cuối cùng để Manager sinh ra JSON/bài viết không đúng định dạng. Việc thêm specialist hay prompt lúc này chỉ làm tăng chi phí, độ trễ và thêm điểm lỗi.

Kiến trúc đích là:

```text
User + identity + entitlements
  -> route proposal (LLM nhỏ / deterministic rules)
  -> AnswerObligation[] + server-validated QueryPlan
  -> domain services / typed tools / optional retrieval
  -> evidence ledger theo từng obligation
  -> completeness + freshness + conflict + policy gate
  -> deterministic renderer OR tool-less synthesis manager
  -> typed FinalResponse + citations + SSE + durable audit trace
```

`AnswerObligation` là hợp đồng: hệ thống biết chính xác phần nào người dùng yêu cầu, dữ liệu nào bắt buộc, dữ liệu nào thiếu, và câu trả lời cuối được phép khẳng định ở mức nào.

## 2. Các vấn đề đã quan sát trong codebase hiện tại

### P0 — đúng đắn và chất lượng câu trả lời

1. **Route chỉ biểu diễn một task/capability, không biểu diễn đầy đủ các phần của câu hỏi.** `ResearchPlan.question_id` chưa được gắn nhất quán vào execution context. Không thể chứng minh mọi metric, kỳ báo cáo, mã cổ phiếu hoặc chuỗi macro trong câu hỏi đã được trả lời.
2. **Compiler chọn specialist trước, rồi mới chọn một default tool.** Một câu hỏi đa domain (ví dụ SSI + so sánh ngành + vĩ mô) dễ bị co thành một tool hoặc một nhánh `if/else`.
3. **“Kỳ gần nhất” bị suy diễn bằng quý lịch hiện tại thay vì quý đã công bố.** Ngày 16/07/2026 có thể bị yêu cầu Q3/2026, sau đó future-period gate tự chặn kết quả; đây là lỗi semantics chứ không phải dữ liệu không có.
4. **Tool thành công không đồng nghĩa trả lời đầy đủ.** Financial/macro tool hiện có thể trả `SUCCESS` khi chỉ có một phần dữ liệu trả về, dù một số metric/series/đối tượng bắt buộc bị thiếu.
5. **Final response boundary không đồng nhất.** Chỉ một số tool có renderer xác định; dữ liệu từ tool khác có thể đi qua Manager và thành JSON thô hoặc văn bản không đúng UX.
6. **Evidence gate thiên về pillar/specialist.** Gate tốt cho khuyến nghị directional, nhưng không thay thế kiểm tra completeness theo từng fact, comparison, screener, market recap hoặc news request.

### P1 — độ tin cậy, độ trễ, chi phí

1. Pre-collection, specialist summarizer và Manager đều có thể gọi tool: ba lớp trùng trách nhiệm, khó biết tool nào là nguồn quyết định và retry ở đâu.
2. AnySearch premium chạy nhiều query tuần tự, có thể hết thời gian trước bước tổng hợp.
3. Tool-budget cấu hình và budget thực tế trong runtime chưa cùng một nguồn chân lý; một counter không được tăng.
4. Verifier có nhánh fail-open; không chấp nhận được cho số liệu hoặc kết luận đầu tư có điều kiện.
5. Thesis snapshot/scenario đang áp dụng quá rộng, kể cả khi không phải câu hỏi outlook cùng ticker; lịch sử ticker rỗng có thể khớp sai.
6. Đường legacy vẫn được gọi cho một số hard-refuse trong agents mode, làm metadata và hành vi khó dự đoán.
7. Bộ evaluation đang chấm route/tool/safety tốt hơn là chấm *đủ nghĩa vụ trả lời* và *tính chính xác số liệu*. Vì thế test pass không phản ánh trải nghiệm thực tế.
8. Các pool concurrency LLM production đang bằng 0 trong local settings. Đây là lỗi vận hành độc lập với kiến trúc trả lời nhưng chặn khả năng chạy đồng thời.

### Phân tách sản phẩm

AI Chat và Trading Agents đã tách ở ranh giới domain: không có `AnalysisRun`/FK của Trading Agents trong chatbot. Các thành phần dùng chung hợp lý là model profile, provider/capacity và AnySearch; không chia sẻ session, task runtime, evidence ledger hay output contract.

## 3. Mô hình kiến trúc tham chiếu cho chatbot lớn

### 3.1 Lớp giao tiếp và session

- Web/mobile/API chỉ gửi message, identity, locale, entitlement và idempotency key.
- Session memory là dữ liệu tối thiểu có thời hạn; không coi toàn bộ transcript là nguồn chân lý.
- Mọi request có `request_id`, `conversation_id`, `user_id`, model profile, deadline và quota budget.
- SSE/WebSocket chỉ là transport. Trạng thái workflow và audit trace phải được lưu bền ngoài process để có thể resume, debug và đánh giá.

### 3.2 Lớp control plane: route và plan

Route classifier chỉ trả lời: phạm vi VN equity có hợp lệ không, loại câu hỏi là gì, có cần ticker/period/clarification không, và capability nào có thể cần. Nó **không** được tự quyết định số liệu hay kết luận.

Sau route là planner có output Pydantic/JSON schema đã validate ở server:

```text
AnswerObligation
  id
  kind: fact | comparison | explanation | screening | market_recap | news | outlook
  entities: ticker/index/sector
  metric_codes / series_codes / filters
  period_policy: exact | latest_published | latest_market | range
  required_capabilities
  completion_rule: all | at_least_one | optional
  source_policy
  renderer
```

Server kiểm soát whitelist metric, source, quyền và deadline; LLM chỉ đề xuất plan, không được tạo SQL, URL tùy ý hoặc vượt policy. Các nghĩa vụ độc lập được chạy song song; các nghĩa vụ phụ thuộc chạy theo DAG.

### 3.3 Lớp execution/data plane

Mỗi domain có **service contract** ổn định, không tạo một tool/agent cho từng metric:

- `financial_facts`: metric registry, company, period policy, published-date-aware lookup.
- `market_data`: index/session/price/OHLCV/money flow.
- `quant`: Factor IC, rank, factor metadata; tuyệt đối không diễn dịch rank thành expected return.
- `macro`: series registry, frequency, observation date, source.
- `screener`: filter contract, universe, as-of date, result cardinality.
- `news_retrieval`: AnySearch query family, source tier, freshness, deduplication and citations.
- tương lai `knowledge_retrieval`: RAG/Graph RAG sau một interface retrieval tương tự, không xâm nhập Trading Agents.

Mỗi tool trả về typed envelope thay vì text tự do:

```text
ToolOutcome
  status: success | partial | no_data | retryable_error | fatal_error
  requested: ...
  returned: ...
  missing: ...
  source/citations
  as_of/published_at
  freshness
  retry_hint
  latency_ms/token_cost
```

`partial` là trạng thái bậc một. Nó không được ngụy trang thành `success`.

### 3.4 Evidence, policy và finalization plane

Evidence ledger gắn `obligation_id`, nguồn, timestamp, provenance, tool status và claim type. Sau execution, một deterministic policy engine xác định:

- obligation nào complete/partial/missing;
- có conflict hoặc stale/future period không;
- claim nào được phép là fact, inference, scenario hoặc phải từ chối;
- có cần retry/fallback/clarification hay không.

Chỉ sau gate mới chọn một trong hai đường:

1. **Deterministic renderer**: fact, bảng so sánh, screener, market recap có dữ liệu cấu trúc. Không gọi Manager nếu không cần diễn giải.
2. **Tool-less manager/synthesizer**: news, outlook, directional hoặc câu hỏi cần lập luận. Manager chỉ nhìn evidence bundle đã kiểm soát, không có tool để gọi lại. Output phải qua `FinalResponse` Pydantic schema và validator/citation verifier.

Điều này loại bỏ JSON thô và chấm dứt tình trạng Manager vô tình điều phối lần hai.

### 3.5 Multi-agent: dùng có chọn lọc

Mặc định phù hợp nhất cho AI Chat hiện tại là **single domain agent with typed tools**, cộng deterministic fast paths. Multi-agent chỉ dành cho:

- câu hỏi directional/outlook thật sự cần nhiều góc nhìn độc lập (fundamental + quant + technical; macro/news tùy policy);
- luồng có ranh giới quyền/ownership tách biệt;
- tác vụ nghiên cứu dài cần parallelism hoặc handoff có kiểm soát.

Khi dùng, supervisor chỉ lập kế hoạch và tổng hợp evidence; specialist thực thi một scope hẹp; mỗi handoff có input/output schema, deadline và failure semantics. Không dùng Manager gọi lại specialist sau pre-collection.

## 4. Patterns theo loại câu hỏi

| Loại request | Đường thực thi | Output contract |
|---|---|---|
| Khái niệm/giáo dục | direct model, VN-equity scope guard | câu trả lời ngắn, không tool nếu không cần fact thời điểm hiện tại |
| Một hoặc vài số liệu | financial fast path | facts + kỳ công bố + nguồn + missing metrics |
| So sánh nhiều doanh nghiệp | obligations song song + deterministic comparison | bảng chuẩn hóa period/as-of; nêu ô thiếu |
| “Hôm qua thị trường thế nào?” | market recap fast path | ngày giao dịch chính xác, index, thanh khoản, breadth/money-flow nếu có |
| Screener/cổ tức cao nhất | screener contract + completeness gate | universe, as-of, filter, top-N; không nói “cao nhất” nếu universe không đầy đủ |
| News / ngành / policy | retrieve -> dedup/rerank -> grounded synthesis | citations, freshness, tách fact và inference |
| Có nên mua / outlook | obligation DAG + selected specialists + directional gate | short watchlist khi pillar bắt buộc thiếu; chỉ có full thesis khi evidence complete |

## 5. Reliability, governance và vận hành

- Retries phân biệt `retryable_error` với `no_data`; exponential backoff, circuit breaker và deadline chung của request.
- Tool calls có per-tool quota, concurrency pool, timeout, idempotency và backpressure; tool và specialist budget dùng một source of truth.
- Identity/entitlement truyền đến mọi service; retrieval có security trimming. Không tin vào filter do LLM tự sinh.
- Source policy theo domain: database là primary cho dữ liệu structured nội bộ; AnySearch/nguồn uy tín là fallback hoặc evidence news. Mọi dữ liệu web có provenance và freshness.
- Trace per request: route, plan version, obligation outcomes, tool calls, citations, model/tokens/cost/latency, gate decision, final-response validation. API key/URL không xuất hiện trong client, trace hoặc tool result.
- Dead-letter/async job dành cho research dài; interactive request phải có deadline và graceful partial response minh bạch.

## 6. Evaluation và release gates

Mỗi test case phải khai báo expected `AnswerObligation[]`, expected sources/tools, fact assertions và rubric UX. Không chỉ chấm “tool đã được gọi”.

Các metric release tối thiểu:

- obligation coverage: yêu cầu bắt buộc được trả lời hoặc được báo thiếu minh bạch;
- numeric exactness và period correctness;
- citation/provenance coverage;
- false-claim rate, gate-bypass rate, tool error transparency;
- p50/p95 latency, timeout/retry rate, tokens/cost theo route và model;
- human usefulness score theo 3 cấp nhà đầu tư;
- regression suite cho route, fast path, partial data, future periods, multilingual input và concurrent users.

## 7. Lộ trình đề nghị

### Phase 0 — sửa correctness trước (P0)

1. Thêm Pydantic `AnswerObligation`, `QueryPlan`, `ToolOutcome`, `FinalResponse`; persist plan/outcomes trong `agent_run` metadata.
2. Thay compiler specialist-first bằng obligation-first; gắn `obligation_id` vào evidence.
3. Sửa semantics `latest_published`: tách `as_of_date`, period người dùng yêu cầu và báo cáo đã công bố.
4. Thay `SUCCESS` mơ hồ bằng `success/partial/no_data/error` và enforce completion rule.
5. Đưa toàn bộ fact/comparison/screener/market recap qua renderer xác định; Manager tool-less cho synthesis.
6. Tách gate theo task/obligation; directional gate không chạy cho simple fact.

### Phase 1 — tối ưu vận hành và trải nghiệm

1. Gộp ownership execution: scheduler là nơi duy nhất gọi/retry tool; Manager không điều phối tool.
2. Fast paths cho financial facts, market recap, screener, comparison.
3. AnySearch: initial queries bounded-parallel, adaptive follow-up, deadline reserve cho synthesis; source tier/dedup/citation.
4. Scope thesis/scenario chỉ cho same-ticker directional/outlook.
5. Đưa verifier về fail-closed cho numeric/high-stakes claim; graceful fallback có lý do.
6. Thiết lập pool concurrency production khác 0 và stress test multi-user.

### Phase 2 — mở rộng có kiểm soát

1. Tool catalog/registry phiên bản hóa; mỗi domain service có schema và contract test.
2. RAG/knowledge base ở chatbot bằng `knowledge_retrieval` capability sau khi ingestion, ACL, evaluation và citation contract sẵn sàng.
3. Chỉ thêm specialist khi benchmark cho thấy single-agent + typed tools không đạt; benchmark phải chứng minh cải thiện chất lượng cao hơn chi phí/latency.
4. Background research jobs và notification cho tác vụ dài, không kéo dài synchronous chat vô hạn.

## 8. Nguồn tham khảo kiến trúc

- Microsoft, *AI Agent Orchestration Patterns*: https://learn.microsoft.com/en-us/azure/architecture/ai-ml/guide/ai-agent-design-patterns
- Microsoft, *Develop an Agentic RAG Solution*: https://learn.microsoft.com/en-us/azure/architecture/ai-ml/guide/rag/rag-agentic
- Microsoft, *Design a Secure Multitenant RAG Inferencing Solution*: https://learn.microsoft.com/en-us/azure/architecture/ai-ml/guide/secure-multitenant-rag
- Google Cloud, *Orchestrate access to disparate enterprise systems*: https://docs.cloud.google.com/architecture/agenticai-orchestrate-access-disparate-systems

## 9. Non-goals

- Không ghép AI Chat vào `AnalysisRun` hoặc runtime của Trading Agents.
- Không để LLM truy vấn SQL tùy ý, tự đặt API URL, hoặc tự vượt entitlement/source policy.
- Không biến mọi metric thành một tool/agent riêng.
- Không mặc định multi-agent cho mọi câu hỏi; complexity phải chứng minh bằng benchmark.
