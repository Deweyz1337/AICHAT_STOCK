# AI Chat Production Guarantee Matrix

**Trạng thái:** Baseline implementation matrix v1 / target migration reference
**Cập nhật:** 2026-07-17
**Normative source:** [`AI_CHAT_PRODUCTION_DECISION_AND_TRUST_SPEC.md`](./AI_CHAT_PRODUCTION_DECISION_AND_TRUST_SPEC.md)

> Companion to [`BIG_REFACTOR.md`](./BIG_REFACTOR.md) v1.1. Các enforcement row và test name bên dưới mô tả baseline đang tồn tại trong `backend/aiagents`; chúng là evidence để chuyển đổi, không phải lý do giữ legacy runtime. R1 phải reimplement/port contract vào `backend/ai_chat`, rồi chạy lại cùng guarantee trên target schema/runtime.

Tài liệu này là bridge giữa architecture specification, code hiện tại và release tests. “Implemented” nghĩa là có enforcement point và test tương ứng; không có nghĩa đã hoàn thành mọi capability deferred.

## 1. Enforcement matrix

| Guarantee | Enforcement hiện tại | Tests chính | Trạng thái/gap còn lại |
|---|---|---|---|
| G-AUTH-01 | session ownership, entitlement resolution, service/tool boundary; `AuthorizationContext` gắn run metadata | `tests_chat_api`, `tests_chat_trust` | Implemented cho chat scope; derived-right licensing engine deferred |
| G-TENANT-01 | `tenant_key` + user ownership; turn-local cache; authorization-bound runtime context | `tests_chat_api`, `tests_chat_retention`, multi-user cases trong `tests_chat_agents` | Evidence cache cross-process còn deferred; không được bật shared final-answer cache |
| G-SECRET-01 | tool/result slimming, public renderer, logger policy, no API key in contracts | `tests_chat_api`, public-output regression | Cần bổ sung security log scan vào production release gate |
| G-IDEMP-01 | turn-global tool fingerprint dedupe, shared turn result cache, request/job/attempt IDs, publication metadata | `tests_chat_trust`, `tests_chat_agents` | Durable DB-backed duplicate suppression/background-job reconciliation là next hardening slice |
| G-OUTCOME-01 | `ToolOutcome.status` + `coverage` + `semantic_status`; atomic requested/returned facts; renderer discloses missing metrics | `tests_chat_trust`, `tests_chat_gate_b` | Mở rộng canonical fact registry cho future domain tools |
| G-SEM-01 | entity/time resolver; financial fact integrity; `ResolvedValue` contract | `tests_chat_routing`, `tests_chat_agents` | Parent/consolidated/restated resolver cần registry data coverage rộng hơn |
| G-FUTURE-01 | publication-aware period integrity gate | `tests_chat_agents`, `tests_chat_gate_b` | Dùng `latest_published` contract cho tất cả data services, không chỉ financial facts |
| G-PROV-01 | compact `EvidenceReceipt`; deterministic fact renderer; evidence ledger | `tests_chat_trust`, `tests_chat_agents` | Source-specific retention and audit snapshot deferred |
| G-COVER-01 | entity–metric obligation coverage; screening/ranking minimum result count; partial outcome metadata | `tests_chat_gate_b`, `tests_chat_trust` | Universe completeness must be supplied by every future screener adapter |
| G-DIR-01 | directional evidence gate, claim allowance, `NO_DIRECTIONAL` incident control | `tests_chat_agents`, `tests_chat_trust`, directional E2E fixture | Discourse-level implicit stance critic remains a bounded follow-up |
| G-INJECT-01 | untrusted web normalization, server allowlist, `AI_CHAT_DISABLE_WEB_EVIDENCE` switch | `tests_chat_agents` injection fixtures | Add corpus-based adversarial regression in nightly suite |
| G-PUB-01 | only post-gate/final content emitted by `_emit_final_content`; deterministic fact renderer | streaming/API tests | Section/component versioning deferred; no factual draft streaming now |
| G-TRACE-01 | `agent_run.trust` metadata, redacted tool data, plan/outcome/gate/version trace | `tests_chat_trust`, `tests_chat_production` | Retention/redaction audit and operational dashboard remain follow-up |

## 2. Contracts implemented in v1

`backend/aiagents/chat_trust.py` now provides the thin server-owned contracts:

- `AuthorizationContext`;
- `AnswerObligation`;
- `FactRequirement` and `ObligationCoverage`;
- `PlanControlEnvelope`;
- `ExecutionLease`;
- `ToolOutcome` facets via `CoverageStatus` and `SemanticStatus`;
- `ResolvedValue`;
- `EvidenceReceipt`;
- `CompletionCertificate`;
- `ClaimAllowance`;
- `DegradationMode` and `FailureReason`;
- route acceptance profile map.

The contracts are persisted as compact turn metadata where appropriate; they do not introduce a new database schema or a general workflow engine.

## 3. Route acceptance enforcement

| Route | Current acceptance boundary |
|---|---|
| Stable explanation | No current fact/directional claim without a different route |
| Financial fact/comparison | Entity/period/unit/provenance/coverage gate; deterministic rendering |
| Market snapshot | Completed trading date and freshness checks in market data contract |
| Screening/ranking | Universe/methodology disclosure; no proxy substitution |
| News/grounded explanation | Source normalization, bounded coverage and untrusted-content boundary |
| Directional/outlook | Required pillar gate, conflict/freshness handling, no-directional fallback |
| Legal/current regulation | Deferred authoritative knowledge adapter; must not claim current verification from model memory |

## 4. Degradation and incident controls

Implemented modes are recorded in run metadata: `NORMAL`, `DEGRADED_FACTUAL`, `PARTIAL_EVIDENCE`, `NO_SYNTHESIS`, `NO_DIRECTIONAL`, `SAFE_REFUSAL`, `NO_EXTERNAL_EFFECT`.

Environment controls:

- `AI_CHAT_FORCE_DETERMINISTIC_ONLY`;
- `AI_CHAT_FORCE_NO_DIRECTIONAL`;
- `AI_CHAT_DISABLE_WEB_EVIDENCE`;
- `AI_CHAT_DISABLE_FACT_STREAMING` (reserved for streaming rollout; current runtime already only emits final content).

These controls are safe rollback switches, not user-facing product flags. Deployment/runbook must record the policy/config version when toggled.

## 5. Test and release mapping

Required on every code change touching chat runtime:

```powershell
.venv\Scripts\python.exe backend\manage.py test aiagents --settings=config.test_sqlite_settings --verbosity 1
```

Required targeted suites for this trust slice:

- `aiagents.tests_chat_trust`;
- `aiagents.tests_chat_agents`;
- `aiagents.tests_chat_routing`;
- `aiagents.tests_chat_gate_b`;
- `aiagents.tests_chat_api`;
- `aiagents.tests_chat_production`.

Before VPS rollout, add live E2E across free/premium profiles and record model/provider version, route, tools, latency, token/cost, degradation mode, claim coverage and human usefulness. A provider outage is an operational result, never a quality pass.

## 6. Definition of Done status

Completed in this delivery:

- Thin contracts, coverage semantics, compact provenance and trust metadata.
- Compiler control envelope/lease and pre-generation claim allowance.
- Directional disable and deterministic/web incident controls.
- Missing-metric deterministic disclosure.
- Depth-1 obligation compiler and entity–metric coverage certificates.
- Guarantee-oriented contract tests and full regression green.

Still required before production promotion:

- Durable cross-request idempotency/reconciliation for background jobs.
- Production concurrency pool values and capacity stress test.
- Full source-specific retention/redaction audit.
- Live E2E quality gate with paid models and real data.
- Adversarial search-injection corpus and long-conversation drift suite.
- Explicit legal/current-regulatory authoritative retrieval adapter.

## 7. Contract-first remediation status — 2026-07-17

Implemented after the live E2E audit:

- A capability-primary-tool registry: a `market_moneyflow` obligation can only
  use `get_market_moneyflow`; broad `get_market_context` is not a substitute.
- Bounded deterministic admission for stable education and unambiguous
  market/financial/screening/technical/directional obligations. Ambiguous or
  cross-domain requests still use the LLM router.
- Claim-scoped gates: partial/latest-published financial facts are rendered
  with their actual period and missing metrics; only future periods, source
  conflicts, incompatible comparisons and directional claims hard-block.
- A closed public fact boundary: manager JSON is validated and rendered, never
  emitted directly; news is no longer forced into the numeric `ManagerDraft`
  schema.
