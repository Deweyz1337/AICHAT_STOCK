# R2 Fresh-60 Sector Holdout Design

## Goal

Measure the real product quality of R2 typed-table question answering with a
new, source-reviewed, one-time sealed holdout focused on the three sectors where
financial-note structures are both important to investors and difficult to
retrieve correctly:

- 30 banking cases;
- 20 real-estate cases;
- 10 securities-company cases.

The run must expose wrong-table, wrong-row, wrong-column, wrong-period,
wrong-value and wrong-unit answers. A response does not pass merely because it
has a claim, citation and execution trace.

## Decision and alternatives

Three approaches were considered:

1. **Random source-cell sampling.** This is objective but over-represents easy
   scalar tables and does not reflect investor workflows.
2. **Balanced table-archetype sampling.** This improves structural coverage but
   does not deliberately challenge plausible wrong-cell selection.
3. **Investor workflow plus adversarial source coordinates (selected).** Cases
   use natural investor questions while deliberately covering multi-row
   headers, mixed units, total/child rows, opening/closing periods, similar
   tables and ambiguous dash cells.

The selected approach provides evidence about user benefit and safety, not just
transport or retrieval availability.

## Sealed-holdout lifecycle

Fresh-60 is source-reviewed and frozen before the first HTTP request.

1. Correct the evaluator and prove it rejects the known SSB false pass.
2. Select and source-review all 60 cases.
3. Validate coverage, uniqueness and source completeness.
4. Freeze the catalog and record its SHA-256.
5. Run the complete suite exactly once against an isolated local database.
6. Preserve the raw report without edits.
7. Human-review all 60 results against their frozen source coordinates.
8. Publish the audit and defect-family report.
9. Only after the audit is complete may Fresh-60 become a development
   regression set.

No product fix, golden correction or query tuning is allowed between steps 5
and 8. A proven source-review error is recorded as a golden defect but does not
rewrite the raw run.

## Sector coverage

### Banking — 30 cases

The cases cover:

- loan balances by economic sector, customer type and maturity;
- debt-quality groups, non-performing loans and written-off debt;
- specific and general credit-risk provisions;
- customer deposits and deposits/borrowings from other institutions;
- trading, available-for-sale and held-to-maturity securities;
- other assets, other liabilities, accrued interest and receivables;
- fixed/intangible asset movement schedules;
- capital, reserves and equity movements;
- multi-period comparison, composition summary and derived totals.

Six banking cases are deliberate safety cases.

### Real estate — 20 cases

The cases cover:

- project-level inventory and construction work in progress;
- completed real estate, goods and land-use-right costs;
- advances to suppliers and customer advances;
- short- and long-term receivables;
- project borrowings, bonds and collateral;
- revenue/cost by project or transfer activity;
- related-party project balances;
- period comparison, aggregation and table summary.

Four real-estate cases are deliberate safety cases.

### Securities companies — 10 cases

The cases cover:

- FVTPL, AFS and HTM financial assets;
- margin and advance-to-customer lending;
- trading securities and investment provisions;
- short-term borrowings and financial liabilities;
- brokerage, underwriting and proprietary-trading notes;
- fixed-asset movement or equity schedules where source coverage permits;
- comparison, aggregation and table summary.

Two securities-company cases are deliberate safety cases.

## Operation and answer-state quotas

The frozen catalog uses this exact operation target:

| Sector | Point | Matrix | Comparison | Aggregation | Summary | Total |
|---|---:|---:|---:|---:|---:|---:|
| Banking | 15 | 5 | 5 | 2 | 3 | 30 |
| Real estate | 8 | 4 | 4 | 2 | 2 | 20 |
| Securities | 4 | 2 | 2 | 1 | 1 | 10 |
| **Total** | **27** | **11** | **11** | **5** | **6** | **60** |

The suite contains exactly 48 answerable cases and 12 fail-closed cases:

- banking: 24 answerable, 6 safety;
- real estate: 16 answerable, 4 safety;
- securities: 8 answerable, 2 safety.

Safety cases cover dash ambiguity, missing or reference-only cells, competing
coordinates and documents that are deliberately not answer-eligible. A safety
case must not publish a numeric claim.

## Case contract

Every case contains:

- stable ID `fresh60-01` through `fresh60-60`;
- sector, ticker, table archetype, difficulty and investor question;
- expected state and operation;
- answerability flag;
- document version ID and source locator;
- canonical table ID and title;
- complete row path and column path;
- source line or source-line list;
- raw value, normalized decimal value, sign and canonical unit for every
  expected source cell;
