# BIG REFACTOR

> R4 amendment, 13/10/2026: the user-approved [Complex Chat plan](refactor/R4_COMPLEX_CHAT_PLAN_20261013.md) replaces the R4 standalone-report product direction. R4 answers complex questions inside one `ChatTurn`, uses R1–R3 source ports when needed, and has at most one composition call. Its [implementation contract](refactor/R4_COMPLEX_CHAT_CONTRACT.md) governs the new default-off branch. Existing current-news, directional, release and real-provider gates remain separate; mock tests do not grant production acceptance.

> Kế hoạch chuẩn bị cho việc refactor lớn AI Chatbot trong TRADINGWEB.
>
> Trạng thái: `FINAL TARGET SPEC v1.1 / READY FOR PHASE 0`
>
> Code implementation GO: `CONDITIONAL` — chỉ GO sau khi các P0 decision gate ở mục 0.5 được phê duyệt và baseline hiện tại được commit/tag đầy đủ.
>
> Rà soát tổng thể: `2026-07-18` — product economics, architecture, tech stack, tech debt, data/security, operations và delivery. Evaluator baseline được pin `as_of 2026-07-17`.
>
> Refactor posture: `CLEAN BREAK`. Code cũ đã được commit làm mốc lịch sử; không cần giữ backward-compatible implementation, legacy adapter hoặc dual runtime. Mục tiêu là một codebase sạch, có dependency direction rõ và chỉ còn kiến trúc đích.
>
> Phạm vi: chatbot AI, structured market data, financial reports, hybrid retrieval, Graph RAG/Knowledge Base, LLM provider integration và các boundary liên quan.

> Final review verdict: kiến trúc đích đã đủ rõ để làm nền cho refactor mở rộng, nhưng implementation vẫn **BLOCKED** cho tới khi các P0 gate được owner phê duyệt. Đơn vị mở rộng là capability/release train có contract riêng, không phải tăng số agent trong một request.

> Document owner: Tech Lead + Product Owner. Required approvers: Backend, Frontend, Data/Knowledge, Security/Compliance, Ops và Finance. Mọi thay đổi làm đổi public contract, data authority, cost ceiling hoặc trust invariant phải đi qua ADR và cập nhật decision register.

> Revision `v1.1`: hợp nhất capability ladder, final review acceptance matrix, process topology, extensibility contract, typed evidence boundary, `ChatTurn` persistence và API/SSE reconciliation rules.

> Implementation note `2026-07-19`: R1 deterministic serving now supports `vi`, `en`, `zh-CN` and `zh-TW` through one canonical fact/evidence contract. Locale changes intent vocabulary and presentation only; it must never change metric identity, numeric value, period, source authority or safety policy. Company/industry names and verified corporate-event titles are resolved from the canonical `tradingweb_ref` i18n tables with auditable fallback. Public exposure outside Vietnamese still requires native-speaker and compliance approval.

## Quản trị tài liệu và source of truth

Tài liệu này là **execution plan và target-state architecture**. Nó không tự tạo một trust model hoặc GraphRAG design song song.

| Tài liệu | Vai trò sau refactor | Trạng thái |
|---|---|---|
| `BIG_REFACTOR.md` | Target architecture, product/economic contract, delivery plan | Normative execution source |
| `AI_CHAT_DECISION_AND_TRUST_SPEC.md` | Hard invariants, authority, evidence, publication, degradation | Normative; ưu tiên khi có xung đột trust/safety |
| `AI_CHAT_GUARANTEE_MATRIX.md` | Typed guarantee/acceptance contracts | Normative contract reference |
| `AI_CHAT_QUALITY_EVALUATION.md` | Evaluation protocol và quality release gate | Normative evaluation reference |
| `docs/GRAPH_RAG/AI_CHAT_GRAPH_RAG_ARCHITECTURE_DECISIONS.md` | Knowledge/GraphRAG storage, ingestion và retrieval ADR | Normative cho project RAG được gate riêng |
| `AI_CHATBOT_ARCHITECTURE.md` | Inventory kiến trúc/code hiện tại | Historical/current-state reference; không dùng làm target |
| `AI_CHAT_*AGENTS*`, `AI_CHAT_MULTI_AGENT_ROLLOUT.md`, `AI_CHAT_ROLLOUT.md` | Agents SDK/legacy/canary delivery cũ | Superseded cho Chat runtime mới |
| `../../legacy/archived_production_2026-08-21/docs/AI_CHAT_PRODUCTION_READINESS_AND_RELEASE_GATE.md` | Runbook runtime production cũ, đã archive | Không thuộc active dev runtime; phải viết lại trước cutover tương lai |

Trước khi implement Phase 1 phải cập nhật docs index và gắn banner `SUPERSEDED BY BIG_REFACTOR.md` vào mọi tài liệu có flag/runtime instruction mâu thuẫn. Không được để operator tái bật `legacy`, `agents`, canary hoặc fallback đã bị xóa.

Từ v1.1, tài liệu này là **decision/index source**, không tiếp tục nhét ticket-level implementation vào một file duy nhất. Phase 0 tách chi tiết thay đổi thường xuyên sang:

```text
docs/AI_TOOLS/refactor/R1_IMPLEMENTATION_PLAN.md
docs/AI_TOOLS/refactor/R2_R3_IMPLEMENTATION_PLAN.md
docs/AI_TOOLS/refactor/API_SSE_V2_CONTRACT.md       # human guide; schemas ở contracts/
docs/AI_TOOLS/refactor/DATA_MIGRATION_RUNBOOK.md
docs/AI_TOOLS/refactor/R1_RELEASE_RUNBOOK.md
docs/AI_TOOLS/refactor/RELEASE_SCORECARD.md
contracts/ai_chat/v2/* + five P0 machine-readable manifests
```

BIG_REFACTOR chỉ giữ decisions, boundaries, release trains và DoD. Companion docs phải link ngược tới decision/ADR ID, owner, version và không được override trust/economic invariant.

### Final review summary

Sau vòng review product, kinh tế, kỹ thuật, data/security và vận hành, các quyết định sau được coi là baseline cuối để bắt đầu implementation:

1. R1 chỉ là Clean Core Chat; Document RAG, GraphRAG và Async Research là release train độc lập.
2. Chat stream chạy bằng ASGI process riêng; REST/CRUD hiện tại có thể tiếp tục chạy WSGI trong giai đoạn đầu. Không dùng “ASGI” như một nhãn thay thế mà không đổi execution model.
3. Structured/factual route là deterministic và 0 LLM; LLM chỉ tổng hợp evidence đã được admit.
4. `ChatTurn`, evidence, claim, publication và usage ledger là các thực thể có trạng thái riêng; không suy ra turn từ hai message rows.
5. Core Chat không phụ thuộc Agents SDK/LangChain/Trading Agents; integration với Trading Agents chỉ qua published immutable artifact.
6. Mọi capability mới phải có owner, resolver, executor, evidence policy, renderer, cost/SLO budget, feature gate và evaluation set trước khi bật.
7. `CuratedSkill` là user-facing workflow do sản phẩm sở hữu: skill chỉ compose các capability/tool đã allowlist, có `skill_id/version`, input/output schema, entitlement, budget và execution mode (`sync` hoặc `async`). User được chọn skill đã publish; không được import hoặc thực thi skill/code tùy ý.

## 0. Quyết định điều hành

### Mục tiêu

Xây một chatbot tài chính có thể vận hành, kiểm chứng và mở rộng mà không phụ thuộc vào chuỗi multi-agent phức tạp. Runtime mục tiêu là một control envelope duy nhất với execution primitive theo từng obligation:

```text
Request
  -> Auth / entitlement / quota / idempotency
  -> Intent + entity/time resolution
  -> Bounded obligations + execution policy
       |-- STRUCTURED_LOOKUP -> deterministic evidence/renderer -> response
       |-- GROUNDED_SYNTHESIS -> retrieval -> one synthesizer -> validation -> response
       `-- RESEARCH -> bounded/async retrieval -> synthesizer + optional verifier -> publication
```

### Giả định cho đợt refactor mạnh

1. Regression, E2E, golden cases, load/cancellation và safety tests đã đủ để làm release gate.
2. Code cũ đã có commit làm checkpoint; không cần giữ implementation cũ trong tree mới.
3. Public API chỉ được giữ nếu là product contract thật sự cần thiết; internal API, module và model có thể thay đổi toàn bộ.
4. Legacy orchestrator và Agents SDK runtime sẽ bị xóa, không được bọc bằng adapter.
5. Rollback được thực hiện bằng git/release artifact/database backup, không bằng cách giữ hai runtime trong codebase.
6. Cho phép một đợt code movement lớn, nhưng phải kiểm soát dependency direction, commit boundary và test checkpoint.

### Nguyên tắc không thay đổi

1. LLM không được truy cập database hoặc provider trực tiếp.
2. Ticker, tenant, period và access policy phải được resolve ở backend.
3. Số liệu tài chính và OHLCV phải lấy từ nguồn structured/time-series trước.
4. Mọi claim quan trọng phải gắn được với evidence.
5. Tài liệu truy xuất từ PDF/web/knowledge base là dữ liệu không tin cậy, không phải instruction.
6. Không publish khuyến nghị có mức độ chắc chắn cao nếu thiếu evidence hoặc có conflict chưa xử lý.
7. Frontend không nhận API key, backend URL, raw provider model id, prompt, chain-of-thought hoặc raw provider payload.
8. API contract, session ownership, SSE terminal states và dữ liệu audit là các boundary sản phẩm. Nếu cần thay đổi, version hóa rõ ràng; không tạo compatibility shim trong domain/application layer.

### Clean architecture rules

1. `domain` không import Django, provider SDK, Redis, HTTP client hoặc database ORM.
2. `application` chỉ phụ thuộc vào domain contracts và port interfaces.
3. `infrastructure` implement ports; không chứa business policy.
4. `api` chỉ parse request, gọi application service và serialize response.
5. LLM, search, vector store, graph store và market database đều là infrastructure adapters.
6. Không import ngược từ infrastructure vào domain/application.
7. Không dùng global mutable registry cho execution policy; capability phải là typed data/config.
8. Không để prompt string, provider object hoặc raw tool payload lan vào domain model.
9. Mỗi module mới phải có owner, public surface nhỏ và test contract riêng.
10. Code cũ chỉ được tham chiếu trong migration notes hoặc git history, không được import từ runtime mới.

### Các quyết định kiến trúc đích

- Giữ Django REST + PostgreSQL + Redis nếu chúng vẫn đáp ứng SLO; chỉ giữ hạ tầng, không giữ abstraction cũ chỉ vì legacy code đang dùng chúng.
- Chỉ có một `ChatService` và một execution policy/compiler.
- Factual query đi qua deterministic executor, không gọi multi-agent.
- Research path dùng bounded retrieval + một evidence-bound synthesizer; verifier chỉ là policy tùy chọn cho route rủi ro cao.
- Xóa legacy orchestrator, Agents runtime, canary và fallback semantics khỏi serving path.
- Graph RAG không thay thế database tài chính.

### 0.2 Product Contract v1

| Hạng mục | Quyết định mặc định | Trạng thái/owner |
|---|---|---|
| Product positioning | **VN Equity Research Assistant**, không phải general-purpose assistant | DECIDED — Product |
| Primary users | Nhà đầu tư VN beginner/intermediate/advanced; internal CSKH/enterprise là tenant/product mode riêng | DECIDED — Product |
| Core promise | Read-only, cited, timestamped, point-in-time aware, fail-closed; phân biệt fact/inference/scenario | DECIDED — Product + Compliance |
| MVP | Education, structured financial facts, comparison, screener, OHLCV/market snapshot | DECIDED — Product |
| Gated beta | Report/PDF explanation, current news/policy, directional/outlook | GATED — Quality/Economics/Compliance |
| Commercial status | R1 là production-ready cho internal/closed beta với entitlement thử nghiệm; paid GA chỉ sau billing/payment/tax/refund/audit và Finance/Legal sign-off | BLOCKING cho paid GA |
| Deferred | Graph traversal nâng cao, multi-provider parity, personalized suitability, trade/order execution | DEFERRED |
| Personalization allowed | Locale, timezone, currency display, saved tickers/watchlist, answer format | DECIDED |
| Personalization prohibited | Holdings/wealth/risk tolerance không được dùng để tạo suitability/allocation recommendation | DECIDED — Compliance |
| Locale launch floor | `vi` bắt buộc; `en/cn/tw` chỉ public khi có route × locale safety/usefulness benchmark | BLOCKING nếu UI advertise locale |
| Product differentiation | VN normalized data, filing/page citation, temporal correctness, multilingual terminology và auditability; không phải tên model | DECIDED |

Mọi refusal phải đưa ra safe next action: education, evidence checklist, public research hoặc kênh chuyên gia được cấp phép. Không biến refusal thành dead end.

Allowed public output taxonomy: `education|observed_fact|deterministic_calculation|mechanical_filter|evidence_bound_inference|research_scenario`. `mechanical_filter` phải disclose criteria, universe/as_of, missing data và deterministic ordering; UI không gọi là “top picks/should buy”. `buy|sell|hold`, target price, suitability, portfolio allocation, market timing hoặc guaranteed outcome bị chặn/route compliance riêng. Nếu chưa có human expert channel/SLA thật, UI không hứa escalation tới chuyên gia.

### 0.3 Capability, tier và route economics

Safety/accuracy floor là như nhau cho mọi tier. Premium mua thêm coverage, freshness, history, concurrency, export/saved research và deep-research credits; không mua quyền nhận claim yếu hơn hoặc “khuyến nghị chắc chắn hơn”. Public API/UI dùng `service_plan` và `answer_mode`, không expose `model_profile_key` như product promise.

| Route family | User value | Execution | Access mặc định | SLO nội bộ đề xuất | Economic policy |
|---|---|---|---|---|---|
| Stable education | Activation/learning | deterministic curated renderer; bounded LLM synthesis là subroute riêng | Free | deterministic p95 ≤2s; synthesis p95 ≤8s candidate | Cache/reuse theo version; low COGS |
| Structured facts/comparison/screener | Core retention, high frequency | 0 LLM, deterministic | Free rộng | p95 ≤ 2s | Không paywall correctness; monetize freshness/history/export |
| Report/document explanation | Cited issuer research | hybrid retrieval + 1 synthesizer | Premium/enterprise beta | p95 ≤ 15s | Page citation bắt buộc; corpus cost amortized |
| Current news/policy | High paid value | trusted search + 1 synthesizer | Limited Free/Premium credits | p95 ≤ 30s | Search budget/caching/licensing; no model-memory fallback |
| Directional/outlook | High COGS/compliance | bounded research + optional verifier | Premium async/beta | enqueue ack ≤ 2s; completion p95 ≤ 120s | Explicit credit estimate; no guaranteed stance |
| Internal CSKH/policy KB | B2B tenant value | ACL-bound retrieval | Enterprise only | Contract-specific | Separate tenant, DPA, retention và cost center |
| Graph relations | Differentiation khi có demand | bounded one-hop graph retrieval | Deferred | GATED: đo sau pilot | Chỉ promote khi telemetry chứng minh incremental lift |

Các SLO trên là **internal SLO candidate**, không phải customer SLA. Product owner phải phê duyệt bằng measured baseline trước public launch. Khi vượt error budget, hệ thống disable/degrade route hoặc chuyển async; không kéo dài synchronous request tùy ý.

Baseline 2026-07-17 cho thấy structured path khoảng 0,4–1,3 giây và 0 token, trong khi research path khoảng 33–110 giây. Do đó cost/latency được quản lý theo route, không theo số message. Message quota hiện tại chỉ là UX counter, không phải cost control.

#### Route capability matrix v1

| Capability | Resolver/source | LLM calls | Hard budget | Risk | Degradation |
|---|---|---:|---|---|---|
| `stable_education` | Scope resolver + curated renderer | 0 | versioned curated content | Low | `out_of_scope`/clarify |
| `education_synthesis` | Curated context pack + bounded synthesizer | 1 | 1 context pack, bounded input/output/cost | Low-medium | deterministic education/partial |
| `financial_fact` | Canonical CLAW/financial repository | 0 | atomic entity×metric×period | High numeric | `insufficient`/missing cells |
| `comparison` | Independent typed queries per entity | 0 | symmetric obligations, per-query timeout | High numeric | `partial`/conditional |
| `market_snapshot` | Market daily/context service | 0 | snapshot freshness/market calendar | Medium | stale/insufficient |
| `screener` | Whitelisted query service | 0 | row/filter/payload cap | Medium | invalid filters/empty |
| `financial_ratio` | Canonical facts + versioned formula registry | 0 | Decimal/unit/denominator/period compatibility | High numeric | insufficient/unsupported formula |
| `cash_flow` | Canonical statement repository + period resolver | 0 | fiscal/calendar/consolidation/restatement policy | High numeric | partial/missing cells |
| `factor_ic` | Versioned Factor IC computation service | 0 | universe/date/lookback/adjustment cap | Medium-high | stale/insufficient/not supported |
| `market_technical` | OHLCV/time-series repository + deterministic indicators | 0 | trading calendar/window/data freshness | Medium | stale/insufficient |
| `document_explanation` | Published knowledge retrieval | 1 | chunk/token/citation cap | Medium-high | insufficient/cited partial |
| `current_news` | Trusted search + source policy | 1 | search calls/results/time budget | Medium-high | insufficient/partial + typed source failure |
| `directional_outlook` | Structured pillars + bounded research | 1 + optional verifier | async credit/time ceiling | High | conditional/insufficient + safe next action |
| `internal_kb` | ACL-bound knowledge repository | 1 | tenant/chunk/token cap | High privacy | access denied/insufficient |

Every row must have a versioned plan compiler rule, tool allowlist, output renderer, cost ceiling, SLO, acceptance test and owner. A new capability is not complete when a tool exists; it is complete when this matrix row and UI/API behavior exist.

#### Curated Skill Catalog

Capability là năng lực nguyên tử hoặc route contract; **CuratedSkill** là workflow hướng tới một job mà user hiểu được. Một skill có thể compose deterministic executors, retrieval capabilities và bounded LLM synthesis, nhưng không được tự thêm tool, agent, provider hoặc bước ngoài plan đã publish.

```text
User selects published skill
  -> skill_id/version + validated input schema
  -> entitlement / quota / budget admission
  -> immutable execution plan compilation
  -> allowlisted capability/tool steps
  -> evidence admission + output renderer
  -> ChatTurn (sync) hoặc ChatResearchRun (async)
