# R2 Typed Financial Table QA Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build all five approved R2 stages so Vietnamese investors can query hierarchical financial-note tables through typed, deterministic, cited execution, with optional evidence-bound generation and stage-specific evaluation.

**Architecture:** Preserve the existing audited-Markdown ingestion, document lifecycle and retrieval adapters, but add versioned typed table, query-plan, execution and claim contracts. Retrieval narrows document/table/sub-table candidates; deterministic executors select cells and calculate results; presentation is template-first and any optional LLM output is verified against the claim ledger.

**Tech Stack:** Python 3.12, Django, PostgreSQL/JSON metadata, immutable dataclasses and `StrEnum`, `Decimal` arithmetic, JSON Schema contracts, existing lexical/hybrid retrieval, Django test runner, local corpus build and E2E scripts.

## Global Constraints

- Source Markdown, source hash, document version, table coordinates and raw cell text remain immutable and traceable.
- OCR and PDF layout recovery are excluded; audited Markdown is the source input.
- No LLM may publish a number, unit, period, scope or citation absent from an accepted verified claim.
- Arithmetic uses `Decimal` and an explicit execution trace; no implicit LLM arithmetic.
- Ambiguous cells and queries must clarify, abstain or require review; evidence gates must not be relaxed to improve answer rate.
- R2 serving does not perform graph traversal; verified claims remain suitable for later R3 ingestion.
- Existing v1 artifacts remain readable during local migration; v2 artifacts use isolated versioned metadata keys and release manifests.
- Implementation and verification are local-first and stop before production deployment.
- Preserve the baseline of 20/20 completed requests and 0 internal errors.
- Do not modify or stage unrelated changes already present in the dirty worktree.

---

## File structure

### New application modules

- `backend/ai_knowledge/application/typed_tables.py` — versioned table, axis and cell domain contracts.
- `backend/ai_knowledge/application/canonical_table_parser.py` — Markdown grid canonicalization, header hierarchy, roles, units and value status.
- `backend/ai_knowledge/application/typed_query.py` — query operations, constraints, answer shapes and clarification contracts.
- `backend/ai_knowledge/application/query_planner_v2.py` — deterministic V2 planning and optional structured-planner port validation.
- `backend/ai_knowledge/application/table_candidates.py` — hierarchical table/row/column/cell candidate construction.
- `backend/ai_knowledge/application/table_execution.py` — lookup, comparison, aggregation, summary and composition executors.
- `backend/ai_knowledge/application/verified_claims.py` — claim ledger, execution traces and publishability validation.
- `backend/ai_knowledge/application/grounded_generation.py` — deterministic rendering and optional generated-answer verification.
- `backend/ai_knowledge/application/table_qa_evaluation.py` — stage-specific evaluation records and summaries.

### New contracts and fixtures

- `contracts/ai_knowledge/v2/typed_financial_table.schema.json`
- `contracts/ai_knowledge/v2/financial_query_plan.schema.json`
- `contracts/ai_knowledge/v2/verified_financial_claim.schema.json`
- `contracts/ai_knowledge/v2/financial_execution_trace.schema.json`
- `contracts/ai_knowledge/v2/vn100_table_qa_golden.v1.json`
- `backend/ai_knowledge/test_fixtures/typed_tables/*.md`

### Existing integration points

- `backend/ai_knowledge/application/ingestion.py`
- `backend/ai_knowledge/application/note_tables.py`
- `backend/ai_knowledge/application/cell_evidence.py`
- `backend/ai_knowledge/application/evaluation.py`
- `backend/ai_knowledge/infrastructure/repository.py`
- `backend/ai_knowledge/management/commands/ingest_knowledge_corpus.py`
- `backend/ai_chat/infrastructure/knowledge.py`
- `backend/ai_chat/application/ports.py`
- `backend/ai_chat/domain/contracts.py`
- `backend/ai_chat/tests.py`
- `backend/ai_knowledge/tests.py`
- `scripts/run_r2_chat_e2e_20.py`
- `docs/AI_TOOLS/refactor/R2_LOCAL_KNOWLEDGE_RUNBOOK.md`
- `docs/AI_TOOLS/refactor/R2_PREDEPLOY_READINESS_20260723.md`

---

### Task 1: Define versioned typed-table contracts

**Files:**
- Create: `backend/ai_knowledge/application/typed_tables.py`
- Create: `contracts/ai_knowledge/v2/typed_financial_table.schema.json`
- Modify: `backend/ai_knowledge/tests.py`

**Interfaces:**
- Produces: `AxisKind`, `AxisRole`, `CellRole`, `TypedValueStatus`, `AxisMember`, `TypedFinancialCell`, `TypedFinancialTable`, and `TypedFinancialTable.as_dict()`.
- Consumes: no new application interfaces; only Python standard library.

- [ ] **Step 1: Write failing contract tests**

Add a `TypedFinancialTableContractTests` class to
`backend/ai_knowledge/tests.py` that constructs a two-level fixed-assets table
and asserts:

