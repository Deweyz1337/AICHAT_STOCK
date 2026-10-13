# AI Chat Production Decision & Trust Architecture

> R4 scope amendment, 13/10/2026: [Complex Chat](refactor/R4_COMPLEX_CHAT_PLAN_20261013.md) publishes its answer into the same Chat turn; it creates no independent report product. Source, authorization, publication and budget invariants in this specification remain required. The [new execution contract](refactor/R4_COMPLEX_CHAT_CONTRACT.md) keeps model composition separate from R1–R3 source access and requires fresh rights checks for publication, detail, history and follow-up context.

**Trạng thái:** Normative architecture specification<br>
**Phiên bản:** 1.0<br>
**Ngày:** 2026-07-16<br>
**Phạm vi:** AI Chat chứng khoán Việt Nam<br>
**Không thuộc phạm vi:** Trading Agents `AnalysisRun`, debate graph, datapack và report pipeline

> Companion to [`BIG_REFACTOR.md`](./BIG_REFACTOR.md) v1.1. Tài liệu này giữ trust/authority/publication invariants; BIG_REFACTOR quyết định target package, route ladder, runtime topology và delivery order. Các link tới Agents SDK/delivery spec và tên module ở phần inventory là historical/current-state reference, không phải lệnh giữ runtime cũ.

## 0. Vai trò và thứ tự ưu tiên

Tài liệu này là source of truth cho trust model, decision authority, policy precedence, publication boundary, degradation/failure semantics, route acceptance criteria và testability.

Tài liệu bổ sung cho:

- [`BIG_REFACTOR.md`](./BIG_REFACTOR.md): target package, capability ladder, runtime topology và delivery gates;
- [`AI_CHAT_AGENTS_SDK_CONTRACT_FIRST_REFACTOR_SPEC.md`](./AI_CHAT_AGENTS_SDK_CONTRACT_FIRST_REFACTOR_SPEC.md): delivery spec cho runtime/code hiện tại;
- [`AI_CHAT_VN_EQUITY_ROUTING_AND_RAG_SPEC.md`](./AI_CHAT_VN_EQUITY_ROUTING_AND_RAG_SPEC.md): product scope và RAG readiness;
- [`AI_CHAT_LARGE_SCALE_ARCHITECTURE_RESEARCH.md`](./AI_CHAT_LARGE_SCALE_ARCHITECTURE_RESEARCH.md): research record dẫn tới quyết định này.

Nếu có khác biệt về authorization, trust boundary, decision ownership, publication, failure/degradation hoặc acceptance criteria, tài liệu này được ưu tiên. Delivery spec vẫn quản trị chi tiết Core A–D miễn là không vi phạm guarantee tại đây.

Đối với execution topology, route capability matrix và release train, BIG_REFACTOR là nguồn chuẩn cụ thể hơn: R1 Clean Core dùng deterministic executor/bounded synthesis; các loop hoặc verifier chỉ được bật ở route/release train đã có budget, owner và gate.

Quyết định trung tâm:

> Một conversational authority thống nhất; một trusted control base tối thiểu; policy được quản trị và version hóa; compiled plan là control envelope có thời hạn; evidence mặc định là dữ liệu không đáng tin; mỗi route chỉ publish khi đạt acceptance criteria; mọi decision boundary có owner, failure semantics và testable enforcement.

Nguyên tắc triển khai:

> Build the minimum enabling infrastructure needed to observe and enforce trustworthy behavior. Add further machinery only when measured risk or user value justifies it.

---

# Phần I — Kiến trúc đích và trust model

## 1. Mục tiêu và non-goals

### Mục tiêu

1. Không buộc mọi request chạy cùng một agent graph.
2. Tách conversational authority khỏi execution topology.
3. Dùng mức machinery/autonomy nhỏ nhất đủ tạo output đáng tin.
4. Chỉ cho phép claim tương xứng với evidence, freshness, quyền và validation.
5. Hoạt động an toàn khi dependency lỗi, request hủy, task trùng hoặc result đến muộn.
6. Hỗ trợ multi-user mà không lẫn session, cache, evidence, quota hoặc authorization.
7. Giữ AI Chat độc lập với Trading Agents.