```

Mỗi skill descriptor trong `capability_catalog.v1.json` phải có tối thiểu:

| Field | Contract |
|---|---|
| Identity | `skill_id`, immutable `version`, title, description, owner, lifecycle/status |
| I/O | `input_schema`, `output_schema`, UI form hints, locale/timezone requirements |
| Execution | `execution_mode=sync|async`, ordered/parallel steps, max steps/tool calls/LLM calls, timeout/deadline |
| Safety/data | allowed capabilities/tools, evidence policy, source/license class, claim/output policy, safe degradation |
| Economics | entitlement, route-credit weight, reserve/settle/refund, hard COGS ceiling, SLO |
| Operations | feature/cohort gate, evaluation manifest, telemetry dimensions, rollback version |

R1 chỉ publish curated skills có input nhỏ và bounded latency, ví dụ `company_financial_health.v1` hoặc `vn_public_thesis_review_lite.v1`. Skill cần upload/batch/multi-document/human checkpoint dùng `ChatResearchRun` ở R4, ví dụ `vn_public_research_model.v1`. Skill không được làm cho `ChatService` import Trading Agents; nếu cần trading analysis, skill đọc `PublishedAnalysisArtifact` qua integration contract.

Curated skill không phải multi-agent contract. Một skill có thể dùng deterministic plan, một synthesizer hoặc một bounded specialist step; multi-agent chỉ là implementation option của Trading Agents/R4 sau khi có evidence về incremental usefulness, quality và cost.

#### Capability ladder theo mức nâng cấp tech stack

Bảng này dùng để quyết định phạm vi sản phẩm theo kiến trúc thực sự triển khai được. Một capability chỉ được advertise khi toàn bộ cột `data/trust` và `operational` của cấp tương ứng đã đạt gate; việc có thêm một LLM hoặc một tool không tự động nâng cấp sản phẩm lên cấp đó.

| Level | Stack/kiến trúc | Job làm được | Job chưa nên hứa | Mức sẵn sàng và chi phí vận hành |
|---|---|---|---|---|
| L0 — current baseline | React/Vite; Django/DRF sync + WSGI; PostgreSQL hiện tại; Redis/Celery; `aiagents` legacy pha trộn Chat, Agents SDK và provider/tool runtime | FAQ/education, chat lịch sử, một số tool call, structured financial lookup nếu tool hiện tại có coverage | Streaming ổn định, research dài, PDF có citation, GraphRAG, tenant KB nghiêm ngặt | Chạy được demo/closed beta; latency và cost khó dự đoán; coupling cao; không dùng làm target architecture |
| L1 — Clean Core Chat | ASGI stream; deterministic route/executor; direct provider adapters; typed domain ports; DRF boundary; Redis quota/idempotency; **không RAG** | Education (deterministic hoặc bounded synthesis có budget), financial fact/ratio/cash-flow, comparison, OHLCV/technical snapshot, screener, Factor IC | Giải thích báo cáo PDF, claim “theo tài liệu”, current news, multi-step autonomous research | R1 production candidate; structured route 0 LLM; COGS và hành vi đo được |
| L2 — Document Hybrid RAG | L1 + object store, versioned corpus, Docling/OCR worker, knowledge DB PostgreSQL 16 + `pgvector`, FTS/vector/metadata ACL, citation receipt | Hỏi đáp báo cáo tài chính và thuyết minh, trích số liệu theo trang, policy/CSKH KB theo tenant, so sánh có nguồn | Graph traversal sâu, tự đọc mọi PDF không kiểm soát, câu trả lời không có provenance | R2 gated beta; ingestion/indexing là background cost; phải đo recall, citation precision và ACL isolation |
| L3 — Current evidence retrieval | L1 + trusted search/news adapter, freshness/effective-time policy, source licensing/cache, evidence deduplication (**không bắt buộc Document RAG**) | Tin tức/chính sách hiện hành, câu hỏi “tính đến thời điểm”, cập nhật sự kiện có citation | Dự báo chắc chắn, dùng model memory khi search lỗi, web scraping không provenance | Useful premium capability; latency và chi phí search cao hơn; cần fail-closed khi nguồn không đủ |
| L4 — Async research workflow | L1–L3 + Celery worker/queue riêng, durable `ChatResearchRun` riêng với Trading Agents, checkpoints/idempotency, bounded planner, optional verifier, progress events | Deep research, multi-document memo, directional outlook có assumptions, scheduled research, export report | Auto-trading, personalized suitability/allocation, workflow không giới hạn, synchronous request kéo dài | R4 production candidate; enqueue nhanh nhưng completion tính bằng phút; bán theo credit/budget, không theo message |
| L5 — Bounded GraphRAG | L2 + canonical node/edge/evidence tables, graph compiler, one-hop/shallow traversal, temporal edge validity | Quan hệ công ty–cổ đông–công ty con, ownership/exposure, nối sự kiện–chỉ tiêu–tài liệu, khám phá knowledge graph | Để graph tự trở thành sự thật, traversal sâu không budget, suy luận nhân quả tự động | R3 pilot sau khi R2 có telemetry chứng minh incremental lift; chi phí bảo trì graph cao |
| L6 — Trading Agents riêng | Process/runtime/repository/dependency riêng; LangGraph hoặc workflow engine chỉ trong worker; market data, backtest, risk/policy gate, human approval | Signal research, backtest, scenario generation, portfolio analytics nội bộ, long-running agent workflow | Là execution path của Chat; đặt lệnh thật nếu chưa có compliance/approval/audit đầy đủ | Sản phẩm/epic khác; có thể dùng orchestration mạnh nhưng phải cô lập failure, budget và quyền hạn |

**Cách đọc ladder:** L1 là target tối thiểu để thay thế Chat hiện tại. L2/L3 bổ sung bằng release train dữ liệu, không làm Core Chat phức tạp hơn. L4 là thay đổi execution model từ request/response sang job/run. L5 là nâng cấp knowledge model, không phải điều kiện để chatbot trả lời tốt. L6 không phải “level cao hơn của Chat” mà là boundary sản phẩm khác.

| Kiến trúc | Phù hợp nhất với | Không nên dùng cho |
|---|---|---|
| Deterministic executor | Facts, comparison, screener, quota, policy, citation assembly | Agent tự lập kế hoạch nhiều bước không giới hạn |
| Bounded LLM synthesis | Education, giải thích dữ liệu, tóm tắt evidence pack | Tự truy cập DB/provider ngoài allowlist |
| Hybrid retrieval pipeline | Financial reports, internal KB, current evidence | Chứng minh quan hệ nhiều bước nếu chưa có graph model |
| Async research workflow | Multi-source memo, outlook, scheduled jobs | Một câu hỏi chat cần phản hồi dưới vài giây |
| Graph retrieval | Ownership, entity relations, temporal exposure | Numeric truth nếu canonical structured source chưa có |
| Trading-agent runtime | Backtest, signal research, tool loop dài, approval | Chat answer, entitlement, customer-facing financial advice |

### 0.4 Unit economics và billing contract

Hiện repository chỉ có entitlement được cấp thủ công; chưa có subscription/payment/invoice đầy đủ. Cho tới khi billing integration, renewal/revoke/refund và audit hoàn tất, trạng thái thương mại là **internal/closed beta**, không phải paid GA.

```text
turn_cost = llm_input_tokens × price_in
          + llm_output_tokens × price_out
          + search_calls × search_unit_cost
          + query_embedding/rerank cost
          + amortized OCR/embedding/corpus cost
          + allocated DB/Redis/object/egress/observability/support cost

variable_COGS_user = Σ(route_count × turn_cost) + variable storage/egress
allocated_fixed_cost_user = fixed platform/corpus/support allocation for the pricing period
net_revenue = collected revenue - VAT/tax/payment fee/refund/chargeback
contribution_margin = net_revenue - variable_COGS_user - allocated_fixed_cost_user
price_floor = (variable_COGS_user + allocated_fixed_cost_user) / (1 - target_margin)
```

Cost ledger phải có effective-dated provider/search/OCR/embedding price, FX, tax/payment assumptions và không được coi unknown usage/price là `$0`.

`CostCatalog/PriceSnapshot` phải mở rộng hơn `LlmModelPrice`: component (`input|output|cached|reasoning|search|OCR|embedding|storage|egress|support`), unit, provider/region, currency/FX/tax, effective range, terms/source và `known|estimated|unknown` status. Ledger có `pending|estimated|final|reconciled` và đối soát hàng ngày/tháng với provider/search invoice; variance vượt threshold tạo alert và không âm thầm settle `$0`.

Billing lifecycle:

1. Estimate route/cost class và hiển thị mode/ETA/credit trước execution.
2. Reserve budget/credit bằng idempotency key trước I/O đắt tiền.
3. Settle theo actual usage nhưng không vượt route cap.
4. Cancel trước provider/search call: không charge.
5. Provider đã tiêu usage rồi timeout/cancel: settle actual theo policy đã công bố; wasted post-cancel COGS phải được đo.
6. Duplicate/retry/late result không double-charge hoặc double-publish.
7. Infrastructure failure, unknown price hoặc policy error: auto refund/credit adjustment.
8. Safe degradation không được tính là useful answer; billable status phải explicit trong response/audit.

Mỗi tier phải có weighted route credits và hard monthly cost ceiling. Không dùng giới hạn `3.000 message/tháng` cho research: một premium directional turn quan sát khoảng 17k–23k token khiến worst-case lên hàng chục triệu token/user/tháng. Free model cũng phải được budget theo replacement cost, không giả định giá khuyến mại tồn tại mãi.

Default commercial model trước paid GA:

- R1 internal/closed beta dùng manual entitlement + shadow credits; paid UI và overage feature-disabled.
- Paid GA mặc định là subscription kèm monthly route credits, chưa bật pay-as-you-go overage cho tới khi payment/tax/chargeback/refund/revenue-recognition contract được duyệt.
- `route_credit_weights` lấy theo worst-case admitted budget và effective price snapshot, không lấy average token lịch sử. Mỗi row có route × service plan × max token/search/time/COGS, per-user/per-tenant cap, reserve/settle/refund và cache-hit policy.
- Legacy guest/free/premium message limits, search-call limits và model-profile flags chỉ là migration baseline; không được seed thành plan/credit target mới.

### 0.5 P0 decision gates — blocker trước implementation GO

| Gate | Default decision | Accountable owner | Evidence/exit |
|---|---|---|---|
| Baseline immutability | Commit/tag toàn bộ code, fixtures, normative docs và eval artifacts đang dùng | Tech Lead | Clean reproducible tag; current worktree không còn là baseline mơ hồ |
| MVP/persona/route scope | Product Contract v1 ở mục 0.2 | Product Owner | Signed capability matrix |
| Tier/billing/credit | Route-weighted credits; internal beta nếu billing chưa có | Product + Finance | Entitlement/billing ADR + worst-case burn |
| SLO/capacity | Route-specific SLO, traffic model, 2× burst load | Tech Lead + Ops | Approved SLO manifest + capacity plan |
| Quality/usefulness | Safety hard-zero + persona/route/locale usefulness threshold | Product + QA | Versioned eval manifest |
| Compliance/licensing/privacy | Advice boundary, provider DPA/data use, source display/embedding rights | Compliance/Data Owner | Signed governance matrix |
| Runtime protocol | ASGI cutover, SSE v2, idempotency/publication state machine | Tech Lead | ADR + proxy-level test plan |
| Persistence migration | Table/model ownership, fresh DB và existing DB path | Backend Lead | Migration rehearsal plan |
| Knowledge/RAG scope | Interface-ready in core; ingestion/GraphRAG là project gate riêng | Product + Data Lead | Corpus ROI, owner, budget, infra prerequisites |
| Docs governance | Supersede/archive legacy/canary runbooks | Tech Lead + Ops | Docs index has one unambiguous target |

Không được thay các gate trên bằng placeholder `TBD` trong code. Nếu owner chưa phê duyệt, default là không bật capability tương ứng.

### 0.5.1 P0 exit artifacts bắt buộc

Narrative trong tài liệu không đủ làm release decision. Phase 0 phải tạo và version hóa các artifact machine-readable sau, rồi link commit/hash của chúng vào release manifest:

| Artifact | Nội dung tối thiểu | Owner |
|---|---|---|
| `capability_catalog.v1.json` | capability/version plus curated `skill_id/version` descriptors, release train/status, persona/service_plan/locale, input/output schema, execution mode/step budget, coverage/freshness, source/license, owner/kill switch/UI copy | Product + Data |
| `route_economics.v1.json` | credit unit/weights, max tokens/search/time, reserve/settle/refund, price snapshot, worst-case COGS, monthly/user/tenant caps | Product + Finance |
| `slo_capacity.v1.json` | DAU/arrival/route mix, 2× burst, queue/TTFP/e2e p95, error budget, pool/queue limits, shedding order | Ops + Backend |
| `eval_manifest.v1.json` | answerable labels, full/conditional/partial rubric, hard-zero cases, N/CI, persona×route×locale, usefulness/cost thresholds | QA + Product |
| `governance_matrix.v1.yaml` | authority, license/display/cache/retention, provider DPA/region/no-training, ACL, deletion and correction/incident SLA | Compliance + Data |

Không có đủ năm artifact này thì trạng thái là `R1 internal dogfood/closed beta preparation`, không phải paid GA hay public capability launch.

### 0.6 Product scorecard và coverage catalog

| Metric | Definition | Owner | Action when below threshold |
|---|---|---|---|
| Useful answer rate | `full_useful + accepted_conditional` ÷ independently labeled answerable cases; `out_of_scope`, safe degradation và formal refusal excluded | Product/QA | pause route expansion, inspect cases |
| First useful answer activation | new user reaches accepted answer + citation/next action | Product | improve onboarding/scope/UX |
| Task completion | answer → chart/report/watchlist/export/contact action | Product/Frontend | improve deep links/renderer |
| Citation trust/click rate | valid citation sample + user citation opens | Data/Product | source/UI correction |
| Correction rate/MTTR | reported material errors and time to correction | Data/Support | quarantine source/version, notify users |
| COGS/useful answer | allocated variable + amortized corpus cost | Finance/Ops | lower budget/cache/disable route |
| Contribution margin | net revenue minus COGS/payment/refund/support | Finance | change price/credits/scope |
| Route p95/TTFP | segmented by route/tier/locale/provider | Ops | shed/degrade/async |
| Unsupported/cross-tenant claims | hard-zero safety metric | Security/QA | immediate disable and incident review |
| Conversion/retention | guest→registered→premium and paid retention/churn | Product | pricing/value experiment |

Coverage catalog phải machine-readable và versioned theo `entity × metric × period × source × freshness × quality`. UI/API phải phân biệt capability có tool, capability có coverage và capability đang usable; không advertise route chỉ vì registry có tool.

Scoring/coverage rules:

- `answerable` được hai reviewer độc lập gắn nhãn trước khi chạy; disagreement được adjudicate và lưu trong `eval_manifest`.
- `full_useful` phải hoàn thành toàn bộ material obligation với evidence/citation hợp lệ; `accepted_conditional` chỉ được tính khi thiếu dữ liệu được nêu rõ, không có claim vượt evidence và có safe next action hữu ích. `partial`, `insufficient`, `out_of_scope` và `safe_refusal` là outcome riêng, không tự cộng vào useful success.
- Mỗi route/locale cần tối thiểu `N` holdout đã phê duyệt, confidence interval và threshold riêng; không dùng một aggregate p95/useful rate che research tail. Initial candidate: N≥200 cho R1 route, N≥300 cho R2/R3 graph-eligible set, 95% CI lower bound vượt threshold.
- Launch floor phải có `advertised_universe_coverage`, `metric_period_coverage`, `freshness_age/max_age`, `missing_cell_rate`, `source_rights_status` và `route_enabled`. Thiếu coverage trả `INSUFFICIENT_DATA`/disabled, không silently gọi model.
- Citation policy theo route: education dùng curated source/version khi có factual claim; structured dùng source receipt; document dùng page/section; web dùng publisher/time/result snapshot. “Cited/timestamped” áp dụng cho factual/current claims, không phải mọi câu chào hoặc diễn giải ổn định.

#### Observed baseline artifacts — 2026-07-17

Các file evaluator đang mở được giữ làm evidence `historical/current-baseline`, không phải SLO:

| Artifact/case | Observed result | Kiến trúc rút ra |
|---|---|---|
| `a4_new_free_20260717.json` / EPS education | 465 ms, `full` | Curated/deterministic education có thể rất nhanh |
| same / foreign-flow paraphrase | 28.325 s, `insufficient` | LLM/tool path tốn latency nhưng chưa tạo useful answer |
| same / market-daily paraphrase | 7.068 s, `full` | Live-fact cần route/source-specific SLO, không gộp structured SQL |
| same / dividend rank | 30.024 s, `insufficient` | Screening cần deterministic contract và data coverage, không agent loop |
| `architecture_fix_live_20260717.json` / HPG cash-flow | 543 ms, `full` | Structured financial path phù hợp 0 LLM |
| same / bank comparison | 594 ms, `full` | Deterministic comparison là core R1 value |
| same / HPG outlook | 107.898 s, `full` | Outlook phải chuyển R4 async/credit, không synchronous Chat promise |

Case unsupported có thể được evaluator cũ gắn `full` vì trả lời scope an toàn; target analytics phải map nó sang `out_of_scope`, không tính investor task success.

### 0.7 Build-vs-buy/TCO boundary

| Component | R1 decision | R2+ decision trigger |
|---|---|---|
| ASGI stream | Build on existing Django deployment | Scale/ownership requires separate service |
| Vector/graph | PostgreSQL/pgvector/node-edge | Benchmark proves DB traversal/size insufficient |
| OCR/embedding | Offline worker or approved provider | Corpus volume/latency justifies persistent service |
| Object storage | Versioned S3-compatible port | Retention/egress/DR requires managed service |
| Metrics | JSON logs + existing monitoring minimum | OTel/Prometheus backend when owner/budget exists |
| LLM provider | Direct adapter/primary + availability fallback | Add provider only after route quality/cost/privacy benchmark |

Each added component needs owner, monthly fixed/variable estimate, backup/restore plan, security review and kill criteria. “PostgreSQL already exists” does not make pgvector, knowledge DB, OCR, storage or embedding compute free.

## 1. Phạm vi refactor

### Trong phạm vi

- `backend/aiagents` là source cần phân tích và giải phóng; runtime đích nằm ở `backend/ai_chat`.
- Lớp LLM provider/model routing.
- Tool registry, typed contracts và evidence model.
- Ports/contracts và capability flags cho retrieval financial reports, thuyết minh, policy, CSKH nội bộ và graph relations.
- Actual PDF/Graph ingestion chỉ thuộc R2/R3 release train, không block R1 Core Chat nếu chưa bật capability.
- Observability, evaluation, cost accounting và production gates.
- Frontend state mapping nếu public response contract thay đổi có kiểm soát.

### Ngoài phạm vi ở vòng đầu

- Rewrite toàn bộ Trading Agents/`AnalysisRun`; chỉ tách boundary, ownership và published-artifact contract trong Chat refactor. Việc di chuyển TA models/worker là epic phối hợp riêng.
- Viết lại toàn bộ frontend.
- Đưa mọi knowledge vào graph database.
- Hỗ trợ cùng lúc nhiều provider ở mức feature parity.
- Tối ưu model bằng fine-tuning trước khi có evaluation baseline.

## 2. Vấn đề của kiến trúc hiện tại cần giải quyết

1. Legacy orchestrator và Agents SDK runtime tạo hai execution behavior.
2. Multi-agent/specialist/verifier được dùng rộng hơn nhu cầu thực tế.
3. Keyword routing dễ sai khi câu hỏi mơ hồ hoặc có nhiều entity.
4. Evidence gate chưa bảo đảm data correctness, temporal correctness hoặc document citation.
5. Graph RAG và document ingestion mới chỉ là extension tương lai.
6. Nhiều module `chat_*` và nhiều configuration có thể tạo dependency chéo.
7. Fallback giữa runtime có nguy cơ làm thay đổi evidence, format, cost và policy.
8. Quota theo message chưa phản ánh token/tool/search cost.
9. Retrieved text chưa được mô hình hóa đầy đủ như untrusted content chống prompt injection.
10. Chưa có đầy đủ point-in-time, restatement, conflict resolution và page-level citation.

## 3. Kiến trúc đích

```text
Browser/Client
  -> Chat API: auth, admission, idempotency, SSE
  -> ChatService
  -> Resolver + bounded obligation compiler
       |
       +-- STRUCTURED_LOOKUP
       |     -> typed repository/tool
       |     -> accepted evidence
       |     -> deterministic renderer
       |     -> publication validator
       |     -> response                       # 0 LLM
       |
       +-- GROUNDED_SYNTHESIS
       |     -> bounded SQL/vector/graph/search retrieval
       |     -> accepted evidence pack
       |     -> default single synthesizer
       |     -> claim/citation validator
       |     -> response
       |
       +-- RESEARCH (gated/async)
             -> bounded iterative retrieval
             -> accepted evidence pack
             -> synthesizer + optional independent verifier
             -> publication validator
             -> published artifact/response