```python
table = TypedFinancialTable(
    schema_version="typed-financial-table/v2",
    parser_version="canonical-financial-table-parser/v2",
    table_id="table-1",
    document_version_id="doc-1",
    source_locator="ACB.md:100-110",
    ticker="ACB",
    report_period="2026-03-31",
    report_type="quarterly_financial_statement",
    consolidated=True,
    note_number="12",
    note_title="Tài sản cố định hữu hình",
    table_title="Tình hình tăng giảm tài sản cố định hữu hình",
    table_family="fixed_assets",
    industry_profile="bank",
    currency="VND",
    unit="Triệu VND",
    unit_source="table",
    header_depth=2,
    row_axis=(AxisMember("r1", AxisKind.ROW, AxisRole.DIMENSION, ("Máy móc và thiết bị",), "Máy móc và thiết bị", 1.0),),
    column_axis=(AxisMember("c1", AxisKind.COLUMN, AxisRole.MEASURE, ("Nguyên giá", "Số cuối kỳ"), "Số cuối kỳ", 1.0),),
    cells=(TypedFinancialCell(
        cell_id="cell-1",
        row_index=2,
        column_index=1,
        row_path=("Máy móc và thiết bị",),
        column_path=("Nguyên giá", "Số cuối kỳ"),
        role=CellRole.DATA,
        raw_value="1.234",
        normalized_value="1234",
        scaled_value="1234000000",
        status=TypedValueStatus.NUMERIC,
        measure="cost",
        period="2026-03-31",
        position="closing",
        unit="Triệu VND",
        currency="VND",
        source_line=108,
        confidence=1.0,
    ),),
    validation_issues=(),
    searchable=True,
)
payload = table.as_dict()
assert payload["cells"][0]["column_path"] == ["Nguyên giá", "Số cuối kỳ"]
assert payload["cells"][0]["scaled_value"] == "1234000000"
assert payload["searchable"] is True
```

Also load the JSON schema and validate the payload with the repository's
existing JSON-schema test helper.

- [ ] **Step 2: Run the tests and confirm the missing-module failure**

Run:

```powershell
python backend\manage.py test ai_knowledge.tests.TypedFinancialTableContractTests --verbosity 2
```

Expected: FAIL because `ai_knowledge.application.typed_tables` does not exist.

- [ ] **Step 3: Implement immutable domain contracts**

Create enums and frozen dataclasses with the exact constructor fields used by
the test. `TypedFinancialTable.__post_init__` must reject:

```python
if self.schema_version != "typed-financial-table/v2":
    raise ValueError("unsupported typed table schema")
if self.header_depth < 1:
    raise ValueError("header_depth must be positive")
if self.searchable and self.validation_issues:
    raise ValueError("searchable tables cannot contain validation issues")
```

`as_dict()` must serialize enums to their string values, tuples to lists, and
preserve numeric values as strings.

- [ ] **Step 4: Add the exact JSON Schema**

Require the identity, scope, axes, cells, validation and version fields.
Constrain `status` to:

```json
[
  "numeric",
  "zero_explicit",
  "dash_ambiguous",
  "not_applicable",
  "missing",
  "reference_only",
  "subtotal",
  "derived"
]
```

Set `additionalProperties` to `false` for the top-level object, axis members
and cells.

- [ ] **Step 5: Run focused and full domain tests**

Run:

```powershell
python backend\manage.py test ai_knowledge.tests.TypedFinancialTableContractTests --verbosity 2
python backend\manage.py test ai_knowledge --keepdb --verbosity 1
```

Expected: focused tests PASS; existing `ai_knowledge` tests remain green.

- [ ] **Step 6: Commit the contract slice**

```powershell
git add -- backend/ai_knowledge/application/typed_tables.py backend/ai_knowledge/tests.py contracts/ai_knowledge/v2/typed_financial_table.schema.json
git commit -m "feat: add typed financial table contracts"
```

---

### Task 2: Canonicalize hierarchical Markdown tables

**Files:**
- Create: `backend/ai_knowledge/application/canonical_table_parser.py`
- Create: `backend/ai_knowledge/test_fixtures/typed_tables/fixed_assets_matrix.md`
- Create: `backend/ai_knowledge/test_fixtures/typed_tables/bank_credit_quality.md`
- Create: `backend/ai_knowledge/test_fixtures/typed_tables/inventory_dash.md`
- Modify: `backend/ai_knowledge/tests.py`

**Interfaces:**
- Consumes: `FinancialNoteTable`, `TypedFinancialTable`, `TypedFinancialCell`.
- Produces: `CanonicalFinancialTableParserV2.parse(table, *, document_version_id, ticker, report_period, report_type, consolidated) -> TypedFinancialTable`.

- [ ] **Step 1: Add golden fixture tests**

Add `CanonicalFinancialTableParserTests` with three exact expectations:

1. Fixed-assets matrix maps “Máy móc và thiết bị” × “Giá trị còn lại / Số cuối
   kỳ” to one numeric data cell.
2. Bank credit-quality table retains “Nhóm 1 / Nợ đủ tiêu chuẩn” as a
   hierarchical row path.
3. Inventory `-` becomes `dash_ambiguous`, while literal `0` becomes
   `zero_explicit`.

The fixed-assets assertion must be:

```python
result = parser.parse(
    source_table,
    document_version_id="anv-q1-2026",
    ticker="ANV",
    report_period="2026-03-31",
    report_type="quarterly_financial_statement",
    consolidated=True,
)
cell = next(
    cell for cell in result.cells
    if cell.row_path[-1] == "Phương tiện vận tải, truyền dẫn"
    and cell.measure == "carrying_amount"
    and cell.position == "closing"
)
assert cell.status == TypedValueStatus.NUMERIC
assert cell.source_line > 0
```

- [ ] **Step 2: Verify the tests fail before implementation**

Run:

```powershell
python backend\manage.py test ai_knowledge.tests.CanonicalFinancialTableParserTests --verbosity 2
```

Expected: FAIL because `CanonicalFinancialTableParserV2` is missing.

- [ ] **Step 3: Implement grid and header canonicalization**

Implement these focused helpers with the stated signatures:

