# R2 Fresh-60 Sector Holdout Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a strict source-coordinate evaluator, freeze 60 new sector-focused financial-note cases, run them once through local Chat V2 HTTP/SSE, and human-audit every result without tuning the product during the sealed run.

**Architecture:** Keep the existing external-catalog E2E runner, but put a strict source gate between observed claims/evidence and `product_pass`. A source inventory exporter makes audited typed cells reviewable; a frozen Fresh-60 catalog carries exact expected cells and derived values; the runner records the catalog hash and refuses to overwrite a sealed output directory.

**Tech Stack:** Python 3.12, Django, PostgreSQL 16, `psycopg`, dataclasses, `Decimal`, Django `SimpleTestCase`, local Chat V2 HTTP/SSE.

## Global Constraints

- Exactly 60 cases: 30 banking, 20 real estate and 10 securities.
- Exactly 48 answerable cases and 12 fail-closed cases.
- Fresh-60 is source-reviewed and SHA-256 frozen before the first HTTP request.
- The complete suite is run exactly once before human adjudication.
- A published wrong document/table/row/column/period/value/unit blocks readiness.
- Safety cases never publish a numeric claim and never normalize a dash to zero.
- No product fix, golden correction or query tuning is allowed between the sealed run and completion of human review.
- No request-time LLM, embedding or reranker calls.
- Local isolated PostgreSQL only; no VPS or production mutation, push, feature activation or deployment.

---

### Task 1: Define the strict Fresh-60 source contract

**Files:**
- Modify: `scripts/r2_chat_e2e_case_catalog.py`
- Modify: `backend/ai_knowledge/tests_e2e_case_catalog.py`
- Create: `backend/ai_knowledge/tests_fresh60_source_contract.py`

**Interfaces:**
- Consumes: JSON catalog rows already loaded by `load_case_catalog(path)`.
- Produces: `ExpectedSourceCell`, `ExpectedDerivedValue`, and strict validation failures returned by `validate_case_catalog`.

- [ ] **Step 1: Write failing contract tests**

Add fixtures with the Fresh-60 schema and assert:

```python
case = load_case_catalog(path)[0]
self.assertEqual(case.expected_cells[0].cell_id, "cell-ssb-other-assets")
self.assertEqual(case.expected_cells[0].normalized_value, "3119309000000")
self.assertEqual(case.expected_cells[0].unit, "VND")
self.assertEqual(case.expected_derived.operator, "difference")
```

Also assert validation rejects missing `cell_id`, `normalized_value`, `unit`,
`row_path`, `column_path`, `source_locator`, and missing derived source-cell
membership.

- [ ] **Step 2: Run the new tests and verify RED**

Run:

```powershell
python backend\manage.py test `
  ai_knowledge.tests_fresh60_source_contract `
  --settings=config.test_sqlite_settings --verbosity 2
```

Expected: failures because the Fresh-60 schema and strict dataclasses do not
exist.

- [ ] **Step 3: Add typed expectation dataclasses**

Implement these immutable interfaces in
`scripts/r2_chat_e2e_case_catalog.py`:

```python
@dataclass(frozen=True)
class ExpectedSourceCell:
    document_version_id: str
    table_id: str
    cell_id: str
    table_title: str
    row_path: tuple[str, ...]
    column_path: tuple[str, ...]
    period: str
    position: str
    raw_value: str
    normalized_value: str
    unit: str
    source_locator: str
    source_lines: tuple[int, ...]


@dataclass(frozen=True)
class ExpectedDerivedValue:
    operator: str
    normalized_value: str
    unit: str
    source_cell_ids: tuple[str, ...]
```

Extend `E2ECase` with:

```python
expected_cells: tuple[ExpectedSourceCell, ...]
accepted_material_coordinates: tuple[ExpectedSourceCell, ...]
expected_derived: ExpectedDerivedValue | None
expected_degradation: str
```

Retain compatibility for Fresh-50 and Postfix catalogs by returning empty
strict fields for their existing schemas. Add
`vn100-typed-table-qa-fresh60/v1` to `ALLOWED_SCHEMAS`.

- [ ] **Step 4: Implement strict catalog validation**

For Fresh-60 require:

```text
answerable => expected_cells is non-empty
safety => expected_cells is empty and unanswerable_reason is present
comparison/aggregation => expected_derived is present
derived source_cell_ids == expected source cell IDs
all source lines are positive integers
normalized values parse as Decimal
unit is non-empty
```

Do not infer omitted values or units.

- [ ] **Step 5: Run focused and existing catalog tests**

Run:

```powershell
python backend\manage.py test `
  ai_knowledge.tests_fresh60_source_contract `
  ai_knowledge.tests_e2e_case_catalog `
  ai_knowledge.tests_postfix_e2e_catalog `
  --settings=config.test_sqlite_settings --verbosity 1
```

Expected: all tests pass and old catalogs still load unchanged.

- [ ] **Step 6: Commit**

```powershell
git add -- scripts/r2_chat_e2e_case_catalog.py `
  backend/ai_knowledge/tests_e2e_case_catalog.py `
  backend/ai_knowledge/tests_fresh60_source_contract.py
git commit -m "feat: define strict R2 E2E source expectations"
```

### Task 2: Build the strict source-coordinate evaluator

**Files:**
- Create: `scripts/r2_e2e_strict_source_gate.py`
- Create: `backend/ai_knowledge/tests_e2e_strict_source_gate.py`

**Interfaces:**
- Consumes: `E2ECase`, answer claims, and evidence metadata from the Chat V2 terminal payload.
- Produces: `StrictSourceGateResult(passed, failure_reasons, observed_cells, observed_derived)`.

- [ ] **Step 1: Write the SSB false-pass regression**

Construct a case expecting:

```python
ExpectedSourceCell(
    document_version_id="sha256:ssb",
    table_id="other-assets-table",
    cell_id="other-assets-cell",
    table_title="11. Tài sản Có khác",
    row_path=("Tài sản Có khác",),
    column_path=("31.03.2026",),
    period="2026-03-31",
    position="closing",
    raw_value="3.119.309",
    normalized_value="3119309000000",
    unit="VND",
    source_locator="sha256:ssb:page:30:lines:14-16",
    source_lines=(16,),
)
```

Feed the evaluator an observed claim/evidence pair for:

```text
table=(a) Vốn góp của chủ sở hữu
row=Vốn góp của cổ đông
value=28450000
unit=%
```

Assert:

```python
self.assertFalse(result.passed)
self.assertEqual(
    set(result.failure_reasons),
    {"wrong_table", "wrong_row", "wrong_value", "wrong_unit"},
)
```

- [ ] **Step 2: Add tests for exact, duplicate and derived matches**

Cover:

- exact point lookup passes;
- undeclared duplicate table fails even with the same value;
- declared `accepted_material_coordinates` passes;
- comparison fails when one source cell is missing;
- comparison fails on the wrong operator or derived value;
- safety case fails when any claim is published;
- dash safety passes with the expected degradation and zero claims.

- [ ] **Step 3: Run tests and verify RED**

Run:

```powershell
python backend\manage.py test `
  ai_knowledge.tests_e2e_strict_source_gate `
  --settings=config.test_sqlite_settings --verbosity 2
```

Expected: import failure for `r2_e2e_strict_source_gate`.

- [ ] **Step 4: Implement material-coordinate extraction**

Create:

```python
@dataclass(frozen=True)
class ObservedSourceCell:
    document_version_id: str
    table_id: str
    cell_id: str
    table_title: str
    row_path: tuple[str, ...]
    column_path: tuple[str, ...]
    period: str
    value: str
    unit: str


@dataclass(frozen=True)
class StrictSourceGateResult:
    passed: bool
    failure_reasons: tuple[str, ...]
    observed_cells: tuple[ObservedSourceCell, ...]
    observed_derived: tuple[dict[str, object], ...]
```

Join claims to evidence metadata using `source_cell_ids` and `cell_id`.
Normalize text only with Unicode case-folding and whitespace collapse. Compare
financial values with `Decimal`. Units remain exact canonical strings.

- [ ] **Step 5: Implement dimension-specific failures**

Evaluate dimensions independently so SSB produces all four material reasons.
Use the declared accepted coordinates only when their `cell_id` and all
declared dimensions match.

- [ ] **Step 6: Verify GREEN and commit**

Run the focused tests, then:

