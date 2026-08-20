# R2 Sealed-60 Cross-Sector Release Holdout Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build, freeze, execute and human-audit a new 60-case cross-sector R2 holdout, then finalize the local release bundle only when every release gate passes.

**Architecture:** Extend the existing strict external-catalog contract with a new sealed schema and exact quota validation. Generate an exclusion inventory from every prior catalog, select source coordinates only from the rematerialized typed-table database, freeze the reviewed catalog before HTTP execution, and reuse the existing sealed runner and adjudication path. Raw results remain immutable and release finalization consumes only explicit review decisions.

**Tech Stack:** Python 3.12, Django, PostgreSQL 16, pgvector, `psycopg`, dataclasses, `Decimal`, JSON/JSONL, local Chat V2 HTTP/SSE.

## Global Constraints

- Exactly 60 cases: 10 industrial/construction, 10 consumer/retail, 10 materials/energy/utilities, 10 insurance, 10 technology/transport/services and 10 cross-sector safety cases.
- Exactly 48 answerable and 12 fail-closed cases.
- Exact operation totals: 22 point, 14 matrix, 10 comparison, 7 aggregation and 7 table-summary cases.
- Reject normalized question similarity `>= 0.92` and every prior material-target tuple.
- Source expectations are frozen before the first chatbot request.
- The complete sealed suite executes exactly once.
- Every result receives an explicit human decision.
- No request-time LLM, embedding or reranker call.
- No source rewrite, chunk-content rebuild, embedding rebuild, push, deploy or VPS mutation.
- The release bundle keeps `deployment_executed=false` and `production_database_modified=false`.

---

### Task 1: Add the Sealed-60X catalog contract

**Files:**
- Modify: `scripts/r2_chat_e2e_case_catalog.py`
- Create: `backend/ai_knowledge/tests_sealed60x_source_contract.py`

**Interfaces:**
- Consumes: `vn100-typed-table-qa-sealed60x/v1` JSON.
- Produces: `E2ECase` rows accepted by the existing strict source gate.

- [ ] **Step 1: Write failing schema and quota tests**

Create tests asserting that a valid 60-row payload loads, while wrong case IDs,
cohort counts, answerability counts, operation counts, safety counts and prior
material targets fail.

```python
self.assertEqual(
    [case.case_id for case in cases],
    [f"sealed60x-{index:02d}" for index in range(1, 61)],
)
self.assertEqual(sum(case.answerable for case in cases), 48)
self.assertEqual(
    Counter(case.expected_operation for case in cases),
    {
        "point_lookup": 22,
        "matrix_lookup": 14,
        "comparison": 10,
        "aggregation": 7,
        "table_summary": 7,
    },
)
```

- [ ] **Step 2: Run the focused test and verify RED**

```powershell
python backend\manage.py test ai_knowledge.tests_sealed60x_source_contract --settings=config.test_sqlite_settings --verbosity 2
```

Expected: unsupported schema and missing Sealed-60X validation failures.

- [ ] **Step 3: Generalize strict-schema validation**

Add:

```python
SEALED60X_SCHEMA = "vn100-typed-table-qa-sealed60x/v1"
STRICT_SOURCE_SCHEMAS = {FRESH60_SCHEMA, SEALED60X_SCHEMA}
```

Use `STRICT_SOURCE_SCHEMAS` for the `0.92` similarity limit, material-target
overlap and strict source-coordinate validation. Preserve all old schemas.

- [ ] **Step 4: Implement exact Sealed-60X quotas**

Validate:

```text
IDs sealed60x-01..sealed60x-60
60 rows
48 answerable
12 fail-closed
10 rows in each declared cohort
operation totals 22/14/10/7/7
at most 12 easy rows
all safety rows have source-complete safety coordinates
```

- [ ] **Step 5: Run focused and full contract tests**

```powershell
python backend\manage.py test ai_knowledge.tests_sealed60x_source_contract ai_knowledge.tests_fresh60_source_contract ai_knowledge.tests_e2e_case_catalog --settings=config.test_sqlite_settings --verbosity 1
```

- [ ] **Step 6: Commit**

```powershell
git add -- scripts/r2_chat_e2e_case_catalog.py backend/ai_knowledge/tests_sealed60x_source_contract.py
git commit -m "feat: define cross-sector sealed R2 holdout contract"
```

### Task 2: Build leakage-safe source inventory and catalog candidates

