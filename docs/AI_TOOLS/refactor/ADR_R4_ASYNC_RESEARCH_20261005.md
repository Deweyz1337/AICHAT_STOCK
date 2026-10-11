# ADR R4: bounded asynchronous research foundation

Date: 2026-10-05 (Asia/Saigon). Owner: R4 Sol implementation chat. Status: foundation subset reviewed and locally accepted (27 independent synthetic tests); runtime exposure remains unavailable. Full P0/P1 acceptance remains open.

## Decisions

1. R4 belongs to `ai_chat`. A future `ChatResearchRun` owns durable execution; `PublishedResearchArtifact` owns publication. Research has its own job API and ChatTurn keeps an immutable reference. No Trading Agents import or reuse of the whole ChatService loop.
2. `current_news` remains a separately governed source/capability with its current disabled gate. R4 orchestration does not enable it. Graph is optional and requires the R3 source/coverage gates for findings that use graph.
3. The first internal output shape is `factual_memo`, a request intent in the new isolated contract, not a new published capability or skill. Product-owned `vn_public_research_model.v1` remains a later skill choice; the existing serving catalog is unchanged. `directional_outlook` intent only validates scope/horizon here and grants no directional permission.
4. A versioned job budget counts planner, synthesizer, verifier and retry calls together. This foundation uses `r4-internal-hard-caps/v1` and synthetic usage. It preserves a reserve for finalization. It does not amend the current serving `max_llm_calls=1` policy, approve prices or authorize provider calls.
5. Run state describes execution; answer state `full | partial | insufficient` is separate. Completing a pure domain transition is not evidence acceptance, publication permission, settlement or a production guarantee.
6. Schemas validate shape. Cross-field constraints, dependency graphs, root coverage, allocation sums, request identity and lifecycle are checked in domain/application code. Schema-only acceptance is insufficient.

## Scope of this batch

Sol reviewed and delegated request, hard budget, usage, bounded DAG plan, pure run state and checkpoint identity guards. The implementation uses only the standard library and remains disconnected from serving. Separate Luna owners implemented code and independent contract tests/schema; Sol reviewed both and ran acceptance. The planning chat's earlier agents were stopped before implementation; these files were created in the execution chat.

This is a **subset of P0 and P1**, not completion of either full milestone. Evidence admission/reference, CandidateObservation/AcceptedEvidence/ProposedFinding, finding/artifact/event/API schemas, evidence port/fixture adapter, authorization lease, durable storage and publication are deliberately deferred. Missing root obligations must be explicit in a plan, but evidence sufficiency cannot yet be certified. No live data or provider call is involved.

## Reviewed public interface for Luna tickets

All dataclasses are frozen, collections are tuples, unknown fields in `from_dict` are rejected, and booleans are not accepted as integer counts. Domain errors use `ResearchContractError(ValueError)` with a stable `.code`. Internal constructors validate as well as parsers. Wire dates are canonical `YYYY-MM-DD`; datetimes use RFC3339 (YYYY-MM-DD, T/t, HH:MM:SS, optional 1–6 fractional digits, and Z/z or a ±HH:MM offset) and serialize in UTC. Compact ISO, spaces as separators, fractional offset seconds and excess fractional precision are rejected. `to_dict` emits only the documented fields. Every schema has `additionalProperties: false`.

Lead review on 2026-10-05 confirms this interface against BIG_REFACTOR, the trust spec and the runtime runbook. This is an internal foundation contract, not an API authorization envelope. Tenant/principal, current source rights, lease and accepted evidence are deliberately absent; no caller may treat these pure objects as admission/publication authority. The serving catalog and its existing one-call limit are unchanged.

Validation details: direct constructors require the documented domain types (including tuples and real Enum members for the named ResearchRunState/ResearchAnswerState fields; answer_kind, step kind and gap reason_code remain string vocabularies); wire parsers require JSON objects/arrays, exact key sets and supported versions. Dates reject datetime instances and noncanonical date strings; datetimes and `now` must be aware. Counters reject floats, strings and bool. Collections validate their member types before checking uniqueness. Embedded objects must be their documented dataclass types. Parsing failures must become `ResearchContractError`, not raw TypeError/KeyError. Wire parsers convert arrays to tuples and enum strings to Enum members. Public error codes for general validation are `invalid_shape`, `unsupported_version`, `invalid_field`, `invalid_request`, `invalid_budget`, `invalid_usage`, `invalid_step`, `invalid_gap`, `invalid_plan`, `invalid_run`, `invalid_checkpoint`; policy errors are `request_conflict`, `deadline_exceeded`, `budget_exceeded`, `finalization_reserve`, `finalization_tools_forbidden`, `invalid_transition`, `stale_cancellation_epoch`, `cancellation_requested`, `terminal_run`, `checkpoint_mismatch`, `checkpoint_dependencies`, `checkpoint_unknown_step`. Tests may assert the policy-specific codes and general error type for constructor validation.