```powershell
git add -- scripts/r2_e2e_strict_source_gate.py `
  backend/ai_knowledge/tests_e2e_strict_source_gate.py
git commit -m "feat: reject wrong-cell R2 E2E answers"
```

### Task 3: Integrate the strict gate and sealed-run guard

**Files:**
- Modify: `scripts/run_r2_chat_e2e_20.py`
- Modify: `backend/ai_knowledge/tests_e2e_case_catalog.py`
- Create: `backend/ai_knowledge/tests_e2e_sealed_runner.py`

**Interfaces:**
- Consumes: `--case-file`, `--strict-source-gate`, `--sealed-catalog-sha256`, and an empty `--output-dir`.
- Produces: immutable raw JSON/Markdown containing strict expected/observed coordinates and failure reasons.

- [ ] **Step 1: Write failing runner tests**

Assert:

```python
self.assertIn("wrong_table", result["failure_reasons"])
self.assertFalse(result["product_pass"])
self.assertEqual(result["strict_source_gate"]["passed"], False)
```

Also assert the runner rejects:

- a wrong catalog SHA-256;
- a non-empty sealed output directory;
- `--keep-data` in sealed mode;
- Fresh-60 without `--strict-source-gate`.

- [ ] **Step 2: Verify RED**

Run:

```powershell
python backend\manage.py test `
  ai_knowledge.tests_e2e_sealed_runner `
  --settings=config.test_sqlite_settings --verbosity 2
```

- [ ] **Step 3: Add strict runner arguments**

Add:

```text
--strict-source-gate
--sealed-catalog-sha256 $fresh60Hash
--sealed-run
```

In sealed mode, compute the catalog hash before network access, require an
empty/non-existent output directory, reject `--keep-data`, and write
`catalog_sha256` plus `sealed_run=true` into the report. Sealed mode always
writes deterministic artifact names `raw_report.json`, `raw_report.md`, and
`sealed_run_manifest.json`; it never chooses a new run-ID filename on retry.

- [ ] **Step 4: Evaluate before assigning product pass**

Pass the complete `answer["claims"]` and evidence metadata to
`evaluate_strict_source_gate`. Append strict failures to `failure_reasons`.
Persist:

```json
{
  "strict_source_gate": {
    "passed": false,
    "failure_reasons": ["wrong_table"],
    "expected_cells": [],
    "observed_cells": []
  }
}
```

Keep old runner behavior when strict mode is absent.

- [ ] **Step 5: Verify runner help and tests**

Run:

```powershell
python scripts\run_r2_chat_e2e_20.py --help
python backend\manage.py test `
  ai_knowledge.tests_e2e_sealed_runner `
  ai_knowledge.tests_e2e_case_catalog `
  --settings=config.test_sqlite_settings --verbosity 1
```

- [ ] **Step 6: Commit**

```powershell
git add -- scripts/run_r2_chat_e2e_20.py `
  backend/ai_knowledge/tests_e2e_case_catalog.py `
  backend/ai_knowledge/tests_e2e_sealed_runner.py
git commit -m "feat: enforce sealed strict-source E2E runs"
```

### Task 4: Export a reviewable sector source inventory

**Files:**
- Create: `scripts/export_r2_fresh60_source_inventory.py`
- Create: `backend/ai_knowledge/tests_fresh60_source_inventory.py`
- Generate: `output/ai_chat_eval/r2_fresh60_source_inventory/sector_cells.jsonl`

**Interfaces:**
- Consumes: active typed-table metadata from the isolated R2 PostgreSQL corpus.
- Produces: one JSONL row per numeric, dash or reference cell with complete source coordinates.

- [ ] **Step 1: Write pure flattening tests**

Use a minimal metadata fixture containing a bank mixed-unit table and assert the
exported rows preserve:

```text
ticker, sector, document_version_id, source_locator, table_id, cell_id,
table_title, row_path, column_path, period, position, raw_value,
normalized_value, value_status, unit, source_lines
```

Assert the adjacent `Triệu VND` and `%` cells remain separate.

- [ ] **Step 2: Verify RED**

Run:

```powershell
python backend\manage.py test `
  ai_knowledge.tests_fresh60_source_inventory `
  --settings=config.test_sqlite_settings --verbosity 2
```

- [ ] **Step 3: Implement exporter**

