# R1/R2/R3 readiness evaluation — 2026-09-03

## Scope

- Catalog: `evaluation/question_catalogs/r3_readiness_100_vi.txt`
- Runtime result: `output/ai_chat_eval/finance_catalog_20260903T220359.json`
- Human-readable runtime output: `output/ai_chat_eval/finance_catalog_20260903T220359.md`
- API under test: local Django/ASGI at `http://127.0.0.1:8001`
- Financial year used by templates: 2025
- Companies rotated across the catalog: FPT, VCB, SSI, MWG, FRT, VNM, SAB, REE,
  GMD, PVD, BMP, HPG, DGC, PNJ, VHC
- Knowledge corpus: `vn-financial-reports-r2-combined-wave2-20260813-v3`

The 100 questions intentionally mix deterministic financial facts, document retrieval,
derived calculations, governance and ownership relationships, market data boundaries,
risk disclosures, and provenance follow-ups. This is a routing/readiness evaluation, not
an assertion that every company has a complete published corpus.

## Headline result

- 100/100 requests completed at the transport layer; no request returned a runtime error.
- Total request time was about 72.2 seconds: 299 ms minimum, 722 ms average, and 1,775 ms maximum.
- All non-empty answers passed the runner's evidence-bound transport check.
- The router never selected R3 because R3 is still an offline staging system and has no chat route.
- The dominant result is fail-closed: 59 `insufficient`, 14 `clarify`, and 7 `out_of_scope`.
- Only 12 answers were marked `full`. Manual review found that the automatic `full` label is
  too optimistic for at least three governance questions.

## Routing distribution

| Selected routes | Questions | Interpretation |
|---|---:|---|
| R2 | 67 | Direct document retrieval was attempted. |
| R1 + R2 | 21 | Structured lookup was attempted, then document fallback ran. |
| R1 | 11 | Deterministic/educational/capability-only handling. |
| R1 + R1 + R2 | 1 | Duplicate R1 trace exists and should be normalized. |
| R3 | 0 | Expected while R3 remains offline-only. |

Capability classification was `document_explanation` for 89 questions, `financial_fact`
for 4, `stable_education` for 3, `corporate_action_history` for 2, and
`valuation_snapshot` for 2. This distribution shows that R1's metric coverage remains too
narrow: many ordinary statement facts are classified or degraded into R2.

## Answer-state distribution

| State | Count |
|---|---:|
| `insufficient` | 59 |
| `clarify` | 14 |
| `full` | 12 |
| `out_of_scope` | 7 |
| `partial` | 6 |
| `review_required` | 2 |

By domain:

| Domain | Total | Main result |
|---|---:|---|
| Balance sheet | 20 | 5 full, 6 clarify, 9 insufficient |
| Income statement | 20 | 1 full, 6 clarify, 10 insufficient, 2 out of scope, 1 review required |
| Cash flow | 10 | 1 clarify, 8 insufficient, 1 out of scope |
| Derived analysis | 10 | 1 clarify, 9 insufficient |
| Governance/relationships | 15 | 5 full, 5 partial, 5 insufficient |
| Market/valuation | 10 | 7 insufficient, 3 out of scope |
| Research/risk | 10 | 1 full, 1 partial, 1 review required, 6 insufficient, 1 out of scope |
| Provenance follow-up | 5 | 5 insufficient |

## Manual truth review

### Answers that behave correctly

- Cases 5, 11, 14, and 17 are clean R1 structured facts with one supporting claim and
  evidence item each.
- Case 18 correctly falls back from R1 to R2 and returns the retained earnings value for HPG.
- Cases 61 and 62 retrieve coherent board evidence for FPT and VCB.
- Case 86 retrieves a directly relevant auditor opinion for BMP.
- The system generally fails closed when the corpus or an enabled capability is unavailable;
  this is preferable to fabricating financial values.

### High-priority semantic failures

1. **False `full` on a set-intersection question — case 70.** The question asks who belongs
   to both PVD's board and executive management. The answer only reproduces the executive
   table and never retrieves the board or calculates the intersection.
2. **False `full` on a facet-filter question — case 71.** The question asks for independent
   BMP board members. The evidence lists the board but does not identify any row as
   independent, so the requested facet is unsupported.
