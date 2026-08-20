# R2 Architectural Remediation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace score-led financial-note QA with a typed operand and coordinate-resolution pipeline that eliminates known wrong-cell, multi-cell, answerability, policy-mapping, and lineage defects.

**Architecture:** The planner produces operation-specific operand specifications. A coordinate resolver applies hard eligibility before ranking and returns resolved operands or typed failure details. The executor consumes only resolved operands; verified claims and rendering remain downstream, while application errors preserve their actual category.

**Tech Stack:** Python 3, Django, dataclasses, `Decimal`, Django `SimpleTestCase`/`TestCase`, existing typed financial-table contracts, existing local E2E runner.

## Global Constraints

- Local development only; no push, VPS mutation, feature activation, or deployment.
- No company, question, or Fresh-60 case-specific production exceptions.
- Request-time LLM, embedding, and reranker calls remain zero.
- A dash, blank, or reference-only cell is never converted to zero.
- Score differences never override failed hard constraints.
- Fresh-60 decisions and expected source coordinates remain immutable.
- Temporary compatibility adapters must be removed before completion.

---

### Task 1: Typed operand and coordinate contracts

**Files:**
- Create: `backend/ai_knowledge/application/financial_coordinates.py`
- Modify: `backend/ai_knowledge/application/typed_query.py`
- Modify: `backend/ai_knowledge/application/typed_tables.py`
- Test: `backend/ai_knowledge/tests_financial_coordinates.py`

**Interfaces:**
- Produces: `FinancialOperandSpec`, `CoordinateIdentity`,
  `ResolvedCoordinate`, `ResolutionStatus`, `CoordinateResolution`.
- `FinancialQueryPlanV2.operands` is a tuple of typed operand specifications.
- Existing scalar plan properties remain readable during the migration but are
  derived into a single operand at the planner boundary.

- [ ] **Step 1: Write failing contract tests**

```python
def test_coordinate_identity_includes_every_material_dimension(self):
    identity = CoordinateIdentity.from_table_cell(table, cell)
    self.assertEqual(identity.position, "closing")
    self.assertEqual(identity.row_path, ("Cộng",))
    self.assertNotEqual(identity, replace(identity, position="opening"))

def test_multi_cell_plan_serializes_every_operand(self):
    plan = make_plan(operands=(opening_operand, closing_operand))
    restored = FinancialQueryPlanV2.from_dict(plan.as_dict())
    self.assertEqual(restored.operands, (opening_operand, closing_operand))
```

- [ ] **Step 2: Run tests and verify missing contracts fail**

Run:

```powershell
python backend/manage.py test ai_knowledge.tests_financial_coordinates -v 2
```

Expected: import failure for `financial_coordinates` or missing `operands`.

- [ ] **Step 3: Implement immutable contracts and serialization**

```python
@dataclass(frozen=True)
class FinancialOperandSpec:
    operand_id: str
    table_families: tuple[str, ...]
    table_title_terms: tuple[str, ...]
    row_dimensions: tuple[QueryConstraint, ...]
    column_dimensions: tuple[QueryConstraint, ...]
    measure: str = ""
    position: str = ""
    periods: tuple[str, ...] = ()

@dataclass(frozen=True)
class CoordinateIdentity:
    document_version_id: str
    table_id: str
    row_path: tuple[str, ...]
    column_path: tuple[str, ...]
    period: str
    position: str
    measure: str
    unit: str
    value_status: str
```

Implement strict `as_dict`/`from_dict` methods and a single-operand projection
for plans created by existing callers.

- [ ] **Step 4: Run focused and typed-table tests**

Run:

```powershell
python backend/manage.py test ai_knowledge.tests_financial_coordinates ai_knowledge.tests_typed_tables -v 2
```

Expected: all pass.

- [ ] **Step 5: Commit**

```powershell
git add -- backend/ai_knowledge/application/financial_coordinates.py backend/ai_knowledge/application/typed_query.py backend/ai_knowledge/application/typed_tables.py backend/ai_knowledge/tests_financial_coordinates.py
git commit -m "feat: define typed financial coordinate contracts"
```