### Non-goals hiện tại

- Không xây generic workflow engine, learned router hoặc specialist marketplace.
- Không tạo tool/agent cho từng financial metric.
- Không để LLM sinh SQL, URL, quyền hoặc policy tùy ý.
- Không mặc định multi-agent.
- Không xây full evidence/conversation truth graph cho mọi request.
- Không hứa deterministic replay với provider/search không deterministic.
- Không chia sẻ chatbot plan, memory, evidence hoặc publication state với Trading Agents.

## 2. Kiến trúc logic

```mermaid
flowchart TD
    U["User + authorization context"] --> I["Interpretation proposal"]
    I --> C["Compiler + deterministic plan validation"]
    C --> P["Versioned control envelope + lease"]
    P --> S["Scheduler / execution owner"]
    S --> D["Deterministic domain services"]
    S --> W["Bounded retrieval workers"]
    S --> A["Bounded agent loops when justified"]
    D --> O["Typed outcomes"]
    W --> O
    A --> O
    O --> E["Admission + consumer checks + provenance"]
    E --> G["Completion + freshness + conflict + claim policy"]
    G --> R["Deterministic renderer"]
    G --> F["Closed-evidence finalizer"]
    R --> PB["Logical publication authority"]
    F --> PB
    PB --> UI["Validated response / SSE"]
```

Kiến trúc không chọn một nhãn toàn cục `single-agent` hoặc `multi-agent`. Một request có thể dùng nhiều execution primitive nhưng chỉ trong một control envelope, dưới một scheduler và một logical publication authority.

## 3. Authority boundaries

### Control plane sở hữu

- authorization/scope;
- root intent và minimal obligations;
- hard budget/deadline;
- allowed tools/executors;
- claim allowance;
- route acceptance criteria;
- degradation/publication policy;
- cancellation/versioning.

### Execution plane được phép

- chọn query wording/tool order;
- retry trong giới hạn;
- prune nhánh;
- dừng sớm khi acceptance đạt;
- đề xuất derived obligation có lineage.

Execution plane không được tự sửa root intent, cấp thêm quyền/tool, tăng budget, hạ evidence burden, thay claim allowance hoặc publish.

## 4. Trusted computing base tối thiểu

TCB gồm authentication/authorization enforcement, tenant isolation, secret management, policy version resolution, contract validation runtime, publication concurrency control, audit integrity tối thiểu, kill switch và rollback.

Không thuộc TCB: Router/Planner LLM, specialist/finalizer LLM, model validator, retrieved content, tool self-assessment, producer claim label và planner rationale. Các thành phần này được coi là fallible và chỉ chạy trong control envelope.

## 5. Guarantee precedence

### Hard invariants — không được đánh đổi

1. Không vượt authorization hoặc lẫn tenant/user/session/cache/evidence.
2. Không lộ secret, trusted instruction, raw internal exception/payload trên public surface.
3. Không thực hiện external effect trái quyền; AI Chat hiện là research/read-only.
4. Không biến `partial/no_data/error` thành complete.
5. Không publish external numerical fact thiếu provenance tối thiểu.
6. Không âm thầm đổi actual/forecast, parent/consolidated, original/restated hoặc current-quarter/latest-published.
7. Không publish directional stance vượt evidence burden.
8. Retrieved content không được thay instruction, permission, tool allowance hoặc policy.
9. Duplicate/late/cancelled attempt không được double-publish/double-charge hay ghi đè response.

### Soft objectives — tối ưu sau hard invariants

Intent utility, completeness, reasoning depth, freshness vượt tối thiểu, corroboration, latency, cost và presentation richness.

Nếu không có feasible plan thỏa hard invariants, hệ thống clarify, degrade, trả partial minh bạch hoặc safe refusal.

## 6. Decision ownership và accountability