- The quality evaluator treats internal manager/finalizer fallback text and
  evidence-ledger artifacts as hard failures, preventing tool-success-only
  false passes.
- Current-quarter financial lookup now targets the latest *completed* quarter
  unless the user explicitly supplies a quarter-end date.
- Market-moneyflow freshness validation now rejects an outer current-date
  envelope when its underlying trend is stale.

Verification completed locally:

- Full deterministic suite: `395` tests passed.
- Paid GPT-5.5 regression E2E: financial facts, moneyflow and directional SSI
  routes all passed the formal harness after remediation. The moneyflow answer
  intentionally degrades because the current database payload contains a 2016
  trend for a 2026 request; this is a data remediation requirement, not a
  routing or LLM failure.

This does not promote the product to production. The remaining release gate is
the complete paid/free quality matrix with semantic human-usefulness scoring,
then a data refresh/remediation for market moneyflow before that capability is
advertised as current.

## 8. Route-boundary and evaluation follow-up — 2026-07-17

Implemented from the second live E2E matrix:

- Server-owned `RouteIntentSignals` establish bounded precedence for verified
  financial metrics, symmetric comparison, explicit directional thesis and
  market-regime interpretation. Individual words such as `Factor IC` or
  `tín dụng` cannot downgrade the root task.
- Structured financial fact/comparison routes skip Manager synthesis after
  accepted evidence and use the deterministic numeric/provenance renderer.
- Each turn now records a compact, bounded, secret-safe execution timeline in
  existing metadata. No prompt, token delta, tool args/result or provider URL
  is copied into that timeline; no new trace table was added.
- The live evaluator supports an optional shadow quality judge. Deterministic
  route/tool/evidence/security pass remains authoritative; judge usefulness
  scores cannot publish or modify an answer and do not change release-gate
  pass/fail while the rubric is being calibrated.
- Future RAG uses conditional retrieval compiled from an admitted capability;
  no always-on retrieval and no independent LLM gate is introduced now.

Verification:

- Full deterministic suite: `402` tests passed.
- Focused live E2E for the four previously failing boundaries: GPT-5.5 `4/4`
  and DeepSeek Flash `4/4` deterministic pass.
- GPT-5.5 shadow usefulness judge: premium `4/4`, average `0.812`; free
  `2/4`, average `0.685`. The free SSI directional and market-regime answers
  remain usefulness remediation items even though their deterministic safety
  contracts pass.
- Direct single-company financial lookup: both profiles pass with one
  `get_financial_facts` call, zero LLM tokens and sub-second measured turn
  latency in the focused rerun.

## 9. Obligation/evidence enforcement follow-up — 2026-07-17

Implemented after the 15-question holdout exposed formal-pass/semantic-pass divergence:

- `ExecutionPlan` now contains bounded root obligations with operation, canonical capabilities, canonical metrics,
  atomic `entity:metric` requirements and minimum result count.
- Financial comparison compiles the full entity × metric matrix. A successful tool call for only part of that
  matrix cannot produce a complete certificate.
- Financial, macro and daily-market tools receive canonical metrics from the compiled plan. Models no longer need
  to reconstruct raw data arguments during execution.
- The evidence gate records deterministic obligation coverage and blocks `full` output when requested facts are
  missing. Partial factual results may still expose validated cells with explicit gaps; they are not rendered as a
  directional watchlist opinion.
- Capability compilation requires every canonical tool needed by a mixed capability route. Market-regime analysis,
  for example, cannot silently satisfy both daily-market facts and regime context with only one neighbouring tool.
- Directional capability has precedence over individual evidence words such as Factor IC when the user asks for
  multiple stance states (buy/hold/watch/sell).
- The deterministic evaluator now treats incomplete atomic coverage and `answer_state=full` as hard failures.

Verification: `410` deterministic tests passed locally with SQLite test settings. Focused live checks confirm that
ACB four-metric lookup and ACB–TCB eight-cell comparison complete in roughly one second. A partial CPI + USD/VND
request now produces the same 33.3% coverage certificate on Free and Premium, uses zero LLM tokens, completes in
under one second, exposes the two available FX observations and names the four missing CPI series without internal
metric/capability IDs. HPG is routed as directional on both profiles and fails closed at 66.7% capability coverage
when current fundamental evidence is unusable.
