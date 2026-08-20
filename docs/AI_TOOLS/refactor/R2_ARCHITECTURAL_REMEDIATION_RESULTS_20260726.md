# R2 Architectural Remediation — Effectiveness Report

Date: 2026-07-26  
Scope: local development only; no deployment, no production/VPS mutation.

## Executive result

The deterministic R2 financial-note path improved from **8/60** strict
product passes to **58/60**, while keeping all execution local and making
**zero LLM, embedding, or reranker calls**.

| Metric | Baseline | Final | Change |
|---|---:|---:|---:|
| Transport pass | 58/60 (96.7%) | 60/60 (100%) | +2 cases |
| Strict product pass | 8/60 (13.3%) | 58/60 (96.7%) | +50 cases / +83.4 pp |
| Median end-to-end latency | 188 ms | 176 ms | -12 ms |
| p95 end-to-end latency | 300 ms | 311 ms | +11 ms |
| Maximum latency | 326 ms | 469 ms | +143 ms |
| LLM calls | 0 | 0 | unchanged |
| Embedding calls | 0 | 0 | unchanged |
| Reranker calls | 0 | 0 | unchanged |

The p95 increase is the cost of searching across compatible document
versions instead of incorrectly locking a cell date to a document date.
Median latency still improved, and all 60 HTTP flows completed.

Final E2E evidence:

- `output/ai_chat_eval/r2_architectural_remediation_fresh60_dev_iter13/r2-r2-architectural-remediation-fresh60-dev-iter13-0982c0a8f7.json`
- `output/ai_chat_eval/r2_architectural_remediation_fresh60_dev_iter13/r2-r2-architectural-remediation-fresh60-dev-iter13-0982c0a8f7.md`

## Architectural changes that produced the gain

1. Introduced typed financial coordinates and operands before execution:
   document version, table, row path, column path, period, position,
   measure, unit, and value status.
2. Separated `cell period` from `document period`. A comparative
   31/12/2025 column in a Q1/2026 report no longer forces retrieval of the
   2025 annual report.
3. Added explicit table-title anchors to the query plan. Numbered and
   Roman-numeral VAS note references can override a noisy inferred family.
4. Separated table-title language from row intent and operation intent.
   Words such as “so sánh” or “ngắn hạn” inside a table title no longer
   change the requested operation or become a false row constraint.
5. Added a coordinate resolver before the deterministic executor.
   Missing, ambiguous, and review-required coordinates now fail with typed
   states instead of silently selecting a convenient cell.
6. Added hard period filtering at the cell level, bounded latest-document
   preference, and semantic full-row-path scoring.
7. Made multi-row summaries and aggregations discovery-based. A recognized
   row alias no longer excludes the other named rows.
8. Preserved position and complete source lineage through execution,
   claims, and evidence receipts.
9. Centralized VAS vocabulary and unit normalization, including both
   `Ngàn VND` and `Nghìn VND`.
10. Separated policy-blocked, capability-mismatch, missing-evidence, and
    retryable failures.

## Verification

The complete backend regression suite passed:

- **373/373 tests passed**
- Django system check: no issues
- Final fresh-60 development E2E: **60/60 transport**, **58/60 strict product**
- Model calls: **0 LLM / 0 embedding / 0 reranker**

## Two remaining cases

### 1. Fresh60-18 — genuine source ambiguity

The same report contains two tables with the same title and the same folded
row label:

- one coordinate is numeric (`1.500.000` triệu đồng);
- one coordinate is a dash.

The current `review_required` result is safer than forcing the numeric
coordinate. The frozen judgment expects the numeric table, but the user
question does not identify the subtable. This should be resolved by either:

- enriching the question/judgment with the parent subtable path; or
- adding a source-level subtable identity during ingestion.

It should not be “fixed” by globally preferring numbers over dashes.

### 2. Fresh60-36 — stale local typed-table materialization

The source unit is `Ngàn VND`. The current code now normalizes this unit
correctly, but the local E2E database was materialized before that parser
change. Its stored scaled values are therefore 1,000 times too small.

Required action: rematerialize/reindex the typed-table contracts with the
current parser before the release-candidate run. Do not add a runtime
multiplier workaround to the executor.

## Release recommendation

R2 is architecturally ready for a new local rematerialization and a fresh
sealed holdout. It is not yet a deployment instruction.

Before production:

1. rematerialize the 293 Markdown documents with the current parser;
2. rebuild the local release-candidate indexes;
3. run a new sealed holdout not used during this remediation;
4. audit all ambiguity/review-required outcomes;
5. promote the same immutable artifacts to VPS;
6. run deployment smoke tests and only then approve release.