`finalizing` and `cancel_requested` are strict bool. A checkpoint whose completed set does not yet contain the finalizer cannot consume the protected LLM/token reserve; its usage must fit the non-finalizing ceilings. Completed finalization permits total ceilings. Checkpoints remain records of counters and dependencies only, not proof of evidence, charged money or atomic completion.

### Request (`ResearchRequest`)

Fields: `request_id`, `idempotency_key`, `question`, `entity_ids: tuple[str, ...]`, `as_of: date`, `period_start: date`, `period_end: date`, `answer_kind` (`factual_memo` default or `directional_outlook`), `horizon_months: int | None` (default null), `locale` (`vi` default; allowed vi/en/zh-CN/zh-TW), `timezone` (`Asia/Ho_Chi_Minh` default; valid IANA ZoneInfo name).

- IDs/question/entity IDs are nonblank strings; request/idempotency/entity IDs max 128 characters; question max 4000 characters; 1–4 unique entities. Whitespace is not silently removed from a semantic field. IDs cannot have surrounding whitespace.
- `period_start <= period_end <= as_of` preserves actual-period semantics.
- Factual memo has no horizon. Directional intent needs exactly one entity and horizon 1–24 months; it is not accepted directional evidence.
- `to_dict` includes `schema_version: research-request/v1`; `from_dict` requires that version and all fields (including defaults as serialized).
- `canonical_request_hash(request)` hashes canonical JSON excluding only request_id/idempotency_key and sorting the entity set. Question, scope, as_of, horizon, locale and timezone remain semantic identity.
- `check_request_identity(existing_hash, incoming_request)` returns `duplicate` for the same canonical hash and raises `request_conflict` otherwise. Caller must scope the idempotency key by tenant/principal/branch in P2; the pure helper is not a global dedup store.

### Budget and usage (`ResearchBudget`, `ResearchUsage`)

Budget fields: `policy_version` (exactly `r4-internal-hard-caps/v1`), `max_steps` (1–32), `max_tool_calls` (0–128), `max_search_calls` (0–32), `max_llm_calls` (1–16), `max_input_tokens` (1–1000000), `max_output_tokens` (1–100000), `deadline: datetime`, `finalization_llm_calls`, `finalization_input_tokens`, `finalization_output_tokens` (each positive and no greater than its corresponding total).

Usage fields, all nonnegative integers, default zero: `tool_calls`, `search_calls`, `llm_calls`, `input_tokens`, `output_tokens`. Search is a separate cap and is not required to be a subset of generic tool calls in this isolated policy.

Budget wire version is `research-budget/v1`; usage is an embedded object without a version. Both have `to_dict/from_dict`.

`charge_usage(budget, used, delta, *, now, finalizing=False) -> ResearchUsage` rejects time at/after deadline, negative values, total cap overflow, or acquisition that consumes the finalization reserve. Finalization cannot make evidence-producing tool/search calls and can use its reserved LLM/tokens. All calls including failed attempts must be accounted by a future scheduler. Money/unknown provider usage is a P2 contract gap, never interpreted as zero here.

The minimal valid plan is `retrieve -> finalize` with `max_llm_calls=1`: finalize contains the single closed-evidence synthesizer and rendering. An additional synthesize or verify step is optional and consumes the same job cap. The reserve is a protected portion of the total, not an extra call counted a second time.

### Plan (`ResearchStep`, `ResearchGap`, `ResearchPlan`)

Step fields: `step_id`, `kind` (`retrieve | synthesize | verify | finalize`), `obligation_ids: tuple[str, ...]`, `depends_on: tuple[str, ...]`, `allocation: ResearchUsage`. IDs are nonblank, no surrounding whitespace, max 128. Obligation IDs are nonempty and unique. Dependencies unique and cannot reference self. Only retrieve can allocate tool/search calls. Synthesize/verify must allocate at least one LLM call. Finalize may use deterministic rendering but the complete plan must allocate at least the reserved finalization LLM/input/output counts.

Gap fields: `obligation_id`, `reason_code` (`unavailable_source | unsupported_scope | source_forbidden | dependency_error | insufficient_evidence`).

Plan fields: `plan_id`, `version` (positive int), `request_hash` (64 lowercase hex), `policy_version` (same as budget), `budget: ResearchBudget`, `root_obligation_ids: tuple[str, ...]` (1–16 unique), `steps: tuple[ResearchStep, ...]`, `unmet_obligations: tuple[ResearchGap, ...]` (default empty).

- Steps must be unique, within max_steps and form an acyclic graph with no missing dependency.
- Every referenced obligation belongs to the root set. Each root has a non-finalize step or an explicit unmet gap. A finalize-only reference cannot satisfy a root. Covered roots and unmet roots are disjoint; unknown/duplicate gaps fail.
- Exactly one finalize step exists, and every other step is its transitive dependency. This prevents retrieval after finalization.
- Non-finalize aggregate allocations fit within totals minus finalization reserve; finalization allocation is at least the reserve; all allocations together fit all hard caps.
- Wire version is `research-plan/v1`; Plan, Step and Gap provide `to_dict/from_dict` (only Plan has a schema_version).

### Run/checkpoint guards