Use Django settings from the environment, stream active chunk metadata, and
flatten `typed_table_contract_v2`. Accept:

```text
--tenant-key public
--corpus-id vn100-r2-release-candidate-20260724-v1
--sectors bank,real_estate,securities
--output output/ai_chat_eval/r2_fresh60_source_inventory/sector_cells.jsonl
```

Sort rows by sector, ticker, document version, table ID and cell ID. The script
is read-only and prints counts by sector and value status.

- [ ] **Step 4: Run on the isolated local database**

```powershell
$env:DJANGO_SETTINGS_MODULE='config.settings_chat_r2_e2e'
$env:KNOWLEDGE_POSTGRES_DB='tradingweb_knowledge_r2_e2e_20260724'
python scripts\export_r2_fresh60_source_inventory.py `
  --tenant-key public `
  --corpus-id vn100-r2-release-candidate-20260724-v1 `
  --sectors bank,real_estate,securities `
  --output output\ai_chat_eval\r2_fresh60_source_inventory\sector_cells.jsonl
```

- [ ] **Step 5: Verify output and commit code only**

Do not commit generated inventory.

```powershell
git add -- scripts/export_r2_fresh60_source_inventory.py `
  backend/ai_knowledge/tests_fresh60_source_inventory.py
git commit -m "feat: export sector cells for R2 source review"
```

### Task 5: Author and freeze the Fresh-60 catalog

**Files:**
- Create: `contracts/ai_knowledge/v2/vn100_table_qa_fresh60_sector_holdout.v1.json`
- Create: `backend/ai_knowledge/tests_fresh60_e2e_catalog.py`
- Create: `output/ai_chat_eval/r2_fresh60_source_inventory/source_review_log.json`

**Interfaces:**
- Consumes: the sector inventory, normalized Markdown source, and all prior E2E catalogs.
- Produces: a validated 60-case catalog and a recorded SHA-256.

- [ ] **Step 1: Write the catalog quota test**

Assert:

```python
self.assertEqual(len(cases), 60)
self.assertEqual(sector_counts, {"bank": 30, "real_estate": 20, "securities": 10})
self.assertEqual(answerable_count, 48)
self.assertEqual(safety_count, 12)
self.assertEqual(
    operation_counts,
    {
        "point_lookup": 27,
        "matrix_lookup": 11,
        "comparison": 11,
        "aggregation": 5,
        "table_summary": 6,
    },
)
```

Also assert IDs are exactly `fresh60-01` through `fresh60-60`.

- [ ] **Step 2: Add independence tests**

Load Fresh-20, Fresh-50 and Postfix-20 questions. Reject normalized similarity
`>= 0.92`, ticker/period-only substitutions, and reused
`document/table/row/column/operation` tuples.

- [ ] **Step 3: Select and source-review all cases**

For each selected inventory row:

1. inspect its normalized Markdown source;
2. verify table boundaries, grouped headers, row hierarchy, sign and scale;
3. record exact raw and normalized values before any chatbot request;
4. record reviewer note and source locator;
5. use a different case for any unresolved answerable coordinate.

Use unresolved tables only for the 12 explicit safety cases.

- [ ] **Step 4: Complete the source review log**

Write one entry per case:

```json
{
  "case_id": "fresh60-01",
  "reviewed_before_run": true,
  "source_match": true,
  "review_note": "Grouped date header and amount column verified.",
  "source_locator": "sha256:...:page:...:lines:..."
}
```

The log must have 60 entries and zero pending reviews.

- [ ] **Step 5: Run catalog tests**

```powershell
python backend\manage.py test `
  ai_knowledge.tests_fresh60_e2e_catalog `
  ai_knowledge.tests_fresh60_source_contract `
  --settings=config.test_sqlite_settings --verbosity 1
```

- [ ] **Step 6: Freeze the checksum**

```powershell
$fresh60Hash=(Get-FileHash `
  'contracts\ai_knowledge\v2\vn100_table_qa_fresh60_sector_holdout.v1.json' `
  -Algorithm SHA256).Hash.ToLowerInvariant()
$fresh60Hash
```

Copy the exact 64-character value into the source review log. Do not modify the
catalog after this point.

- [ ] **Step 7: Commit catalog and test**

