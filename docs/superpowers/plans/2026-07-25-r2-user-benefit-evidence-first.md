# R2 User-Benefit Evidence-First Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Eliminate known wrong-cell publications, improve exact-cell recall, and deliver safe deterministic comparison, table summary, clarification, and citation UX for R2 financial-note questions.

**Architecture:** Keep the current typed-table pipeline and strengthen its boundaries: the planner emits explicit financial coordinates, the candidate builder matches those coordinates, the executor publishes only unique compatible targets, and the renderer explains verified or unresolved choices. Fresh-50 becomes a development regression set; a separate new suite measures unbiased behavior.

**Tech Stack:** Python 3.12, Django, PostgreSQL-backed local R2 repository, dataclasses/`StrEnum`, Django `SimpleTestCase` and `TestCase`, HTTP/SSE E2E runner.

## Global Constraints

- Zero wrong-cell publication has priority over answer rate.
- No LLM, query-time embedding, reranker, re-index, Graph RAG, or model change.
- Every numeric answer must retain source-cell evidence and execution trace.
- Dash is never normalized to zero.
- Fresh-50 is a development regression set, not a sealed holdout.
- Work locally on `main`; commit locally; do not push, mutate VPS, activate production flags, or deploy.

---

### Task 1: Freeze defect families as executable regression fixtures

**Files:**
- Create: `backend/ai_knowledge/tests_fresh50_regressions.py`
- Modify: `contracts/ai_knowledge/v2/vn100_table_qa_fresh50.v1.json`

**Interfaces:**
- Consumes: `FinancialQueryPlannerV2.plan`, `HierarchicalTableCandidateBuilder.build`, `FinancialTableExecutor.execute`.
- Produces: focused regression helpers and assertions for the adjudicated fresh-50 defect families.

- [ ] **Step 1: Write failing regression tests**

Add tests that construct typed tables from the exact audited coordinate shapes
and assert:

```python
self.assertEqual(result.status, ExecutionStatus.READY)
self.assertEqual(result.cells[0].row_path, ("Cộng",))
self.assertEqual(result.values[0].normalized_value, "704349494282")
```

Cover CII wrong subtotal, TCB wrong movement row, numeric-neighboring-dash,
opening-period inventory lookup, comparison, and table summary.

- [ ] **Step 2: Run the new module and verify RED**

Run:

```powershell
python backend\manage.py test ai_knowledge.tests_fresh50_regressions --settings=config.test_sqlite_settings --verbosity 2
```

Expected: failures reproduce wrong target, no eligible cells, dash poisoning,
comparison failure, and summary failure.

- [ ] **Step 3: Keep fixtures minimal and source-shaped**

Each fixture contains only the table metadata and coordinates required to
reproduce one defect. Do not copy answer outputs or mock the executor.

- [ ] **Step 4: Commit the red tests**

```powershell
git add -- backend/ai_knowledge/tests_fresh50_regressions.py contracts/ai_knowledge/v2/vn100_table_qa_fresh50.v1.json
git commit -m "test: freeze R2 fresh-50 defect families"
```

### Task 2: Correct typed planning for totals, movements, comparison, and summary

**Files:**
- Modify: `backend/ai_knowledge/application/query_planner_v2.py`
- Modify: `backend/ai_knowledge/tests_fresh50_regressions.py`
- Test: `backend/ai_knowledge/tests_table_execution.py`

**Interfaces:**
- Consumes: `FinancialQueryPlannerV2.plan(query, QueryPlanningContext)`.
- Produces: `FinancialQueryPlanV2` with required row/column constraints and correct `FinancialOperation`.

- [ ] **Step 1: Add planner-specific failing assertions**

Assert these plans:

```python
cii.operation == FinancialOperation.POINT_LOOKUP
tcb.operation == FinancialOperation.MATRIX_LOOKUP
comparison.operation == FinancialOperation.COMPARISON
summary.operation == FinancialOperation.TABLE_SUMMARY
```

Also assert semantic constraints for `total`, `movement=disposal`,
`position=opening/closing`, and `measure=accumulated_depreciation`.

- [ ] **Step 2: Run planner tests and verify RED**

Run the exact new planner test methods and confirm failures come from missing or
incorrect constraints.

- [ ] **Step 3: Implement minimal semantic catalogs**

Add bounded aliases for:

```python
total: ("tong", "tong cong", "cong", "total")
movement: ("thanh ly", "mua trong ky", "tang", "giam")
summary: ("tom tat bang", "trinh bay the nao", "gom nhung gi")
```

Change `Tổng <published table concept>` to point lookup with a total-row
constraint. Keep aggregation only for explicit calculation language.

- [ ] **Step 4: Run focused planner and existing typed-table tests**

Expected: new planner assertions pass and no existing planner test regresses.

- [ ] **Step 5: Commit**

```powershell
git add -- backend/ai_knowledge/application/query_planner_v2.py backend/ai_knowledge/tests_fresh50_regressions.py
git commit -m "fix: plan financial-note coordinates explicitly"
```

### Task 3: Make hierarchical candidate selection coordinate-first