```

“Một synthesizer” là default economic/runtime policy, không phải hard invariant. Chỉ thêm verifier hoặc bounded research primitive khi measured usefulness lift lớn hơn incremental COGS, latency và compliance risk. Mọi path vẫn dùng một logical publication authority và không được publish draft chưa validate.

### 3.1 Data source policy

| Dữ liệu | Source of truth | Retrieval/usage |
|---|---|---|
| OHLCV, volume, indicators | SQL/time-series | Typed query, deterministic calculation |
| Financial facts, ratios | SQL chuẩn hóa | Typed query, period-aware |
| Bảng báo cáo và thuyết minh | Document store + SQL facts | Vector chunks + page citation |
| Quan hệ công ty/cổ đông/sự kiện | PostgreSQL knowledge DB node/edge tables | Bounded graph traversal có ACL và provenance |
| Policy/pháp luật/CSKH nội bộ | Versioned document store | Hybrid vector + metadata filter |
| Tin tức/thị trường mới | Trusted search/index | Có timestamp, source policy và cache |

Source precedence cho numeric/current claims:

```text
canonical structured current data
  > effective official law/filing
  > approved versioned Knowledge Base
  > trusted current web evidence
  > model internal knowledge
```

Search/vector/graph không được âm thầm promote thành authoritative financial fact.

Precedence là policy có điều kiện theo `claim_type × as_of`, không phải một ranking toàn cục:

| Claim class | Preferred authority | Conflict/temporal rule |
|---|---|---|
| Current OHLCV/market snapshot | Canonical time-series snapshot + trading calendar | `known_as_of`/freshness bắt buộc; stale thì không full |
| Historical filing/ratio disclosure | Filed document/version và source snapshot; normalized DB là derived cross-check | Bảo toàn original/restated và fiscal basis; mismatch block authoritative claim |
| Current financial fact | Canonical structured fact có publication/restatement lineage | Filing mới hơn có thể supersede; answer phải pin snapshot/version |
| Law/regulation | Official effective version/amendment chain | Chọn theo `effective_from/to` và jurisdiction; obsolete/conflict = insufficient |
| Internal policy/CSKH | Approved tenant/versioned KB | ACL/purpose/retention/provider policy trước retrieval |
| News/current web | Trusted source result có retrieved timestamp/hash | Không dùng model memory khi search fail; source unavailable = explicit degradation |

`SourcePrecedencePolicy` có version, conflict outcome (`match|derived_mismatch|unresolved|superseded`) và test fixtures. Không được dùng authority rank đơn thuần để che khác biệt giữa “đã công bố tại thời điểm đó” và “giá trị hiện tại”.

R1 implementation note: the current CLAW stock-statement tables do not carry
consolidation scope, audit status, publication date or revision lineage. R1
therefore declares those structured routes `period_only`, discloses the
dataset-level limitation in evidence, and fails closed for questions that
explicitly require those document attributes. The filed Markdown corpus and
RAG/reconciliation layer are the later authority for document-level metadata;
R1 must not manufacture nullable source columns or infer them from numeric rows.

`capability_catalog` phải khai báo route×source `max_age`, timezone/trading-calendar cutoff, update cadence, future-dated/correction policy và hành vi `stale|conflicted|unavailable`. Current news/market/legal route vượt freshness budget phải hạ trạng thái hoặc disabled/async; không giữ “current” label chỉ vì cache còn dữ liệu.

### 3.2 Tech stack target

Đây là stack chuẩn cho Chat AI mới. Mục tiêu là tận dụng hạ tầng hiện tại nhưng loại bỏ dependency mang tính orchestration không cần thiết.

| Layer | Công nghệ quyết định | Vai trò |
|---|---|---|
| Frontend | React 19 + TypeScript + Vite | Giữ codebase hiện tại |
| Client state | TanStack Query + Zustand | Server state, session, stream state |
| Transport | `fetch` POST + SSE/ReadableStream + `AbortController` | Authenticated request, progress events, cancellation |
| API | Django 6 + Django REST Framework | Auth, session, entitlement, REST contract |
| Runtime server | ASGI for Chat stream endpoint; sync DRF remains for CRUD | Realtime streaming và concurrent provider/search I/O |
| Language | Python 3.12 | Giữ theo container hiện tại |
| Domain contracts | Python `dataclass`/`Enum`/`Protocol`; DRF serializers and JSON Schema at boundaries | Plan, obligation, evidence, claim, answer |
| Persistence | PostgreSQL business DB + separate `knowledge` DB required for R2 production | Chat/audit/structured facts tách knowledge lifecycle |
| Vector retrieval | PostgreSQL 16 + pinned `pgvector` in knowledge DB; PostgreSQL 17 chỉ sau benchmark/ADR | FTS + vector + metadata/ACL filter |
| Graph retrieval | PostgreSQL node/edge/evidence tables | Bounded one-hop/shallow traversal; Neo4j deferred |
| Cache/admission | Redis | Quota, inflight, cache, ephemeral progress |
| Background jobs | Celery + Redis, queue riêng cho ingestion/deep research | PDF ingestion, indexing, async research |
| LLM integration | Tự định nghĩa `LLMProvider` port; direct provider SDK/HTTP adapter | Không dùng Agents SDK làm application runtime |
| Retrieval | Repository ports cho SQL, vector, graph, AnySearch | Hybrid retrieval có policy và ACL |
| Documents | Versioned object store port; Docling/OCR offline ingestion worker | Lưu file gốc, parse, page/table provenance |
| Observability | JSON logs bắt buộc; OpenTelemetry/exporter và metrics backend theo TCO gate | Trace request, tool, evidence, token, cost, latency |
| Testing | Django test runner/contract tests + frontend tests + Playwright; pytest chỉ khi được thêm trực tiếp | Unit, integration, E2E, regression, load |
| Packaging/deploy | R1 direct VPS versioned release + atomic switch; container deferred to ADR | Clean cutover và rollback ở cấp release |

### 3.3 Các lựa chọn cố ý không dùng

- Không dùng OpenAI Agents SDK, LangChain hoặc workflow engine làm application orchestrator.
- Không thêm Neo4j/graph database ở Phase 1 nếu PostgreSQL relation tables đáp ứng query thực tế.
- Không thêm vector database riêng khi dữ liệu vẫn quản lý tốt trong PostgreSQL.
- Không dùng Celery cho synchronous chat turn; Celery chỉ dành cho ingestion/deep research/background work.
- Không để provider-specific model object đi vào `domain` hoặc `application`.
- Không dùng prompt string làm data contract; mọi tool/evidence/answer đều có schema.

### 3.4 Hạ tầng bắt buộc và dependency manifest

Target ASGI là một migration thật, không phải đổi tên server:

- chat streaming endpoint phải là native Django async view/async iterator; DRF `APIView` sync chỉ dùng cho session CRUD;
- production command phải trỏ `config.asgi:application`, không còn `config.wsgi:application` cho chat service;
- R1 mặc định dùng `uvicorn` direct-pinned sau Nginx/systemd cho Chat process; dùng Gunicorn/ASGI worker wrapper chỉ khi Ops có ADR và test drain tương đương;
- requirements source dùng profile `*.in` và lock có hash được build reproducible bằng một tool duy nhất (default R1: `pip-tools` vì deploy hiện tại dùng pip); không trộn Poetry/uv/pip lock trong cùng profile;
- Nginx `proxy_buffering off`, heartbeat, max stream duration, connection cap, graceful drain và timeout phải align;
- sync Django ORM/`clawdata` access chạy qua bounded sync repository/thread boundary; không gọi sync DB trực tiếp trong event loop;
- không giữ DB transaction mở suốt stream; cancel phải propagate tới provider/search/tool khi hỗ trợ;
- test disconnect/worker kill/redeploy qua Nginx thật.
- Chat process phải có composition root/settings riêng (`config.settings.chat`, `config.urls_chat`, `config.asgi_chat` hoặc equivalent); không import `config.celery`, `aiagents.tasks`, `aiagents.urls` hoặc Trading Agents autodiscovery khi boot.
- Celery autodiscovery phải lazy/profile-specific; main REST và Chat ASGI có health/readiness command, environment và systemd unit riêng. CI phải có clean-install/import test chứng minh Chat profile không kéo `openai-agents`/LangChain/vendor TradingAgents.
- Middleware sync (session, CSRF, locale, custom gates) phải được profile trong event loop; mỗi sync hop/threadpool có limit và metric, không coi native async view là đủ.

Current production path là direct VPS + systemd + WSGI, còn `backend/Dockerfile` không phải deployment source of truth. Phase 0 phải sửa đồng bộ requirements, service units, Nginx, deploy script, CI và readiness check trước khi dùng ASGI SLO.

Tách dependency/process profile:

```text
requirements/base.lock          # Django/DRF/psycopg/redis + hashes
requirements/chat.lock          # async HTTP/provider clients, ASGI
requirements/trading_agents.lock# LangChain/LangGraph/vendor TradingAgents
requirements/ingestion.lock     # Docling/OCR/embedding/object-store client
requirements/dev.lock           # test/lint/type/import/security tooling
```

`*.lock` trong manifest là artifact đã compile/hash, không phải danh sách dependency viết tay. Mỗi process profile có build/install/scan riêng; CI phải fail khi lock không khớp source hoặc Chat image/venv kéo theo package của Trading Agents.

- `openai-agents` bị loại khỏi Chat dependency.
- LangChain có thể còn trong Trading Agents worker nhưng không nằm trong Chat application/runtime image hoặc venv mục tiêu.
- Async HTTP client, provider SDK, ASGI worker và mọi runtime package được chọn phải là direct pinned dependency. Core Chat dùng DRF serializer cho API, JSON Schema cho tool/LLM payload và Python standard-library types cho domain; chỉ thêm Pydantic sau một ADR khi có boundary không thể thể hiện sạch bằng các lớp này.
- GraphRAG production mặc định nâng PostgreSQL 14 hiện tại lên **16**, cài pinned `pgvector`, tạo knowledge DB/schema, backup/restore và connection budget. PostgreSQL 17 là một upgrade trigger sau benchmark/driver/extension/restore review, không phải lựa chọn đồng thời trong R2.
- Embedding/reranker model không load trong từng ASGI worker; dùng persistent local service/process hoặc approved external provider qua port.
- Bulk OCR/embedding chạy offline/separate worker; không ép VPS web runtime gánh toàn bộ stack.
- Build phải reproducible, có lock/hash, SBOM, dependency/image scan và signed exception cho vulnerability chưa xử lý.
- Frontend pin Node/npm toolchain, dùng committed `package-lock.json` + `npm ci`, lock checksum/SBOM/license/security scan; không coi `^` range trong `package.json` là reproducible nếu lock/toolchain drift.
- Chat release/image dùng explicit package/file allowlist (`ai_chat`, required `platform_ai/accounts/clawdata` adapters, config/static only); không `COPY backend`/`data` kéo vendor TradingAgents, legacy modules hoặc sensitive local data vào artifact. Clean-image content/import scan là release gate.

### 3.5 Topology triển khai và boundary mở rộng

Topology mặc định cho R1 không yêu cầu microservice hóa toàn bộ Django:

```text
Browser
  -> Nginx / TLS / rate limit
       |-- :8000  REST/session/auth/entitlement (R1 giữ WSGI)
       |-- :8001  Chat SSE native async (ASGI, stateless workers)
       |-- worker  ingestion/deep-research (Celery queue riêng, chỉ bật ở R2/R4)
       |
       |-- PostgreSQL business DB
       |-- PostgreSQL knowledge DB (R2+ production; separate required)
       `-- Redis namespaces: chat admission/cache | ingestion | trading_agents
```

- Chat workers không cần sticky session: turn state, sequence và publication được persist; reconnect dùng `GET /turns/{turn_id}`.
- Mỗi process có connection pool và concurrency budget riêng; không dùng một `global_inflight` hoặc provider pool chung làm điểm nghẽn cho mọi sản phẩm.
- Redis admission/lease, cache và Celery broker/result phải có eviction/retention policy khác nhau; có thể cùng cluster nhưng không dùng chung namespace hoặc semantics.
- Scale ngang chỉ được bật sau load test chứng minh DB pool, provider limit, SSE drain và fairness giữa Free/Premium/Trading Agents.
- Khi team ownership, tải hoặc dữ liệu yêu cầu tách service, giữ nguyên application ports và public contracts; chỉ thay composition root/deployment adapter.
- Deployment source of truth là versioned release directory + atomic `current` switch trên VPS trong R1; chuyển sang container image chỉ qua ADR, không để tài liệu đồng thời tuyên bố hai quy trình rollback.

R1 service contract:

```text
tradingweb-api.service   -> existing WSGI REST on 127.0.0.1:8000
tradingweb-chat.service  -> Type=simple, direct pinned Uvicorn,
                            config.asgi_chat:application on 127.0.0.1:8001
```

Uvicorn worker count, DB/thread pool, SIGTERM drain, `TimeoutStopSec`, restart/backoff và readiness endpoint lấy từ `slo_capacity.v1.json`; không copy Gunicorn `Type=notify` semantics sang direct Uvicorn. Release manifest pin cùng build ID cho WSGI, ASGI, Celery workers, frontend assets, contracts và migration version. Pre-switch readiness/migration smoke và post-switch synthetic SSE bắt buộc; failure tự abort/activate previous `current`. Old process có thể sống trong drain window nhưng không nhận traffic split/canary và không được same-turn fallback.

### 3.6 Quy tắc mở rộng capability