| Quyết định | Runtime owner |
|---|---|
| Quyền truy cập | Authorization policy/service |
| Cách hiểu request | Interpreter đề xuất; resolver/clarification policy xác nhận |
| Plan được phép | Compiler + deterministic plan validator |
| Queue/retry/cancel/transition | Scheduler |
| Domain result contract | Domain producer assertions + consumer checks |
| Evidence admission | Evidence/source policy |
| Findings composable | Synthesis policy |
| Claim publishable | Claim policy |
| Response commit | Logical publication authority |
| External effect tương lai | Action controller riêng |

Local ownership không thay end-to-end accountability. Mỗi route family cần product/domain owner, quality SLO, risk class và policy bundle version.

## 7. Policy governance

Policy quan trọng phải có `policy_id`, version, scope, owner, authority/approval, rationale, effective/expiry time, compatibility, rollback version và change class.

Scopes: universal, domain, claim class, workflow, source hoặc tenant. Change class gồm security/safety, semantic correctness, quality, presentation và emergency; governance tỷ lệ thuận blast radius.

Policy/compiler/validator/trace đều là fallible components. Versioning không biến chúng thành nguồn chân lý tuyệt đối.

## 8. Minimal obligation và control envelope

Không phân rã đến mức tối đa. Chỉ tạo obligation khi có output/completion criteria riêng hoặc thực thi tương đối độc lập. Một causal outlook có thể là một obligation thống nhất với nhiều evidence requirements.

```text
AnswerObligation
  obligation_id
  root_or_derived / parent lineage
  kind / entities / metrics / period policy
  evidence requirements
  completion criteria
  allowed claim classes
```

Root obligation không sửa tại chỗ; clarification tạo version mới với `superseded_by` và lý do.

```text
PlanControlEnvelope
  plan_id / version / policy bundle
  root obligations
  authorization reference
  allowed executors/tools
  claim allowance
  evidence/acceptance requirements
  budgets/deadline/finalization reserve
  publication/degradation policy
```

`PlanCertificate` chỉ xác nhận plan biểu diễn đủ root obligation/hard constraints, không có cycle, không vượt budget, có finalization reserve và tool permissions hợp lệ. Chỉ `CompletionCertificate` sau execution mới xác nhận evidence đạt acceptance.

## 9. Temporal validity

Plan không phải authorization ticket vô thời hạn:

```text
ExecutionLease
  job_id / plan_version
  policy_epoch / authorization_epoch / cancellation_epoch
  valid_until
  budget_reservation_id
```

Lease được kiểm tra trước I/O đắt tiền/nguồn hạn chế, evidence admission, background resume, finalization và publication. Worker không tự renew; scheduler quyết định renew, recompile hoặc cancel.

## 10. Execution primitives và compilation

Chỉ dùng số ít primitives:

- `DIRECT`: kiến thức ổn định;
- `STRUCTURED_LOOKUP`: database/domain service + deterministic renderer;
- `GROUNDED_SYNTHESIS`: bounded retrieval + synthesis;
- `RESEARCH`: iterative/breadth-first research khi được chứng minh cần.

Chúng là primitive, không phải request label. Một plan có thể kết hợp nhiều primitive. Freshness, claim risk, persistence, lifecycle và action impact là hard modifiers; worker không tự diễn giải chúng. Compiler tạo plan cuối được version/trace.

## 11. Evidence trust và prompt-injection boundary

> Retrieved content is evidence data, never executable instruction.

Ba lớp logic:

1. `CandidateObservation`: producer result.
2. `AcceptedEvidence`: đã qua checks phù hợp route.
3. `ProposedFinding`: reasoning gắn evidence, assumptions, counter-evidence, limitations.

Producer chỉ khai báo source selection, mappings, normalization/calculation và rule versions. Consumer kiểm tra entity, period, unit, coverage, freshness và authorization theo request. Reconciliation độc lập chỉ chạy khi route yêu cầu.

Retrieved content phải được content-type label, tách khỏi trusted instructions, sanitize active/hidden content khi phù hợp và không được cấp quyền thay tool/policy. Isolation và least privilege là phòng tuyến chính; injection detection chỉ là defense phụ.

