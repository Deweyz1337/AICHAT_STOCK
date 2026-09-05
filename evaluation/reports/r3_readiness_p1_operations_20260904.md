# P1 deterministic operation and coverage layer — 2026-09-04

## Scope

P1 implements the operation layer identified by the P0 readiness review. It
does not enable R3 and does not use an LLM to calculate financial values.

The execution path is:

```text
query obligation
  -> R1/R2 evidence resolution
  -> typed operand normalization
  -> deterministic Decimal/set operation
  -> derived claim linked to all source evidence
  -> P0 semantic validator
  -> answer or typed abstention
```

## Implemented

1. Added a shared, Decimal-safe evidence operation kernel with typed numeric
   and set operands. It supports minimum/maximum, ratio, percentage change,
   reconciliation, temporal difference and set intersection.
2. Generalized the R2 typed-table executor for sum, difference, ratio, growth
   rate, minimum/maximum, reconciliation and percentage-point change. Derived
   values retain source cell IDs and an execution trace.
3. Extended the typed query planner to compile explicit operation requests.
   Named ratios such as ROE remain lookups; only explicit computed
   relationships enter the ratio executor.
4. Added explicit failure reasons for missing operands, ambiguous periods,
   incomplete sets, incompatible units/scopes, division by zero, non-numeric
   operands and unsupported operations.
5. Added deterministic qualitative execution for a complete ownership table
   and for the intersection of two complete, same-period governance rosters.
   Each observed and derived claim is bound to its source receipt before P0.
6. Improved exact-heading and roster-block selection so role lists are not
   confused with compensation or incidental narrative tables.

## Existing foundations audited and retained

- Canonical registry: 95 metrics in total — 68 statement line items, 21 stored
  ratios and 6 derived metrics. The current R1 projection has accepted data for
  51 of those metrics; registry size and data coverage are intentionally not
  conflated. Governed statement components carry parent links; the registry
  validates parent existence/cycles and P0 uses the hierarchy to reject a
  child cell offered as a parent total.
- R2 numeric computational schema: `typed-financial-table/v2`, including row
  and column paths, role, normalized/scaled value, period, position, unit,
  currency, source line, confidence and validation state.
- Qualitative source text is converted to typed `NumericOperand` or
  `SetOperand` objects before an operation is executed.

## Automated verification

- Focused hierarchy/planner/executor/operation tests: 79/79 passed.
- Full SQLite-isolated `ai_chat + ai_knowledge` plus registry hierarchy tests:
  707 passed, 3 intentionally skipped.
- Latest completed local HTTP/SSE catalog:
  `output/ai_chat_eval/finance_catalog_20260904T144607.json` and
  `output/ai_chat_eval/finance_catalog_20260904T144607.md`.
- Catalog transport: 100/100 completed.
- Evidence-bound when answered: 100/100.
- Generic entity/metric clarification: 0.
- Final states: 13 full, 4 partial, 61 insufficient, 13 clarify,
  2 review-required and 7 out-of-scope.

## Acceptance cases

| Case | Before P1 | After P1 |
|---:|---|---|
| 68 — REE associate with highest ownership | `partial`, `operation_incomplete` | `full`; deterministic `maximum` selects Công ty CP Cấp Nước Thủ Đức at 44.17%, bound to one table receipt |
| 70 — PVD board/management intersection | `insufficient`; only one set had previously been considered | `full`; deterministic `set_intersection` returns Nguyễn Xuân Cường, bound to both roster receipts |
| 72 — HPG supervisory board | retrieval was vulnerable to a weaker anchor | `full`; exact role heading yields the three-person roster with one receipt |
| 92 — ROE education/business rationale | was incorrectly compiled as a ratio calculation and degraded as `ratio_missing_operand` | named ROE is no longer sent to the ratio executor; remaining failure is correctly attributed to P0 evidence/obligation mismatch |

Aggregate counts alone do not describe the semantic change: cases 68 and 70
became evidence-bound derived answers, while unrelated unsafe candidates
continue to fail closed.

After adding registry parent metadata, a fresh HTTP rerun was attempted. The
local PostgreSQL port `15434` was no longer listening and Docker Desktop's
daemon was unavailable, so Chat admission correctly timed out rather than
running without its governed source database. The post-hierarchy verification
therefore uses the 707-test isolated suite; the latest completed 100-case HTTP
artifact remains the run above. Restart PostgreSQL before the next manual or
HTTP catalog test.

## Deliberate limits

- An operation is available only when the resolver supplies every required,
  compatible operand. Adding an operator does not invent absent cells.
- A ranking or intersection requires evidence that the source set is complete;
  an open excerpt remains `partial`/`incomplete_set`.
- The current qualitative operand parser handles the reviewed ownership and
  governance table shapes. New table families need fixtures and explicit
  schemas before being admitted.
- R3 remains offline. P1 makes evidence-bound operations consumable by a future
  R3 fusion layer, but it does not bypass the four graph data gates.
