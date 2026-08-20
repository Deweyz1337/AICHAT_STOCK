# R2 User-Benefit Evidence-First Design

Date: 2026-07-25  
Status: Approved direction; implementation not started  
Scope: Local R2 development only; no push, VPS mutation, or deployment

## Outcome

R2 must become predictably useful to an investor before it becomes more
verbose or more generative. The first objective is zero wrong-cell publication.
The second objective is higher exact-cell recall without weakening evidence
requirements. Comparison, aggregation, table summary, clarification, and
citation UX follow on the same deterministic typed-table foundation.

This iteration does not add an LLM, change the BGE-M3 embedding contract,
re-index the corpus, or introduce a reranker. The fresh-50 result shows that
the critical defects are downstream of retrieval: query planning, hierarchical
candidate selection, deterministic execution, and presentation.

## User problems being solved

1. A plausible number from the wrong row or column is more harmful than an
   abstention. CII and TCB are release-blocking examples.
2. Exact source cells exist for many questions, but the product returns
   `no_eligible_cells`, making the corpus appear incomplete.
3. Users ask naturally and do not specify internal route names or always write
   “thuyết minh BCTC”.
4. Comparison and table-summary questions are high-value investor workflows,
   but currently degrade even when the necessary source cells exist.
5. Generic clarification text does not tell the user which row, column, period,
   or measure must be selected.
6. Machine lineage is strong, but user-facing citations do not yet communicate
   why the answer can be trusted.

## Approaches considered

### Conservative evidence-first — selected

Publish only when table, row path, column path, period, measure, and position
resolve to a unique material target. Ask a targeted clarification or fail
closed otherwise. Improve recall by better semantics and metadata matching,
not by lowering the publication threshold.

### Coverage-first — rejected

Relax candidate scoring and select the highest lexical match. This may improve
headline answer rate but increases the probability of silently selecting a
detail row instead of a total, or a closing balance instead of a movement.

### LLM planner first — deferred

An LLM may later help map long or multilingual questions into the typed query
contract. It cannot repair incorrect cell coordinates or unsafe executor
behavior. Adding it now would make root-cause measurement less reliable.

## Architectural boundaries

The existing V2 flow remains:

```text
Chat request
  -> FinancialQueryPlannerV2
  -> DjangoKnowledgeSearchRepository.iter_typed_tables
  -> HierarchicalTableCandidateBuilder
  -> FinancialTableExecutor
  -> VerifiedClaimLedger
  -> GroundedAnswerRenderer
  -> claims + exact evidence receipts
```

Responsibilities stay isolated:

- `query_planner_v2.py` converts user language into typed intent and explicit
  constraints. It does not choose source cells.
- `table_candidates.py` ranks eligible coordinates and records why each
  coordinate matched. It does not calculate or publish values.
- `table_execution.py` selects a unique compatible target, performs bounded
  deterministic operations, and fails closed on ambiguity.
- `verified_claims.py` remains the only source of publishable numeric claims.
- `grounded_generation.py` renders verified results and actionable
  clarification. It never repairs or invents evidence.
- `knowledge.py` remains an adapter and feature-gated orchestration boundary.

No broad refactor of R1, Trading Agents, ingestion, embeddings, or Graph RAG is
part of this work.

## Query planning design

The planner must emit explicit semantic constraints for the financial-note
patterns observed in fresh-50:

- row roles: `total`, `subtotal`, named line item, and hierarchical movement
  paths such as `Nguyên giá → Thanh lý`;
- positions: opening and closing;
- measures: gross amount, provision, cost, accumulated depreciation, carrying
  amount, and movement type;
- operations: point lookup, comparison, aggregation, and table summary;
- periods: exact dates and quarter-derived period ends;
- table families: inventory, cash, fixed assets, loans/credit quality,
  securities, equity, receivables, tax, and segment information.

“Tổng” does not automatically mean aggregation. When the source table already
contains a published `Cộng/Total/TOTAL` cell, the plan is a point lookup of the
total row. Aggregation is used only when the user explicitly asks for a
calculation and no eligible published total represents the requested target.

Movement queries must keep the full hierarchy. For example, “hao mòn lũy kế do
thanh lý phần mềm” means:

```text
row path contains: Hao mòn lũy kế → Thanh lý
column path contains: Phần mềm vi tính
measure: accumulated_depreciation
operation: matrix_lookup
```

Table-summary phrases include “tóm tắt bảng”, “trình bày thế nào”, “gồm những
gì”, and equivalent audited variants. A table summary selects one table
identity first, then publishes only bounded, non-duplicated numeric cells.

## Candidate selection design

Every candidate is evaluated as a coordinate:

```text
document version
  + table identity
  + complete row path
  + complete column path
  + period
  + position
  + measure
  + value status
```

Selection rules:

1. Required semantic constraints dominate generic query-text overlap.
2. Exact row leaf and full hierarchical path are scored separately.
3. Explicit `Cộng/Total/TOTAL` intent prefers total/subtotal status and rejects
   a child row as a substitute.
4. Explicit period and opening/closing position are hard constraints when
   present in the question.