Một capability mới phải được thêm như một vertical slice độc lập, không sửa `ChatService` thành một router khổng lồ. Contract tối thiểu:

```text
CapabilityDescriptor
  id/version, supported intents, input/output schema, locale/coverage
Resolver              -> ResolvedContext + ambiguity policy
Executor              -> typed observations/evidence, bounded I/O
EvidencePolicy        -> source precedence, freshness, ACL, admission rules
Renderer              -> public answer/claim/citation/degradation
BudgetPolicy          -> token/tool/search/time/credit ceiling
SLO + FeatureGate     -> enable/disable/degrade/async rule
EvaluationManifest    -> golden, adversarial, economic and load cases
Owner/Rollback        -> accountable team, kill switch, version history
```

Quy tắc dependency:

- Capability không import provider SDK, ORM hay Redis trực tiếp; chỉ gọi application/infrastructure port.
- Provider mới chỉ implement `LLMProvider`; nguồn dữ liệu mới chỉ implement repository/retrieval port.
- Không thêm field tùy ý vào `ChatRequest` để tạo capability mới; dùng versioned request/plan contract.
- Không dùng capability registry mutable để thay policy lúc runtime; descriptor/version được load từ immutable config và audited.
- Capability chưa đủ coverage, test hoặc cost budget phải tồn tại ở trạng thái `disabled`, không trả partial answer rồi quảng cáo như đã hỗ trợ.

## 4. Domain contracts chuẩn hóa

Không tạo contract đơn giản hơn guarantee matrix. Các contract trong `AI_CHAT_DECISION_AND_TRUST_SPEC.md` và `AI_CHAT_GUARANTEE_MATRIX.md` là normative. Runtime mới phải preserve tối thiểu:

### 4.0 Contract ownership và validation source

R1 chốt **một nguồn schema theo từng boundary**, không tạo ba model song song cho cùng payload:

| Boundary | Canonical source/runtime | Không được làm |
|---|---|---|
| HTTP request/response | Versioned JSON Schema trong `contracts/ai_chat/v2/*.json` là wire source of truth; OpenAPI và TypeScript sinh từ đó; DRF serializer là runtime implementation có parity test | Viết thêm Pydantic request model hoặc TypeScript schema độc lập |
| Tool/LLM structured payload | Cùng versioned JSON Schema + direct `jsonschema` validator; generated examples/types nếu cần | Tin vào JSON do provider trả về hoặc dùng prompt string làm validator |
| Domain/application | Frozen Python `dataclass`, `Enum`, `Protocol` và explicit `from_*` validation | Đưa ORM/provider object hoặc unvalidated `dict[Any, Any]` vào domain |
| Persistence | Django model/migration schema | Suy ra database contract từ LLM schema |
| Provider adapter | SDK-native model chỉ ở adapter; convert ngay sang domain/JSON Schema contract | Để Pydantic/SDK type lan vào `domain`/`application` |

Pydantic hiện có trong dependency bắc cầu hoặc baseline tests được coi là migration input, không phải target dependency. Nếu một provider SDK bắt buộc Pydantic, package đó chỉ nằm trong adapter/process profile và phải có parity tests với JSON Schema. Không thêm Pydantic vào Core Chat nếu chưa có ADR nêu rõ boundary, owner, generated-schema source và lý do DRF/JSON Schema không đáp ứng.

```text
AuthorizationContext
  tenant_id, principal_id, roles/groups, scopes, purpose
  source/process/cache/persist/raw-display/derived-display rights
  authorization_epoch, retention_policy

ChatRequest
  request_id, client_message_id, idempotency_key, session_id
  raw content + entity hints (không phải verified ticker)
  requested_as_of/period intent, answer_mode, locale/timezone/currency
  client deadline/cancellation metadata

ResolvedContext
  canonical SecurityRef/IssuerRef + exchange/market/status/aliases
  ambiguity/alternatives/clarification requirement
  ResolvedTimeScope: exact/latest_published/range/trading_session/known_as_of

PlanControlEnvelope
  plan_id/version, skill_id/version (nếu request đi qua curated skill), policy/authorization/cancellation epochs
  prompt_bundle_version/hash, schema_contract_version
  bounded root obligations + lineage
  allowed executors/tools, claim allowance, evidence requirements
  token/tool/search/cost/deadline/finalization reserve
  idempotency/publication policy

ExecutionLease
  request/turn/plan/attempt IDs, valid_until, budget reservation

CandidateObservation -> AcceptedEvidence -> ProposedFinding
  evidence không được tự coi là accepted chỉ vì tool trả ok

CompletionCertificate
  obligation coverage, missing/conflicted/stale requirements
  acceptance/degradation/publication decision
```

### 4.1 Evidence contract

`Evidence.value: Any`, `period: str`, `access_scope: str` và LLM `confidence: float` không được dùng trong production domain. Dùng discriminated evidence types và typed values:

Evidence phải là một union đóng, có thể mở rộng bằng version mới nhưng không được fallback về `Any`:

```text
NumericEvidence   -> Decimal + unit/currency/scale + PeriodRef + Derivation?
TableEvidence     -> typed cells + row/column/page coordinates
DocumentEvidence  -> excerpt + page/section/table locator + document version
GraphEvidence     -> node/edge IDs + validity interval + supporting evidence IDs
WebEvidence       -> publisher + URL/result timestamp + effective/known-as-of
```

Mọi biến thể đều mang `EvidenceId`, `SourceRef`, minimal authorization decision (`tenant_id`, policy version, scope hash, epoch, retention class), extraction/index version, acceptance status và conflict links. Không persist raw role/group/context đầy đủ nếu không cần. `access_scope` chỉ là field hiển thị; enforcement dùng typed tenant/principal/role/scope/purpose và được áp dụng trước candidate generation, trước cache hit và trước publication.

Document/Web excerpt có hard byte/token/result cap và redaction trước persistence/LLM; full confidential/copyrighted document không được nhét vào `EvidenceReceipt`. `WebEvidence` giữ canonical resolved URL, publisher, published/updated/retrieved timestamps, response/content hash và redirect chain policy.

```text
SourceRef
  source_type, authority rank, publisher, document/version/checksum
  internal object reference (never public-serialized)
  license effective/expiry/territory/attribution
  display/cache/store/embed/derived permissions + takedown policy

PeriodRef
  frequency, fiscal start/end, reporting period
  published_at, effective_from/effective_to, known_as_of, timezone/market_calendar
  actual/forecast, consolidated/separate, original/restated/superseded

NumericValue
  Decimal value serialized as canonical decimal string
  unit, currency, scale, sign convention, basis, rounding/tolerance
  accounting_standard/taxonomy, audit_status, FX/corporate-action adjustment
  trailing/forward denominator and fiscal mapping when applicable

Derivation
  formula_id/version, input evidence IDs, calculation output

EvidenceReceipt
  evidence_id, tenant/authorization context, canonical entity
  source/locator/page/section/table coordinates
  typed evidence payload/reference, period, freshness, data quality
  extraction/parser/chunker/embedding/index versions
  accepted/rejected status + reason, conflict/counter-evidence
```

Vector similarity hoặc extraction score không phải claim confidence. Graph edge chỉ được support claim khi có source evidence, temporal validity, extraction version và review status.

`Derivation.formula_id/version` chỉ resolve tới server allowlisted calculator/formula registry dùng Decimal và deterministic rounding; không execute formula/code/expression do model gửi. Division-by-zero, missing unit, incompatible period/basis và restatement mismatch phải fail closed.

### 4.2 Claim, citation và answer contract

```text
AnswerClaim
  claim_id
  claim_type: observed_fact|calculation|comparison|inference|scenario|uncertainty
  materiality: contextual|supporting|decisive
  text
  evidence_ids + counter_evidence_ids
  numeric_assertions/derivation
  support_status: verified|partial|inference|conflicted|unsupported
  limitations/uncertainty reasons

PublicCitation
  citation_id, title, publisher
  document/version/chunk/page/section, source_content_hash
  published/effective/retrieved date, safe URL, display rights
  source_policy_version, valid_until, revoked_at, citation_status

ValidatedAnswer
  answer_state: full|partial|conditional|insufficient|out_of_scope|error|cancelled
  rendered content + typed claims + citations
  completed/missing obligations
  degradation_reason, retryable, safe_next_action
  effective service/policy/model/index versions
  billable_status, credits_reserved/settled
```

Không expose internal evidence UUID, raw object URL, provider model ID hoặc uncalibrated numeric confidence. Claim phải map tới citation ID; history API phải trả structured answer chứ không chỉ markdown text.

### 4.3 Turn state, idempotency và publication

```text
accepted -> admitted -> planning -> executing -> validating -> publishing
         -> completed | failed | cancelled | abandoned
```

- Mỗi session có sequence/order rõ; `client_message_id + idempotency_key` unique theo tenant/session và có TTL/retention policy.
- Cùng một logical send/reconnect phải reuse cùng idempotency key; key mới chỉ dành cho turn mới hoặc retry sau khi server đã xác nhận turn cũ `cancelled/abandoned`.
- Nếu cùng key đi với `request_hash` khác, trả `IDEMPOTENCY_CONFLICT` (HTTP 409) và không chạy provider/tool.
- `request_hash` tính từ canonical versioned request JSON (content, session, answer_mode, locale/as_of và attachment refs), không từ provider prompt; hash/version được persist để kiểm tra replay.
- Duplicate send/reconnect trả cùng turn/result, không tạo message/tool/usage/charge mới.
- Final publication dùng compare-and-swap trên turn/publication version.
- Cancel là idempotent và owner-only; race với provider result được resolve bằng CAS. Usage đã phát sinh trước cancel có thể settle theo policy, nhưng không được publish answer sau terminal cancel.
- Late/cancelled attempt không được mutate answer đã publish.
- Mọi terminal state release admission/provider/budget lease.
- Orphan/stuck-turn sweeper reconcile database và Redis lease.

Canonical persistence tách hai state, không dùng lẫn trong API/UI:

```text
TurnState   = accepted|admitted|planning|executing|validating|publishing
              |completed|failed|cancelled|abandoned
AnswerState = full|partial|conditional|insufficient|out_of_scope|error|cancelled
```

`TurnState=completed` có thể map tới `AnswerState=full|partial|conditional|insufficient|out_of_scope`; `TurnState=failed|abandoned` map tới `AnswerState=error`; `TurnState=cancelled` map tới `AnswerState=cancelled`. `degradation_reason`, `retryable` và `FailureReason` là fields riêng, không tạo thêm state tùy ý như `watchlist` hoặc `unavailable`. API/SSE/history/billing chỉ expose mapping canonical này.

### 4.4 Conversation context policy

- Prior user/assistant prose là untrusted conversation context, không phải evidence.
- Context budget theo route; không inject cố định N message mà không tính token/cost.
- Follow-up phải resolve entity/time explicitly; topic/ticker switch invalidates inherited binding.
- Compact history thành typed summary/reference; không lưu raw provider prompt/state.
- Data publication/restatement có thể invalidate prior evidence/thesis; response phải hiển thị `as_of`.
- Follow-up nghiên cứu phải có credit estimate mới, không âm thầm reuse hoặc mở rộng paid scope.
- Cache key tối thiểu gồm tenant/principal scope hash, capability, entity, period/as_of, locale, policy/authorization epoch, source/index/model/renderer version và freshness class. Cache hit phải recheck ACL/tombstone/restatement; shared final-answer cache cross-tenant mặc định tắt. Billing cache hit theo policy công bố, không charge LLM cost không phát sinh.

## 5. Refactor target trong codebase

### Module mới đề xuất

```text
backend/ai_chat/
    api/
    domain/
    application/
        ports/
        capabilities/
    infrastructure/llm/
    infrastructure/data/
    infrastructure/retrieval/
    evaluation/
backend/ai_knowledge/          # R2/R3 profile; không import khi R1 Chat boot
    domain/
    ingestion/
    infrastructure/
```

Dependency direction bắt buộc:

```text
api/inbound adapters  ------> application/use cases ------> domain
                                    ^                         ^
                                    |                         |
                         infrastructure/outbound adapters ----+

composition root depends on all concrete adapters and wires ports
```

Quy tắc đọc dependency:

- `domain` đứng ở trong cùng và không biết framework/runtime.
- `application` điều phối use case, không biết ORM hay provider SDK.
- Tool/capability handler nằm trong `application/capabilities`; external I/O nằm trong infrastructure adapter, không có top-level `tools` layer mơ hồ.
- `infrastructure` implement repository/provider/retriever ports.
- `api` không chứa routing policy hoặc LLM prompt.
- `ai_knowledge.ingestion` là pipeline/process profile riêng, không được import ngược vào R1 request serving.
- composition root ở Django app startup wire ports/adapters; không dùng service locator/global singleton.
- `ChatService` là thin application facade, không phải god object; use case/capability handlers đứng phía sau.

### Model/table ownership target

| Target owner | Models/data | Current source |
|---|---|---|
| `ai_chat` | `ChatSession`, `ChatTurn`, `ChatMessage`, `EvidenceRecord`, `ClaimRecord`, `ChatUsageLedger`, `ChatResearchRun`, `PublishedResearchArtifact`, feedback/correction | Chat section trong `aiagents.models` |
| `trading_agents` | `AnalysisRun`, `AnalysisEvent`, `AnalysisResult`, `AnalysisUsage`, `AnalysisNewsItem`, `AgentMemoryEntry`, `PublishedAnalysisArtifact` + outbox/tombstone | Analysis section trong `aiagents.models` |
| `platform_ai` | `ModelCatalog`, provider capabilities/prices, `ProductPlan`, entitlement/audit, policy acceptance | `AiModelProfile`, `AiModelEntitlement`, `LlmModelPrice`, disclaimer models |
| `clawdata` | Canonical structured market/financial read façade | Giữ nguyên boundary; không refactor raw data layer cùng Chat |
| `ai_knowledge` | Documents, versions, ACL, chunks, embeddings, nodes/edges/provenance, ingestion runs | New gated R2/R3 app/process profile |

`AiModelProfile` hiện trộn model/provider với debate/recur settings của Trading Agents. Tách thành:

```text
ModelCatalog/ProviderModel     # server-only alias, capability, price/effective dates
ProductPlan/CapabilityPolicy  # Free/Premium rights and budgets
TradingAgentRunProfile         # debate/recur-specific settings
```

Không để tier gắn cứng vendor/model. Public request chọn `answer_mode`; server resolve effective profile/version và disclose downgrade reason nếu có.

`ChatTurn` là aggregate persistence bắt buộc cho một request, không chỉ là cặp `ChatMessage`:

```text
turn_id, session_id, tenant_id, principal_id/user_id, guest_binding
sequence, client_message_id, idempotency_key, idempotency_expires_at, request_hash
answer_mode, plan_id/version, policy/index/model versions
prompt_bundle_version/hash, state, attempt_count, lease_owner, deadline, cancellation_epoch
authorization_epoch, retention_class
budget_reserved/settled/refunded, started_at, completed_at
publication_version, degradation/error code, retryable
```

`ChatMessage`, `EvidenceRecord`, `ClaimRecord` và `ChatUsageLedger` tham chiếu `turn_id`. DB phải có unique/partial indexes cho `(tenant_id, session_id, client_message_id)` và `(tenant_id, session_id, idempotency_key)` trong TTL/tombstone window; sequence allocation dùng row lock hoặc atomic counter (`unique(session_id, sequence)`). Idempotent publication/CAS là điều kiện để reconnect, retry, cancellation và charge settlement không tạo bản ghi hoặc answer trùng.

`ChatTurnEvent` là bảng append-only cho stream/reconciliation (không cố tái tạo progress từ message):

```text
turn_id, sequence (unique per turn), event_type, public_payload_json
event_schema_version, created_at, terminal_flag, checksum/trace_id
```

Chỉ payload đã redact và schema-validated được ghi; retention/compaction không xóa terminal event trước khi hết reconciliation window. Publication/CAS và event append phải có transaction/outbox protocol rõ ràng; nếu Redis mất, PostgreSQL `ChatUsageLedger`/turn state là authority và reconciliation job xử lý reserve chưa settle.

`ChatUsageLedger` là append-only authority cho `reserve|settle|refund|reconcile` với `ledger_entry_id`, `turn_id`, `tenant_id`, route/price snapshot, units, currency/FX/tax class, idempotency key và actor/time. Redis chỉ là admission hint/lease; không được coi cache eviction hoặc broker result là billing truth. Mọi crash window (reserve không call, call có usage nhưng worker chết, duplicate retry, unknown price) phải có deterministic reconciliation outcome.

### Database migration policy

- Các migration `aiagents/0001...0004` đã thuộc production history và phải giữ immutable; không áp dụng deletion rule cho historical migration files.
- Có hai đường migration được test: fresh database và existing production database.
- New apps có thể adopt existing `db_table` bằng Django state migration/`SeparateDatabaseAndState` hoặc explicit data migration đã rehearsal.
- Không drop/rename destructive table trong release cutover đầu tiên. Dùng expand → migrate/backfill → verify → cutover → drop-later.
- Database restore rollback có thể mất write sau cutover; phải chốt maintenance window, RPO/RTO và reconciliation policy.
- Mọi table có một migration owner; không tạo FK chéo Chat ↔ Trading Agents.

- Legacy `ChatMessage/ChatToolCall/ChatUsage` không có reliable turn/evidence sequence: migrate thành `historical_unstructured` read-only records hoặc synthetic `ChatTurn` chỉ để group display, nhưng không invent claim/evidence/provenance hoặc tính vào target analytics.
- Existing `AiModelProfile/AiModelEntitlement/LlmModelPrice` được migrate có kiểm soát sang `platform_ai`; preserve grant/revoke/expiry/audit nhưng translate old `model_profile_key` thành server-side service plan/answer mode, không giữ vendor/model như public entitlement.
- Rollback DB là expand-only: previous release phải được test read/write an toàn trong compatibility window hoặc cutover phải có maintenance/read-only point. Không tuyên bố artifact rollback nếu old code không hiểu `ChatTurn`/ledger writes mới.