### Task 2: Hard-constraint coordinate resolver

**Files:**
- Create: `backend/ai_knowledge/application/coordinate_resolver.py`
- Modify: `backend/ai_knowledge/application/table_candidates.py`
- Test: `backend/ai_knowledge/tests_coordinate_resolver.py`
- Test: `backend/ai_knowledge/tests_fresh50_regressions.py`

**Interfaces:**
- Consumes: `FinancialOperandSpec`, typed tables, and coordinate identities.
- Produces: `CoordinateResolution` with one result per operand.
- `HierarchicalTableCandidateBuilder` remains temporarily as a compatibility
  adapter and delegates eligibility to the resolver.

- [ ] **Step 1: Write failing eligibility and ambiguity tests**

```python
def test_wrong_table_cannot_win_with_higher_generic_token_overlap(self):
    result = resolver.resolve(operand, (wrong_table, correct_table))
    self.assertEqual(result.resolved[0].coordinate.table_id, correct_table.table_id)

def test_total_operand_rejects_child_row(self):
    result = resolver.resolve(total_operand, (table_with_total_and_children,))
    self.assertEqual(result.resolved[0].cell.row_path, ("Cộng",))

def test_materially_distinct_coordinates_return_typed_ambiguity(self):
    result = resolver.resolve(operand, (two_compatible_tables,))
    self.assertEqual(result.status, ResolutionStatus.AMBIGUOUS)
    self.assertIn("table_id", result.conflicting_dimensions)
```

- [ ] **Step 2: Run tests and verify resolver is missing**

Run:

```powershell
python backend/manage.py test ai_knowledge.tests_coordinate_resolver -v 2
```

Expected: import failure for `coordinate_resolver`.

- [ ] **Step 3: Implement two-phase resolution**

Implement:

```python
class FinancialCoordinateResolver:
    def resolve(
        self,
        operands: tuple[FinancialOperandSpec, ...],
        tables: tuple[TypedFinancialTable, ...],
    ) -> CoordinateResolution:
        ...
```

Eligibility must validate ticker/document scope, table family/title, full row
path, full column path, measure, position, period, unit preference, and value
status. Ranking runs only on eligible coordinates. Deduplicate by
`CoordinateIdentity` before uniqueness checks.

- [ ] **Step 4: Adapt candidate builder without weakening its public tests**

Make `HierarchicalTableCandidateBuilder` use the same eligibility predicates.
Do not copy normalization or path-matching logic into both files.

- [ ] **Step 5: Run focused candidate and known-defect tests**

Run:

```powershell
python backend/manage.py test ai_knowledge.tests_coordinate_resolver ai_knowledge.tests_table_candidates ai_knowledge.tests_fresh50_regressions -v 2
```

Expected: all pass and no wrong-coordinate fixture publishes a child or
neighboring coordinate.

- [ ] **Step 6: Commit**

```powershell
git add -- backend/ai_knowledge/application/coordinate_resolver.py backend/ai_knowledge/application/table_candidates.py backend/ai_knowledge/tests_coordinate_resolver.py backend/ai_knowledge/tests_fresh50_regressions.py
git commit -m "feat: enforce hard financial coordinate resolution"
```

### Task 3: Operation-specific multi-cell execution

**Files:**
- Create: `backend/ai_knowledge/application/execution_requests.py`
- Modify: `backend/ai_knowledge/application/table_execution.py`
- Modify: `backend/ai_knowledge/application/query_planner_v2.py`
- Test: `backend/ai_knowledge/tests_table_execution.py`
- Test: `backend/ai_knowledge/tests_fresh60_regressions.py`

**Interfaces:**
- Consumes: `CoordinateResolution.resolved`.
- Produces: operation-specific execution requests with explicit operand IDs.
- Derived `ExecutionValue.source_cell_ids` contains every direct source.

- [ ] **Step 1: Add failing comparison and aggregation operand tests**