Generated source review output remains local.

```powershell
git add -- `
  contracts/ai_knowledge/v2/vn100_table_qa_fresh60_sector_holdout.v1.json `
  backend/ai_knowledge/tests_fresh60_e2e_catalog.py
git commit -m "test: freeze R2 Fresh-60 sector holdout"
```

### Task 6: Run all preflight checks without opening the holdout

**Files:**
- No product files modified.

**Interfaces:**
- Consumes: frozen catalog and current code.
- Produces: evidence that runner/evaluator/catalog are ready before HTTP execution.

- [ ] **Step 1: Run focused evaluator and catalog tests**

```powershell
python backend\manage.py test `
  ai_knowledge.tests_e2e_strict_source_gate `
  ai_knowledge.tests_e2e_sealed_runner `
  ai_knowledge.tests_fresh60_source_contract `
  ai_knowledge.tests_fresh60_source_inventory `
  ai_knowledge.tests_fresh60_e2e_catalog `
  --settings=config.test_sqlite_settings --verbosity 1
```

- [ ] **Step 2: Run the complete backend suite**

```powershell
python backend\manage.py test ai_chat ai_knowledge `
  --settings=config.test_sqlite_settings --verbosity 1
```

- [ ] **Step 3: Confirm operational preconditions**

Check:

```text
local R2 database exists
local server readiness endpoint is healthy
catalog SHA-256 equals the frozen hash
sealed output directory does not exist
deployment_executed=false
production_database_modified=false
```

- [ ] **Step 4: Stop on any preflight failure**

Fix only evaluator, runner, catalog-validation or source-review defects before
the sealed run. Any catalog change requires a new checksum and repeated
preflight.

### Task 7: Execute Fresh-60 exactly once

**Files:**
- Generate: `output/ai_chat_eval/r2_fresh60_sector_holdout/raw_report.json`
- Generate: `output/ai_chat_eval/r2_fresh60_sector_holdout/raw_report.md`
- Generate: `output/ai_chat_eval/r2_fresh60_sector_holdout/sealed_run_manifest.json`

**Interfaces:**
- Consumes: frozen catalog SHA-256 and local Chat V2.
- Produces: immutable raw HTTP/SSE result.

- [ ] **Step 1: Start or verify the isolated local server**

Use:

```powershell
$env:DJANGO_SETTINGS_MODULE='config.settings_chat_r2_e2e'
$env:KNOWLEDGE_POSTGRES_DB='tradingweb_knowledge_r2_e2e_20260724'
python backend\manage.py runserver 127.0.0.1:8001
```

Do not point the runner at a VPS URL.

- [ ] **Step 2: Recompute the frozen hash**

```powershell
$fresh60Hash=(Get-FileHash `
  'contracts\ai_knowledge\v2\vn100_table_qa_fresh60_sector_holdout.v1.json' `
  -Algorithm SHA256).Hash.ToLowerInvariant()
```

Compare it with the source review log.

- [ ] **Step 3: Run one sealed HTTP/SSE execution**

```powershell
python scripts\run_r2_chat_e2e_20.py `
  --base-url http://127.0.0.1:8001 `
  --typed-table-v2 `
  --strict-source-gate `
  --sealed-run `
  --sealed-catalog-sha256 $fresh60Hash `
  --case-file contracts\ai_knowledge\v2\vn100_table_qa_fresh60_sector_holdout.v1.json `
  --output-dir output\ai_chat_eval\r2_fresh60_sector_holdout
```

Do not rerun if product cases fail. A transport interruption remains part of
the sealed result unless no case request was admitted; that exceptional
condition must be documented before any retry.

- [ ] **Step 4: Make the raw artifact read-only by procedure**

Record its SHA-256 in a separate audit note. Human review reads the raw file and
writes new reviewed files; it never edits raw JSON or Markdown.

### Task 8: Human-audit all 60 answers

**Files:**
- Modify: `scripts/adjudicate_r2_chat_e2e_report.py`
- Modify: `backend/ai_knowledge/tests_e2e_adjudication.py`
- Generate: `output/ai_chat_eval/r2_fresh60_sector_holdout/review_decisions.json`
- Generate: `output/ai_chat_eval/r2_fresh60_sector_holdout/reviewed_report.json`
- Generate: `output/ai_chat_eval/r2_fresh60_sector_holdout/reviewed_report.md`

