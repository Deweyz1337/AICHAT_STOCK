# R2 Typed Financial Table QA — Design

**Status:** Proposed for implementation  
**Date:** 2026-07-24  
**Scope:** Complete all five stages required to make R2 financial-note QA production-ready, stopping before deployment  
**Baseline:** 20/20 requests complete, 0 internal errors, 5/20 human-accepted answers, 0 online LLM/embedding/reranker calls

## 1. Objective

Upgrade R2 from a single-cell selector over flat Markdown tables into an
evidence-first financial table QA system that can:

1. preserve and understand hierarchical financial-note tables;
2. translate investor questions into validated structured query plans;
3. execute lookups, comparisons and arithmetic deterministically;
4. use generation only after claims are verified; and
5. measure failures at each pipeline stage instead of only at the final answer.

The target is not to force every question to receive an answer. The target is
to maximize correct, cited answers while preserving safe clarification and
abstention when the source is ambiguous.

## 2. Design principles

1. **The source remains authoritative.** Every value must trace to an immutable
   source cell, table, document version and source file.
2. **Structure is not text.** Tables are represented as grids with hierarchical
   axes, measures and functional cell roles; raw Markdown remains attached for
   citation and audit.
3. **Retrieval and execution are separate.** Retrieval proposes evidence;
   typed executors determine the answer.
4. **LLMs may plan and explain, but not invent facts.** An LLM cannot publish a
   number, unit, period or citation that is absent from the verified claim set.
5. **Arithmetic is executable.** Calculations use deterministic operators and
   record inputs, formula and output.
6. **Ambiguity is a product state.** Clarification and abstention are expected
   outcomes, not hidden errors.
7. **R2 remains compatible with R3/R4.** Verified typed cells and claims become
   clean inputs for later graph and workflow layers.

These principles follow established table-QA patterns: table
canonicalization and functional analysis, independent row/column selection,
sub-table retrieval, and explicit numerical execution rather than implicit
language-model arithmetic.

## 3. Scope and non-goals

### In scope

- Financial statements and note tables already available as audited Markdown.
- Hierarchical headers, row groups, matrix tables, reference columns and units.
- `point_lookup`, `row_lookup`, `column_lookup`, `matrix_lookup`,
  `comparison`, `aggregation`, `table_summary` and
  `multi_table_composition`.
- Deterministic answer templates for simple outputs.
- Optional structured LLM planning and evidence-bound synthesis.
- Offline migration/reprocessing of the current 293-document corpus.
- Stage-specific benchmarks, E2E investor tests and release gates.
- Local-first implementation and verification; production packaging may be
  prepared, but deployment is excluded.

### Out of scope

- OCR or PDF layout recovery; audited Markdown is the source input.
- Autonomous investment recommendations or order execution.
- Free-form multi-agent research.
- Graph traversal as part of R2 serving. R3 may consume R2 typed claims later.
- Fine-tuning a dedicated Table QA model in the first implementation.
- Relaxing evidence gates merely to increase answer rate.

## 4. Target architecture

```text
Audited Markdown
    |
    v
Canonical Table Parser
    |
    v
Typed Financial Table Store <---------------------+
    |                                             |
    v                                             |
Hierarchical Retriever                            |
    |                                             |
    v                                             |
Validated Query Planner -- clarification ---------+
    |
    v
Typed Executor
    |
    v
Claim & Evidence Validator
    |
    +--> deterministic response template
    |
    +--> evidence-bound LLM synthesis
    |
    v
Answer + claims + citations + execution trace
```

The existing ingestion lifecycle, document versions, provenance, lexical
retrieval and serving contracts are retained wherever possible. The principal
change is replacing flat row/column assumptions with typed table and typed
query contracts.

## 5. Stage 1 — Canonical table model

### 5.1 Responsibilities

The canonical parser converts every Markdown table into a logical grid without
discarding the original representation. It must:

- identify table title, note number and table family;
- identify header rows, row headers/stubs, data cells and reference cells;
- build hierarchical row and column paths;
- recognize current/prior periods, opening/closing positions and measures;
- attach units at document, section, table, column and cell level;
- distinguish numeric values from codes, note references and row indexes;
- classify blank, dash, zero and not-applicable cells;
- preserve cell coordinates and raw text;
- emit confidence and validation issues rather than guessing silently.

### 5.2 Core contracts

`TypedFinancialTable`:

- `table_id`, `document_version_id`, `source_locator`;
- company, report period, report type and consolidation scope;
- note number, normalized title and table family;
- logical grid size and header depth;
- row and column axes;
- table-level unit and currency;
- canonical cells;
- parser version, schema version and validation state.

`AxisMember`:

- stable ID and normalized label;
- complete hierarchical path;
- axis type: row or column;
- semantic role: dimension, measure, period, position, scope or label;
- aliases and confidence.

`TypedCell`:

- physical and logical coordinates;
- row path and column path;
- raw and normalized values;
- numeric value using decimal-safe representation;
- unit, currency, scale and period;
- measure and dimension bindings;
- value status;
- source provenance and parser confidence.

Required value statuses:

- `numeric`;
- `zero_explicit`;
- `dash_ambiguous`;
- `not_applicable`;
- `missing`;
- `reference_only`;
- `subtotal`;
- `derived`.

### 5.3 Validation

A table is searchable only if:

- its grid is rectangular after canonicalization;
- all published numeric cells retain raw source text and provenance;
- reference columns cannot be classified as financial measures;
- period and unit inheritance are deterministic or explicitly unresolved;
- every unresolved structural issue is recorded.

An unresolved table can remain retrievable for source discovery, but its cells
cannot become publishable claims.

## 6. Stage 2 — Structured query planner

### 6.1 Query plan

The planner converts a natural-language question into `FinancialQueryPlan`:

- entity/ticker;
- document/report constraints;
- requested period and comparison periods;
- table family and title constraints;
- row dimensions;
- column dimensions;
- requested measure;
- operation;
- expected answer shape;
- unit preference;
- required and optional constraints;
- planner confidence and unresolved fields.

Supported operations:

1. `point_lookup`;
2. `row_lookup`;
3. `column_lookup`;
4. `matrix_lookup`;
5. `comparison`;
6. `aggregation`;
7. `table_summary`;
8. `multi_table_composition`;
9. `source_trace`.

### 6.2 Two-layer planning

1. A deterministic parser extracts tickers, periods, consolidation scope,
   common measures, known table families and common Vietnamese financial
   aliases.
2. An optional LLM planner handles complex language and emits only the
   versioned query-plan schema.

The LLM output is never executed directly. It must be validated against the
schema, entity catalog, supported operations and actual table metadata. Invalid
or unavailable dimensions become clarification or abstention.

### 6.3 Clarification policy

The system asks a targeted clarification only when two or more candidates
remain materially different after applying all explicit constraints.

The clarification names the missing dimension, for example:

- nguyên giá, hao mòn lũy kế hay giá trị còn lại;
- số đầu kỳ hay cuối kỳ;
- riêng lẻ hay hợp nhất;
- tổng số hay một bộ phận cụ thể.

It must not ask the user to repeat ticker or period already present.

## 7. Stage 3 — Retrieval and deterministic executors

### 7.1 Hierarchical retrieval

Retrieval proceeds from coarse to fine:

1. document constraints;
2. table candidates;
3. relevant row and column substructures;
4. exact cell candidates.

Lexical, dense and reranking channels may contribute to candidate recall, but
hard metadata constraints and typed structure decide eligibility. Candidate
count may adapt to score separation and query complexity instead of using one
fixed top-k for every question.

### 7.2 Executor boundary

Every executor receives:

- a validated query plan;
- typed table candidates;
- an operator budget;
- an immutable evidence context.

Every executor returns:

- selected cells;
- deterministic operation trace;
- typed result;
- confidence and ambiguity state;
- evidence receipts;
- no prose.

### 7.3 Executor behavior

- Lookup executors intersect row dimensions, column dimensions, measure,
  period, scope and unit.
- Comparison requires comparable measure, scope, unit and period semantics.
- Aggregation uses decimal-safe operators with explicit sign and scale rules.
- Table summary returns a bounded set of verified rows/cells rather than a
  generated narrative.
- Multi-table composition executes a bounded directed plan whose intermediate
  outputs are typed claims.
- Source trace returns the original cell/table/document lineage.

Unsupported operations and budget exhaustion fail closed.

## 8. Stage 4 — Evidence-bound answer generation

### 8.1 Claim ledger

Before presentation, executor results are converted into `VerifiedClaim`
records:

- claim ID and claim type;
- subject, predicate and object;
- value, unit, period and scope;
- supporting cell IDs;
- execution trace ID;
- verification state.

No response may contain a factual number not present in an accepted claim.

### 8.2 Presentation paths

Simple lookup, comparison and aggregation use deterministic templates.

An LLM may be used for table summaries and multi-table explanations when:

- all input claims are accepted;
- the prompt contains only the question, verified claims and allowed context;
- output numbers, units, periods and citations are checked against the claim
  ledger;
- unsupported sentences are removed or the response is rejected.

### 8.3 Safety outcomes

The public result states are:

- `full`;
- `partial`;
- `clarify`;
- `insufficient`;
- `review_required`;
- `out_of_scope`.

Internal exceptions never become fabricated answers. They emit an error trace
and a safe public response.

## 9. Stage 5 — Evaluation and release gates

### 9.1 Evaluation layers

Measure each layer independently:

- document Recall@K;
- table Recall@K and table selection accuracy;
- row selection accuracy;
- column/measure selection accuracy;
- exact-cell accuracy;
- unit, period and scope accuracy;
- operation and execution accuracy;
- claim-evidence entailment;
- citation/source-trace correctness;
- clarification precision and recall;
- abstention precision;
- false-positive answer rate;
- human acceptance;
- latency and optional-model cost.

### 9.2 Dataset slices

The evaluation set must cover:

- banks, securities, industrials, retail, construction and other VN100 sectors;
- simple two-column tables;
- multi-level headers;
- fixed-asset movement tables;
- inventory and receivable tables;
- related-party matrices;
- segment reporting;
- provision/risk classification;
- multi-period and multi-company comparisons;
- ambiguous dash, blank, unit and reference-column cases.

Cases are tagged by answer shape and difficulty so aggregate scores cannot hide
matrix or multi-table failures.

### 9.3 Required gates before production

The exact numerical thresholds are established from the expanded golden set,
but these invariants are mandatory:

- 0 uncited published numeric claims;
- 0 reference/code cells published as financial values;
- 0 arithmetic result without an execution trace;
- 100% source lineage for accepted claims;
- no regression in 20/20 transport completion and 0 internal-error baseline;
- every previously accepted case remains accepted unless the source is proven
  wrong;
- false-positive answers take precedence over answer-rate improvements.

The release report must include confidence intervals or sample counts for every
headline percentage and separate deterministic from LLM-assisted results.

## 10. Migration and compatibility

### 10.1 Versioning

- Introduce versioned table, cell, query-plan and claim contracts.
- Keep v1 readers during local migration.
- Do not overwrite existing indexed artifacts.
- Build v2 artifacts into an isolated release candidate.
- Promote only after parity, quality and provenance gates pass.

### 10.2 Reprocessing strategy

Reprocessing the 293 Markdown documents is expected because v2 produces new
table structure and cell semantics. Raw parsing and document manifests are
reused where source hashes match; only structure-dependent artifacts must be
rebuilt.

The local pipeline should produce a portable release bundle containing:

- schema and parser versions;
- source hashes;
- typed tables and cells;
- retrieval indexes;
- benchmark results;
- model identifiers and embedding dimensions, if applicable;
- reproducibility manifest.

The VPS should validate and import the bundle instead of repeating expensive
local parsing/index construction where the production storage format permits.

## 11. Testing strategy

Implementation follows test-first slices:

1. contract and parser unit tests;
2. golden table fixtures for each structural archetype;
3. property tests for coordinates, unit inheritance and value statuses;
4. planner schema and clarification tests;
5. executor exact-cell and arithmetic tests;
6. claim-ledger and generation-verifier tests;
7. retrieval-component evaluation;
8. the existing fresh-20 E2E;
9. an expanded investor-focused E2E set, emphasizing financial notes;
10. full backend regression and frontend citation verification.

Every bug discovered from a real report becomes a minimized regression fixture,
not another unrestricted regex branch.

## 12. Delivery sequence

Although all five stages are approved, implementation remains incremental:

1. contracts and canonical table model;
2. parser and offline v2 materialization;
3. structured planner and clarification;
4. point/row/column/matrix executors;
5. comparison and aggregation executors;
6. summary and multi-table composition;
7. claim ledger and answer verifier;
8. component benchmarks;
9. corpus rebuild and expanded E2E;
10. release candidate audit and production runbook.

Each slice must preserve a working test suite. No production deploy is part of
this design.

## 13. Success criteria

The design is successful when:

- the current five accepted cases remain correct and cited;
- the 15 remaining fresh-20 cases are resolved by correct answer, targeted
  clarification or justified abstention, with no false positives;
- matrix tables are no longer forced into a single row-label lookup;
- unit, period, scope and dash semantics are explicit and auditable;
- comparisons and arithmetic are reproducible from execution traces;
- generated explanations cannot introduce unsupported numerical facts;
- R2 exposes verified typed claims that R3 can consume without reparsing source
  Markdown;
- a local release bundle can be validated on the VPS without architectural
  changes;
- the system is ready for deployment review, but remains undeployed.

## 14. Key references

- Microsoft Research, [PubTables-1M](https://www.microsoft.com/en-us/research/publication/pubtables-1m/)
- Herzig et al., [TAPAS](https://aclanthology.org/2020.acl-main.398/)
- Glass et al., [Row–Column Intersection](https://aclanthology.org/2021.naacl-main.96/)
- Wang et al., [FinQA](https://aclanthology.org/2021.emnlp-main.300/)
- Yin et al., [TaCube](https://aclanthology.org/2022.emnlp-main.145/)
- Saeed et al., [Inner Table Retriever](https://aclanthology.org/2023.acl-long.551/)
- Sui et al., [BlendSQL](https://aclanthology.org/2024.findings-acl.25/)
- Srivastava et al., [Evaluation of LLM mathematical reasoning in financial document QA](https://aclanthology.org/2024.findings-acl.231/)