```python
def test_comparison_requires_and_preserves_both_named_operands(self):
    result = executor.execute_comparison(request_with_opening_and_closing)
    self.assertEqual(result.trace.input_cell_ids, (opening_id, closing_id))
    self.assertEqual(result.values[-1].source_cell_ids, (opening_id, closing_id))

def test_missing_aggregation_operand_never_falls_back_to_scalar(self):
    result = executor.execute(aggregation_request_with_missing_operand)
    self.assertEqual(result.status, ExecutionStatus.INSUFFICIENT_EVIDENCE)
    self.assertIn("missing operand", result.reason)
```

- [ ] **Step 2: Run tests and observe the scalar-collapse failures**

Run:

```powershell
python backend/manage.py test ai_knowledge.tests_table_execution ai_knowledge.tests_fresh60_regressions -v 2
```

Expected: new tests fail because the executor accepts a candidate collection
instead of resolved operand bindings.

- [ ] **Step 3: Implement execution request types and executor entry points**

```python
@dataclass(frozen=True)
class ResolvedExecutionRequest:
    operation: FinancialOperation
    operands: tuple[ResolvedOperand, ...]
    aggregation: str = ""
```

Lookup requires one operand, comparison at least two, aggregation the complete
planned set, and summary one locked table identity. Validate unit, scope,
measure, period, total-child duplication, and value status before calculation.

- [ ] **Step 4: Update planner to emit explicit operands**

Opening/closing comparison emits two operands. Named-row aggregation emits one
operand per requested row. Published totals remain one lookup operand.

- [ ] **Step 5: Run execution, planner, and regression tests**

Run:

```powershell
python backend/manage.py test ai_knowledge.tests_table_execution ai_knowledge.tests_fresh50_regressions ai_knowledge.tests_fresh60_regressions -v 2
```

Expected: all pass.

- [ ] **Step 6: Commit**

```powershell
git add -- backend/ai_knowledge/application/execution_requests.py backend/ai_knowledge/application/table_execution.py backend/ai_knowledge/application/query_planner_v2.py backend/ai_knowledge/tests_table_execution.py backend/ai_knowledge/tests_fresh60_regressions.py
git commit -m "feat: preserve financial execution operands"
```

### Task 4: Central VAS domain normalization

**Files:**
- Create: `backend/ai_knowledge/domain/financial_vocabulary.py`
- Create: `backend/ai_knowledge/tests_financial_vocabulary.py`
- Modify: `backend/ai_knowledge/application/query_planner_v2.py`
- Modify: `backend/ai_knowledge/application/table_candidates.py`
- Modify: `backend/ai_knowledge/application/canonical_table_parser.py`
- Modify: `backend/ai_knowledge/application/cell_evidence.py`

**Interfaces:**
- Produces: `fold_financial_text`, `concept_aliases`,
  `canonical_financial_concept`, `unit_multiplier`.
- Planner, resolver, parser, and evidence scaling consume the same registry.

- [ ] **Step 1: Write failing registry and unit tests**

```python
def test_ngan_vnd_and_nghin_vnd_have_same_multiplier(self):
    self.assertEqual(unit_multiplier("Ngàn VND"), Decimal("1000"))
    self.assertEqual(unit_multiplier("Nghìn VND"), Decimal("1000"))

def test_vas_aliases_map_to_domain_concepts_without_company_rules(self):
    self.assertEqual(canonical_financial_concept("Tổng cộng"), "total")
    self.assertEqual(canonical_financial_concept("Giá trị hao mòn lũy kế"), "accumulated_depreciation")
```

- [ ] **Step 2: Run tests and verify the registry is absent**

Run:

```powershell
python backend/manage.py test ai_knowledge.tests_financial_vocabulary -v 2
```

Expected: import failure for `financial_vocabulary`.

- [ ] **Step 3: Implement and adopt the registry**

Move shared folding, aliases, and monetary scale handling into the domain
module. Keep table-family inference and operation planning in the planner.
Delete duplicated aliases after callers use the registry.

- [ ] **Step 4: Run parser, planner, candidate, and evidence tests**

Run:

```powershell
python backend/manage.py test ai_knowledge.tests_financial_vocabulary ai_knowledge.tests_canonical_table_parser ai_knowledge.tests_cell_evidence ai_knowledge.tests_table_candidates ai_knowledge.tests_fresh50_regressions -v 2
```