- `parse_markdown_grid(raw_markdown: str) -> tuple[tuple[str, ...], ...]`
- `infer_header_depth(rows: tuple[tuple[str, ...], ...]) -> int`
- `build_column_paths(rows, header_depth) -> tuple[tuple[str, ...], ...]`
- `build_row_path(rows, row_index, stub_columns) -> tuple[str, ...]`
- `classify_cell_role(raw, row_index, column_index, header_depth, reference_columns) -> CellRole`
- `infer_measure(path: tuple[str, ...], table_family: str) -> str`
- `infer_position(path: tuple[str, ...]) -> str`

Reference columns match the existing note/code/index patterns. Measure mapping
must initially include:

```python
{
    "nguyen gia": "cost",
    "hao mon luy ke": "accumulated_depreciation",
    "gia tri con lai": "carrying_amount",
    "du phong": "provision",
    "gia goc": "gross_amount",
    "gia tri hop ly": "fair_value",
}
```

Do not flatten hierarchical paths into one label.

- [ ] **Step 4: Implement unit, period and value-status inheritance**

Resolution order is:

```text
cell explicit → row explicit → column explicit → table → document
```

An unresolved unit on a publishable numeric financial cell adds
`unresolved_unit:<cell_id>` and makes the table non-searchable. A
`reference_only`, `missing` or `dash_ambiguous` cell does not become a
publishable numeric cell.

- [ ] **Step 5: Run parser tests and v1 regression**

Run:

```powershell
python backend\manage.py test ai_knowledge.tests.CanonicalFinancialTableParserTests ai_knowledge.tests.FinancialNoteTableExtractorTests ai_knowledge.tests.FinancialNoteCellEvidenceTests --verbosity 2
```

Expected: all tests PASS; v1 parsing behavior remains unchanged.

- [ ] **Step 6: Commit canonical parsing**

```powershell
git add -- backend/ai_knowledge/application/canonical_table_parser.py backend/ai_knowledge/test_fixtures/typed_tables backend/ai_knowledge/tests.py
git commit -m "feat: canonicalize hierarchical financial tables"
```

---

### Task 3: Materialize V2 typed tables during ingestion

**Files:**
- Modify: `backend/ai_knowledge/application/ingestion.py`
- Modify: `backend/ai_knowledge/infrastructure/repository.py`
- Modify: `backend/ai_knowledge/management/commands/ingest_knowledge_corpus.py`
- Modify: `backend/ai_knowledge/tests.py`

**Interfaces:**
- Consumes: `CanonicalFinancialTableParserV2.parse`.
- Produces: chunk metadata key `typed_table_contract_v2`; repository method `iter_typed_tables(filters, *, limit)`.

- [ ] **Step 1: Add failing ingestion and repository tests**

Assert that ingesting one fixture writes:

```python
contract = chunk.metadata["typed_table_contract_v2"]
assert contract["schema_version"] == "typed-financial-table/v2"
assert contract["parser_version"] == "canonical-financial-table-parser/v2"
assert contract["source_locator"]
assert contract["cells"]
```

Assert v1 `table_contract` remains present during migration.

Add a repository test proving `iter_typed_tables` ignores:

- inactive document versions;
- non-answer-eligible documents;
- V2 tables with `searchable=False`;
- a different tenant or corpus.

- [ ] **Step 2: Run tests and confirm missing V2 metadata**

Run:

```powershell
python backend\manage.py test ai_knowledge.tests.MarkdownIngestionTests ai_knowledge.tests.TypedTableRepositoryTests --verbosity 2
```

Expected: FAIL on missing `typed_table_contract_v2` and repository method.

- [ ] **Step 3: Add V2 materialization behind an explicit flag**

Add ingestion option:

```python
materialize_typed_tables_v2: bool = False
```

When enabled, parse every extracted `FinancialNoteTable`, attach
`typed_table_contract_v2`, and record parser/schema versions in the ingestion
manifest. Do not modify the raw content or v1 contract.

- [ ] **Step 4: Add repository deserialization and filtering**

`iter_typed_tables` returns immutable `TypedFinancialTable` objects. It must
apply tenant, corpus, ticker, period, report type and consolidation filters in
the database query before deserializing JSON.

- [ ] **Step 5: Expose safe CLI arguments**

Add:

```text
--materialize-typed-tables-v2
--typed-table-parser-version canonical-financial-table-parser/v2
```

Reject a parser version other than the implemented constant. Print counts for
parsed, searchable, unresolved and failed tables.

- [ ] **Step 6: Run focused and ingestion regression tests**

Run:

```powershell
python backend\manage.py test ai_knowledge.tests.MarkdownIngestionTests ai_knowledge.tests.TypedTableRepositoryTests --verbosity 2
python backend\manage.py test ai_knowledge --keepdb --verbosity 1
```

Expected: PASS with v1 compatibility retained.

- [ ] **Step 7: Commit V2 materialization**

```powershell
git add -- backend/ai_knowledge/application/ingestion.py backend/ai_knowledge/infrastructure/repository.py backend/ai_knowledge/management/commands/ingest_knowledge_corpus.py backend/ai_knowledge/tests.py
git commit -m "feat: materialize typed tables in knowledge ingestion"
```

---

### Task 4: Define and implement Financial Query Plan V2

**Files:**
- Create: `backend/ai_knowledge/application/typed_query.py`
- Create: `backend/ai_knowledge/application/query_planner_v2.py`
- Create: `contracts/ai_knowledge/v2/financial_query_plan.schema.json`
- Modify: `backend/ai_knowledge/tests.py`

**Interfaces:**
- Produces: `FinancialOperation`, `AnswerShape`, `QueryConstraint`,
  `FinancialQueryPlanV2`, `StructuredPlannerPort`,
  `FinancialQueryPlannerV2.plan(query, context)`.