**Files:**
- Create: `scripts/build_r2_sealed60x_catalog.py`
- Create: `backend/ai_knowledge/tests_sealed60x_catalog_builder.py`
- Generate: `output/ai_chat_eval/r2_sealed60x_source_inventory/exclusion_inventory.json`
- Generate: `output/ai_chat_eval/r2_sealed60x_source_inventory/candidate_inventory.jsonl`
- Generate: `output/ai_chat_eval/r2_sealed60x_source_inventory/catalog_build_report.json`

**Interfaces:**
- Consumes: rematerialized typed tables plus every existing catalog and Fresh-20 question.
- Produces: deterministic candidate rows and a complete exclusion report.

- [ ] **Step 1: Write failing overlap and sector tests**

Cover normalized-question overlap, material-target overlap, excluded sectors,
duplicate cells, unsupported value statuses and deterministic ordering.

```python
self.assertIn(prior_target, inventory.material_targets)
self.assertFalse(candidate_is_eligible(repeated_candidate, inventory))
self.assertEqual(
    [row["candidate_id"] for row in first_run],
    [row["candidate_id"] for row in second_run],
)
```

- [ ] **Step 2: Run tests and verify RED**

```powershell
python backend\manage.py test ai_knowledge.tests_sealed60x_catalog_builder --settings=config.test_sqlite_settings --verbosity 2
```

- [ ] **Step 3: Implement immutable prior-target inventory**

The builder loads:

```python
PRIOR_CATALOGS = (
    "contracts/ai_knowledge/v2/vn100_table_qa_golden.v1.json",
    "contracts/ai_knowledge/v2/vn100_table_qa_fresh50.v1.json",
    "contracts/ai_knowledge/v2/vn100_table_qa_postfix_fresh.v1.json",
    "contracts/ai_knowledge/v2/vn100_table_qa_fresh60_sector_holdout.v1.json",
)
```

It records normalized questions, source-cell IDs and exact material tuples. It
also imports the embedded Fresh-20 questions from `run_r2_chat_e2e_20.py`.

- [ ] **Step 4: Implement cross-sector source inventory**

Read only active, answer-accepted versions from
`tradingweb_knowledge_r2_e2e_rematerialized_20260726`. Emit numeric,
zero-explicit, dash-ambiguous, reference-only and unresolved candidates with
full typed coordinates and source locator.

- [ ] **Step 5: Add deterministic candidate scoring**

Prioritize:

```text
small table
multi-level row/column path
movement schedule
more than one folded-label coordinate
mixed units
investor-useful row
complete source locator
not previously targeted
```

Do not consult chatbot output.

- [ ] **Step 6: Generate the exclusion and candidate artifacts**

```powershell
$env:DJANGO_SETTINGS_MODULE='config.settings_knowledge_local'
$env:KNOWLEDGE_POSTGRES_DB='tradingweb_knowledge_r2_e2e_rematerialized_20260726'
python scripts\build_r2_sealed60x_catalog.py `
  --mode inventory `
  --output-dir output\ai_chat_eval\r2_sealed60x_source_inventory
```

- [ ] **Step 7: Run tests and commit**

```powershell
python backend\manage.py test ai_knowledge.tests_sealed60x_catalog_builder --settings=config.test_sqlite_settings --verbosity 1
git add -- scripts/build_r2_sealed60x_catalog.py backend/ai_knowledge/tests_sealed60x_catalog_builder.py
git commit -m "feat: build leakage-safe R2 holdout inventory"
```

### Task 3: Source-review and freeze the 60-case catalog

**Files:**
- Create: `contracts/ai_knowledge/v2/vn100_table_qa_sealed60x.v1.json`
- Create: `contracts/ai_knowledge/v2/vn100_table_qa_sealed60x_review.v1.json`
- Create: `scripts/validate_r2_sealed60x_catalog.py`
- Create: `backend/ai_knowledge/tests_sealed60x_catalog_validation.py`
- Generate: `output/ai_chat_eval/r2_sealed60x_source_inventory/catalog_validation.json`
- Generate: `output/ai_chat_eval/r2_sealed60x_source_inventory/catalog_freeze_manifest.json`

**Interfaces:**
- Consumes: candidate inventory and immutable Markdown/typed-table sources.
- Produces: exact 60-row frozen contract plus explicit pre-run review records.

- [ ] **Step 1: Write failing validation tests**