**Files:**
- Modify: `backend/ai_knowledge/application/table_candidates.py`
- Modify: `backend/ai_knowledge/tests_table_candidates.py`
- Modify: `backend/ai_knowledge/tests_fresh50_regressions.py`

**Interfaces:**
- Consumes: `FinancialQueryPlanV2`, `tuple[TypedFinancialTable, ...]`.
- Produces: `HierarchicalCandidateResult` whose top candidates satisfy required semantic coordinates before generic query overlap.

- [ ] **Step 1: Add failing candidate tests**

Tests must show:

- total-row constraint rejects `Các khoản tương đương tiền`;
- full movement hierarchy outranks closing-balance rows;
- exact opening position remains eligible;
- English/Vietnamese inventory row aliases match without lowering hard period
  or measure constraints;
- duplicate parser representations collapse to one material coordinate.

- [ ] **Step 2: Verify RED**

Run:

```powershell
python backend\manage.py test ai_knowledge.tests_table_candidates ai_knowledge.tests_fresh50_regressions --settings=config.test_sqlite_settings --verbosity 2
```

- [ ] **Step 3: Implement coordinate matching**

Separate row-leaf, row-hierarchy, column, period, position, measure, and status
components. Required constraints filter candidates; generic `query_row`
contributes only a tie-break score. Add total/subtotal role matching without
changing the stored source coordinate.

- [ ] **Step 4: Verify focused tests GREEN**

Confirm top candidates have expected table IDs, row paths, column paths, and
values.

- [ ] **Step 5: Commit**

```powershell
git add -- backend/ai_knowledge/application/table_candidates.py backend/ai_knowledge/tests_table_candidates.py backend/ai_knowledge/tests_fresh50_regressions.py
git commit -m "fix: select typed cells by financial coordinates"
```

### Task 4: Enforce safe target uniqueness and isolate dash status

**Files:**
- Modify: `backend/ai_knowledge/application/table_execution.py`
- Modify: `backend/ai_knowledge/tests_table_execution.py`
- Modify: `backend/ai_knowledge/tests_fresh50_regressions.py`

**Interfaces:**
- Consumes: ordered `CellCandidate` values.
- Produces: one unique lookup target or typed fail-closed status; never a plausible wrong coordinate.

- [ ] **Step 1: Add failing executor tests**

Assert:

- a non-selected dash does not downgrade a selected numeric coordinate;
- materially different coordinates with equal scores clarify;
- duplicate representations of one coordinate do not clarify;
- requested total cannot resolve to a child row;
- movement lookup cannot resolve to a period balance.

- [ ] **Step 2: Verify RED**

Run the new methods and confirm the existing CII/TCB behavior fails them.

- [ ] **Step 3: Implement material-coordinate identity**

Deduplicate candidates by:

```text
table_id + row_path + column_path + period + position + measure + normalized value
```

Perform dash checks only on selected material coordinates. Return a structured
ambiguity reason containing conflicting dimensions for the renderer.

- [ ] **Step 4: Run executor, candidate, and fresh-50 regression modules**

Expected: CII/TCB and dash-neighbor cases pass; ambiguity safety stays green.

- [ ] **Step 5: Commit**

```powershell
git add -- backend/ai_knowledge/application/table_execution.py backend/ai_knowledge/tests_table_execution.py backend/ai_knowledge/tests_fresh50_regressions.py
git commit -m "fix: prevent unsafe typed-cell publication"
```

### Task 5: Correct comparison, aggregation, and deterministic table summary

**Files:**
- Modify: `backend/ai_knowledge/application/table_execution.py`
- Modify: `backend/ai_knowledge/application/verified_claims.py`
- Modify: `backend/ai_knowledge/tests_table_execution.py`
- Modify: `backend/ai_knowledge/tests_fresh50_regressions.py`

**Interfaces:**
- Produces: comparison with two source values plus one derived value; aggregation without subtotal duplication; bounded one-table summary.

- [ ] **Step 1: Add failing reasoning-operation tests**

Assert:

```python
len(comparison.cells) == 2
comparison.values[-1].derived is True
comparison.trace.steps[0].operator == "difference"
```

Add aggregation fixtures containing a total and its child rows, and a summary
fixture containing numeric, dash, reference, and duplicate cells.

- [ ] **Step 2: Verify RED**

Confirm comparison cannot currently bind both periods, aggregation double-count
risk is detected, and summary does not lock one table.

- [ ] **Step 3: Implement bounded reasoning pools**

Comparison groups by the same material target across opening/closing. Aggregation
prefers an explicit published total; otherwise sums only compatible leaf cells.
Summary locks the highest unambiguous table identity and publishes at most the
configured deterministic cell budget.

- [ ] **Step 4: Verify claim lineage**

Assert all source and derived claims reference valid source cell IDs and one
execution trace.

- [ ] **Step 5: Commit**

```powershell
git add -- backend/ai_knowledge/application/table_execution.py backend/ai_knowledge/application/verified_claims.py backend/ai_knowledge/tests_table_execution.py backend/ai_knowledge/tests_fresh50_regressions.py
git commit -m "feat: execute safe comparison and table summary"
```