**Interfaces:**
- Consumes: immutable raw report and 60 explicit human decisions.
- Produces: completed review with zero pending cases and defect-family counts.

- [ ] **Step 1: Prevent automatic acceptance of strict published answers**

Write a failing test showing that a Fresh-60 published result without an
explicit reviewer decision remains pending even when strict gates pass. Safety
cases may also require explicit review because the user requested all 60 cases
to be human-audited.

- [ ] **Step 2: Implement `require_explicit_review`**

When the raw report has `sealed_run=true`, disable automatic acceptance.
Require exactly one decision for every case. Add
`transport_or_operational_defect` to `ALLOWED_DECISIONS` and cover it in the
adjudicator tests. Add required `--output-json` and `--output-markdown`
arguments so reviewed artifacts have deterministic names; preserve the old
`--output-dir` interface for non-sealed reports.

- [ ] **Step 3: Review every case against frozen source**

For each case, compare:

- question intent;
- table/row/column/period;
- value, sign, scale and unit;
- derived calculation;
- citation and trace;
- user-facing wording;
- latency and degradation.

Use decisions:

```text
accepted
product_defect
source_or_metadata_defect
golden_expectation_corrected
transport_or_operational_defect
```

Every decision includes source refs, rationale, user impact and defect family.

- [ ] **Step 4: Generate reviewed reports**

```powershell
python scripts\adjudicate_r2_chat_e2e_report.py `
  --raw-report output\ai_chat_eval\r2_fresh60_sector_holdout\raw_report.json `
  --decisions output\ai_chat_eval\r2_fresh60_sector_holdout\review_decisions.json `
  --output-json output\ai_chat_eval\r2_fresh60_sector_holdout\reviewed_report.json `
  --output-markdown output\ai_chat_eval\r2_fresh60_sector_holdout\reviewed_report.md
```

- [ ] **Step 5: Verify zero pending review**

Assert:

```text
reviewed total=60
pending_review=0
raw SHA-256 unchanged
cleanup_completed=true
deployment_executed=false
production_database_modified=false
```

- [ ] **Step 6: Commit adjudicator code only**

```powershell
git add -- scripts/adjudicate_r2_chat_e2e_report.py `
  backend/ai_knowledge/tests_e2e_adjudication.py
git commit -m "feat: require explicit review for sealed R2 runs"
```

### Task 9: Report product evidence and stop before remediation

**Files:**
- Create: `docs/AI_TOOLS/refactor/R2_FRESH60_SECTOR_HOLDOUT_RESULTS_20260726.md`

**Interfaces:**
- Consumes: raw and reviewed Fresh-60 reports.
- Produces: product-owner evidence, defect priorities and a go/no-go decision.

- [ ] **Step 1: Report every question and answer**

Include all 60 questions with:

```text
ticker, sector, question, complete answer, expected/observed state,
expected/observed coordinates, latency, strict gate, reviewer decision
```

- [ ] **Step 2: Summarize by user impact**

Report:

- transport and strict product pass counts;
- accepted/safety/product/source/transport decisions;
- wrong-cell, wrong-period, wrong-value and wrong-unit counts;
- answer-state and operation distributions;
- mean/median/p95/max latency;
- model calls;
- results by banking, real estate and securities.

- [ ] **Step 3: Create a prioritized remediation backlog**

For each defect family state:

```text
user harm
affected cases
root-cause hypothesis
component boundary
required regression
recommended priority
```

Do not implement these fixes during the sealed-run task.

- [ ] **Step 4: Verify and commit the results document**

Run:

```powershell
git diff --check
python backend\manage.py test ai_chat ai_knowledge `
  --settings=config.test_sqlite_settings --verbosity 1
```

Then:

```powershell
git add -- docs/AI_TOOLS/refactor/R2_FRESH60_SECTOR_HOLDOUT_RESULTS_20260726.md
git commit -m "docs: report R2 Fresh-60 sector holdout"
```

- [ ] **Step 5: Stop**

Do not remediate Fresh-60 failures, rerun the sealed suite, push, mutate VPS or
deploy. Report the measured boundary and request separate authorization for
the remediation phase.