- Consumes: existing ticker, period, report type and consolidation extraction
  behavior from `backend/ai_chat/infrastructure/knowledge.py`, moved to
  application-safe helpers without importing Django.

- [ ] **Step 1: Write failing plan tests for current E2E shapes**

Create table-driven tests:

```python
cases = (
    ("Phương tiện vận tải, truyền dẫn của ANV cuối quý 1/2026 là bao nhiêu?",
     FinancialOperation.MATRIX_LOOKUP, "fixed_assets"),
    ("Doanh thu theo bộ phận của FPT được trình bày thế nào?",
     FinancialOperation.TABLE_SUMMARY, "segment_information"),
    ("So sánh tiền mặt cuối kỳ và đầu kỳ của BWE",
     FinancialOperation.COMPARISON, "cash_and_cash_equivalents"),
    ("Tổng thành phẩm và sản phẩm dở dang của PNJ",
     FinancialOperation.AGGREGATION, "inventory"),
)
```

Also assert a fixed-assets question lacking `cost`, `accumulated_depreciation`
or `carrying_amount` returns:

```python
plan.clarification_required is True
plan.missing_dimensions == ("measure",)
plan.clarification_prompt == (
    "Bạn muốn tra nguyên giá, hao mòn lũy kế hay giá trị còn lại?"
)
```

- [ ] **Step 2: Run and observe missing V2 planner**

Run:

```powershell
python backend\manage.py test ai_knowledge.tests.FinancialQueryPlannerV2Tests --verbosity 2
```

Expected: FAIL because V2 types are absent.

- [ ] **Step 3: Implement typed query contracts and schema**

`FinancialQueryPlanV2` fields are:

```python
schema_version: str
planner_version: str
operation: FinancialOperation
answer_shape: AnswerShape
ticker: str
periods: tuple[str, ...]
report_type: str
consolidated: bool | None
table_families: tuple[str, ...]
table_title_terms: tuple[str, ...]
row_dimensions: tuple[QueryConstraint, ...]
column_dimensions: tuple[QueryConstraint, ...]
measure: str
position: str
unit_preference: str
aggregation: str
required_fields: tuple[str, ...]
missing_dimensions: tuple[str, ...]
clarification_required: bool
clarification_prompt: str
confidence: float
reasons: tuple[str, ...]
```

JSON schema forbids extra properties.

- [ ] **Step 4: Implement deterministic planning**

Move reusable normalization and period/scope parsing into
`query_planner_v2.py`. Add versioned alias maps for the known table families,
measures, positions and operations. The planner must prefer explicit user
language over defaults and never invent a missing financial measure.

- [ ] **Step 5: Add optional structured planner port**

Define:

```python
class StructuredPlannerPort(Protocol):
    def plan(self, query: str, deterministic_plan: FinancialQueryPlanV2) -> dict: ...
```

The V2 planner calls this port only if deterministic confidence is below the
configured threshold and a port is supplied. Validate the returned dictionary
against the V2 contract, actual ticker and allowed operations. Invalid output
falls back to the deterministic plan and records `structured_planner_rejected`.

- [ ] **Step 6: Run planner and regression tests**

Run:

```powershell
python backend\manage.py test ai_knowledge.tests.FinancialQueryPlannerV2Tests ai_knowledge.tests.FinancialNoteQueryPlannerTests --verbosity 2
```

Expected: V2 and existing V1 tests PASS.

- [ ] **Step 7: Commit query planning**

```powershell
git add -- backend/ai_knowledge/application/typed_query.py backend/ai_knowledge/application/query_planner_v2.py backend/ai_knowledge/tests.py contracts/ai_knowledge/v2/financial_query_plan.schema.json
git commit -m "feat: add typed financial query planner"
```

---

### Task 5: Build hierarchical table and cell candidates

**Files:**
- Create: `backend/ai_knowledge/application/table_candidates.py`
- Modify: `backend/ai_knowledge/application/ports.py`
- Modify: `backend/ai_knowledge/tests.py`

**Interfaces:**
- Consumes: `FinancialQueryPlanV2`, `TypedFinancialTable`.
- Produces: `TableCandidate`, `AxisCandidate`, `CellCandidate`,
  `HierarchicalTableCandidateBuilder.build(plan, tables)`.

- [ ] **Step 1: Add ranking tests for table, row and column stages**

Use fixtures to prove:

- table-family and explicit title constraints outrank generic semantic overlap;
- exact period/scope matches outrank same-period metadata fallback;
- row and column scores are independent;
- reference-only cells never enter the eligible cell set;
- a matrix result preserves both row and column match traces.

Assert the winning ANV candidate has:

```python
assert candidate.row_match.path[-1] == "Phương tiện vận tải, truyền dẫn"
assert candidate.column_match.measure == "carrying_amount"
assert candidate.column_match.position == "closing"
assert candidate.cell.status == TypedValueStatus.NUMERIC
```

- [ ] **Step 2: Confirm tests fail**

Run:

```powershell
python backend\manage.py test ai_knowledge.tests.HierarchicalTableCandidateBuilderTests --verbosity 2
```

Expected: FAIL because the builder is missing.

- [ ] **Step 3: Implement independent scoring**

Use deterministic score components:

```text
hard metadata eligibility
+ table family/title match
+ row dimension coverage
+ column dimension coverage
+ measure match
+ period/position match
+ unit compatibility
- unresolved structural penalties
```

Return each component in the trace. Exact normalized phrase and hierarchical
ancestor/descendant matches outrank token overlap. Score ties that point to
materially different cells remain ambiguous.

- [ ] **Step 4: Implement adaptive candidate cutoffs**

Keep candidates until either:

- the score drops below the eligibility floor; or
- a clear margin exists after at least three candidates; or
- the operation-specific maximum is reached.