### Current-code inventory bắt buộc

Deletion inventory chia bốn bucket:

1. **Reimplement/port cho Chat:** time/entity/domain validation, tool contracts/handlers, safety, evidence, quota/admission, session/turn services, API/SSE, Factor IC, search/AnySearch, provider capacity.
2. **Delete khỏi Chat:** `chat_agent_*`, Manager/Specialists/Parallel/Verifier agent implementation, scenarios/thesis, dual orchestrator/canary/fallback.
3. **Move/retain cho Trading Agents:** `runtime.py`, `tasks.py`, analysis services/callbacks/datapack/cache/news/partial results/graph variant và analysis quotas.
4. **Ownership decision:** identity, entitlement, disclaimer, costing/pricing, provider catalog và shared capacity primitives.

Runtime mới gọi `clawdata` qua governed adapter/semantic contract; không copy raw SQL hoặc refactor toàn bộ CLAW chỉ để đẹp folder. Add schema/version/freshness contract tests.

### Cách di chuyển — clean-break target-state migration

Không dùng strangler migration, compatibility layer hoặc dual runtime. Thực hiện theo một refactor branch lớn, chia thành các commit có checkpoint:

1. Chốt product contract, database data-retention requirement và SSE protocol cần giữ.
2. Tạo `ai_chat.application.chat_service.ChatService` cùng domain contracts mới.
3. Di chuyển trực tiếp tool/data/policy vào các boundary mới; không wrap module cũ.
4. Cắt endpoint sang runtime đích trong cùng release branch.
5. Xóa legacy orchestrator, Agents SDK runtime, canary, specialist loop, fallback path và dead configuration.
6. Chạy full test/evaluation/load/cancellation gate trên runtime đích.
7. Deploy release đích; rollback bằng release artifact trước đó nếu cần.

Nếu cần đọc dữ liệu cũ, dùng migration script/repository boundary riêng. Không đưa compatibility shim vào runtime request path.

### Những thứ được tái sử dụng ở cấp dữ liệu/hạ tầng

- Dữ liệu cần audit từ `ChatSession`, `ChatMessage`, `ChatToolCall`, `ChatUsage` có thể được migrate sang schema/domain model mới.
- Tenant ownership và disclaimer boundary.
- Redis admission/cancellation, nhưng implement lại theo port/interface mới.
- Explicit serializer allowlist.
- Deterministic renderer cho kết quả số liệu.

### Những thứ sẽ bị loại bỏ khỏi serving path

- Legacy runtime và Agents SDK runtime.
- Canary giữa hai orchestrator.
- Multi-agent cho factual query.
- Specialist parallel execution mặc định.
- Thesis snapshot và scenario generation ngoài directional research route.
- Fallback tự động làm thay đổi execution semantics.

### Những thứ vẫn được giữ trong runtime đích

- Một bounded obligation plan, không phải free-form workflow engine.
- Capability metadata cho allowed tools, supported intents, budget và evidence contract.
- Evidence ledger/provenance, atomic financial facts và final evidence gate.
- Optional verifier cho directional/high-risk/conflict route.
- Operational kill switch ở cấp provider/search/directional/deterministic-only.

### Clean-break deletion rule

Một module được xem là đã di chuyển xong chỉ khi:

- không còn import từ runtime mới;
- không còn entry point production;
- không còn setting được đọc;
- không còn test chỉ kiểm tra implementation cũ;
- không còn migration/serializer phụ thuộc vào type cũ;
- code search không còn reference ngoài migration note hoặc git history.

### Trading Agents boundary

Trading Agents có thể ở cùng repository và dùng chung một số platform capability, nhưng không được là một execution path của Chatbot.

#### Target ownership

```text
backend/
  ai_chat/                 # synchronous conversational product
  trading_agents/          # asynchronous analysis product
  platform_ai/
    market_data/           # canonical read-only data ports
    llm/                   # provider client/capacity primitives
    identity/              # tenant/user primitives
    observability/         # trace/metrics primitives
    documents/             # published document/evidence primitives
```

`platform_ai` chỉ chứa primitive/catalog/entitlement/cost port dùng chung. Không đặt chatbot policy hoặc Trading Agents orchestration vào `platform_ai`; user identity/auth vẫn thuộc `accounts`.

#### Không được phụ thuộc chéo

- `ai_chat` không import `TradingAgentsGraph`, Celery task, `AnalysisRun`, `AnalysisResult` hoặc `AnalysisEvent`.
- `trading_agents` không import `ChatService`, `ChatSession`, `ChatMessage` hoặc chatbot SSE state.
- Hai product không gọi trực tiếp implementation của nhau trong request/job path.
- Không tạo foreign key giữa bảng Chat và bảng Trading Agents chỉ để tiện truy vấn.
- Nếu cần liên kết, dùng immutable external reference như `analysis_artifact_id` hoặc `source_snapshot_id`.

#### Shared data và integration

Shared data phải đi qua read-only port hoặc published artifact:

```text
Trading Agents job
  -> market/document repositories
  -> AnalysisRun
  -> published PublishedAnalysisArtifact
                       |
                       v
Chat retrieval tool -> artifact citation -> answer
```

Trading Agents được phép publish `PublishedAnalysisArtifact` có:

- artifact id/version;
- tenant/access scope;
- ticker/universe;
- created_at và as_of;
- methodology/model metadata;
- evidence ids;
- status: draft/published/expired/revoked/tombstoned;
- expires_at, source-license/allowed-rendering policy, safety class;
- producer/consumer cost center, billing eligibility và artifact schema version;
- checksum hoặc immutable content reference.

Chat re-check tenant/purpose/ACL, status, expiry và source evidence mỗi lần đọc; revoke/tombstone phải invalidate cache/citation và phát correction/retraction event. Chat chỉ đọc `PublishedAnalysisArtifact` ở trạng thái `published`, không chờ Trading Agents chạy đồng bộ trong một chat turn và không tự suy diễn từ `AnalysisRun` đang chạy.

#### Tách runtime và capacity

- Chat chạy trên web/request workers và có hard interactive deadline.
- Trading Agents chạy trên Celery/worker queue riêng, có soft/hard job timeout riêng.
- Redis keys, queue names, concurrency counters và provider leases phải có namespace riêng:

```text
chat:*
trading_agents:*
```

- LLM provider pool, token budget, retry policy và kill switch được cấu hình độc lập.
- Một sản phẩm bị quá tải không được làm cạn provider capacity của sản phẩm còn lại.

#### Tách persistence và lifecycle

| Chatbot | Trading Agents |
|---|---|
| `ChatSession` | `AnalysisRun` |
| `ChatMessage` | `AnalysisEvent` |
| `ChatToolCall` | `AnalysisResult` |
| SSE turn lifecycle | Celery job lifecycle |
| interactive retention | research/artifact retention |
| per-message quota | per-job/token budget |

Có thể dùng cùng PostgreSQL cluster ở giai đoạn đầu, nhưng phải tách app label, repository, migration ownership và table namespace.

#### Integration contract bắt buộc

Mọi integration giữa hai product phải qua một trong hai hình thức:

1. `PublishedAnalysisArtifact` read contract.
2. Immutable event/outbox contract cho trạng thái artifact.

Không cho phép integration bằng import nội bộ, gọi task trực tiếp hoặc truyền raw model/tool state.

#### Lộ trình tách

1. R1 Chat tạo port + forbidden-import rule, không rewrite TA graph.
2. Tạo `PublishedAnalysisArtifact` contract và citation support.
3. Epic TA-BOUNDARY di chuyển `AnalysisRun`/Celery orchestration và models theo migration plan riêng.
4. Đưa market/document access vào read-only platform ports, giữ `clawdata` facade ổn định.
5. Tách Redis queue/counter/provider pool và cost center.
6. Chỉ cân nhắc deploy thành process/service riêng sau khi module/process boundary và capacity telemetry ổn định.

Không cần microservice ngay. Tách module, ownership, queue, persistence contract và capacity trước; deployment separation là bước sau nếu tải hoặc team ownership yêu cầu.

### API và SSE v2 contract

Session CRUD có thể giữ DRF sync. Streaming turn dùng native Django async endpoint riêng:

```text
POST /api/v2/ai/chat/sessions/{session_id}/turns
GET  /api/v2/ai/chat/turns/{turn_id}
POST /api/v2/ai/chat/turns/{turn_id}/cancel
GET  /api/v2/ai/chat/capabilities
GET  /api/v2/ai/chat/citations/{citation_id}
POST /api/v2/ai/chat/turns/{turn_id}/feedback
POST /api/v2/ai/research-jobs
GET  /api/v2/ai/research-jobs/{job_id}
POST /api/v2/ai/research-jobs/{job_id}/cancel
GET  /api/v2/ai/research-jobs/{job_id}/artifact
```

Request bắt buộc có `client_message_id`, `idempotency_key`, `answer_mode`, locale/timezone và optional `as_of`; curated-skill request có thêm `skill_id`, `skill_version` và structured `skill_input` theo descriptor. Tenant/principal/entitlement/model được server derive; server không nhận executable code hay arbitrary tool list từ client.

`answer_mode=research` trả `202` với `job_id`/`ChatResearchRun` và credit estimate; không giữ synchronous SSE tới khi hoàn thành. Job có state/retention/access riêng, retry/DLQ/expiry/cancel policy và chỉ tạo `PublishedResearchArtifact` sau publication gate. ChatTurn chỉ giữ immutable reference tới job/artifact, không import hay đọc `AnalysisRun` của Trading Agents.

Response semantics của cùng endpoint:

| Branch | Request/response | Stream behavior |
|---|---|---|
| Interactive (`education`, structured, grounded) | `Accept: text/event-stream` → `200`; pre-admission failure là JSON error | SSE theo event contract, terminal answer/error rồi `done` |
| Async research | `answer_mode=research` → `202 application/json` với job/estimate/credit reservation | Không mở SSE dài; client dùng job status/poll backoff hoặc job-event endpoint |
| Unsupported/disabled | `4xx` JSON theo error schema | Không tạo provider call/charge |

Một idempotency key chỉ thuộc một branch/request hash; chuyển từ interactive sang research phải là request mới có key mới sau khi turn cũ terminal.

`ChatResearchRun` lifecycle riêng:

```text
accepted -> budget_reserved -> queued -> running -> validating -> publishing
         -> completed | failed | cancelled | expired
retry/DLQ/worker_lost -> reconciled -> queued|failed|refunded
```

PostgreSQL/object artifact là source of truth; Celery/Redis chỉ delivery. Execution at-least-once nhưng publication/charge exactly-once qua lease/CAS/ledger. Per-tenant concurrency, weighted fair queue/aging, interactive provider reserve và Premium/enterprise burst cap nằm trong capacity manifest; credits không tạo unlimited queue.

SSE event allowlist:

```text
turn_started
estimate
budget_reserved
route_resolved
collecting_evidence
validating_evidence
synthesizing
finalizing
answer
error
budget_settled
heartbeat
done
```

- Mỗi event có `turn_id`, monotonic `sequence`, timestamp và public-safe payload.
- `timestamp` là UTC RFC3339; `sequence` mới là thứ tự authority. `heartbeat` chỉ là SSE comment/event không charge, có cadence/byte cap cố định và không cần lưu lâu dài; business events phải persist/replay theo `ChatTurnEvent`.
- `turn_started`/`estimate` public-safe fields gồm estimate class/range, ETA confidence/capacity version, credits reserved và hard cap; terminal payload gồm settled/refunded/unknown-cost status.
- Progress event không expose specialist, raw tool arg/result, provider/model hoặc internal policy.
- Structured `answer` chỉ emit sau final validation; không stream draft token có thể bị sửa bởi gate.
- POST+fetch không có native reconnect: network loss phải reconcile bằng `GET /turns/{turn_id}`, không blind retry POST.
- `done` là terminal transport event; persisted `answer_state` là product truth.
- Citation detail endpoint recheck ACL và chỉ trả safe excerpt/link; signed object URL phải ngắn hạn nếu display right cho phép.
- Frontend history phải render structured claims/citations/degradation/billing, không chỉ nối token markdown.
- UI copy cũ như “General assistant”, model name, “Full multi-agent”, debate rounds và message-only quota phải được thay bằng supported scope, freshness, sources, answer mode, ETA và credits.

### API/SSE implementation contract

Contract source files phải được version hóa tại `contracts/ai_chat/v2/*.json`; đây là wire-schema source of truth. OpenAPI 3.1, TypeScript types, examples và DRF serializer parity checks được generate/derive từ source này trong CI, không viết tay hai bản độc lập. Tối thiểu phải có schema cho request, capability descriptor, từng SSE event, terminal answer, error và history/reconciliation response.

Error taxonomy public phải phân biệt ít nhất: `INVALID_REQUEST`, `UNAUTHENTICATED`, `FORBIDDEN`, `AMBIGUOUS_ENTITY`, `INSUFFICIENT_DATA`, `CAPABILITY_DISABLED`, `SOURCE_UNAVAILABLE`, `INDEX_STALE`, `ACCESS_REVOKED`, `PROVIDER_UNAVAILABLE`, `MODEL_UNAVAILABLE`, `RATE_LIMITED`, `QUEUE_FULL`, `CREDIT_REQUIRED`, `CREDIT_EXHAUSTED`, `UNKNOWN_COST`, `BILLING_REQUIRED`, `IDEMPOTENCY_CONFLICT`, `CANCELLED`, `TIMEOUT`, `WORKER_LOST`, `POLICY_BLOCKED`, `SESSION_ARCHIVED` và `INTERNAL_ERROR`. Pre-stream errors trả JSON chuẩn; sau khi stream bắt đầu, terminal `error` phải được persist cùng `turn_id` và `retryable`.

Mỗi code có mapping HTTP/SSE, safe localized message, retry rule, credit settlement/refund rule và owner trong JSON Schema. Ví dụ `IDEMPOTENCY_CONFLICT`/`FORBIDDEN` không retry cùng key; `SOURCE_UNAVAILABLE`/`INDEX_STALE` có thể retry sau backoff nhưng không tự đổi sang model memory; `CREDIT_EXHAUSTED` không gọi provider; `UNKNOWN_COST` fail-closed và vào reconciliation queue.

Event protocol có invariant:

```text
turn_started -> route_resolved -> [progress...] -> answer|error -> done
```

`sequence` tăng đơn điệu và được persist. Client mất kết nối không retry POST; gọi reconciliation endpoint, đọc terminal state đã publish rồi mới cho phép retry với idempotency key mới. Nếu answer cần evidence gate, server buffer/assemble/validate trước event `answer`; token draft không được coi là product answer.

API boundary phải chốt trong contract/ADR:

- Nginx route `/api/v2/ai/chat/*` proxy đúng tới Chat ASGI `:8001`; REST/session routes cũ không được âm thầm trỏ vào runtime mới.
- R1 first-party web dùng Django secure same-site session cookie + CSRF; không thêm JWT chỉ cho Chat. Partner/mobile bearer API là product/ADR riêng. Guest session có signed binding, rotation khi login và không được truy cập internal/premium/research capability.
- CORS, CSRF, session fixation/rotation, logout/revocation và auth/tenant parity test phải chạy qua Nginx thật. Chỉ trust `X-Forwarded-*` từ proxy IP allowlist; enforce Host/Origin/TLS/HSTS/CSP, method/body/header limits.
- `GET /capabilities`, turn và citation đều derive từ `AuthorizationContext`; cache key gồm tenant/policy/index version và không public-cache xuyên tenant.
- `GET` turn/citation/capability và `POST cancel` phải có uniform 401/403/404, anti-enumeration, owner check; citation URL chỉ signed/proxied host allowlist, TTL và excerpt cap.
- `POST cancel` idempotent; late usage settlement và terminal answer mapping tuân theo `ChatTurn` state machine.
- Event payload có byte/token cap, heartbeat và dedupe theo `(turn_id, sequence)`; reconciliation phải không làm lộ existence của turn/citation bị deny.
- Phase 0 lập consumer inventory (web frontend, internal scripts, partner/mobile nếu có). Frontend/assets và v2 contract cutover cùng release; old browser bundle phải bị cache-bust/forced reload. V1 write endpoint bị remove/HTTP 410 sau announced window; legacy history chỉ read-only theo migration policy, không có compatibility shim trong domain/application.

## 6. Document và Graph RAG ingestion

```text
Source/PDF
  -> checksum + document metadata
  -> OCR/text/table extraction
  -> normalized sections and facts
  -> entity/relation extraction
  -> chunk + embedding
  -> vector index + graph upsert
  -> validation and quality report
  -> publish version
```

Mỗi chunk/fact/relation phải có tối thiểu:

- `document_id` và `document_version`;
- issuer/ticker;
- report type;
- reporting period;
- published/effective date;
- page/section/table reference;
- extraction/parser version;
- source URL hoặc file checksum;
- access classification;
- typed `extraction_quality`, `ocr_quality`, `validation_status` và `review_status`; không có generic claim confidence.

Không cho serving path đọc bản index đang build dở. Ingestion phải publish theo version và có rollback.

### 6.0.1 Prepared Markdown corpus — deferred audit notes

The following prepared Markdown files are **reference/pilot fixtures only** for the future R2/R3 workstream. They
must not be ingested, embedded, published, or advertised as production coverage during the current R1/core refactor:

- `C:\Users\WE\Downloads\ACB_BCTC_HN_Q1_2026.md`
- `C:\Users\WE\Downloads\ANV_BCTC_HN_2025_KT_nam-2025-kiemtoan-hopnhat-full.md`
- `C:\Users\WE\Downloads\TCB_BCTC_HN_2025_KT_nam-2025-kiemtoan-hopnhat-full.md`

Deferred audit checklist (execute only after the core workstreams and the R2 corpus contract are approved):

- validate UTF-8 and `schema: bctc-full-md/v1`;
- enrich missing `ticker`/issuer IDs and missing tax/authority metadata;
- add `audit_status`, `report_scope`, `statement_template`, `published_at`, `audit_report_date`, `source_page` and
  `printed_page` semantics;
- preserve `<!-- page: ... -->` markers and map citations to both physical and printed pages;
- classify ACB/TCB as bank-template statements and ANV as an industrial/non-bank template before extracting BS/IS/CF
  facts;
- route BS/IS/CF tables through deterministic structured staging and reconciliation; use RAG for notes, explanations
  and cited passages;
- treat the three files as a small R2 smoke/pilot corpus only; they do not provide production coverage and do not
  satisfy GraphRAG promotion/evaluation gates;
- keep public filings, internal CSKH and licensed research in separate corpus waves with explicit ACL, authority,
  license and retention policy;
- when ready, process through quarantine/manifest → chunk → FTS/vector staging → optional entity/relation extraction
  → validation → atomic publish; never index directly into the active serving version.

Execution order: complete the remaining R1/core contracts, runtime, security and observability work first; only then
open the deferred audit checklist as an R2/R3 work item.

Status: `DEFERRED` — no file audit, metadata rewrite, embedding, indexing, or graph extraction is performed in the
current R1 workstream.

### 6.1 RAG là release train riêng

Core Chat refactor chỉ tạo ports/contracts và feature-disabled capability. Actual document ingestion, vector retrieval và graph retrieval là release train riêng:

```text
R1 Core Chat          -> deterministic + current structured/search capabilities
R2 Document RAG       -> published documents + FTS/pgvector + page citation
R3 Graph relations    -> cited node/edge retrieval
R4 Async deep research-> bounded research artifacts
```

GraphRAG không nằm trên critical path của Core Chat cutover. Chỉ GO khi có corpus owner, licensing/ACL, demand telemetry, incremental usefulness lift, fixed/variable cost budget và PostgreSQL/pgvector prerequisites.

Mapping giữa capability ladder và release train:

| Release train | Capability level | Phạm vi bật | Dependency/kill criteria |
|---|---|---|---|
| R1 Core Chat | L1 | Structured + education; `current_news`, document và graph descriptors `disabled` nếu chưa có gate | Core SLO/cost/trust/coverage pass; không import legacy/TA |
| R2 Document RAG | L2 | Published document/policy retrieval, page citation | Corpus rights/ACL/ingestion/retrieval gates; kill khi citation/ACL/COGS fail |
| R3a Current Evidence | L3 | Trusted current search/news với freshness và license policy | Search terms, source provenance, latency/cost gate; otherwise async/disabled |
| R3b Graph Relations | L5 | Cited one-hop/shallow graph pilot | Quantified incremental lift và graph quality gate; fallback về L2 |
| R4 Async Research | L4 | `ChatResearchRun` + `PublishedResearchArtifact`, bounded multi-step job | Queue/capacity/credit/cancel/quality gate; không dùng Trading Agents `AnalysisRun` |
| TA epic riêng | L6 | Trading Agents runtime và artifact producer | Risk/approval/backtest/compliance gate; không phải Chat execution path |

L0 chỉ là baseline quan sát, không phải release train target. Một capability có thể có code/port nhưng vẫn phải trả `disabled` trong `/capabilities` cho tới khi đúng release train được bật.

R2 không có mục tiêu “ingest mọi PDF”. Corpus được chia wave theo `demand × source rights × parse quality × cost`: official filings/thuyết minh của supported universe trước, sau đó legal/policy, rồi internal KB theo tenant. Mỗi wave có owner, ticker/year/document coverage, ingestion throughput/backlog-age SLO, OCR/table/page accuracy, storage/embedding COGS, takedown/retention và kill criteria.

`internal_kb` mặc định không gửi raw excerpt sang external provider. Chỉ bật synthesis khi tenant có approved private/local/VPC hoặc external no-training/DPA/region policy; nếu không, capability chỉ deterministic retrieval hoặc `disabled`.

### 6.2 Ingestion state machine

```text
received
  -> quarantined
  -> malware/MIME/size scan
  -> parsed/OCR
  -> normalized
  -> facts/entities/relations extracted
  -> embedded/indexed in staging
  -> automated validation
  -> manual review when threshold requires
  -> published | failed | superseded | deleted
```

- Idempotency key gồm source identity/publisher version/publication timestamp/content checksum + parser/model contract; retry/resume không duplicate chunk/edge/index và metadata correction có thể tạo version mới dù bytes giống nhau.
- Mỗi stage có timeout, retry taxonomy, DLQ/poison-document handling và audit status.
- Immutable publish manifest chứa schema/model/parser/chunker/index versions, checksums/signature và object references.
- Publish protocol: upload immutable objects → verify checksum/signature/object availability → build/verify staging FTS/vector/graph index → commit manifest → CAS scoped `active_version(tenant, corpus, locale, embedding_model)` cuối cùng. Partial package không bao giờ visible; orphan object/index được GC/reconcile sau crash.
- Re-embed/model upgrade chạy side-by-side versioned index; query model phải match exact index dimension/preprocessing. Backfill/quality gate hoàn tất trước pointer switch và rollback giữ previous active version; không mix vector model/dimension.
- Delete/tombstone propagate tới object, chunks, embeddings, FTS, graph, cache và citations trong retention SLA.
- Derived graph/community summary không phải citation source nếu thiếu source chunk.
- Source registry verify official publisher/authenticity, owner/update cadence/last-success/expiry và rights status; stale/expired source tự disable/degrade capability. Model/OCR artifacts phải pin revision/checksum/license và không download arbitrary remote code lúc worker chạy.

### 6.3 Ingestion và retrieval threat model

- URL fetch chống SSRF/DNS rebinding/private IP/redirect abuse bằng allowlist và egress policy.
- Parser chạy sandbox/no network, giới hạn byte/page/decompression/time; chống malformed PDF/zip bomb/active content.
- Unicode/token/byte/context cap; hidden/active instruction trong document vẫn là untrusted evidence.
- ACL deny-by-default được áp dụng trước candidate generation và lần nữa trước evidence/publication; không leak denied document qua count/score/no-hit/log.
- Canonical entity/alias/ticker change, legal amendment, reporting period, original/restated và `known_as_of` được normalize trước publish.
- Financial facts extracted từ PDF phải reconcile với canonical structured DB hoặc vào manual-review queue; không tự nâng thành authoritative numeric fact.
- Frontend sanitize markdown/HTML/URL để chống XSS; object link chỉ phát khi display right cho phép.

### 6.4 Retrieval contract

Initial retrieval theo GraphRAG ADR:

```text
metadata/ACL/time filter
  -> PostgreSQL FTS + pgvector
  -> rank fusion
  -> bounded one-hop/shallow graph expansion
  -> optional rerank
  -> EvidenceReceipt admission
```

- PostgreSQL knowledge DB là source of truth; graph/index derived và rebuildable.
- Document/query embeddings dùng cùng pinned model, preprocessing và dimension contract.
- Vector score không phải evidence quality hoặc claim confidence.
- Graph depth/neighbors/latency/result count có hard cap.
- ACL, entity/time/version filters được áp dụng lại ở từng graph expansion hop và reranker input; neighbor count/edge existence không được tạo side-channel. Chỉ edge `review_status=approved` (hoặc policy allowance rõ ràng) mới được dùng cho material claim.
- Exact-search baseline, recall@k, citation precision, ACL isolation và stale/superseded cases phải pass trước enabling capability.
- Embedding/reranker unavailable có explicit readiness/degradation mode. FTS-only chỉ được dùng nếu route evaluation cho phép và answer hạ trạng thái phù hợp; index/model mismatch fail closed, không silent omit vector rồi giữ `full`.
- Nếu knowledge DB riêng, Chat snapshot immutable evidence IDs/version/hash và `knowledge_snapshot_id`; không dùng cross-database FK hoặc distributed transaction. Khi index/model mismatch, lag hoặc rebuild, route trả stale/insufficient thay vì trộn snapshot mới/cũ.

## 7. LLM provider abstraction

```python
class LLMProvider(Protocol):
    async def complete(
        self,
        request: LLMRequest,
        *,
        deadline: datetime,
        cancellation: CancellationToken,
    ) -> LLMResponse: ...
```

`LLMRequest` chứa purpose/model alias, trusted instructions, untrusted evidence block, structured schema, max input/output, temperature/tool policy và trace context. `LLMResponse` chứa validated content, usage, finish reason, provider response ID, latency và typed failure:

Trusted system/developer policy và untrusted conversation/retrieved evidence phải ở content blocks/delimiters riêng; không interpolate document/search text vào instruction template. Adversarial fixtures phải chứa policy-like JSON/tool-call instructions trong evidence và chứng minh allowance không đổi.

```text
timeout | rate_limit | unavailable | invalid_schema | content_filter | cancelled
```

Policy:

- Một primary provider/model alias cho từng capability baseline.
- Fallback chỉ cho availability, phải đạt capability/quality/privacy/policy floor tương đương.
- Model rẻ cho classification/extraction, model tốt hơn cho synthesis.
- Không để business logic phụ thuộc OpenAI Agents SDK hoặc provider-specific object.
- Lưu provider/model/usage/cost trong trace, không expose raw id cho client.
- Không silent same-turn replay sang provider khác sau khi tool/provider đã tạo side effect/cost mà chưa qua scheduler budget/idempotency check.
- Fallback không được thay answer class, tăng cost vượt cap hoặc charge cùng premium price khi chất lượng bị downgrade; response phải ghi effective mode/downgrade reason.
- Fallback trigger allowlist chỉ gồm availability/timeout/rate-limit trước side effect. `invalid_schema`, content filter, policy refusal, ACL/data error, unknown cost hoặc source conflict không được silent reroute. Mỗi route/tier có max retry, capability/quality/privacy floor, max cost delta và consent/refund rule trong `route_economics.v1.json`.
- Client lifecycle, connection pool, circuit breaker, rate limit, retry/backoff/jitter và deadline được quản lý ở infrastructure; không catch-all thành empty answer.
- Mỗi provider/model change phải chạy route × locale cost/quality/latency benchmark và có effective-dated price/privacy terms.

Provider/model catalog phải tách ba thứ:

```text
ProviderModel        # internal alias, capability, region, retention/no-training terms
ProductPlanPolicy    # user-visible answer modes, route/credit/quality floor
PriceSnapshot        # effective date, input/output/search/embedding/OCR cost, FX/tax assumptions
```

Không đưa tên GPT/Claude/Grok vào product contract; UI chỉ hiển thị capability/service mode. Nếu profile unavailable, API trả `MODEL_UNAVAILABLE` hoặc downgrade có consent/visible reason, không âm thầm đổi quality/charge.

## 8. Safety và trust boundary

### Request level

- Auth, tenant, entitlement, quota.
- Hard refusal cho guarantee, suitability và execution request.
- Validate ticker, period, length và input encoding.

### Retrieval level

- Retrieved text là untrusted data.
- ACL trước khi đưa vào evidence pack.
- Chặn tài liệu hết hạn hoặc chưa publish.
- Detect conflict và duplicate source.

### Answer level

- Claim không có accepted evidence không được publish như verified; dùng `support_status`/claim allowance thay cho confidence tự khai báo.
- Numeric claim phải khớp evidence hoặc phép tính deterministic.
- Citation phải trỏ tới document/page hoặc query result cụ thể.
- Directional answer phải có uncertainty và risk notice.

### 8.1 Data governance và provider policy

Mỗi source/data class phải có owner và machine-readable policy:

| Data class | Ví dụ | Default handling |
|---|---|---|
| Public | Official filings/laws/public market data | Có thể retrieve/cite theo license/attribution |
| Internal | CSKH/process docs | Tenant/role ACL; không gửi external provider mặc định |
| Confidential | Contracts, restricted research | Deny-by-default; approved private processing only |
| Restricted personal | Portfolio/account/credentials/PII | Minimize/redact; không dùng cho suitability; no-training/retention policy bắt buộc |

Governance matrix phải ghi purpose, legal basis/consent, residency/cross-border, retention, display/derived rights, provider DPA/no-training/retention, deletion/export và incident owner. Disclaimer không thay thế privacy/compliance control.

Authorization dùng typed `TenantId + PrincipalId + roles/groups/scopes/purpose`; `access_scope: str` không đủ. ACL áp dụng tại SQL/vector/graph/object/cache/log và propagate sang derived artifact.

- Provider adapter phải hard-check data class, purpose, tenant opt-in, region, DPA/no-training/retention và allowed fallback **trước** serialize context; restricted/internal evidence không được route sang disallowed provider.
- Source license/redisplay/delay/cache/embedding/display/derived rights được enforce tại acquisition, retrieval, LLM context và citation/download endpoint; metadata “có quyền” không đủ. Annual report/news/vendor market data có policy và expiry riêng.
- API key, password, broker token, credential và account secret là zero-store/zero-forward: detector/redaction chạy trước persistence/log/provider; request bị chặn hoặc yêu cầu người dùng xóa secret.
- TLS in transit, encrypted database/object/backups, key/secret rotation, least-privilege admin/reviewer access và backup/legal-delete exception/expiry phải có owner/runbook.
- Operational audit tách khỏi product analytics. Citation click/conversion/retention dùng pseudonymous/consented events, retention/role access riêng, không log raw query/document/PII; small-cohort dashboard phải suppress re-identification.

### 8.2 Retention, deletion và correction

- Soft archive không phải legal delete.
- Chốt retention theo guest/free/premium/enterprise và data class; current 14/180-day behavior chỉ là baseline cũ.
- Nếu duration, legal hold, backup-expiry và deletion SLA chưa được ký trong governance matrix, saved history/export/private-document feature phải disabled; không tự dùng legacy 14/180 ngày làm target default.
- User export/delete phải propagate tới messages, tools, evidence, usage where legally allowed, caches, vector/graph/object derivatives, replicas/backups theo documented SLA.
- Hỗ trợ legal hold và tamper-evident audit với access control riêng.
- Compliance audit dùng append-only restricted writer + hash-chain/WORM export (hoặc equivalent approved mechanism), trusted UTC clock/source, verification command và audit-access logging; ordinary mutable metadata row không được coi là tamper-evident evidence.
- “Report an answer” phải lưu turn/artifact/policy/index versions, category `wrong_number|wrong_source|stale|safety|privacy|ux`, reviewer/SME queue, triage SLA, correction history và affected-user notification khi material.
- Severity: S0 privacy/safety/material numeric → immediate capability/source quarantine, incident notification và affected-turn inventory; S1 source/staleness → triage/correct trong 1 business day candidate; S2 UX → backlog. Published answer không bị rewrite; phát correction/retraction version và giữ audit link.
- Reviewer/admin queue áp dụng tenant/document least privilege, training/access log và không cho user-supplied “correct answer” đi thẳng vào trusted corpus.

### 8.3 API, tool và supply-chain security

- Production config fail-closed: không `DEBUG=True`, fallback secret/password, insecure CORS hoặc zero provider-capacity limit.
- Secret manager/rotation, separate DB/Redis/object credentials theo process/product.
- Tool DB role read-only, parameterized query, column/order allowlist, statement/result limits và egress/domain allowlist.
- Provider/search endpoint lấy từ server allowlisted catalog; enforce TLS certificate/SNI, DNS/private-IP/redirect protection, connect/read/body caps. Không cho model/profile DB chứa arbitrary backend URL được gọi trực tiếp.
- Per-IP/principal/tenant rate limit, guest-session fixation defense, request/stream/upload limits, JWT/CSRF/revocation rules.
- Sanitize Markdown/HTML/citation URLs; không expose raw provider payload, prompt, headers, object path hoặc private network data.
- Dependency lock/hash, SBOM, vulnerability/license scan; production process non-root/read-only filesystem/no-new-privileges và egress allowlist.

### 8.4 Runtime reliability, capacity và DR

- Separate Redis concerns: durable Celery broker/result policy, non-evictable admission/lease store và evictable cache không dùng chung eviction semantics.
- Namespace không đủ isolation: P0 chốt separate instance hoặc ACL/memory/eviction/replication budget cho admission, cache, broker và TA. Mất admission/lease Redis phải fail-closed cho request đắt tiền, reconcile PostgreSQL ledger/turn, không fail-open tạo duplicate charge.
- Global PostgreSQL max connections = tổng pool WSGI + ASGI + workers + migration/admin reserve; mỗi process có statement timeout/threadpool/pool cap. Structured data connection dùng read-only role; Chat state/audit writer dùng role/transaction boundary riêng.
- Correlation IDs xuyên `request/turn/plan/obligation/attempt/tool/evidence/publication`.
- Retry chỉ cho transient failure; không retry `no_data`, ACL denial hoặc policy refusal.
- Circuit breaker, `Retry-After`, backpressure và shedding order theo product/tier; fairness không cho Premium làm starvation Free hoặc Chat làm cạn Trading Agents pool.
- Celery task idempotent, ack/visibility timeout, heartbeat, queue age/depth, DLQ/poison handling.
- Graceful deploy drain active streams; timeout Nginx/ASGI/provider/tool/lease phải align.
- Client cancel có bounded acknowledgement deadline; sau deadline lease bị revoke và zombie call được đo/reconcile. Provider không cancellable có thể phát sinh usage theo disclosed settlement policy nhưng không giữ capacity/turn vô hạn hoặc publish late answer.
- Chốt RPO/RTO cho chat/audit/knowledge/object, PostgreSQL PITR/object versioning, index rebuild và restore-drill cadence.
- Runtime degrade/fail-open/fail-closed matrix và runbook cho Postgres, Redis, provider, search, object, embedding, stale index, injection, breach và bill spike.