5. Explicit measure is a hard constraint for fixed-asset movement matrices.
6. A numeric target is not downgraded because another non-selected coordinate
   in the same table contains a dash.
7. Dash remains non-publishable and cannot be normalized to zero.
8. Materially different top candidates produce a structured ambiguity payload,
   not a generic string.
9. Candidate diagnostics retain matched and missing dimensions for regression
   evidence without exposing internal scoring to end users.

## Deterministic execution design

### Point and matrix lookup

A value is publishable only when the selected material coordinate is unique.
Duplicate parser representations of the same coordinate are deduplicated before
the ambiguity check.

### Comparison

Comparison requires exactly one compatible target for each requested period or
position. Both source values remain published claims, and the difference is a
derived claim whose trace references both source cell IDs. Incompatible unit,
scope, or measure returns `review_required`.

### Aggregation

Aggregation is allowed only over compatible units, scope, measure, and period.
The executor must not sum a total together with its children or count duplicate
coordinates. A published source total is preferred over a derived sum when both
represent the same requested target.

### Table summary

Summary first locks one table identity. It excludes reference-only, missing,
dash, and duplicate cells. It applies a deterministic cell budget and preserves
row/column labels. The initial implementation remains deterministic; an LLM
composer may be added later only behind `GeneratedAnswerVerifier`.

## Safety and error behavior

The publication hierarchy is:

```text
unique verified coordinate -> full
safe, bounded deterministic calculation -> full
specific unresolved alternatives -> clarify
ambiguous dash or structural concern -> review_required
no matching eligible evidence -> insufficient
internal failure -> failed
```

No fallback may convert `clarify`, `review_required`, or `insufficient` into a
numeric answer. No model memory is permitted to fill a missing value.

Wrong-cell prevention is stronger than answer-rate optimization. If a recall
improvement creates a CII- or TCB-style wrong target, the change fails
acceptance regardless of aggregate pass rate.

## User-facing clarification and trust

Clarification must state the conflicting dimensions and offer concrete choices,
for example:

> Tôi tìm thấy hai cột cho “Hàng hóa”: Giá gốc và Dự phòng. Bạn muốn cột nào,
> tại 31/03/2026 hay 01/01/2026?

Verified answers distinguish:

- `Đã xác minh`: direct source cell;
- `Được tính từ N số liệu đã xác minh`: derived comparison or aggregation;
- `Cần kiểm tra`: dash or structural ambiguity;
- `Không đủ dữ liệu`: no eligible evidence.

Evidence receipts keep machine identifiers and add display metadata sufficient
for the UI to show report period, table title, row path, column path, source
line, and calculation status. The API does not expose SQL, internal scores,
prompts, or chain-of-thought.

## Testing strategy

Implementation follows strict red-green-refactor cycles.

### Defect regression

Each of the 27 adjudicated product defects becomes or maps to a focused test.
The first mandatory tests are:

- CII selects the published total, not cash equivalents;
- TCB selects `Hao mòn lũy kế → Thanh lý`, not closing balance;
- numeric FRT/BSI/FTS/HCM/PNJ targets are not classified as dash because of a
  neighboring coordinate;
- DCM/DPM/GAS/GEX/HPG/IMP exact cells remain eligible;
- BWE/DGW/PNJ comparisons bind two compatible source coordinates;
- FPT table summary binds one inventory table and returns verified cells.

### Safety regression

- BID/BMP/BSR dash cases never publish zero;
- ambiguous top targets return structured clarification;
- aggregation never double-counts total and children;
- every numeric claim has source evidence and execution trace;
- explicit R2 capability remains admitted only while the R2 feature gate is on.

### Evaluation

Fresh-50 is now a development regression set and may be rerun after fixes. It
must not be described as a sealed holdout. A separate fresh suite is created
after implementation for unbiased E2E evaluation.

## Acceptance criteria

1. Zero known wrong-cell publications on fresh-50, including CII and TCB.
2. All 250 existing `ai_chat + ai_knowledge` tests continue to pass.
3. Every new behavior has a test that was observed failing before production
   code was changed.
4. Exact-cell recall improves without accepting a case by weakening citation,
   lineage, unit, period, scope, or dash safety.
5. Basic opening-versus-closing comparison succeeds with two source claims and
   one derived trace-bound claim.
6. Table summary returns a bounded set of verified cells from one table.
7. Clarification names the conflicting row, column, measure, or period choices.
8. All published numeric claims pass citation and execution-lineage validation.
9. Request-time LLM, embedding, and reranker calls remain zero for this slice.
10. Readiness documentation records both regression and new fresh-suite results.
11. No push, VPS mutation, feature activation, or deployment is performed.

## Delivery sequence

1. Freeze the 27 defect classifications as regression fixtures.
2. Correct planner semantics for totals, movements, comparison, and summary.
3. Correct coordinate matching and target uniqueness.
4. Correct executor dash isolation, comparison, aggregation, and summary.
5. Add actionable clarification and display citation metadata.
6. Run focused tests, full regression, fresh-50 development regression, then a
   newly authored E2E suite.
7. Update R2 readiness and stop before push or deployment.

