# P0 semantic correctness rerun — 2026-09-04

## Inputs

- Baseline: `output/ai_chat_eval/finance_catalog_20260903T220359.json`
- P0 rerun: `output/ai_chat_eval/finance_catalog_20260904T140906.json`
- Catalog: `evaluation/question_catalogs/r3_readiness_100_vi.txt`
- Corpus: `vn-financial-reports-r2-combined-wave2-20260813-v3`
- Local PostgreSQL: `ai-knowledge-pg18-1103` on `127.0.0.1:15434`

## Automated checks

- P0 targeted regression: 27/27 passed.
- Full `ai_chat`: 282 passed, 2 intentionally skipped.
- Combined `ai_chat + ai_knowledge`: 686 passed, 3 intentionally skipped.
- Python compile check: passed.
- E2E catalog transport: 100/100 completed with no generic ticker/metric clarification.

## Before/after summary

| State | Baseline | After P0 | Delta |
|---|---:|---:|---:|
| `full` | 12 | 10 | -2 |
| `partial` | 6 | 5 | -1 |
| `insufficient` | 59 | 62 | +3 |
| `clarify` | 14 | 14 | 0 |
| `review_required` | 2 | 2 | 0 |
| `out_of_scope` | 7 | 7 | 0 |

The lower `full` count is intentional. P0 favors a truthful abstention over publishing a
semantically unsupported answer.

The route trace is now normalized:

- R2: 67
- R1 → R2: 22
- R1: 11
- duplicate `R1 → R1 → R2`: 0

## Regression cases

| Case | Baseline | After P0 | Outcome |
|---:|---|---|---|
| 23 — total cost of goods sold | `full`, but selected `Giá vốn khác` | `insufficient` with `metric_hierarchy_mismatch` | Fixed: child row cannot satisfy requested total. |
| 63 — current SSI management roster | `partial` without a precise reason | `partial` with `completeness_unverified` | Fixed: incompleteness is explicit. |
| 68 — associate with highest ownership | raw table returned as `partial` | `partial` with `operation_incomplete` | Fixed for safety; calculation remains P1 work. |
| 70 — intersection of PVD board and management | false `full` from management table only | `insufficient` / `qualitative_no_evidence` | Fixed: one set cannot satisfy an intersection. |
| 71 — independent BMP board members | false `full` from generic board table | `insufficient` / `qualitative_no_evidence` | Fixed: independent-role evidence is mandatory. |
| 75 — complete VHC board roster | irrelevant related-party row | correct six-person 2025 board roster, `full` | Fixed: company rows are not person rows and completeness is checked. |

## What P0 added

- Versioned answer-obligation validator v2.
- Required qualitative concepts and set-intersection obligations.
- Independent-board-member facet validation.
- Explicit roster completeness requirement.
- Validation of both `full` and `partial` evidence.
- Hierarchy-aware typed-cell validation before claim/evidence binding.
- Stricter qualitative evidence matching and organization/person discrimination.
- De-duplicated route traces.

## Remaining work

P0 prevents the reviewed false-positive publications; it does not calculate missing results.
P1 still needs a deterministic typed operation layer for ranking, ratios, percentage change,
set intersection, temporal diff, and reconciliation. Case 68 is the clearest next acceptance
test: the table is present, but the system correctly refuses to claim that it executed `MAX`.

R3 remains offline-only. It should not be exposed to chat until the graph data gates produce an
eligible release and the P1 operation layer can consume typed relationship operands.