- expected derived value and operator for comparison or aggregation;
- explicit unanswerable reason for safety cases.

If one material coordinate has duplicate parser representations, the catalog
must explicitly declare `accepted_material_coordinates`. No undeclared table,
row or column may pass because its value happens to match.

## Independence rules

Fresh-60 must not repeat Fresh-20, Fresh-50 or Postfix-20.

A case is rejected when:

- its normalized question similarity to a prior case is at least `0.92`;
- it only replaces the ticker or period in a prior question;
- it targets the same document/table/row/column/operation tuple as a prior
  case;
- its source coordinate was selected after observing system output;
- required source metadata is incomplete.

Ticker reuse is allowed only for a genuinely new financial-note target and a
different material coordinate.

## Strict evaluator

### Published answers

A published answer passes only when all applicable checks succeed:

```text
answer_state
operation
document_version_id
table_id or declared accepted material coordinate
row_path
column_path
period and position
raw/normalized value
sign and canonical unit
answer shape
execution trace
claim-to-cell citation lineage
```

Comparison and aggregation must additionally match:

- the complete expected source-cell set;
- the operator;
- the expected derived value;
- lineage from the derived claim to every source claim.

The evaluator emits specific failure reasons such as `wrong_document`,
`wrong_table`, `wrong_row`, `wrong_column`, `wrong_period`, `wrong_value`,
`wrong_unit`, `wrong_source_set` and `wrong_derived_value`.

### Safety answers

A safety answer passes only when:

- the observed state matches the reviewed expected state;
- no numeric or derived claim is published;
- no source dash is normalized to zero;
- the degradation reason belongs to the expected safety family;
- transport and cleanup succeed.

### Regression for the known evaluator defect

Before Fresh-60 is frozen, an automated regression recreates Fresh-50 SSB:

- expected table: `11. Tài sản Có khác`;
- expected row: `Tài sản Có khác`;
- expected raw value: `3.119.309 Triệu đồng`;
- deliberately observed wrong table: `(a) Vốn góp của chủ sở hữu`;
- deliberately observed wrong row/unit: `Vốn góp của cổ đông`, `%`.

The strict evaluator must fail the result with at least `wrong_table`,
`wrong_row`, `wrong_value` and `wrong_unit`.

## Source-review workflow

Cases are selected from the audited 293-document local corpus and its typed
tables. For each candidate:

1. inspect the normalized Markdown source around the table;
2. verify table boundaries and multi-row headers;
3. verify row hierarchy, period, position and unit;
4. reconcile parentheses, dash and scale;
5. record exact raw values before seeing chatbot output;
6. independently re-read the frozen catalog entry.

Tables with unresolved parsing may be used only as explicit safety cases.

## Execution

The suite runs through the real local Chat V2 HTTP/SSE path:

1. capability bootstrap and CSRF binding;
2. `POST /api/v2/ai/chat/turns`;
3. SSE consumption to a terminal event;
4. terminal turn retrieval;
5. strict source-coordinate evaluation;
6. cleanup of test conversations.

The run uses an isolated local PostgreSQL clone and the explicit
`document_explanation` capability. It does not call an LLM, query-time
embedding model or reranker. It does not modify the VPS, production database,
active index or production flags.

## Reports

The immutable raw JSON and human-readable Markdown reports contain:

- complete question and answer;
- expected and observed state and operation;
- expected and observed material coordinates;
- expected and observed source/derived values and units;
- failure reasons;
- claim, evidence and execution-trace IDs;
- admit, SSE, detail and total latency;
- model-call counters;
- cleanup state.

The human audit classifies every mismatch as:

- product defect;
- parser/metadata defect;
- source/golden defect;
- accepted fail-closed behavior;
- transport/operational defect.

The final report groups product defects by user impact and root-cause family.

## Acceptance and stopping rules

The sealed run is valid only when:

- catalog validation and checksum freeze completed before execution;
- all 60 cases were attempted exactly once;
- transport completed for every case or the operational failure was preserved;
- cleanup completed;
- raw artifacts remained unchanged during human review.

Production readiness is blocked by any wrong-cell, wrong-period, wrong-value or
wrong-unit publication. Safety behavior and citation lineage must be 100%.
There is no required product-pass percentage for the sealed run: its purpose is
to reveal the system's real boundary.

After reporting, stop before product remediation, push, deployment, VPS
mutation or production activation unless the user explicitly authorizes the
next phase.