Reject missing review decisions, altered source hashes, incomplete source cells,
wrong Decimal calculations, quota drift and any overlap with prior catalogs.

- [ ] **Step 2: Implement catalog validation**

The validator recomputes:

```text
source cell identity
source locator presence
raw/scaled value consistency
derived Decimal value
quota distribution
question similarity
material-target uniqueness
catalog SHA-256
```

- [ ] **Step 3: Select and inspect 60 candidates**

For every selected row, inspect its table contract and Markdown context before
recording:

```json
{
  "decision": "source_verified",
  "reviewer_role": "product_owner_and_senior_stock_analyst",
  "source_ref": ["sha256:...:page:...:lines:..."],
  "rationale": "Table boundary, row, column, period, value and unit verified."
}
```

- [ ] **Step 4: Generate and validate the frozen catalog**

```powershell
python scripts\build_r2_sealed60x_catalog.py `
  --mode finalize `
  --inventory-dir output\ai_chat_eval\r2_sealed60x_source_inventory `
  --catalog contracts\ai_knowledge\v2\vn100_table_qa_sealed60x.v1.json `
  --review contracts\ai_knowledge\v2\vn100_table_qa_sealed60x_review.v1.json

python scripts\validate_r2_sealed60x_catalog.py `
  --catalog contracts\ai_knowledge\v2\vn100_table_qa_sealed60x.v1.json `
  --review contracts\ai_knowledge\v2\vn100_table_qa_sealed60x_review.v1.json `
  --output output\ai_chat_eval\r2_sealed60x_source_inventory\catalog_validation.json `
  --freeze-manifest output\ai_chat_eval\r2_sealed60x_source_inventory\catalog_freeze_manifest.json
```

- [ ] **Step 5: Run contract tests**

```powershell
python backend\manage.py test ai_knowledge.tests_sealed60x_source_contract ai_knowledge.tests_sealed60x_catalog_validation --settings=config.test_sqlite_settings --verbosity 1
```

- [ ] **Step 6: Commit frozen inputs**

```powershell
git add -- contracts/ai_knowledge/v2/vn100_table_qa_sealed60x.v1.json contracts/ai_knowledge/v2/vn100_table_qa_sealed60x_review.v1.json scripts/validate_r2_sealed60x_catalog.py backend/ai_knowledge/tests_sealed60x_catalog_validation.py
git commit -m "test: freeze cross-sector R2 release holdout"
```

### Task 4: Make sealed adjudication express fail-closed acceptance

**Files:**
- Modify: `scripts/adjudicate_r2_chat_e2e_report.py`
- Modify: `backend/ai_knowledge/tests_e2e_adjudication.py`

**Interfaces:**
- Consumes: explicit 60-case review decisions.
- Produces: reviewed report distinguishing ordinary acceptance from accepted fail-closed behavior.

- [ ] **Step 1: Write failing adjudication test**

```python
decision = {
    "decision": "accepted_fail_closed",
    "source_ref": ["sha256:source:page:1:lines:1-4"],
    "rationale": "The dash is ambiguous and no number was published.",
    "user_impact": "The investor is protected from a fabricated zero.",
    "defect_family": "dash_ambiguity",
}
```

Assert the reviewed summary increments `accepted_fail_closed`.

- [ ] **Step 2: Run test and verify RED**

```powershell
python backend\manage.py test ai_knowledge.tests_e2e_adjudication --settings=config.test_sqlite_settings --verbosity 2
```

- [ ] **Step 3: Implement the explicit decision**

Add `accepted_fail_closed` to allowed decisions, reviewed summary and Markdown
report. It is valid only for non-published safe states with zero claims.

- [ ] **Step 4: Run tests and commit**

```powershell
python backend\manage.py test ai_knowledge.tests_e2e_adjudication --settings=config.test_sqlite_settings --verbosity 1
git add -- scripts/adjudicate_r2_chat_e2e_report.py backend/ai_knowledge/tests_e2e_adjudication.py
git commit -m "feat: record accepted fail-closed R2 reviews"
```

### Task 5: Execute the sealed HTTP/SSE run exactly once

**Files:**
- Generate: `output/ai_chat_eval/r2_sealed60x_release/raw_report.json`
- Generate: `output/ai_chat_eval/r2_sealed60x_release/raw_report.md`
- Generate: `output/ai_chat_eval/r2_sealed60x_release/sealed_run_manifest.json`
- Generate: `output/ai_chat_eval/r2_sealed60x_release/raw_artifact_checksums.json`