### Task 6: Make clarification and citations useful to investors

**Files:**
- Modify: `backend/ai_knowledge/application/grounded_generation.py`
- Modify: `backend/ai_chat/infrastructure/knowledge.py`
- Modify: `backend/ai_knowledge/tests_grounded_generation.py`
- Modify: `backend/ai_chat/tests_document_v2.py`

**Interfaces:**
- Consumes: execution status, conflicting candidate dimensions, and evidence metadata.
- Produces: actionable clarification text and display-ready citation metadata.

- [ ] **Step 1: Add failing UX tests**

Assert clarification contains concrete conflicting row/column/period choices,
and evidence metadata includes:

```python
{
    "table_title": "...",
    "row_path": [...],
    "column_path": [...],
    "period": "...",
    "verification_status": "verified"
}
```

Derived claims use `verification_status="calculated_from_verified_sources"`.

- [ ] **Step 2: Verify RED**

Run the focused renderer and adapter tests.

- [ ] **Step 3: Implement deterministic presentation**

Render `Đã xác minh`, `Được tính từ N số liệu đã xác minh`, `Cần kiểm tra`, and
`Không đủ dữ liệu` without exposing internal scores. Preserve existing machine
IDs and source references.

- [ ] **Step 4: Verify focused tests and frontend contract compatibility**

Run backend tests and the frontend type/build check that covers `aiChatV2.ts`.

- [ ] **Step 5: Commit**

```powershell
git add -- backend/ai_knowledge/application/grounded_generation.py backend/ai_chat/infrastructure/knowledge.py backend/ai_knowledge/tests_grounded_generation.py backend/ai_chat/tests_document_v2.py
git commit -m "feat: explain R2 evidence and ambiguity clearly"
```

### Task 7: Run development regression and fix only demonstrated root causes

**Files:**
- Modify as required by failing regression tests only.
- Update: `output/ai_chat_eval/r2_typed_table_v2_fresh50/` generated artifacts.

**Interfaces:**
- Consumes: fresh-50 catalog and local isolated R2 database.
- Produces: a new raw and source-adjudicated development regression report.

- [ ] **Step 1: Run focused and full backend regression**

```powershell
python backend\manage.py test ai_chat ai_knowledge --settings=config.test_sqlite_settings --verbosity 1
```

- [ ] **Step 2: Run fresh-50 once as a development regression**

Use the explicit R2 capability runner and preserve the generated report.

- [ ] **Step 3: Review every wrong-cell candidate first**

Any wrong-cell output blocks progression even if aggregate pass rate improves.
Apply systematic debugging and add a failing regression before each fix.

- [ ] **Step 4: Re-run focused tests after each fix**

Do not tune embeddings, corpus, or models in response to these development
cases.

- [ ] **Step 5: Commit demonstrated fixes**

Commit by defect family, not as one unrelated bulk change.

### Task 8: Create and run an unbiased post-fix E2E suite

**Files:**
- Create: `contracts/ai_knowledge/v2/vn100_table_qa_postfix_fresh.v1.json`
- Create: `backend/ai_knowledge/tests_postfix_e2e_catalog.py`
- Update generated reports under: `output/ai_chat_eval/r2_typed_table_v2_postfix/`

**Interfaces:**
- Produces: source-reviewed questions with no text overlap with fresh-20 or fresh-50.

- [ ] **Step 1: Source-review new cases before execution**

Cover new tickers or new table targets across point, matrix, comparison,
aggregation, summary, and dash safety. Store exact document/table/row/column
references.

- [ ] **Step 2: Validate catalog uniqueness and source completeness**

Run the catalog test and fix catalog defects before E2E.

- [ ] **Step 3: Run HTTP/SSE exactly once**

Preserve raw output before reviewing results.

- [ ] **Step 4: Adjudicate every mismatch**

Classify accepted safety behavior, product defect, source/metadata defect, or
golden correction with exact source references.

- [ ] **Step 5: Stop if any wrong-cell publication exists**

Do not call the candidate production-ready while a wrong-cell case remains.

### Task 9: Verify, document readiness, and stop before delivery actions

**Files:**
- Modify: `docs/AI_TOOLS/refactor/R2_PREDEPLOY_READINESS_20260723.md`

**Interfaces:**
- Produces: evidence-backed local readiness decision.

- [ ] **Step 1: Run fresh full verification**

Run all `ai_chat + ai_knowledge` tests, `git diff --check`, report invariant
checks, and relevant frontend validation.

- [ ] **Step 2: Update readiness**

Record exact test counts, E2E counts, wrong-cell count, state distribution,
latency, model calls, adjudication status, and remaining blockers.

- [ ] **Step 3: Confirm operational invariants**

Assert:

```text
deployment_executed=false
production_database_modified=false
pending_review=0
cleanup_completed=true
```

- [ ] **Step 4: Commit locally**

```powershell
git add -- docs/AI_TOOLS/refactor/R2_PREDEPLOY_READINESS_20260723.md
git commit -m "docs: record R2 evidence-first verification"
```

- [ ] **Step 5: Stop**

Do not push, create a PR, mutate VPS, enable production flags, or deploy.