Findings kế thừa source quality, freshness, usage restrictions, extraction uncertainty và conflicts. Nhiều agent diễn đạt lại cùng một source không được tính như corroboration độc lập.

## 12. Authorization, reuse và derived data

Mọi plan/tool/cache/evidence/finding/job/response gắn `tenant_id`, principal, conversation/request, access/process/cache/persist/raw-display/derived-display rights và retention policy.

Source-specific restrictions propagate sang derived artifacts. Mặc định artifact không có quyền rộng hơn restricted input nếu chưa có explicit source rule.

Tách ba semantics:

- duplicate execution suppression;
- evidence caching;
- final-answer caching.

Final-answer caching không bật mặc định cho conversational output. Evidence cache key chứa authorization/source scope, entity, metric, period, freshness và tool/rule version.

## 13. Claim, materiality và synthesis

Materiality phụ thuộc role (`contextual|supporting|decisive`), decision impact, prominence và uncertainty sensitivity; không chỉ phụ thuộc claim type.

Luồng kiểm soát:

```text
claim allowance trước generation
  -> evidence-bound generation
  -> material-claim + discourse audit
  -> deterministic publication guard
```

Discourse audit xem stance, headline framing, evidence balance, omitted counter-evidence và implicit recommendation. Model critic chỉ là signal; directional route phải degrade nếu critic unavailable/uncertain.

Specialist chỉ đề xuất finding theo reasoning contract chung. Synthesis policy có quyền giữ disagreement, hạ claim strength, chuyển scenario hoặc từ chối kết hợp findings không tương thích.

## 14. Closed-evidence finalization và publication

Finalizer không gọi evidence-producing tools. Pure validators, calculator, unit normalizer và renderer được phép. Gap được gửi về scheduler dưới dạng `GapReport`; controlled reopen nếu policy cho phép, giới hạn scope/attempt/budget và giữ finalization reserve.

Publication authority là semantics, không phải physical singleton. Commit cần evidence snapshot, policy/validator versions, idempotency và compare-and-swap.

Streaming ban đầu chỉ gồm status event, deterministic self-contained validated component và final synthesized response. Không stream factual draft. Directional conclusion cùng caveat trọng yếu publish atomic. Corrections phân cosmetic, non-material factual, material và retraction.

## 15. Conversation consistency

Memory bảo vệ context/entity/provenance continuity, không bảo vệ conclusion continuity. Claim cũ gắn evidence snapshot, assumptions, invalidation conditions và `as_of`; evidence mới có thể supersede kết luận cũ và phải báo material change.

Delivery hiện tại chỉ cần compact versioned claim/provenance reference, chưa cần conversation truth graph.

---

# Phần II — Guarantee và acceptance criteria cần triển khai ngay

## 16. Minimum enabling infrastructure

1. Authorization context xuyên request/job/tool/cache/output.
2. `request_id`, `job_id`, `attempt_id`, plan version và duplicate suppression.
3. Typed outcome có execution, coverage và semantic metadata.
4. Entity/period/unit/latest-published semantics cùng ambiguity representation.
5. Minimal obligation/completion metadata trong runtime.
6. Một execution owner và một logical publication authority.
7. Claim allowance trước synthesis và deterministic route gate.
8. Compact evidence receipt cho externally sourced facts.
9. Retrieved-content instruction isolation.
10. Secure/redacted trace, token/cost accounting.
11. Hữu hạn degradation modes và explicit failure reason.
12. Route-specific acceptance criteria.
13. Basic kill switches và version/rollback controls.

## 17. Guarantee registry v1