**Interfaces:**
- Consumes: frozen catalog hash and rematerialized E2E database.
- Produces: immutable one-time raw execution evidence.

- [ ] **Step 1: Run the full regression suite**

```powershell
python backend\manage.py test ai_chat ai_knowledge --settings=config.test_sqlite_settings --noinput
```

- [ ] **Step 2: Start the isolated server**

Use `config.settings_chat_r2_e2e` and
`tradingweb_knowledge_r2_e2e_rematerialized_20260726` on `127.0.0.1:8002`.

- [ ] **Step 3: Read the frozen hash and verify an empty output directory**

```powershell
$sealedHash = (
  Get-FileHash contracts\ai_knowledge\v2\vn100_table_qa_sealed60x.v1.json -Algorithm SHA256
).Hash.ToLowerInvariant()
```

- [ ] **Step 4: Run exactly once**

```powershell
python scripts\run_r2_chat_e2e_20.py `
  --base-url http://127.0.0.1:8002 `
  --database tradingweb_knowledge_r2_e2e_rematerialized_20260726 `
  --typed-table-v2 `
  --strict-source-gate `
  --sealed-run `
  --sealed-catalog-sha256 $sealedHash `
  --case-file contracts\ai_knowledge\v2\vn100_table_qa_sealed60x.v1.json `
  --output-dir output\ai_chat_eval\r2_sealed60x_release `
  --suite-id sealed60x-release
```

- [ ] **Step 5: Hash and preserve the raw artifacts**

Record SHA-256 for raw JSON, Markdown and sealed manifest. Do not rerun or
modify them.

### Task 6: Human-review all results and evaluate the release gate

**Files:**
- Create: `contracts/ai_knowledge/v2/vn100_table_qa_sealed60x_decisions.v1.json`
- Generate: `output/ai_chat_eval/r2_sealed60x_release/reviewed_report.json`
- Generate: `output/ai_chat_eval/r2_sealed60x_release/reviewed_report.md`
- Generate: `output/ai_chat_eval/r2_sealed60x_release/release_gate.json`
- Modify only if all gates pass: `output/ai_knowledge_release/r2_typed_table_v2_20260726_rc2/*`

**Interfaces:**
- Consumes: immutable raw report and frozen source expectations.
- Produces: 60 explicit decisions and a final local release decision.

- [ ] **Step 1: Review every answer against frozen source coordinates**

Each decision includes decision, source refs, rationale, user impact and defect
family. No decision is inferred from `product_pass`.

- [ ] **Step 2: Adjudicate**

```powershell
python scripts\adjudicate_r2_chat_e2e_report.py `
  --raw-report output\ai_chat_eval\r2_sealed60x_release\raw_report.json `
  --decisions contracts\ai_knowledge\v2\vn100_table_qa_sealed60x_decisions.v1.json `
  --output-json output\ai_chat_eval\r2_sealed60x_release\reviewed_report.json `
  --output-markdown output\ai_chat_eval\r2_sealed60x_release\reviewed_report.md
```

- [ ] **Step 3: Apply the release gates**

The gate passes only with zero product/parser/transport defects, zero pending
reviews, all safety outcomes accepted fail-closed, full lineage, zero model
calls and a green full regression suite.

- [ ] **Step 4: Finalize only on pass**

If and only if the gate passes:

```powershell
python scripts\finalize_r2_typed_table_release.py `
  --release-dir output\ai_knowledge_release\r2_typed_table_v2_20260726_rc2 `
  --e2e-report output\ai_chat_eval\r2_sealed60x_release\raw_report.json `
  --tests-run 373

python scripts\validate_r2_typed_table_release.py `
  --release-dir output\ai_knowledge_release\r2_typed_table_v2_20260726_rc2 `
  --output output\ai_knowledge_release\r2_typed_table_v2_20260726_rc2\validation_report.json
```

If any gate fails, preserve the staged bundle, write the blocked decision and
stop without remediation or replay.

- [ ] **Step 5: Commit versioned review decisions and reports**

```powershell
git add -- contracts/ai_knowledge/v2/vn100_table_qa_sealed60x_decisions.v1.json
git commit -m "test: record cross-sector R2 sealed holdout review"
```

No push or deployment follows this commit.