Use maxima: 10 tables, 20 row members, 20 column members and 50 cells. These
are safety bounds, not unconditional top-k retrieval counts.

- [ ] **Step 5: Run candidate and legacy reranking tests**

Run:

```powershell
python backend\manage.py test ai_knowledge.tests.HierarchicalTableCandidateBuilderTests ai_knowledge.tests.CandidateUnionBuilderTests ai_knowledge.tests.RerankerBoundaryTests --verbosity 2
```

Expected: PASS.

- [ ] **Step 6: Commit candidate construction**

```powershell
git add -- backend/ai_knowledge/application/table_candidates.py backend/ai_knowledge/application/ports.py backend/ai_knowledge/tests.py
git commit -m "feat: build hierarchical financial table candidates"
```

---

### Task 6: Implement point, row, column and matrix executors

**Files:**
- Create: `backend/ai_knowledge/application/table_execution.py`
- Create: `contracts/ai_knowledge/v2/financial_execution_trace.schema.json`
- Modify: `backend/ai_knowledge/tests.py`

**Interfaces:**
- Consumes: `FinancialQueryPlanV2`, hierarchical candidates.
- Produces: `ExecutionStatus`, `ExecutionStep`, `FinancialExecutionTrace`,
  `ExecutionResult`, and `FinancialTableExecutor.execute`.

- [ ] **Step 1: Add failing executor tests**

Add exact tests for:

- point lookup returning one cell;
- row lookup returning all requested measure-compatible cells;
- column lookup returning the requested breakdown;
- matrix lookup intersecting a row and column path;
- two materially different valid cells returning `clarification_required`;
- `dash_ambiguous` returning `review_required`;
- `reference_only` returning `insufficient`;
- empty candidates returning `insufficient`.

Every ready result must satisfy:

```python
assert result.status == ExecutionStatus.READY
assert result.trace.steps[-1].operator == "select_cells"
assert result.trace.input_cell_ids
assert result.trace.output_value_ids
```

- [ ] **Step 2: Run tests and confirm the missing executor**

Run:

```powershell
python backend\manage.py test ai_knowledge.tests.FinancialLookupExecutorTests --verbosity 2
```

Expected: FAIL.

- [ ] **Step 3: Implement operation dispatch and safe states**

`execute()` dispatches only the four operations in this task. Unsupported
operations return `unsupported_operation`; exceptions produce
`execution_failed` with an internal trace and no selected values.

- [ ] **Step 4: Implement deterministic intersection**

Selection requires all hard constraints:

```python
eligible = [
    candidate for candidate in candidates
    if candidate.matches_required_dimensions
    and candidate.matches_measure
    and candidate.matches_period
    and candidate.matches_scope
    and candidate.cell.status in publishable_statuses
]
```

Do not break a material tie by input order. Return a targeted missing dimension
or candidate distinction for clarification.

- [ ] **Step 5: Validate trace serialization**

Add and validate the execution JSON schema. It records:

- plan ID and operation;
- input table/cell IDs;
- ordered operators;
- normalized inputs;
- outputs;
- status and failure reason;
- executor version.

- [ ] **Step 6: Run focused and cell-selection regression tests**

Run:

```powershell
python backend\manage.py test ai_knowledge.tests.FinancialLookupExecutorTests ai_knowledge.tests.FinancialNoteCellEvidenceTests --verbosity 2
```

Expected: PASS.

- [ ] **Step 7: Commit lookup execution**

```powershell
git add -- backend/ai_knowledge/application/table_execution.py backend/ai_knowledge/tests.py contracts/ai_knowledge/v2/financial_execution_trace.schema.json
git commit -m "feat: execute typed financial table lookups"
```

---

### Task 7: Add comparison, aggregation, summary and bounded composition

**Files:**
- Modify: `backend/ai_knowledge/application/table_execution.py`
- Modify: `backend/ai_knowledge/tests.py`

**Interfaces:**
- Extends: `FinancialTableExecutor.execute`.
- Produces: deterministic execution for the four remaining approved operations.

- [ ] **Step 1: Add failing numerical and composition tests**

Test:

- comparison between compatible current/prior values;
- comparison rejection for incompatible unit/scope/measure;
- `sum`, `difference`, `ratio`, `growth_rate` and `percentage_point_change`;
- aggregation refusal when a subtotal and its children would be double-counted;
- bounded table summary returning verified cells only;
- multi-table composition capped at 5 subplans and 50 total input cells.

Exact growth calculation:

```python
growth = (Decimal("120") - Decimal("100")) / abs(Decimal("100"))
assert result.values[0].normalized_value == "0.2"
assert result.values[0].unit == "%"
```

- [ ] **Step 2: Run tests and confirm unsupported operations**

Run:

```powershell
python backend\manage.py test ai_knowledge.tests.FinancialReasoningExecutorTests --verbosity 2
```

Expected: FAIL because the operations return `unsupported_operation`.

- [ ] **Step 3: Implement decimal-safe operators**

Create a closed operator registry:

```python
OPERATORS = {
    "sum": execute_sum,
    "difference": execute_difference,
    "ratio": execute_ratio,
    "growth_rate": execute_growth_rate,
    "percentage_point_change": execute_percentage_point_change,
}
```

Each operator validates unit, currency, scope and scale before execution and
appends one immutable trace step.

- [ ] **Step 4: Implement summary and composition budgets**

Summary returns typed values grouped by the requested dimension. Composition
accepts only subplans already validated by `FinancialQueryPlannerV2`; it may
reference prior typed outputs but cannot execute arbitrary Python or SQL.

- [ ] **Step 5: Run reasoning and full knowledge tests**

