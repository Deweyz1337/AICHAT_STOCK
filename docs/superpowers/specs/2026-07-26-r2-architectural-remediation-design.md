# R2 Architectural Remediation Design

Date: 2026-07-26  
Status: Approved direction; implementation not started  
Scope: Local development only; no push, VPS mutation, feature activation, or deployment

## Outcome

R2 will be corrected at its architectural boundaries rather than through
case-specific regex patches. The target is one deterministic, typed financial
table QA pipeline in which:

- query intent is represented as an explicit operation and a set of typed
  coordinate requirements;
- source coordinates are resolved independently from execution;
- execution consumes resolved operands and never performs retrieval;
- only verified execution results can become published claims;
- insufficient evidence, ambiguity, review requirements, internal failures,
  and policy violations remain distinct states;
- every published number is traceable to the exact document, table, row path,
  column path, period, position, unit, and source line.

The remediation replaces weak contracts in the current V2 path. It does not
create a parallel V3 path and does not retain compatibility branches that would
leave two competing implementations.

## Product invariants

The following invariants are release-blocking:

1. A plausible value from a wrong coordinate is a failed answer.
2. Abstention is preferred to publishing an unresolved coordinate.
3. A dash, blank, or reference-only cell is never converted to zero.
4. Generic token overlap cannot compensate for a wrong table, row, column,
   measure, position, period, scope, or unit.
5. Multi-cell operations preserve every requested operand.
6. Derived values reference all source cells used in the calculation.
7. A valid financial query cannot become `POLICY_BLOCKED` because evidence was
   missing or an internal component failed.
8. Request-time LLM, embedding, and reranker calls remain zero for this slice.
9. Fresh-60 adjudication remains immutable and is used only as a development
   regression after its sealed evaluation.

## Options considered

### Case-specific lexical patches

Add aliases, regexes, and score bonuses for each failed Fresh-60 case.

This is rejected. It would improve the observed suite while increasing hidden
coupling between Vietnamese phrasing and source layouts. It would also make
future VAS tables and new industries progressively harder to support.

### Typed architectural remediation

Strengthen the contracts between planning, coordinate resolution, execution,
verification, and rendering. Domain vocabulary remains data-driven and
versioned, while selection safety is enforced structurally.

This is selected. It repairs the failure boundaries exposed by Fresh-60 without
introducing an LLM dependency or weakening evidence requirements.

### LLM-first planning

Use a model to translate every user question directly into source coordinates.

This is deferred. A model may later produce a candidate typed plan, but it must
pass the same deterministic validation. It cannot be the authority that selects
or repairs financial evidence.

## Target architecture

```text
User question + request context
  -> Query Normalizer
  -> Financial Intent Planner
  -> Typed Query Contract
  -> Coordinate Resolver
       -> eligible table set
       -> resolved operand set or typed ambiguity
  -> Deterministic Financial Executor
  -> Verified Claim Ledger
  -> Grounded Answer Renderer
  -> Answer + exact evidence receipts
```

### Query Normalizer

The normalizer handles language variation without deciding source coordinates.
It produces normalized phrases and domain concepts from versioned vocabularies:

- VAS terminology and common investor phrasing;
- industry-specific financial-note concepts;
- aliases for totals, positions, measures, movements, periods, and units;
- multilingual aliases only when backed by corpus metadata.

Vocabulary belongs in declarative domain data, not scattered conditional logic.
Adding a company or phrase must not require changing executor behavior.

### Financial Intent Planner

The planner emits a typed query contract containing:

- requested entity and document scope;
- operation type;
- one or more operand specifications;
- table identity requirements;
- complete row and column path requirements;
- measure, position, period, unit, and consolidation constraints;
- requested output shape;
- missing or ambiguous dimensions.

An operand is an explicit object. Comparison, aggregation, and table summary
therefore cannot accidentally collapse into a scalar lookup.

The planner describes the target. It never ranks tables or cells.

### Coordinate Resolver

The current candidate builder evolves into a resolver with two phases:

1. **Eligibility:** apply hard constraints and reject incompatible tables or
   cells.
2. **Ranking:** rank only the remaining compatible coordinates using
   specificity and controlled lexical relevance.

Each resolved coordinate has a stable identity:

```text
document_version_id
  + table_id
  + full row path
  + full column path
  + period
  + position
  + measure
  + unit
  + value status
```

The resolver returns one of:

- a unique coordinate for every requested operand;
- a typed ambiguity containing the conflicting dimensions and alternatives;
- insufficient evidence containing the missing constraints;
- review required for structurally unsafe or non-publishable evidence.

Score differences never override failed hard constraints. Duplicate parser
representations are deduplicated by coordinate identity before uniqueness is
evaluated.

### Deterministic Financial Executor

The executor receives resolved operands rather than an unbounded candidate
list. It supports:

- scalar and matrix lookup;
- comparison over two or more compatible operands;
- aggregation over a validated operand set;
- bounded summary over one locked table identity;
- source trace.

It validates operation-specific preconditions, unit compatibility, period and
scope compatibility, total-versus-child relationships, and dash safety.
Execution cannot search for replacement cells or reinterpret the plan.

### Verified Claim Ledger

Only successful executor outputs can create numeric claims. Direct claims
reference their source coordinate. Derived claims reference all direct inputs
and their calculation step. No renderer or model may create an unverified
numeric claim.