Expected: all pass.

- [ ] **Step 5: Commit**

```powershell
git add -- backend/ai_knowledge/domain/financial_vocabulary.py backend/ai_knowledge/tests_financial_vocabulary.py backend/ai_knowledge/application/query_planner_v2.py backend/ai_knowledge/application/table_candidates.py backend/ai_knowledge/application/canonical_table_parser.py backend/ai_knowledge/application/cell_evidence.py
git commit -m "refactor: centralize VAS financial vocabulary"
```

### Task 5: Typed application failures and policy mapping

**Files:**
- Create: `backend/ai_chat/application/failures.py`
- Modify: `backend/ai_chat/application/service.py`
- Modify: `backend/ai_chat/infrastructure/knowledge.py`
- Modify: `backend/ai_chat/views.py`
- Test: `backend/ai_chat/tests_repository_states.py`
- Test: `backend/ai_chat/tests_document_v2.py`

**Interfaces:**
- Produces: typed application failure codes and retryability.
- Knowledge adapter returns ordinary answer states for ambiguity,
  insufficiency, and review.
- Service maps only real policy failures to `POLICY_BLOCKED`.

- [ ] **Step 1: Write failing error-mapping tests**

```python
def test_claim_without_evidence_is_verification_failure_not_policy_block(self):
    turn = service.run(auth, admitted_turn)
    self.assertEqual(turn.error_code, "INTERNAL_ERROR")
    self.assertEqual(turn.error_detail, "unverified_claims")

def test_repository_failure_maps_to_source_unavailable(self):
    turn = service.run(auth, admitted_turn)
    self.assertEqual(turn.error_code, "SOURCE_UNAVAILABLE")
    self.assertTrue(turn.retryable)
```

- [ ] **Step 2: Run tests and observe current `POLICY_BLOCKED` mapping**

Run:

```powershell
python backend/manage.py test ai_chat.tests_repository_states ai_chat.tests_document_v2 -v 2
```

Expected: new tests receive `POLICY_BLOCKED` or `INTERNAL_ERROR`.

- [ ] **Step 3: Implement typed failure mapping**

Define explicit failure classes/codes for invalid capability, insufficient
data, source unavailable, verification failure, and internal error. Preserve
the existing terminal persistence model and retryability fields.

- [ ] **Step 4: Run chat service, view, and document tests**

Run:

```powershell
python backend/manage.py test ai_chat.tests_repository_states ai_chat.tests_document_v2 ai_chat.tests -v 2
```

Expected: all pass and only genuine policy paths use `POLICY_BLOCKED`.

- [ ] **Step 5: Commit**

```powershell
git add -- backend/ai_chat/application/failures.py backend/ai_chat/application/service.py backend/ai_chat/infrastructure/knowledge.py backend/ai_chat/views.py backend/ai_chat/tests_repository_states.py backend/ai_chat/tests_document_v2.py
git commit -m "fix: preserve typed AI chat failure states"
```

### Task 6: Evidence lineage and architectural boundaries

**Files:**
- Modify: `backend/ai_knowledge/application/table_execution.py`
- Modify: `backend/ai_knowledge/application/verified_claims.py`
- Modify: `backend/ai_knowledge/application/grounded_generation.py`
- Create: `backend/ai_knowledge/tests_architecture.py`
- Test: `backend/ai_knowledge/tests_verified_claims.py`
- Test: `backend/ai_knowledge/tests_grounded_generation.py`

**Interfaces:**
- Evidence receipts expose `position` alongside period and paths.
- Architectural test rejects repository imports from executor, claim ledger,
  and renderer, and rejects renderer creation of numeric claims.

- [ ] **Step 1: Write failing position-lineage and boundary tests**

```python
def test_evidence_receipt_preserves_position(self):
    answer = renderer.render(query, plan, execution, ledger)
    self.assertEqual(answer.evidence[0]["metadata"]["position"], "closing")

def test_execution_layer_has_no_repository_dependency(self):
    self.assert_no_forbidden_imports(
        "ai_knowledge.application.table_execution",
        ("ai_knowledge.infrastructure",),
    )
```