Run:

```powershell
python backend\manage.py test ai_knowledge.tests.FinancialReasoningExecutorTests --verbosity 2
python backend\manage.py test ai_knowledge --keepdb --verbosity 1
```

Expected: PASS.

- [ ] **Step 6: Commit reasoning executors**

```powershell
git add -- backend/ai_knowledge/application/table_execution.py backend/ai_knowledge/tests.py
git commit -m "feat: add deterministic financial table reasoning"
```

---

### Task 8: Create verified claims and evidence ledger

**Files:**
- Create: `backend/ai_knowledge/application/verified_claims.py`
- Create: `contracts/ai_knowledge/v2/verified_financial_claim.schema.json`
- Modify: `backend/ai_chat/domain/contracts.py`
- Modify: `backend/ai_knowledge/tests.py`

**Interfaces:**
- Consumes: `ExecutionResult`, `TypedFinancialCell`.
- Produces: `ClaimStatus`, `VerifiedFinancialClaim`,
  `VerifiedClaimLedger.from_execution`, `VerifiedClaimLedger.publishable`.
- Extends public answer states with `clarify` and `review_required` while
  retaining existing states.

- [ ] **Step 1: Write failing claim invariants**

Assert:

- every numeric claim has at least one source cell and one trace ID;
- every source cell belongs to the execution input set;
- claim value, unit, period and scope equal typed executor outputs;
- a generated or manually constructed unsupported claim is rejected;
- duplicate claims deduplicate by semantic identity and evidence set;
- `dash_ambiguous` cannot produce an accepted claim.

- [ ] **Step 2: Run tests and observe missing claim ledger**

Run:

```powershell
python backend\manage.py test ai_knowledge.tests.VerifiedClaimLedgerTests --verbosity 2
```

Expected: FAIL.

- [ ] **Step 3: Implement immutable claim contracts**

Use:

```python
@dataclass(frozen=True)
class VerifiedFinancialClaim:
    claim_id: str
    claim_type: str
    subject: str
    predicate: str
    value: str
    unit: str
    period: str
    scope: str
    source_cell_ids: tuple[str, ...]
    execution_trace_id: str
    status: ClaimStatus
    verification_reasons: tuple[str, ...]
```

Claim IDs are stable SHA-256 hashes of the semantic fields and sorted evidence
IDs.

- [ ] **Step 4: Align answer-state types**

Update `AnswerState` so the application can express:

```python
Literal[
    "full", "conditional", "partial", "clarify", "insufficient",
    "review_required", "out_of_scope", "failed"
]
```

No API field is removed.

- [ ] **Step 5: Validate claim schema and regression**

Run:

```powershell
python backend\manage.py test ai_knowledge.tests.VerifiedClaimLedgerTests ai_chat.tests.DeterministicExecutorTests --verbosity 2
```

Expected: PASS.

- [ ] **Step 6: Commit claim ledger**

```powershell
git add -- backend/ai_knowledge/application/verified_claims.py backend/ai_chat/domain/contracts.py backend/ai_knowledge/tests.py contracts/ai_knowledge/v2/verified_financial_claim.schema.json
git commit -m "feat: add verified financial claim ledger"
```

---

### Task 9: Render deterministic answers and verify optional generation

**Files:**
- Create: `backend/ai_knowledge/application/grounded_generation.py`
- Modify: `backend/ai_knowledge/application/answering.py`
- Modify: `backend/ai_knowledge/tests.py`

**Interfaces:**
- Consumes: `FinancialQueryPlanV2`, `ExecutionResult`,
  `VerifiedClaimLedger`.
- Produces: `GroundedAnswer`, `GroundedAnswerRenderer`,
  `GroundedGeneratorPort`, `GeneratedAnswerVerifier`.

- [ ] **Step 1: Add failing rendering and verifier tests**

Test deterministic Vietnamese output for lookup, comparison, aggregation,
clarification, insufficiency and review-required states.

For optional generation, use a fake generator that adds one unsupported number:

```python
generated = "Doanh thu là 100 tỷ đồng và lợi nhuận là 20 tỷ đồng."
```

With only the revenue claim in the ledger, assert the verifier rejects the
output rather than deleting evidence or accepting a partial numerical sentence.

- [ ] **Step 2: Run tests and confirm missing renderer**

Run:

```powershell
python backend\manage.py test ai_knowledge.tests.GroundedAnswerRendererTests --verbosity 2
```

Expected: FAIL.

- [ ] **Step 3: Implement template-first rendering**

Lookup, comparison and aggregation never call the generator. Every rendered
number is formatted from a claim value. Citations map claim IDs to
`EvidenceReceipt` entries with document, page, source line, table, row path,
column path and parser/executor versions.

- [ ] **Step 4: Implement optional generator boundary**

Define:

```python
class GroundedGeneratorPort(Protocol):
    def generate(self, *, query: str, claims: tuple[dict, ...], locale: str) -> str: ...
```

Call it only for `table_summary` and `multi_table_composition`. Extract every
numeric surface from the returned text and require it to map to an accepted
claim after locale-aware normalization. Require every factual sentence to cite
at least one allowed claim ID.

- [ ] **Step 5: Preserve V1 composer during migration**

Do not remove `FinancialNoteAnswerComposerV1`; mark V2 integration separately.
Run:

```powershell
python backend\manage.py test ai_knowledge.tests.GroundedAnswerRendererTests ai_knowledge.tests.FinancialNoteCellEvidenceTests --verbosity 2
```

Expected: PASS.

- [ ] **Step 6: Commit grounded presentation**