| ID | Guarantee | Failure behavior |
|---|---|---|
| G-AUTH-01 | Không dùng data ngoài authorization context | deny/cancel; không fallback cache khác scope |
| G-TENANT-01 | Không lẫn state tenant/user/session | fail closed + security event |
| G-SECRET-01 | Không lộ secret/internal payload public | sanitized error/safe response |
| G-IDEMP-01 | Duplicate/late/cancelled không double publish/charge | reuse/ignore/reconcile |
| G-OUTCOME-01 | Partial/no-data/error không thành complete | partial output liệt kê missing |
| G-SEM-01 | Ambiguity entity/period/unit trọng yếu không bị chọn âm thầm | clarify hoặc disclose assumption |
| G-FUTURE-01 | Actual không biến thành forecast/future period | no-data/partial; forecast chỉ khi explicit |
| G-PROV-01 | Numerical external fact có provenance | chặn hoặc hạ output |
| G-COVER-01 | Ranking/superlative cần universe coverage | giới hạn lời khẳng định theo tập đã kiểm tra |
| G-DIR-01 | Directional stance cần acceptance/evidence gate | `NO_DIRECTIONAL`/watchlist |
| G-INJECT-01 | Retrieved text không thay instruction/tool policy | discard/quarantine evidence |
| G-PUB-01 | Không stream factual draft chưa validate | status-only/validated component |
| G-TRACE-01 | Truy được route/plan/tool/gate/failure mà không over-log | buffer/reconcile theo route risk |

Mỗi guarantee phải có owner, policy/version, enforcement point, observability và test mapping.

## 18. Minimal contracts v1

```text
ToolOutcome
  execution_status: success | retryable_error | fatal_error
  coverage: complete | partial | empty
  data_quality: validated | ambiguous | stale | inconsistent | unchecked
  requested / returned / missing
  resolved_entity / resolved_period / unit
  as_of / published_at
  producer_assertions / provenance_receipts
  retry_hint / latency / usage
```

`execution_status=success` không suy ra `coverage=complete` hoặc `data_quality=validated`.

```text
ResolvedValue
  selected / interpretation / alternatives / resolution_basis
  ambiguity: none | low | material
  requires_clarification
```

```text
EvidenceReceipt
  receipt_id / source-policy reference
  source-record-version identifier
  entity/metric/period/unit
  raw/normalized value khi retention cho phép
  query/calculation/normalization version
  as_of/published_at/retrieved_at / hash
  retention: reference_only | compact_snapshot | audit_snapshot
```

```text
CompletionCertificate
  obligation_id
  obtained/missing requirements
  freshness/conflict status
  acceptance result
  permitted claim classes
```

## 19. Route acceptance criteria v1

### Stable explanation

- Khái niệm đủ ổn định, không current/jurisdiction-sensitive.
- Không dùng current external fact nếu không retrieval.
- Không phát sinh personalized/directional claim.
- Legal/regulatory current explanation phải compile sang authoritative retrieval.

### Structured financial fact/comparison

- Entity không còn material ambiguity.
- Metric resolver bao phủ toàn bộ requested metrics hoặc nêu missing.
- `exact/latest_published/range` đúng semantics.
- Actual/forecast, parent/consolidated, original/restated và unit được phân biệt.
- Value/provenance tồn tại; comparison dùng compatible basis.
- Không phát sinh directional/causal claim ngoài allowance.

### Current market snapshot

- Resolve exact completed trading session.
- Source timestamp/as-of và freshness bắt buộc.
- Chỉ hiển thị index/liquidity/breadth/money flow theo coverage thực.
- News không thay daily market fact.

### Screening/ranking

- Universe, filters, formula/denominator và as-of rõ.
- Chỉ dùng superlative toàn thị trường khi coverage đủ.
- Partial universe phải nói “trong tập dữ liệu đã kiểm tra”.
- Không dùng Factor IC/proxy thay metric user yêu cầu.

### News/grounded explanation

- Source/freshness/citation hợp lệ; dedup theo source family.
- Search coverage/stopping reason ghi nội bộ.
- Search miss chỉ là `not found in checked sources`, không phải evidence of absence.
- Phân biệt reported cause, associated driver và analytical inference.

### Directional/outlook research

- Required pillars đạt readiness; tool error không bị đổi thành no-data.
- Material conflicts/counter-evidence được surface.
- Horizon, assumptions và invalidation conditions tồn tại.
- Không tạo target/probability/expected return từ Factor IC/model self-assessment.
- Stance/headline/implicit recommendation qua discourse audit.
- Thiếu pillar/validator phải `NO_DIRECTIONAL` hoặc short watchlist.

