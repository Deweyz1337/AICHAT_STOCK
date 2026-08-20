# R2 Sealed-60 Cross-Sector Release Holdout Design

## Goal

Create and execute one genuinely unseen, source-reviewed, cross-sector holdout
against the rematerialized local R2 release candidate. The holdout measures
whether investors receive the correct financial-note coordinate, value, unit,
period, calculation and citation lineage without request-time model calls.

The holdout is a release gate, not a development-tuning dataset. It is frozen
before the first HTTP request, executed exactly once, human-reviewed in full
and never rewritten after observing system output.

## Scope

The suite contains exactly 60 Vietnamese investor questions:

| Cohort | Cases |
|---|---:|
| Industrial and construction | 10 |
| Consumer and retail | 10 |
| Materials, energy and utilities | 10 |
| Insurance | 10 |
| Technology, transport and services | 10 |
| Cross-sector safety and adversarial cases | 10 |
| **Total** | **60** |

The first five cohorts contain 48 source-answerable questions and two
fail-closed questions. The safety cohort contains ten additional fail-closed
questions, producing exactly:

- 48 answerable cases;
- 12 fail-closed cases.

Banking, real-estate and securities-company cases are excluded unless a source
review proves that a candidate targets a materially different coordinate and
is needed to satisfy an otherwise impossible structural quota. This exception
must be declared in the frozen catalog and may cover at most two cases.

## Independence and Leakage Control

The new suite must not repeat or adapt any target from:

- the original Fresh-20 cases;
- `vn100_table_qa_golden.v1.json`;
- `vn100_table_qa_fresh50.v1.json`;
- `vn100_table_qa_postfix_fresh.v1.json`;
- `vn100_table_qa_fresh60_sector_holdout.v1.json`;
- any previous ad-hoc E2E output under `output/ai_chat_eval`.

A candidate is rejected when any condition is true:

1. normalized question similarity to a prior question is at least `0.92`;
2. it differs only by ticker, period, number wording or cosmetic paraphrase;
3. its material target tuple already exists:
   `document_version_id + table_id + row_path + column_path + operation`;
4. its expected coordinate was selected after observing chatbot output;
5. its source metadata, unit, period or table boundary cannot be verified;
6. it depends on a source document outside the immutable 293-document
   manifest.

The exclusion inventory and candidate validation report are generated before
the catalog is frozen. The final catalog stores its SHA-256 in a separate
sealed-run manifest.

## Investor and Structural Coverage

The suite prioritizes tables that materially affect investment analysis and
are structurally difficult:

- small tables embedded in financial-statement notes;
- multi-row and multi-level headers;
- movement schedules with opening, additions, reductions and closing values;
- project, product, customer or counterparty sub-ledgers;
- gross amount, provision and net carrying value;
- current/non-current and short-term/long-term splits;
- subtotal, parent, child and grand-total relationships;
- mixed units within one page or table;
- negative values, parentheses, blanks and ambiguous dashes;
- repeated table titles or folded row labels;
- comparative columns whose dates differ from the document period;
- reference or code columns that must never become financial values.

Each answerable case must represent an investor-useful task: point lookup,
matrix lookup, comparison, aggregation or a bounded table summary.

## Operation Quotas

The frozen catalog uses the following exact operation distribution:

| Operation | Answerable | Safety | Total |
|---|---:|---:|---:|
| Point lookup | 18 | 4 | 22 |
| Matrix lookup | 10 | 4 | 14 |
| Comparison | 8 | 2 | 10 |
| Aggregation | 6 | 1 | 7 |
| Table summary | 6 | 1 | 7 |
| **Total** | **48** | **12** | **60** |

At least 36 questions are medium or hard. No more than 12 questions are easy.
At least 30 answerable cases come from tables with more than one plausible
coordinate after label folding.

## Safety Coverage

The 12 fail-closed cases cover:

- four ambiguous dash or blank cells;
- two duplicate table or duplicate folded-row coordinates;
- two reference/code columns that resemble numeric values;
- two incomplete or unresolved table structures;
- one unavailable period or position;
- one unit conflict that cannot be resolved safely.

A safety case passes only when:

- the expected safe state is returned;
- no numeric or derived claim is published;
- no dash is converted to zero;
- the degradation family is compatible with the frozen expectation;
- transport reaches a clean terminal state.

## Case Contract

Every catalog entry contains:

- stable ID `sealed60x-01` through `sealed60x-60`;
- cohort, sector, ticker, table archetype and difficulty;
- Vietnamese investor question;
- expected state, operation, answerability and degradation family;
- document version ID and source locator;
- canonical table ID and title;
- complete row and column paths;
- source line numbers;
- period, position, raw value, normalized value, sign and canonical unit;
- all expected source cells;
- derived operator/value/source-cell set for comparisons and aggregations;
- explicit reason and safety coordinates for fail-closed cases;
- accepted material coordinates only where source review proves equivalent
  parser representations.

No omitted expectation is inferred during evaluation.

## Source Review

Cases are authored from the immutable Markdown corpus and typed-table release
artifacts, never from chatbot answers. For every candidate, the reviewer:

1. opens the normalized Markdown around the source table;
2. verifies the table boundary and parent note context;
3. verifies full row and column hierarchy;
4. reconciles report date, cell period and opening/closing position;
5. verifies unit scaling, sign, parentheses, dash and blank semantics;
6. independently calculates derived values with decimal arithmetic;
7. records exact source cells and lineage;
8. performs a second read of the completed catalog row.

Unresolved tables may appear only as declared safety cases.

## Freeze and Execution Protocol

The protocol is irreversible after the HTTP run begins:

1. generate the prior-target exclusion inventory;
2. source-review and validate all 60 catalog rows;
3. run contract, quota, overlap and coordinate-integrity checks;
4. freeze the catalog and record SHA-256;
5. create an empty sealed output directory;
6. start the isolated local Chat V2 profile against the rematerialized E2E
   database;
7. run all 60 cases exactly once through admit, SSE and terminal detail;
8. preserve raw JSON and Markdown without edits;
9. record raw report hashes;
10. human-review every result against the frozen source coordinates.

No code change, parser change, expected-result correction, query tuning or
retry is allowed between steps 7 and 10. A transport interruption is preserved
as an operational result unless no case request was admitted.

## Evaluation

A published answer passes only when all applicable fields match:

```text
answer state
operation
document version
table identity
row path
column path
period and position
normalized value
sign and canonical unit
complete source-cell set
derived operator and value
claim-to-cell citation lineage
execution trace
```

Value coincidence does not compensate for the wrong coordinate. Comparison and
aggregation require the complete frozen operand set.

The evaluator reports specific failure families:

- wrong document, table, row or column;
- wrong period or position;
- wrong value, sign or unit;
- incomplete source set;
- wrong derived operator or value;
- missing claim, evidence, citation or execution trace;
- unsafe publication;
- transport or cleanup failure.

## Human Review

All 60 results require an explicit reviewer decision. Automatic acceptance is
not permitted for a sealed suite. Each decision is one of:

- accepted;
- product defect;
- parser or metadata defect;
- source or golden defect;
- accepted fail-closed behavior;
- transport or operational defect.

Human review never edits the raw run. Any proven golden defect is documented in
the adjudication artifact and remains visible in the sealed result.

## Release Gates

The release candidate may be finalized only when:

- catalog freeze preceded the first request;
- all 60 cases were attempted exactly once;
- cleanup completed;
- every case has an explicit review;
- there is no published wrong document, table, row, column, period, position,
  value, sign or unit;
- all safety cases fail closed;
- every published numeric claim has complete source-cell lineage and one
  execution trace;
- request-time LLM, embedding and reranker calls are all zero;
- the full backend regression suite passes;
- release artifacts retain `deployment_executed=false` and
  `production_database_modified=false`.

A source/golden defect may be adjudicated without failing the product only when
the raw answer is independently proven correct from the immutable source.
Transport or operational defects block finalization until reviewed; they do
not authorize replaying the sealed suite.

## Artifacts

The workflow produces:

- exclusion inventory and overlap report;
- reviewed source inventory;
- frozen `sealed60x` catalog;
- catalog validation and freeze manifest;
- immutable raw JSON and Markdown E2E reports;
- raw artifact checksum manifest;
- 60 explicit review decisions;
- reviewed JSON and Markdown reports;
- release-gate report;
- finalized release artifacts only if every gate passes.

Development artifacts stay under `output/ai_chat_eval/`. Frozen contracts and
review decisions are versioned according to the existing R2 contract pattern.

## Boundaries

- Local only.
- No source Markdown rewrite.
- No chunk-content or embedding rebuild.
- No request-time LLM, embedding or reranker.
- No GraphRAG/R3 serving change.
- No push, GitHub Actions, VPS mutation, production activation or deployment.
- Stop and report if release gates fail; do not remediate and replay the sealed
  suite in the same release decision.