- [ ] **Step 2: Run tests and verify missing position fails**

Run:

```powershell
python backend/manage.py test ai_knowledge.tests_architecture ai_knowledge.tests_verified_claims ai_knowledge.tests_grounded_generation -v 2
```

Expected: position assertion fails before production serialization changes.

- [ ] **Step 3: Propagate position through execution and evidence**

Add position to execution evidence and grounded receipt metadata. Ensure
derived claims retain all direct source IDs and cannot be rendered without a
verified trace.

- [ ] **Step 4: Run focused lineage and architecture tests**

Run:

```powershell
python backend/manage.py test ai_knowledge.tests_architecture ai_knowledge.tests_verified_claims ai_knowledge.tests_grounded_generation -v 2
```

Expected: all pass.

- [ ] **Step 5: Commit**

```powershell
git add -- backend/ai_knowledge/application/table_execution.py backend/ai_knowledge/application/verified_claims.py backend/ai_knowledge/application/grounded_generation.py backend/ai_knowledge/tests_architecture.py backend/ai_knowledge/tests_verified_claims.py backend/ai_knowledge/tests_grounded_generation.py
git commit -m "feat: complete financial evidence lineage"
```

### Task 7: Remove compatibility path and measure effectiveness

**Files:**
- Modify: `backend/ai_chat/infrastructure/knowledge.py`
- Delete or reduce: superseded V1 document-table selection modules only after
  `rg` proves no enabled runtime imports remain
- Modify: `docs/AI_TOOLS/refactor/R2_FRESH60_SECTOR_HOLDOUT_RESULTS_20260726.md`
- Create: `docs/AI_TOOLS/refactor/R2_ARCHITECTURAL_REMEDIATION_RESULTS_20260726.md`
- Create: `output/ai_chat_eval/r2_architectural_remediation/` local ignored artifacts

**Interfaces:**
- Enabled `document_explanation` uses the typed planner, resolver, executor,
  verified ledger, and renderer only.
- Effectiveness report compares before/after defect counts, strict pass,
  transport pass, latency, and request-time model calls.

- [ ] **Step 1: Prove runtime ownership and remove dead compatibility code**

Run:

```powershell
rg -n "FinancialNoteQueryPlannerV1|FinancialNoteCellSelectorV1|FinancialNoteAnswerComposerV1|DjangoFinancialNoteKnowledgeRepository\\b" backend
```

Remove only modules and imports with no enabled runtime or migration use.
Retain historical migrations and fixtures.

- [ ] **Step 2: Run the complete backend regression**

Run:

```powershell
python backend/manage.py test ai_chat ai_knowledge -v 2
```

Expected: zero failures.

- [ ] **Step 3: Run Fresh-60 as a development regression**

Use the existing local sealed runner in development-regression mode without
editing the frozen catalog or human decisions. Save raw and reviewed outputs
under `output/ai_chat_eval/r2_architectural_remediation/`.

- [ ] **Step 4: Produce the effectiveness report**

Report:

```text
transport pass before/after
strict product pass before/after
wrong coordinate before/after
incomplete multi-cell before/after
answerable unresolved before/after
policy blocked before/after
missing position before/after
dash safety regressions
median/p95/max latency before/after
LLM/embedding/reranker query-time calls
```

Do not call Fresh-60 a new holdout.

- [ ] **Step 5: Create and run a new unbiased E2E holdout**

Author questions after implementation, freeze their source coordinates before
running, execute through HTTP/SSE, perform explicit human review, and report
separately from Fresh-60.

- [ ] **Step 6: Commit code and tracked reports**

```powershell
git add -- backend docs/AI_TOOLS/refactor/R2_ARCHITECTURAL_REMEDIATION_RESULTS_20260726.md
git commit -m "refactor: complete R2 typed financial QA pipeline"
```

- [ ] **Step 7: Stop before external release actions**

Do not push, deploy, mutate VPS data, or enable the production feature.