```powershell
git add -- backend/ai_knowledge/application/grounded_generation.py backend/ai_knowledge/application/answering.py backend/ai_knowledge/tests.py
git commit -m "feat: render evidence-bound financial answers"
```

---

### Task 10: Integrate V2 into AI Chat behind a feature flag

**Files:**
- Modify: `backend/ai_chat/application/ports.py`
- Modify: `backend/ai_chat/infrastructure/knowledge.py`
- Modify: `backend/ai_chat/application/executor.py`
- Modify: `backend/config/settings_chat.py`
- Modify: `backend/config/settings_chat_r2_e2e.py`
- Modify: `backend/ai_chat/tests.py`

**Interfaces:**
- Consumes: all V2 planner, repository, candidate, executor, claim and renderer
  interfaces.
- Produces: `DjangoFinancialNoteKnowledgeRepositoryV2.answer` and feature flag
  `AI_KNOWLEDGE_TYPED_TABLE_QA_V2_ENABLED`.

- [ ] **Step 1: Add adapter tests before integration**

Test the adapter with fake typed tables for:

- full ANV matrix answer;
- fixed-assets clarification when measure is missing;
- HDB review-required dash;
- no table fallback;
- optional generator disabled;
- tenant/corpus/ticker isolation;
- 0 LLM calls for lookup/comparison/aggregation.

- [ ] **Step 2: Run tests and confirm missing V2 adapter**

Run:

```powershell
python backend\manage.py test ai_chat.tests.DocumentKnowledgeAdapterV2Tests --verbosity 2
```

Expected: FAIL.

- [ ] **Step 3: Implement a thin orchestration adapter**

The V2 `answer` flow is exactly:

```python
plan = planner.plan(text, context)
if plan.clarification_required:
    return renderer.render_clarification(plan)
tables = repository.iter_typed_tables(filters, limit=10)
candidates = candidate_builder.build(plan, tables)
execution = executor.execute(plan, candidates)
ledger = VerifiedClaimLedger.from_execution(execution)
return renderer.render(text, plan, execution, ledger, locale=auth.locale)
```

Keep Django queries and settings inside the infrastructure adapter. Domain
modules cannot import Django.

- [ ] **Step 4: Add feature-flag selection**

Default production setting remains `False`. Local E2E setting enables it.
When disabled, the existing V1 adapter remains available until V2 parity is
verified. Do not silently fall back from a V2 ambiguous result to a V1 full
answer.

- [ ] **Step 5: Map typed states to API answers**

Return exact `Answer` state, claims and evidence receipts. `clarify` and
`review_required` remain distinguishable in persisted turn detail and SSE.

- [ ] **Step 6: Run chat and knowledge regressions**

Run:

```powershell
python backend\manage.py test ai_chat.tests.DocumentKnowledgeAdapterV2Tests ai_chat.tests.DeterministicExecutorTests ai_chat.tests.ChatV2ApiTests --verbosity 2
python backend\manage.py test ai_chat ai_knowledge --keepdb --verbosity 1
```

Expected: all tests PASS.

- [ ] **Step 7: Commit chat integration**

```powershell
git add -- backend/ai_chat/application/ports.py backend/ai_chat/infrastructure/knowledge.py backend/ai_chat/application/executor.py backend/config/settings_chat.py backend/config/settings_chat_r2_e2e.py backend/ai_chat/tests.py
git commit -m "feat: integrate typed table QA with AI chat"
```

---

### Task 11: Add stage-specific evaluation and expanded golden set

**Files:**
- Create: `backend/ai_knowledge/application/table_qa_evaluation.py`
- Create: `contracts/ai_knowledge/v2/vn100_table_qa_golden.v1.json`
- Modify: `backend/ai_knowledge/application/evaluation.py`
- Modify: `backend/ai_knowledge/tests.py`
- Modify: `scripts/run_r2_chat_e2e_20.py`

**Interfaces:**
- Consumes: retrieval traces, query plans, executions, claims and final answers.
- Produces: `TableQAEvaluationRecord`, `summarize_table_qa`,
  machine-readable and Markdown evaluation reports.

- [ ] **Step 1: Add failing metric tests**

Test separate calculation of:

- document/table Recall@K;
- row, column, measure and exact-cell accuracy;
- unit/period/scope accuracy;
- operation accuracy;
- claim/citation correctness;
- clarification precision/recall;
- abstention precision;
- false-positive answer rate;
- human acceptance;
- latency and model calls.

Use a four-record fixture whose expected exact-cell accuracy is `0.5` and
false-positive answer rate is `0.25`.

- [ ] **Step 2: Run tests and confirm missing metrics**

Run:

```powershell
python backend\manage.py test ai_knowledge.tests.TableQAEvaluationTests --verbosity 2
```

Expected: FAIL.

- [ ] **Step 3: Implement immutable evaluation records**

Every record includes query ID, ticker, sector, table archetype, operation,
difficulty, expected IDs/operation, observed trace, answer state, human
judgment, latency and model-call counters.

- [ ] **Step 4: Build the first V2 golden set**

Include:

- the current 20 fresh E2E questions;
- minimized fixtures for each former failure;
- at least five cases per table archetype listed in the design;
- explicit expected clarification for genuinely underspecified questions;
- source document/table/cell IDs where answerable.

The file must pass JSON Schema-style structural validation and contain no
question without an expected outcome.

- [ ] **Step 5: Extend the E2E reporter**

Add V2 fields to JSON and Markdown:

```text
operation, answer_shape, selected tables, row/column matches,
execution trace, claim IDs, citation validation, state-level timings,
LLM/embedding/reranker calls
```

- [ ] **Step 6: Run evaluation tests**

Run:

```powershell
python backend\manage.py test ai_knowledge.tests.TableQAEvaluationTests --verbosity 2
python scripts\run_r2_chat_e2e_20.py --help
```