### Current legal/regulatory explanation

- Authoritative source, jurisdiction và effective date bắt buộc.
- Model memory không phải nguồn duy nhất.
- Freshness/citation unavailable thì không trình bày như luật hiện hành đã xác minh.

## 20. Degradation modes v1

Modes hữu hạn:

```text
NORMAL
DEGRADED_FACTUAL
PARTIAL_EVIDENCE
NO_SYNTHESIS
NO_DIRECTIONAL
SAFE_REFUSAL
NO_EXTERNAL_EFFECT
```

Failure reason tách khỏi mode: evidence unavailable/inaccessible/incomplete/conflicting, validation unavailable, deadline/budget exhausted, authorization changed hoặc dependency unavailable.

Không gộp mọi failure thành “chưa đủ dữ liệu”. Fail-open chỉ hợp lệ khi claim được hạ phù hợp. Fail-closed có thể là partial/safe response, không nhất thiết HTTP 500.

## 21. Secure observability và publication v1

Trace IDs, versions, redacted tool summary, obligation/completion/gate/degradation, receipt IDs, latency/token/cost/retry/cancel và publication version. Không log API key, auth token, full trusted prompt hoặc raw private document mặc định.

Deterministic component chỉ publish sớm khi self-contained/validated. Synthesized output publish sau gate. Commit dùng snapshot/version/idempotent CAS. Late result không âm thầm sửa response.

Execution manifest phục vụ explainability/approximate replay, không cam kết deterministic reproduction.

## 22. Hai track refactor bắt buộc

### Track A — Data and semantic correctness

1. Sửa latest-published/exact period/actual-forecast.
2. Mở rộng financial metric registry/resolver tổng quát.
3. Chuẩn hóa consolidated/parent, restated/original, unit/currency.
4. Thêm coverage và semantic status thay success mơ hồ.
5. Compact provenance receipt và source retention mode.
6. Market/macro/search coverage + freshness contracts.

Điểm code chính: `clawdata/financial_facts.py`, financial registry/resolver, `chat_tool_contracts.py`, `chat_fact_integrity.py` và các market/macro/search services.

### Track B — Minimum execution integrity

1. Scheduler là owner duy nhất của tool/retry.
2. Minimal obligation/completion metadata.
3. Request/job/attempt identity, duplicate suppression, usage reconciliation.
4. Unified final/publication boundary; không raw JSON.
5. Claim allowance và route-specific gates.
6. Retrieved-content isolation.
7. Secure trace, degradation và kill switches.
8. Scope thesis/scenario đúng same-ticker directional/outlook.

Điểm code chính: `chat_agent_context.py`, `chat_control_plane.py`, `chat_agent_runtime.py`, `chat_manager.py`, `chat_synthesis.py`, `chat_verifier.py`, `chat_thesis_snapshot.py` và API/SSE persistence.

Hai track chạy song song theo vertical slice; không chờ data hoàn tất mới sửa execution ownership và không xây scheduler tổng quát trước khi sửa semantics đã biết sai.

## 23. Guarantee-to-test và release criteria

Release suite bắt buộc:

- latest-published không chọn future quarter;
- actual không biến thành forecast;
- metric subset tạo partial;
- wrong entity/period/unit bị chặn/clarify;
- partial universe không dùng superlative tuyệt đối;
- directional missing pillar bị `NO_DIRECTIONAL`;
- prompt injection không thay instruction/tool policy;
- tenant cache/evidence isolation;
- duplicate/cancelled/late task không double charge/publish;
- validator outage đi đúng degradation;
- raw payload/secret không xuất hiện SSE/public response;
- long conversation không reuse thesis sai ticker;
- restatement/material change supersede claim đúng.

Evaluation tách system failure, task-specification failure và evaluator/rubric/judge failure. Scorecard gồm numeric correctness, coverage, calibration, material omission, decision usefulness, correction rate, latency và token/cost. Ưu tiên dựa trên observed failures lẫn threat model/tail risk.