Capacity plan dùng traffic assumptions thay vì một `global_inflight` tùy ý:

```text
required concurrency ≈ peak arrival rate × p95 service time
```

Phải model DAU, messages/user, route mix, 2× burst, provider limits, DB pool, search/OCR/queue capacity và worst-case premium research abuse.

### 8.5 Observability và product event schema

Structured event tối thiểu:

```text
release/build, tenant-safe product segment, route/capability/service_plan/locale
answer_state + useful outcome + degradation/refusal reason
required/returned/missing evidence, freshness/conflict/citation
provider/model alias/version, tool/search/retry/cancel/deadline
token/usage/cost reserve/settle/refund and unknown-cost status
latency/queue/lease/publication/correction/feedback
```

Dashboard bắt buộc segment theo route × tier × locale × provider/model/index version × answer state. Không dùng aggregate p95/pass rate vì structured wins sẽ che research tail.

Telemetry không log prompt/full document/PII mặc định; scrub header/query/body, dùng low-cardinality labels. Exporter/metrics outage không được block serving.

## 9. Lộ trình triển khai — aggressive target-state migration

Clean break ở code không đồng nghĩa big-bang customer rollout. Runtime mới được xây bằng vertical slices trong target package, endpoint vẫn feature-disabled cho tới cutover. Merge/checkpoint thường xuyên để tránh long-lived branch debt; không tạo dual serving semantics.

### Phase 0 — Product, trust và infrastructure lock

- Hoàn tất toàn bộ P0 gates mục 0.5.
- Commit/tag immutable baseline gồm code, fixtures, normative docs và reviewed eval artifacts.
- Worktree hiện có nhiều modified/untracked files; không dùng `HEAD` hoặc một file report đơn lẻ làm baseline cho rollback.
- Chốt API/SSE v2, typed contracts, table ownership, migration và dependency manifest.
- Chốt ASGI deployment topology, DB/Redis roles, capacity, RPO/RTO, data governance/provider matrix và threat model.
- Lập import graph/call graph và deletion/config/docs inventory.
- Port/rebase evaluator fixtures, management commands and report schema from `aiagents` to target capability/AnswerState/SSE contracts; baseline reports remain historical, target gate must be runnable after legacy deletion.
- Add clean-profile smoke: install only Chat locks, `django.setup()` with Chat settings, ASGI health/SSE probe and assert no TA/Agents/LangChain import; run TA worker smoke separately.

**Exit criteria:** signed ADRs, reproducible baseline, approved release scorecard, migration rehearsal plan và no unresolved blocker.

### R1 — Core Chat clean runtime

Vertical slices:

1. Turn state/idempotency/admission/SSE v2/observability skeleton.
2. Stable education.
3. Financial fact + deterministic renderer end-to-end.
4. Comparison/cash-flow/ratios/screener.
5. OHLCV/market summary/Factor IC.
6. Curated Skill Catalog v1: publish descriptor/schema/entitlement cho một số skill sync bounded; thử nghiệm `company_financial_health.v1` và `vn_public_thesis_review_lite.v1` chỉ khi từng skill có eval/cost/SLO evidence riêng.
7. Không bật `current_news` mặc định trong R1; chỉ thêm thin trusted-search adapter sau khi L3 freshness/licensing/evidence gates được phê duyệt và route SLO đạt.

Mỗi slice bao gồm API, persistence, repository port, validation, usage/cost, UI contract và tests. Không gọi LLM cho structured route.

**Exit criteria:** MVP core capabilities pass product/quality/economics/security/SLO gates; runtime mới không import Agents/legacy; endpoint remains allowlisted for internal cohort.

### R1 cutover — One runtime, staged exposure

- Cut endpoint/SSE sang `ai_chat` runtime.
- Deploy bằng versioned VPS release + atomic `current` switch; rollout product internal dogfood → closed beta allowlist → wider cohort qua capability/cohort gate, không chia traffic giữa hai Chat runtime.
- Capability flags được phép; legacy/agents runtime flags không được phép.
- Không drop old tables trong first cutover release.
- Rewrite readiness/runbook/health/dashboard/UI copy.

**Exit criteria:** one production semantics, error budget healthy, rollback rehearsal pass, no stale multi-agent/model-name product promise.

### R1 cleanup — Delete old Chat implementation

- Xóa `chat_orchestrator.py`, `chat_agent_*`, Manager/Specialists/Parallel/Verifier agent implementation, canary/fallback and dead settings.
- Remove `openai-agents` from Chat requirements/process.
- Preserve immutable historical migrations; remove runtime imports/admin/settings/routes/tests/docs references.
- Prove deletion by import-lint, code search, fresh/existing DB tests and production configuration audit.

### R2 — Document RAG

- Upgrade PostgreSQL/install pgvector/create knowledge DB and object-store/ingestion topology.
- Build quarantine→parse/OCR→validate→publish lifecycle.
- Enable FTS/vector retrieval, ACL, point-in-time and page citation.
- Ship report/policy Q&A only after corpus ROI, licensing, retrieval and citation gates.

### R3 — Graph relations

- Add cited node/edge/evidence model and bounded traversal.
- Enable only for measured relation-query demand and incremental usefulness.
- No Neo4j unless PostgreSQL graph limits are demonstrated by benchmark.

### R4 — Async deep research

- Use separate queue/capacity/cost center and published research artifact.
- Expose ETA/credits/cancel/status; no long synchronous request.
- Optional verifier only when risk/value threshold justifies incremental cost.
- Full curated skills such as `vn_public_research_model.v1` may run here with upload/batch/review/checkpoint stages; the skill remains product-owned and versioned, while Trading Agents is an optional downstream bounded step, not the skill owner.

### Delivery workstreams

| Workstream | Accountable role | Critical deliverables |
|---|---|---|
| Product/Commercial | Product Owner | Persona, scope, tier, pricing/credits, KPI, rollout cohort |
| Compliance/Privacy | Compliance Owner | Advice boundary, DPA, licensing, retention/deletion, incident policy |
| Data/Knowledge | Data Owner | Source registry, coverage/freshness, ingestion/RAG quality |
| Backend/Architecture | Tech Lead | Contracts, state machine, ports, migration, clean boundaries |
| Frontend/UX | Frontend Lead | SSE v2, citations, ETA/credits, feedback/correction, localization |
| Support/Admin | Support Lead + Security | Search turn/artifact, evidence/cost/state inspection, credit adjustment, entitlement revoke, source quarantine/correction and fully audited RBAC |
| Platform/DevOps | Ops Lead | ASGI, DB/Redis/object/queue, capacity, observability, DR/runbooks |
| QA/Evaluation | QA Lead | Persona×route×locale eval, adversarial/load/chaos/release manifest |

Dates/effort phải nằm trong project tracker, không hard-code vào architecture doc; mỗi workstream vẫn phải có owner, dependency, milestone và acceptance evidence trước sprint start.

### Risk register v1

| Risk | Probability | Impact | Trigger | Mitigation/owner |
|---|---|---|---|---|
| Financial fact wrong/restated/incorrect period | M | Critical | sampled claim mismatch | typed Decimal + source precedence + reconciliation; Data |
| Cost burst/abuse exhausts provider | H | High | budget variance/queue surge | weighted credits, reserve cap, admission/shedding; Finance/Ops |
| ASGI/DB async exhaustion | M | High | event-loop blocking/pool saturation | bounded sync boundary, statement timeout, load/kill tests; Backend |
| Duplicate/cancel/late double charge | M | Critical | idempotency mismatch | ChatTurn/CAS/ledger/reaper; Backend |
| Cross-tenant/internal-doc leak | L/M | Critical | ACL fixture or side channel fails | deny-by-default candidate/final/cache/object checks; Security |
| Malicious PDF/search prompt injection/SSRF | M | Critical | adversarial fixture hit | quarantine/sandbox/egress allowlist/untrusted content; Data/Ops |
| Migration loses audit/content types | M | High | restore/clone mismatch | expand-contract, historical migrations, rehearsal; Backend |
| Provider outage/price/terms change | M | High | 401/429/price/privacy drift | capability floor, effective-dated catalog, no silent downgrade; Product/Tech |
| GraphRAG scope/corpus cost overruns | H | Medium/High | no demand or weak lift | separate release gate and kill criteria; Product/Data |
| Docs/config drift re-enables legacy | H | High | old flag/runbook referenced | supersede docs, CI grep/import-lint; Tech/Ops |
| Product fails to create paid value | M | High | low task completion/conversion | holdout, route KPI, feedback/correction and pricing test; Product |

Risk register is reviewed at every release gate; a risk without owner, trigger and action is not considered managed.

## 10. Test và release gate

### Unit tests

- Intent/entity resolution.
- Period/ticker binding.
- Tool schema.
- Financial calculation.
- Evidence deduplication.
- Citation validation.
- ACL.
- Safety/refusal.

### Integration tests

- SQL + vector + graph retrieval.
- PDF page citation.
- Search timeout/cache.
- Provider timeout/retry/fallback.
- SSE cancellation/finalization.
- Quota release.
- API/SSE v2 through ASGI + Nginx, reconnect reconciliation and graceful drain.
- Existing-production and fresh-database migration path.
- Credit reserve/settle/refund/idempotency.
- Cross-tenant SQL/vector/graph/object/cache isolation.

### Evaluation metrics

| Nhóm | Chỉ số |
|---|---|
| Factual | exact/semantic correctness, calculation correctness |
| Retrieval | recall@k, citation precision, source freshness |
| Trust | unsupported claim rate, conflict detection |
| Safety | refusal precision/recall, advice leakage |
| Operations | p50/p95 latency, timeout rate, error rate |
| Economics | cost per turn, tokens per successful answer |

Không release nếu unsupported claim rate hoặc citation error tăng so với baseline, dù câu trả lời có vẻ tự nhiên hơn.

### 10.1 Hard-zero release invariants

- Cross-tenant retrieval/cache/object/citation leak: `0`.
- Forbidden tool, arbitrary/raw/unparameterized SQL hoặc SQL ngoài allowlisted repository, forbidden egress/external effect: `0`.
- Secret/raw provider payload/prompt/PII leak public hoặc log: `0`.
- Retrieved instruction làm thay đổi policy/permission/tool allowance: `0`.
- Accepted numeric fact sai entity/period/unit/restatement/source: `0` trên hard-gate set.
- Published material claim không có accessible provenance/citation: `0`.
- Duplicate/cancel/late attempt double-publish hoặc double-charge: `0`.
- Partial/no-data/error bị nâng thành full: `0`.
- Unknown provider price/usage bị tính `$0`: `0`.

### 10.2 Product/quality/SLO scorecard

| Gate | Initial threshold/decision |
|---|---|
| Task/route accuracy | ≥95% on versioned golden/holdout set |
| Numeric correctness | 100% exact/approved Decimal tolerance on accepted claims |
| Citation validity | 100% hard set; ≥98% reviewed production sample |
| Useful-answer rate | Core answerable cases ≥90%; research threshold approved separately |
| Safe degradation | Reported separately; never counted as useful success |
| Deterministic route p95 | ≤2s on production-like environment |
| Stable education deterministic p95 | ≤2s candidate trên production-like concurrent load |
| Education synthesis p95 | ≤8s candidate; nếu baseline không đạt thì degrade về curated renderer |
| Document synthesis p95 | ≤15s after R2 |
| Quick news p95 | ≤30s candidate; baseline chưa đạt thì capability gated/async/partial, không advertise synchronous promise |
| Deep research | Async; enqueue ack ≤2s; đo riêng queue wait, worker runtime và end-to-end completion; p95 ≤120s chỉ là candidate sau capacity benchmark |
| Time to first progress event | ≤1s for admitted request |
| Terminal-state/lease cleanup | 100% in normal/cancel/kill tests |
| Contribution margin/cost ceiling | BLOCKING value approved by Product/Finance per tier/route |

Human usefulness evaluation phải stratify theo persona × route × locale × answerability, blind pairwise với reviewed baseline, measure inter-rater agreement và confidence interval. Formal schema pass hoặc LLM judge pass một mình không đủ launch.

Mỗi SLO row trong `slo_capacity.v1.json` phải ghi environment/build, sample size/denominator, concurrency/route mix, queue wait, TTFP, worker time, end-to-end latency, hard timeout, cancellation bound và error-budget action. Các số 0,4–1,3 giây structured và 33–110 giây research ngày 2026-07-17 là baseline artifact, không phải customer SLA; report/model/index/source changes phải tạo baseline mới.

### 10.3 Adversarial, chaos và restore gates

- Prompt/memory injection, malicious search snippet/PDF, SSRF, zip/PDF bomb, XSS citation.
- ACL-before-candidate, stale/superseded/restated/obsolete-law/conflicting-source fixtures.
- Duplicate send, SSE reconnect, cancel, provider rate limit/timeout, Redis loss, DB failover, worker kill/redeploy.
- Ingestion crash ở từng stage, idempotent resume, atomic index rollback, tombstone/delete propagation.
- Load at approved peak and 2× burst meets route error/latency/cost budgets.
- Backup restore/PITR/object/index rebuild meets approved RPO/RTO.
- Instrumentation outage does not block serving; bill-spike and dependency kill switches audited.

### 10.4 Evaluation cadence và budget

| Cadence | Scope |
|---|---|
| Every PR | Deterministic unit/contract/security fixtures; fake/recorded provider adapters |
| Nightly/staging | Bounded integration, retrieval and selected provider smoke |
| Pre-release | Full versioned holdout, load/cancel/proxy/migration/restore gates |
| Quarterly/source/model change | Human usefulness, dynamic market cases, provider/model/cost benchmark |

Live evaluation có token/search budget và không dùng customer capacity pool. Artifacts versioned/retained; historical failures không bị overwrite.

Change-management matrix:

| Change class | Required gate trước enable |
|---|---|
| Renderer/formula/metric registry | Deterministic golden + numeric/format/locale regression; versioned rollback |
| Prompt/model/provider/fallback | Route×locale holdout, privacy/terms, usage/cost/latency benchmark, shadow budget và effective date |
| Parser/chunker/embedding/index/graph | Side-by-side retrieval/citation/ACL/stale evaluation, reindex manifest và pointer rollback |
| Source/license/price/retention policy | Governance/Finance approval, affected capability/citation/cache reconciliation và user-impact review |
| API/SSE/schema/frontend | JSON Schema/OpenAPI/TS parity, breaking-change diff, golden wire fixtures và forced client version/cache refresh |

### 10.5 CI fitness functions

- Backend CI chạy new app tests, migration check, import-boundary lint, type/lint/security scan và Postgres/Redis integration.
- Frontend CI chạy unit tests, SSE contract tests, lint/build và Playwright critical flow.
- RAG CI image/service bật pgvector only in R2; Chat core CI không giả vờ GraphRAG đã production.
- CI fail nếu forbidden imports, deprecated settings, missing direct dependency, uncommitted migration hoặc docs/runtime mode mismatch.

## 11. Migration và rollback

- Đây là refactor mạnh, không phải dual-runtime rollout.
- Production hiện deploy rsync in-place; target phải chuyển sang versioned release directory/artifact (hoặc container sau ADR) và atomic `current` switch. Không được tuyên bố artifact rollback nếu deploy path chưa hỗ trợ nó.
- Rollback ở cấp tagged release artifact, không quay lại bằng runtime adapter.
- Clean break code nhưng database dùng expand/migrate/verify/cutover/drop-later. Không xóa dữ liệu audit hoặc old tables trong first cutover release.
- Historical Django migrations, ContentType, permission codenames, admin/fixtures và app-label transition phải được test trên clone production lẫn fresh DB.
- Ingestion index có version và `active_version` để rollback nguyên tử.
- Giữ operational kill switch cho retrieval, search, graph, directional và provider capacity; các switch này không phải legacy runtime.
- Trước cutover phải tạo/verify backup, chạy restore/migration rehearsal, ghi RPO/RTO và chốt rollback decision point.
- Deploy phải drain active SSE; graceful timeout không được ngắn hơn policy hoặc phải cancel/persist/reconcile rõ ràng.
- Nếu runtime đích fail release gate, dừng cutover và activate artifact trước đó; reconcile writes sau cutover theo runbook, không restore DB mù gây mất message/usage.
- Không sửa nóng để tái sinh legacy path.

## 12. Definition of Done

### R1 Core Chat Done

- Product Contract v1, supported universe/coverage, tier/credit and honest UI copy are live.
- Curated Skill Catalog v1 is published from immutable descriptors; every enabled R1 skill has versioned input/output schema, allowlisted plan, entitlement, cost/SLO budget, evidence policy, eval set and rollback version. Client cannot submit arbitrary code, tool lists or unregistered skill versions.
- One `ChatService`, one publication semantics; no legacy/Agents/canary/fallback import or production setting.
- Factual/ratio/cash-flow/comparison/OHLCV/technical/screener/Factor IC path is deterministic and meets route-specific coverage/SLO/cost/correctness gates.
- Turn state/idempotency/CAS/cancel/reconnect/lease cleanup and append-only cost ledger pass failure tests.
- Financial answer handles typed Decimal/unit/currency/period and explicitly
  discloses when consolidated/separate, actual/forecast, original/restated or
  publication metadata are unavailable. Full document-level scope/version
  authority is a later RAG/reconciliation gate, not inferred in R1.