3. **Irrelevant evidence accepted — case 75.** A request for a complete VHC board list returns
   one related-party row (`Coast Beacon Inc.`). The answer is marked `partial`, but this
   evidence should have been rejected as semantically unrelated.
4. **Wrong line-item candidate — case 23.** The question asks for total cost of goods sold,
   but the answer returns the nested row `Giá vốn khác`. A leaf row must not satisfy a total
   metric unless the hierarchy and requested metric match.
5. **Missing operation execution — case 68.** R2 retrieves a valid REE associates table but
   does not compute which ownership percentage is largest. The data are present; the
   operation planner/executor is missing.
6. **Temporal/completeness ambiguity — case 63.** The SSI answer includes both a newly
   appointed and a removed CEO, but does not construct the active management roster at the
   requested reporting date.
7. **Over-broad answer — case 64.** The MWG CEO is present, but an unrelated chief accountant
   row is also returned. Field-level extraction should isolate the requested role.

### Coverage and product gaps

- Ordinary statement values often end as `Chưa có corpus...`, `clarify`, or metric mismatch.
  The main reason pairs are `structured_metric_unresolved` and
  `document_fallback_unresolved` (41 each).
- Derived questions (growth, margins, ratios, reconciliation, maximum, difference) have no
  dependable operand plan and deterministic calculator. Retrieval alone is insufficient.
- Market price, historical valuation, market capitalization, and dividend-history capabilities
  are not enabled or do not have the required market/corporate-action source.
- Stable financial education is still registry-limited; valid concepts can be rejected as
  out of scope.
- The five provenance questions were executed as independent conversations by the current
  catalog runner, so they had no prior answer to reference. They expose a runner limitation,
  not only a chatbot failure.
- Four pilot companies (HPG, DGC, PNJ, VHC) already have known R3 extraction gaps in the
  offline data-gate pilot, consistent with the poor relationship coverage seen here.

## Required changes before enabling R3 chat routing

### P0 — correctness gates

1. Add an answer-obligation object to the plan: requested entity, period, scope, metric or
   relation, required facets, completeness requirement, and requested operation.
2. Before returning `full`, verify every obligation against evidence. A retrieved table is
   not enough when the question requires filtering, intersection, comparison, maximum, or
   temporal resolution.
3. Add semantic evidence validation for relation type and role. Reject related-party rows for
   board-membership claims and reject generic board rows for independent-member claims.
4. Enforce hierarchy-aware metric matching so a component row cannot satisfy a total metric.
5. Normalize route traces so one candidate cannot emit `R1 + R1 + R2`.

### P1 — operation and coverage layer

1. Implement a deterministic calculation service over evidence-bound operands: arithmetic,
   percentage change, ratios, min/max, equality/reconciliation, set intersection, and temporal
   diff.
2. Expand the canonical metric registry across balance sheet, income statement, and cash-flow
   statements, including synonyms and line-item hierarchy.
3. Make R2 return typed cells/rows plus table schema instead of using formatted Markdown as
   the computational interface.
4. Add explicit `missing_operand`, `ambiguous_period`, `incomplete_set`, and
   `unsupported_operation` states rather than generic clarification.

### P2 — R3 and evaluation maturity

1. Finish the four offline data gates and publish at least one eligible graph release before
   exposing R3 to chat.
2. Route relationship candidates to R2 and R3 in parallel, then fuse only verified typed
   relations; R3 must not be a blind fallback based solely on R2 failure.
3. Add multi-turn scenarios to the runner so provenance, correction, and follow-up questions
   share one conversation ID.
4. Store gold expectations for route, state, entity, period, operation, and required evidence;
   transport success is not an answer-quality metric.
5. Add regression fixtures for cases 23, 63, 68, 70, 71, and 75 before the next release.

## Decision

Keep R3 unavailable to end users for now. The current fail-closed behavior is safe, but
automatic answer-state grading and R2 semantic matching are not yet strong enough to support
graph-based expansion. Complete P0 first, then use this catalog as the baseline for P1/R3
regression. A release candidate should have zero false `full` answers on the manually reviewed
cases, not merely a higher response rate.