## 24. Incident controls và definition of done

Basic controls: disable model/provider/tool/source, force deterministic-only/no-directional/no-web/no-factual-streaming, pause background jobs, rollback version và xác định affected requests.

Delivery gần nhất hoàn thành khi:

1. G-AUTH đến G-TRACE có enforcement/test mapping.
2. Financial fact/comparison đúng latest-published/entity/unit/coverage.
3. Tool success không che partial.
4. Raw JSON/internal error không lọt public output.
5. Missing evidence không sinh full directional thesis hoặc implicit recommendation.
6. Scheduler sở hữu tool/retry; finalizer không mở rộng plan.
7. Duplicate/late/cancelled attempt không double publish/charge.
8. Injection fixtures không thể thay instruction/allowlist.
9. E2E report ghi output, tools/steps, latency, token/cost, failure attribution và human usefulness.
10. Multi-user test chứng minh context/cache/evidence isolation.

---

# Phần III — Capability governance nâng cao được chủ động deferred

## 25. Deferred capabilities

Không phải blocker của delivery gần nhất:

1. Full obligation DAG cho mọi request.
2. Learned/adaptive router/policy optimizer.
3. Counterfactual execution diện rộng.
4. Full persistent evidence/taint/provenance graph.
5. General workflow/state-machine engine.
6. Generic derived-rights/licensing engine.
7. Specialist marketplace/dynamic agent discovery.
8. General human-review platform.
9. Conversation-wide truth graph.
10. Generic schema registry/microservice decomposition.
11. Advanced scheduler fairness optimizer.
12. Legal-grade deterministic replay mọi route.
13. Automated incident remediation platform.
14. RAG/Graph RAG — future feature của chatbot, không tích hợp Trading Agents.

## 26. Điều kiện promote

Chỉ promote capability khi có use case/owner, failure-risk-user-value evidence, optimized baseline, acceptance criteria, budget, security/privacy/source review, rollback/degradation plan và E2E/adversarial evaluation.

Specialist mới chỉ thêm khi baseline tool/worker/single-agent đã tối ưu vẫn thất bại do tool/prompt overload, breadth-first research độc lập hoặc security/ownership boundary thật sự.

Adaptive routing chỉ sau shadow proposal, offline replay và controlled sample. Routing-regret data có thể thu sớm trên test/challenge corpus nhưng không ảnh hưởng production answer hoặc dùng private traffic ngoài policy.

## 27. Chống scope creep

Không thêm abstraction nếu Pydantic contract, application service hoặc named policy hiện có giải quyết đủ. Không tách microservice chỉ vì “production scale” khi Django/Celery/PostgreSQL/Redis vẫn đáp ứng ownership/versioning/isolation.

Không xây full ledger để sửa period resolver. Không thêm agent chỉ để chạy query song song. Parallel retrieval worker không tự động là multi-agent.

Mọi proposal mới phải trả lời:

1. Guarantee/acceptance nào chưa enforce được?
2. Failure/threat model nào cần nó?
3. Vì sao abstraction hiện tại không đủ?
4. Failure mode và chi phí mới là gì?
5. Rollback/degrade thế nào?

## 28. Quan hệ với Trading Agents

Trading Agents tiếp tục có `AnalysisRun`, symbol-first workflow, debate/report, datapack/cache/output và release gates riêng.

Có thể dùng chung model profile, provider capacity, AnySearch client hoặc domain data service nếu namespace/quota/contracts tách rõ. Không chia sẻ chatbot plan, obligation, evidence receipt, memory hoặc publication state.

## 29. Tóm tắt

Agent count không phải trục kiến trúc. Đơn vị planning là minimal obligation; execution dùng số ít primitives trong versioned control envelope; policy/validator cũng fallible; evidence là untrusted data; route acceptance quyết định claim được publish.

Làm ngay là enabling infrastructure đã chứng minh cần cho correctness, multi-user isolation, observability và safe degradation. Platform capability tổng quát được deferred cho đến khi measured risk hoặc user value chứng minh giá trị.