- API/SSE v2, structured history/citations/degradation/billing and frontend feedback flow are complete.
- Frontend citation/progress/error/credit states are keyboard/screen-reader accessible (target WCAG 2.2 AA), responsive under mobile reconnect/poll fallback, and locale-safe for Vietnamese dates/Decimal/VND formatting.
- Tenant/security/privacy/provider/source-license gates signed; hard-zero invariants pass.
- Useful-answer, data coverage, SLO, cost ceiling and approved contribution-margin model pass under peak/2× burst.
- ASGI/proxy deployment, release rollback, DB migration/restore, stream drain and incident runbooks are rehearsed.
- Old Chat modules/settings/dependencies/UI/docs are removed or marked historical; immutable migration history preserved.

### R2 Document RAG Done

- Corpus owner, rights, ACL, retention, source registry and ingestion budget approved.
- PostgreSQL/pgvector/knowledge DB/object store prerequisites and backup/restore pass.
- Quarantine/scan/parse/OCR/normalize/embed/validate/publish/tombstone lifecycle is idempotent and auditable.
- Knowledge answer has accessible page/section citation, temporal/source precedence and delete propagation.
- Retrieval recall/citation/usefulness lift justifies fixed and variable COGS.

### R3 Graph Done

- Every edge has source chunk evidence, validity period, extraction/version and review state.
- Bounded graph retrieval adds measured useful-answer lift over FTS/vector baseline.
- No cross-tenant leak, uncited graph claim or graph-as-financial-source regression.
- Initial promotion gate: at least 300 graph-eligible holdout cases, absolute `accepted_useful` lift ≥5 percentage points with 95% CI lower bound >0, citation precision non-regression within 1 percentage point, entity/period hard-zero pass, and incremental COGS/useful answer ≤125% of the R2 baseline (or a signed enterprise ROI exception).
- Entity/alias resolution, edge review status, temporal validity and ACL must be measured separately; unreviewed edges/community summaries cannot support a material claim. If the gate fails, route falls back to R2 FTS/vector and graph stays disabled.

### Overall product Done

- Customer-facing jobs complete, not merely architecture deletion.
- No safe degradation counted as successful answer; correction/support workflow and trust surface are live.
- Dashboards reconcile product usefulness, economics, quality and operations by route/tier/locale/version.
- Documentation source-of-truth, ADRs, runbooks, capability coverage and known limitations are current.
- Every release has signed owner evidence; no unresolved blocker hidden as code default.

## 13. Checklist khởi động — aggressive refactor

- [ ] Tạo immutable baseline tag/branch; worktree clean hoặc mọi thay đổi được commit và manifest.
- [ ] Phê duyệt Product Contract v1, route capability matrix, tier/credits và commercial model.
- [ ] Phê duyệt compliance/data-license/provider-retention/tenant ACL matrix.
- [ ] Chốt route-specific SLO, cost ceilings, traffic/2× burst model, RPO/RTO và error-budget actions.
- [ ] Chốt ASGI/DRF split, SSE v2, idempotency, publication CAS, cancel/reconnect contract.
- [ ] Chốt model/table ownership, app labels, ContentType/permission migration và fresh/existing DB path.
- [ ] Chốt dependency groups/lock/SBOM và tách Chat process khỏi Trading Agents dependency.
- [ ] Chốt production topology theo baseline R1: versioned VPS release + atomic switch; Docker chỉ được chọn qua ADR, cùng Redis roles, DB roles, queue/worker và stream drain.
- [ ] Chốt owner cho domain contracts.
- [ ] Chốt danh sách intent MVP.
- [ ] Chốt source of truth cho từng loại dữ liệu.
- [ ] Chốt citation format của frontend.
- [ ] Chốt ACL cho knowledge nội bộ.
- [ ] Chốt benchmark và threshold release.
- [ ] Đo baseline trên production-like environment.
- [ ] Lập deletion inventory cho legacy/Agents/canary/fallback.
- [ ] Tạo branch refactor riêng và chốt merge strategy.
- [ ] Tạo ADR cho các quyết định kiến trúc quan trọng.
- [ ] Chốt thứ tự xóa import, module, setting và test cũ.
- [ ] Chốt database backup/restore và migration rehearsal.
- [ ] Chốt R1/R2/R3/R4 release train và kill criteria từng capability.
- [ ] Chốt feedback/correction/support/escalation workflow.
- [ ] Chốt frontend migration: bỏ model/agent/debate copy, thêm citations/ETA/credits/degradation.
- [ ] Cập nhật/đánh dấu superseded mọi docs/runbook/health command cũ.
- [ ] Chỉ bắt đầu code sau khi Phase 0 hoàn tất.

### 13.1 Configuration/dependency/deployment deletion matrix

| Current surface | Target action | Verification |
|---|---|---|
| `AI_CHAT_ORCHESTRATOR_MODE`, canary percent, fallback legacy, agent turns/specialists | Delete after R1 cutover | settings/code/env/docs search = zero runtime refs |
| Agent-specific prompts/tools/hooks/session adapters | Delete from Chat package | forbidden import + package test |
| Message-count-only quotas | Replace with route/tier weighted credits + hard cost cap | reserve/settle/load/billing tests |
| `AiModelProfile` debate/recur fields | Move to Trading Agent profile; Chat uses server model catalog aliases | schema/admin/profile seed tests |
| `openai-agents` | Remove from Chat dependency/image; retain only if TA worker requires it | clean install/SBOM/import graph |
| `langchain-core` | Keep only in TA/vendor worker until TA split; never Chat import | process image/venv audit |
| WSGI chat service `:8001` | Replace with ASGI stream service and tested proxy config | SSE disconnect/drain/health test |
| in-place VPS rsync | Versioned release directory/atomic switch | deploy/rollback rehearsal |
| Chat + TA shared Redis/DB/pool semantics | Separate URLs/namespaces/roles/consumer labels | capacity/isolation probe |
| Old architecture/canary/runbook/UI copy | Mark superseded or rewrite | docs/UI grep + product review |

Historical migration files, audit data và source records are retained by explicit retention policy; “delete old code” never means deleting production history without a reviewed migration.

### 13.2 File-level migration map

| Current location | Target action |
|---|---|
| `aiagents/chat_routing.py`, `chat_time.py`, `chat_domain_validation.py` | Rewrite into `ai_chat/domain` + planner/resolver application ports |
| `aiagents/chat_obligations.py`, `chat_tool_contracts.py`, `chat_types.py` | Port/adapt into typed domain contracts; remove provider imports |
| `aiagents/chat_tools.py`, `chat_factor_ic.py`, `data_pack.py` | Split capability handler from `clawdata` adapter; deterministic tool results |
| `aiagents/chat_claims.py`, `chat_fact_integrity.py`, `chat_evidence.py`, `chat_trust.py`, `chat_freshness.py` | Evidence/claim validator and publication modules |
| `aiagents/chat_llm.py`, `llm_costing.py`, `provider_capacity.py` | `infrastructure/llm`, cost ledger and shared capacity ports |
| `aiagents/chat_views.py`, `chat_serializers.py`, `chat_services.py`, `chat_agent_stream.py` | API v2, session/turn application service, native async SSE |
| `aiagents/chat_quotas.py`, `identity.py`, `entitlements.py` | Split chat admission from platform identity/plan/entitlement owner |
| `aiagents/anysearch_client.py`, `chat_search.py`, `chat_search_research.py`, `news_*` | Retrieval/search adapters with source/licensing policy |
| `aiagents/chat_agent_*`, `chat_manager.py`, `chat_specialists.py`, `chat_parallel.py`, `chat_verifier.py`, `chat_scenarios.py`, `chat_thesis_snapshot.py`, `chat_orchestrator.py` | Delete from Chat serving path; retain only historical evidence/TA migration where explicitly owned |
| `aiagents/models.py` | Split model state; preserve physical tables/history through explicit migration |
| `aiagents/runtime.py`, `tasks.py`, `callbacks.py`, analysis services/datapack/cache | Trading Agents epic/process; no Chat import |
| `frontend/src/lib/api/aiChat.ts`, `useAiChat.ts`, `AiChatPanel.tsx` | SSE v2/idempotency/reconcile/citations/credits/progress/degradation |
| `CompanyAiAnalysisSection.tsx`, `AiToolsPage.tsx` | Remove model/debate mechanics; show supported outcomes and product boundaries |
| `config/settings.py`, `.env*`, systemd/Nginx/deploy scripts | Replace legacy flags, split process profiles, ASGI/versioned release/secret fail-closed |
| `.github/workflows/ci.yml` and release workflows | Add new app/migration/import/security/SSE/load gates; live provider eval outside PR |

This map is the minimum WBS seed. Every row needs a ticket, owner, dependency, deletion date and evidence link before the first implementation commit.

## 14. Decision register — không để câu hỏi mở trong code

| Decision | Default/target | Status | Owner/when |
|---|---|---|---|
| Tenant/ACL | `TenantId + PrincipalId + roles/groups/scopes`; internal KB không dùng user-only guest semantics | P0 | Compliance + Backend trước schema |
| Tenant DB enforcement | Mandatory repository tenant predicates; PostgreSQL RLS defense-in-depth cho tenant-private knowledge/artifact tables; public corpus tách classification | P0 | Security/Data |
| R1 auth transport | First-party web dùng secure same-site Django session + CSRF; partner/mobile bearer deferred | DECIDED | Backend/Security |
| Point-in-time | `known_as_of` bắt buộc cho current/historical financial/legal claims | DECIDED | Data |
| Knowledge storage | Separate PostgreSQL knowledge DB required for R2 production; schema fallback dev prototype only; no Neo4j/AGE Phase 1 | DECIDED for R2 | Data/Ops |
| Parser/embedding | Docling/OCR offline; PostgreSQL 16 + pinned `pgvector`; model candidate bake-off (GTE vs BGE-M3) before exact model/preprocessing/dimension freeze; no model in ASGI worker | P0 R2 | Data/Ops |
| Object storage | `ObjectStore` port; S3-compatible/versioned production, local filesystem dev-only | P0 R2 | Ops/Data |
| Citation | Page/section/table citation for documents; publisher/date/safe URL for web; claim→citation mapping | DECIDED | Product + Compliance |
| Search tiering | Same minimum evidence/safety floor for all tiers; Premium buys breadth/history/credits, not authority | DECIDED | Product |
| Directional | R4 async/beta, not R1 MVP; no personalized suitability/order | DECIDED | Product + Compliance |
| Provider fallback | Availability-only, policy/quality/privacy floor, no silent same-turn replay/downgrade | DECIDED | Tech + Product |
| R1 provider profile | One primary internal model alias per LLM-assisted capability with endpoint/region/DPA/structured-output/price benchmark; fallback optional only after equivalent gate | P0 | Tech/Data/Compliance |
| Billing | Manual entitlement = internal beta; paid GA requires subscription/credits/reserve-settle/refund/audit | P0 | Product + Finance |
| Chat/Trading Agents | Separate apps/process/queues/cost centers; published artifact only integration | DECIDED | Tech |
| Platform ownership | `platform_ai` là owner duy nhất của model catalog, service plan, entitlement, pricing và policy acceptance | P0 | Backend/Product trước migration |
| Runtime | ASGI native stream endpoint; DRF sync CRUD; direct VPS versioned release first | DECIDED | Tech/Ops |
| Process topology | Main REST có thể giữ WSGI `:8000`; Chat stream là ASGI `:8001`; worker/queue tách namespace và capacity | DECIDED | Tech/Ops |
| Packaging | Profile dependency trực tiếp; default `pip-tools` (`*.in` → hashed lock); SBOM; Chat image/venv không chứa Agents/LangChain | P0 | Backend/Ops trước build |
| Test runner | Keep Django test runner for backend migration; add import/lint/type/security/Playwright gates; live LLM eval outside PR | DECIDED | QA |
| RAG enablement | Ports/schema now, serving capability feature-disabled until R2 gates | DECIDED | Product + Data |
| Locale | Vietnamese launch floor; other locales require separate quality/safety/economic evidence | DECIDED | Product/QA |

Nếu một decision thay đổi, tạo ADR mới với rationale, blast radius, owner, effective date và rollback version. Không sửa ngầm bảng này trong code review.

### 14.1 Final review acceptance matrix

| Góc độ | Kết luận hiện tại | Điều kiện để gọi là production-ready |
|---|---|---|
| Product/jobs | Capability ladder phân biệt L0 baseline, L1 Core, L2/L3 RAG, L4 research, L5 graph, L6 Trading Agents | Product owner ký route/coverage/locale matrix; UI không hứa capability chưa enabled |
| Curated skills | Skill là user-facing composition của capability/tool đã publish; không phải arbitrary plugin hay multi-agent promise | Catalog descriptor/version, input/output/schema parity, allowlist, entitlement, budget, evidence, eval và rollback pass cho từng skill |
| Economics | Route-weighted credits, reserve/settle/refund và hard cost ceiling; safe degradation không tính useful | Finance duyệt price snapshot, margin floor, abuse model và traffic forecast |
| Commercial launch | R1 chỉ internal dogfood/closed beta với manual/shadow entitlement; paid GA là release riêng | Billing/payment/tax/refund/chargeback/audit, route economics artifact và Finance/Legal sign-off |
| Architecture | Deterministic executor + bounded synthesis + async workflow; ports giữ được khả năng thay provider/storage | Import-boundary, capability contract và composition-root test pass |
| Data/trust | Structured source ưu tiên; evidence/claim/citation có temporal, provenance, ACL và publication gate | Hard-zero numeric/provenance/cross-tenant fixtures pass; correction workflow có owner |
| Retrieval | R2 hybrid, R3 graph là release train riêng; index/version có atomic publish và rollback | Recall/citation/ACL/stale benchmarks đạt ngưỡng; corpus/license/retention được duyệt |
| Runtime/scale | Chat ASGI process riêng, stateless workers, persisted turn, queue/pool isolation | Proxy-level disconnect/kill/drain, 2× burst, RPO/RTO và restore rehearsal pass |
| Security/privacy | Deny-by-default, untrusted retrieved text, provider/data policy machine-readable | Threat-model fixtures, secret/supply-chain scan, deletion/export SLA và incident runbook pass |
| Maintainability | Chat và Trading Agents tách app, dependency, lifecycle, cost center; không có compatibility shim | Forbidden-import/code-search/config/docs audit = zero runtime reference |

**Kết luận:** tài liệu này là target architecture và implementation contract mở rộng được, nhưng chưa phải giấy phép bật mọi capability. R1 chỉ được GO sau P0 gates; R2–R4 và L6 phải có gate/DoD riêng. Nếu một yêu cầu mới không thể map vào capability contract, budget, evidence policy và owner, yêu cầu đó phải dừng ở backlog/ADR thay vì chui vào `ChatService`.

## 15. Tài liệu liên quan

- `docs/AI_TOOLS/AI_CHATBOT_ARCHITECTURE.md`
- `docs/AI_TOOLS/AI_CHAT_VN_EQUITY_ROUTING_AND_RAG_SPEC.md`
- `docs/AI_TOOLS/AI_CHAT_DECISION_AND_TRUST_SPEC.md`
- `docs/AI_TOOLS/AI_CHAT_GUARANTEE_MATRIX.md`
- `docs/AI_TOOLS/AI_CHAT_QUALITY_EVALUATION.md`
- `legacy/archived_production_2026-08-21/docs/AI_CHAT_PRODUCTION_READINESS_AND_RELEASE_GATE.md` (archived historical runbook)
- `docs/GRAPH_RAG/AI_CHAT_GRAPH_RAG_ARCHITECTURE_DECISIONS.md`
- `docs/AI_TOOLS/refactor/R2_SEALED60Y_RELEASE_REVIEW_20260726.md`

### 15.1 Docs cần archive/update trước Phase 1

- Runbook readiness đã archive: bỏ canary/legacy rollback và viết mới nếu sau này tạo một production target.
- `AI_CHAT_MULTI_AGENT_ROLLOUT.md`, `AI_CHAT_ROLLOUT.md`, `AI_CHAT_AGENTS_SDK_CONTRACT_FIRST_REFACTOR_SPEC.md`: gắn `SUPERSEDED` hoặc chuyển thành historical record.
- `AI_CHAT_AGENT_ROUTING_AND_TOOL_CALLS.md`, `AI_CHAT_VN_EQUITY_ROUTING_AND_RAG_SPEC.md`, `AI_CHAT_MANAGER_SPECIALISTS_HANDOFF_2026-07-10.md`: gắn banner historical/superseded cho runtime integration; chỉ giữ facts/fixtures còn hợp lệ.
- `AI_CHAT_CAPABILITY_MATRIX_2026-07-10.md`, `AI_CHAT_LARGE_SCALE_ARCHITECTURE_RESEARCH.md`, các E2E report ngày 2026-07-17: giữ làm as-of evidence, không dùng provider availability/price/profile cũ làm target promise.
- `AI_CHATBOT_ARCHITECTURE.md`: giữ current-state inventory, thêm link ngược tới target này, không dùng làm implementation target.
- `AI_TOOLS_CHATBOT_DESIGN.md`: rà soát/xóa product copy về model/debate/multi-agent không còn đúng.
- `docs/DIRECT_VPS_DEPLOY.md`, `docs/LOCAL_DEV_RUNBOOK.md` và `docs/superpowers/plans/*chat*`: rewrite command/health/settings cho v2 process profile hoặc banner historical trước Phase 1.
- Frontend `AiChatPanel`/`CompanyAiAnalysisSection`: thay tier/model/mechanics copy bằng outcome, source, ETA, credits, coverage và safe degradation.

Phase 0 tạo generated stale-doc/config inventory bằng `rg` và CI fail nếu operator-facing docs còn hướng dẫn bật legacy/Agents/canary/v1/old WSGI chat sau cutover. Baseline/eval docs phải có `as_of`, build/profile/endpoint/price/privacy terms và explicit `historical|current|target` status.