`ResearchRunState(str, Enum)`: accepted, budget_reserved, queued, running, validating, publishing, completed, failed, cancelled, expired.

`ResearchAnswerState(str, Enum)`: full, partial, insufficient.

`ResearchRunSnapshot`: `run_id`, `request_hash`, `plan_version`, `state` (accepted default), `cancellation_epoch` (0 default), `cancel_requested` (false default), `answer_state` (null default). Hash/version/IDs/counts validate. Only completed may carry answer_state and completed must carry one. Snapshot wire version is `research-run/v1`; to_dict/from_dict provided.

`request_cancellation(run) -> ResearchRunSnapshot`: terminal state rejects; first request increments epoch once and sets cancel_requested without changing state; repeat request is idempotent.

`advance_run(run, target, *, budget, now, expected_cancellation_epoch, answer_state=None) -> ResearchRunSnapshot`:

- accepted → budget_reserved → queued → running → validating → publishing → completed is the normal sequence.
- Every nonterminal state can instead fail, cancel or expire. No same-state transition, backward/retry transition or terminal exit in this batch.
- Stale cancellation epoch rejects; after cancel_requested only cancelled/failed/expired may proceed. At/after deadline only expired may proceed. completed requires an explicit answer state; every other target rejects an answer state.
- These are local policy guards, not DB fencing or proof of accepted evidence. Scheduler-controlled reopen/reconciliation is deferred rather than modeled as an unchecked backward transition.

`ResearchCheckpoint`: `run_id`, `request_hash`, `plan_version`, `cancellation_epoch`, `completed_step_ids: tuple[str, ...]`, `usage: ResearchUsage`. Wire version `research-checkpoint/v1`; to_dict/from_dict provided. IDs/counts validate, completed IDs are unique.

`validate_checkpoint(checkpoint, run, plan, *, now) -> None` rejects wrong run/request/plan/cancellation identity, terminal/cancel-requested run, deadline expiry, unknown completed steps, unsatisfied completed dependencies or usage above total caps. It checks both run and plan identities. Checkpoint records no evidence and cannot certify safe finalization; persistence, atomicity and resume authorization remain P2/P3 work.

## File ownership

| Owner | Additive files |
|---|---|
| Sol lead | This ADR and `R4_PARALLEL_STATUS_20261005.md`; review/evidence reports under output/r4_parallel_20261005 |
| Luna implementation | `backend/ai_chat/domain/research_contracts.py`; new `backend/ai_chat/application/research/__init__.py`, `budget.py`, `lifecycle.py`, `checkpoints.py` |
| Luna tests/schema | `backend/ai_chat/tests_research_contracts.py`, `tests_research_lifecycle.py`; `contracts/ai_chat/research/v1/research_contracts.schema.json`, `fixtures/valid_foundation.json`, `fixtures/invalid_foundation.json` |

Existing files, serving catalogs, routes, models, settings, source databases and services are outside this batch. Protected baseline: `output/r4_parallel_20261005/protected_baseline.json` (19 files).

## Acceptance and follow-on

Local acceptance evidence: 27 foundation tests and 14 independent P2-01 pure authority/cost tests pass in `output/r4_parallel_20261005/research_tests_lead_final.log`; existing routing/obligation regression passes 71/71. Protected baseline remains 19/19. [Lead review](R4_FOUNDATION_REVIEW_20261005.md) records code fixes, test-construction corrections and retained initial failures. P2-01 does not implement persistence or actual fencing/settlement; the remaining [P2 tickets](R4_P2_PERSISTENCE_TICKETS_20261005.md) require their own integration acceptance.

Independent tests cover request scope/horizon/date errors; booleans/negative budgets; semantic request conflict; missing/cyclic/late-finalization dependencies; root omission/gaps; reserve overflow; cancellation idempotence/stale epoch/deadline; invalid transitions/answer-state separation; checkpoint identity/dependencies/budget. Schema parity tests validate real domain serialization against JSON Schema and reject unknown fields, malformed counts and versions. Cross-field invalid fixtures may pass schema but must fail domain; tests explicitly preserve that distinction.

First P2 ticket: design additive ResearchRun/StepAttempt/Checkpoint/Outbox/Event/Usage storage and transactional admission with tenant/principal/branch-scoped idempotency, request hash conflict, reservation, execution lease epochs and fencing. Define unknown usage/reserve/settle/refund and crash boundaries before migration. Run PostgreSQL/Redis concurrency and recovery tests in an isolated test environment; standard-library/SQLite tests do not satisfy those gates.

Sources: [implementation plan](R4_PARALLEL_IMPLEMENTATION_PLAN_20261005.md), [BIG_REFACTOR](../BIG_REFACTOR.md), [trust spec](../AI_CHAT_DECISION_AND_TRUST_SPEC.md), [runbook](AI_CHAT_RUNTIME_ARCHITECTURE_AND_RUNBOOK.md), [handoff](../../../AI_CHAT_HANDOFF.md), [G2 checkpoint](../../G2_CHAT_CHECKPOINT_20261005.md). Current capability/economics/skill manifests were reviewed; their pending/gated/disabled status is unchanged.