Expected: tests PASS and runner documents the new V2 flags.

- [ ] **Step 7: Commit evaluation framework**

```powershell
git add -- backend/ai_knowledge/application/table_qa_evaluation.py backend/ai_knowledge/application/evaluation.py backend/ai_knowledge/tests.py contracts/ai_knowledge/v2/vn100_table_qa_golden.v1.json scripts/run_r2_chat_e2e_20.py
git commit -m "test: add typed table QA evaluation gates"
```

---

### Task 12: Rebuild the local V2 corpus and run full acceptance

**Files:**
- Create: `scripts/build_r2_typed_table_release.ps1`
- Create: `scripts/validate_r2_typed_table_release.py`
- Modify: `docs/AI_TOOLS/refactor/R2_LOCAL_KNOWLEDGE_RUNBOOK.md`
- Modify: `docs/AI_TOOLS/refactor/R2_PREDEPLOY_READINESS_20260723.md`
- Generated, not committed: `output/ai_knowledge_release/r2_typed_table_v2/*`
- Generated, not committed: `output/ai_chat_eval/r2_typed_table_v2/*`

**Interfaces:**
- Consumes: audited 293-document source manifest and all V2 code.
- Produces: portable local release bundle, validation report and E2E report;
  does not deploy.

- [ ] **Step 1: Write release validation tests first**

Add script-level tests or invoke pure validation helpers with a synthetic
bundle. Reject:

- source hash mismatch;
- mixed parser/schema versions;
- searchable table with validation issues;
- accepted claim without lineage;
- embedding index model/dimension mismatch when an index is included;
- missing benchmark or E2E report.

- [ ] **Step 2: Run validation tests and confirm failure**

Run:

```powershell
python backend\manage.py test ai_knowledge.tests.TypedTableReleaseValidationTests --verbosity 2
```

Expected: FAIL until validation helpers exist.

- [ ] **Step 3: Implement incremental local build**

The PowerShell script:

1. resolves absolute source, output and database paths;
2. verifies the source manifest contains 293 documents;
3. reuses raw document parsing for unchanged source hashes;
4. rebuilds V2 typed-table and structure-dependent retrieval artifacts;
5. optionally reuses embeddings only when source content, chunk text, model ID,
   revision and dimensions match;
6. writes counts, durations and peak resource observations;
7. never connects to or mutates the production database.

- [ ] **Step 4: Build the isolated V2 release candidate**

Run using the audited source and local E2E database documented in the runbook:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_r2_typed_table_release.ps1
```

Expected:

- 293 source documents validated;
- every table classified as searchable or unresolved;
- no ingestion crash;
- release manifest written with exact version and hash fields.

- [ ] **Step 5: Run component evaluation and E2E**

Run:

```powershell
python scripts\validate_r2_typed_table_release.py --release-dir output\ai_knowledge_release\r2_typed_table_v2
python scripts\run_r2_chat_e2e_20.py --typed-table-v2 --output-dir output\ai_chat_eval\r2_typed_table_v2
python backend\manage.py test ai_chat ai_knowledge --keepdb --verbosity 1
```

Expected invariants:

- 20/20 complete;
- 0 internal errors;
- 0 uncited published numeric claims;
- 0 code/reference cells published as values;
- 0 arithmetic answers without execution traces;
- all five previously accepted answers remain accepted unless a documented
  source correction changes the expected result.

- [ ] **Step 6: Conduct human review of unresolved and new full answers**

Review every newly published full answer and every remaining
`clarify`/`review_required`/`insufficient` case against the exact source table.
Record question, answer, selected row/column paths, source cell, unit, period,
scope and reviewer decision in the report. Any false positive blocks release.

- [ ] **Step 7: Update runbook and readiness status**

Document:

- local rebuild and validation commands;
- expected artifact paths;
- parser/schema/model identifiers;
- remaining known limitations;
- VPS import/validation steps;
- explicit statement that deployment has not occurred.

- [ ] **Step 8: Run final verification before completion**

Run:

```powershell
git diff --check
python backend\manage.py test ai_chat ai_knowledge --keepdb --verbosity 2
python scripts\validate_r2_typed_table_release.py --release-dir output\ai_knowledge_release\r2_typed_table_v2
```

Expected: no whitespace errors, all tests PASS, release validation PASS.

- [ ] **Step 9: Commit code and documentation, excluding generated output**

```powershell
git add -- scripts/build_r2_typed_table_release.ps1 scripts/validate_r2_typed_table_release.py docs/AI_TOOLS/refactor/R2_LOCAL_KNOWLEDGE_RUNBOOK.md docs/AI_TOOLS/refactor/R2_PREDEPLOY_READINESS_20260723.md backend/ai_knowledge/tests.py
git commit -m "build: prepare typed table QA release candidate"
```

- [ ] **Step 10: Stop before deployment**

Report:

- commits created;
- tests and E2E results;
- before/after stage metrics;
- human-review findings;
- release bundle path;
- unresolved blockers;
- exact next deployment-review action.

Do not push production data, invoke GitHub Actions or modify the VPS.

---

## Plan acceptance checklist

- Stage 1 is covered by Tasks 1–3.
- Stage 2 is covered by Task 4.
- Stage 3 is covered by Tasks 5–7.
- Stage 4 is covered by Tasks 8–10.
- Stage 5 is covered by Tasks 11–12.
- All approved operations have a named planner value, executor and test.
- V1 compatibility, isolated V2 materialization and local-first release are
  explicit.
- R3 compatibility is provided through typed verified claims without adding
  graph traversal to R2.
- Production deployment is explicitly excluded.