### Grounded Answer Renderer

The renderer converts typed results into user-facing Vietnamese and supported
locales. It does not infer missing facts. Clarification names concrete
conflicting dimensions and offers source-backed alternatives.

Presentation templates may evolve independently because they consume stable
typed result contracts.

### Application and policy boundary

Application failures are mapped by category:

- unresolved target -> `INSUFFICIENT_DATA`;
- multiple valid targets -> clarification state;
- unsafe evidence -> review-required state;
- unavailable repository/index -> `SOURCE_UNAVAILABLE`;
- unexpected internal exception -> `INTERNAL_ERROR`;
- actual authorization or content-policy violation -> `POLICY_BLOCKED`.

Missing evidence is a verification or source state, not a policy violation.
Capability mismatch is validated before execution and reported with the
appropriate request/capability error instead of being conflated with evidence.

## Contract changes

Implementation introduces versioned internal contracts for:

- `FinancialOperandSpec`;
- `FinancialQueryContract`;
- `ResolvedCoordinate`;
- `ResolvedOperand`;
- `CoordinateResolution`;
- typed ambiguity and insufficiency details;
- operation-specific execution requests;
- evidence receipts including `position`.

The existing public API remains stable where possible. Internal contracts are
migrated atomically through the V2 flow. Temporary adapters may exist inside a
single commit sequence for testability, but they must be removed before the
remediation is declared complete.

## Tech-debt controls

To prevent the remediation itself from becoming debt:

1. No Fresh-60 case IDs or company-specific exceptions in production code.
2. No scoring bonus may bypass a required constraint.
3. No duplicated normalization rules across planner, resolver, and renderer.
4. No executor access to repositories or raw retrieval candidates.
5. No renderer access to unverified numeric cells.
6. No new `except Exception` mapping to policy outcomes.
7. Domain aliases live in one versioned registry with focused tests.
8. Old V1 document-table selection code is not extended and is removed once
   the typed V2 route fully owns the enabled capability.
9. Architectural contract tests accompany unit and E2E regressions.
10. A static dependency test prevents reverse imports across the boundaries.

## Delivery workstreams

### A. Coordinate Fidelity Gate

- introduce typed operands and coordinate identities;
- separate hard eligibility from ranking;
- enforce table identity and complete row/column path semantics;
- reject wrong totals, wrong child rows, wrong measures, and wrong positions;
- return structured ambiguity instead of choosing an unsafe top score.

Acceptance: every known wrong-coordinate Fresh-60 defect stops publishing the
wrong cell, while existing correct and dash-safe cases remain unchanged.

### B. Multi-cell Operation Contract

- represent comparison and aggregation as explicit operand collections;
- resolve every operand independently;
- validate compatibility before execution;
- retain every direct input and derived trace;
- prevent scalar fallback for multi-cell requests.

Acceptance: all requested operands appear in the result or the response states
exactly which operand could not be resolved.

### C. Answerability and Domain Normalization

- extract VAS and investor-language concepts into a versioned registry;
- normalize full hierarchical row and column concepts;
- improve typed ambiguity thresholds without lowering evidence safety;
- add domain fixtures across banking, real estate, and securities.

Acceptance: known answerable queries resolve through general domain concepts,
not case-specific phrases.

### D. Error and Policy Taxonomy

- remove evidence and infrastructure failures from `POLICY_BLOCKED`;
- propagate typed failure states through HTTP and SSE;
- keep terminal-state persistence and retryability correct;
- add tests for valid financial inputs containing policy-like text.

Acceptance: only real policy decisions produce `POLICY_BLOCKED`.

### E. Lineage, Units, and Safety Completion

- add `position` to evidence receipts;
- recognize the normalized `Ngàn VND` scale alias centrally;
- improve dash and ambiguity explanations;
- verify every direct and derived claim against its trace.

Acceptance: all P1 Fresh-60 source/metadata defects are resolved without
weakening dash safety.

## Testing strategy

Implementation uses red-green-refactor for every contract and defect family.

Test layers:

1. domain contract tests;
2. planner and normalization tests;
3. coordinate resolver tests;
4. executor operation tests;
5. claim-lineage and renderer tests;
6. application error-mapping tests;
7. architectural dependency tests;
8. focused Fresh-60 regression fixtures;
9. full `ai_chat + ai_knowledge` backend suite;
10. Fresh-60 development E2E regression;
11. a newly authored, unbiased holdout after remediation.

Fresh-60 expected outcomes are not rewritten to match implementation. A change
passes only when it improves the product against the frozen human decisions.

## Completion criteria

The remediation is complete only when:

1. no known wrong coordinate is published;
2. all known multi-cell requests preserve their operation and operands;
3. all known answerable queries either resolve correctly or return a precise,
   source-backed ambiguity;
4. the two known valid finance requests no longer become `POLICY_BLOCKED`;
5. position and unit lineage defects are fixed;
6. all numeric claims pass evidence and execution-trace validation;
7. existing safety abstentions remain safe;
8. all focused and full regression tests pass;
9. a new holdout confirms improvements without fixture tuning;
10. legacy duplicate paths and temporary compatibility adapters are removed;
11. no push, deployment, or production mutation has occurred.

