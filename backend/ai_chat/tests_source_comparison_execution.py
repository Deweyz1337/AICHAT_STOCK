from dataclasses import replace
from datetime import date
from types import SimpleNamespace

from django.test import SimpleTestCase

from ai_chat.application.source_comparison_execution import (
    execute_source_groups,
    group_source_tables,
)
from ai_chat.domain.contracts import (
    AnswerRequirements,
    Answer,
    AuthorizationContext,
    CandidateRoute,
    ExecutionPlan,
    ExecutionStep,
    Obligation,
    ProbeResult,
    TurnRequest,
)
from ai_chat.infrastructure.knowledge import DjangoFinancialNoteKnowledgeRepositoryV2
from ai_chat.application.service import ChatApplicationService
from ai_chat.tests_margin_source import parse
from ai_chat.infrastructure.canonical_retrieval import canonical_table_plan
from ai_knowledge.application.coordinate_resolver import FinancialCoordinateResolver
from ai_knowledge.application.grounded_generation import GroundedAnswer
from ai_knowledge.application.query_planner_v2 import FinancialQueryPlannerV2
from ai_knowledge.application.table_execution import ExecutionStatus, FinancialTableExecutor


class _TypedTableRepository:
    def __init__(self, tables):
        self.tables = tuple(tables)

    def search_typed_tables(self, query, filters, **kwargs):
        return self.tables


class _PartialDocumentProbe:
    corpus_id = "source-comparison-test"

    @staticmethod
    def probe_coverage_result(obligation, *, tenant_key="public"):
        return ProbeResult(
            "partial",
            "financial_document_partial_observation",
            discovery_attempted=True,
            candidates_found=1,
            corpus_snapshot="source-comparison-test",
        )


class _FallbackExecutor:
    _financial = None

    def __init__(self, fallback):
        self._document = _PartialDocumentProbe()
        self.fallback = fallback

    def execute(self, request, auth, *, execution_plan=None):
        return self.fallback


class SourceComparisonExecutionTests(SimpleTestCase):
    @staticmethod
    def plan():
        return canonical_table_plan(
            FinancialQueryPlannerV2(),
            "Giá trị ghi sổ cho vay ký quỹ SSI năm 2025 theo hai nguồn đã đối chiếu",
            ticker="SSI",
            locale="vi",
            requirements=AnswerRequirements(
                metric_keys=("margin_lending",),
                operation="source_arbitration",
                requested_period=date(2025, 12, 31),
                requested_scope="consolidated",
            ),
            periods=("2025-12-31",),
        )

    @staticmethod
    def table(version: str, table_id: str):
        return replace(
            parse(),
            document_version_id=version,
            table_id=table_id,
            source_locator=f"{version}:page:50:lines:1-4",
        )

    def test_existing_resolver_and_executor_run_once_per_document_group(self):
        first = self.table("sha256:" + "a" * 64, "document-a")
        second = self.table("sha256:" + "b" * 64, "document-b")
        selected = next(
            cell
            for cell in second.cells
            if "Cho vay hoạt động ký quỹ" in " ".join(cell.row_path)
            and "Giá trị ghi sổ" in " ".join(cell.column_path)
            and cell.period == "2025-12-31"
        )
        changed = replace(
            selected,
            raw_value="38616232016647",
            normalized_value="38616232016647",
            scaled_value="38616232016647",
        )
        second = replace(
            second,
            cells=tuple(changed if cell.cell_id == selected.cell_id else cell for cell in second.cells),
        )

        grouped, truncated = group_source_tables((first, second), max_groups=4)
        self.assertFalse(truncated)
        self.assertEqual(len(grouped), 2)
        self.assertEqual([len(group.tables) for group in grouped], [1, 1])

        batch = execute_source_groups(
            self.plan(),
            (first, second),
            FinancialCoordinateResolver(),
            FinancialTableExecutor(),
        )

        self.assertEqual(len(batch.results), 2)
        self.assertEqual(len(batch.ready), 2)
        self.assertTrue(all(item.execution.status == ExecutionStatus.READY for item in batch.ready))
        self.assertEqual(
            {item.execution.values[0].normalized_value for item in batch.ready},
            {"38616232016646", "38616232016647"},
        )

    def test_same_document_pages_are_resolved_once_and_source_cap_is_bounded(self):
        version = "sha256:" + "c" * 64
        page_a = self.table(version, "document-c-page-a")
        page_b = replace(
            self.table(version, "document-c-page-b"),
            source_locator=f"{version}:page:51:lines:5-8",
        )
        independent = tuple(
            self.table("sha256:" + chr(ord("d") + index) * 64, f"document-{index}")
            for index in range(4)
        )

        grouped, truncated = group_source_tables((page_a, page_b), max_groups=4)
        self.assertFalse(truncated)
        self.assertEqual(len(grouped), 1)
        self.assertEqual(len(grouped[0].tables), 2)

        bounded, truncated = group_source_tables(independent, max_groups=2)
        self.assertTrue(truncated)
        self.assertEqual(len(bounded), 2)

    def test_transitive_version_and_primary_bridges_do_not_split_one_group(self):
        first = SimpleNamespace(document_version_id="version-1", source_locator="")
        second = SimpleNamespace(
            document_version_id="version-1",
            source_locator="",
            primary_source_ref="publication://issuer/2025/annual",
        )
        third = SimpleNamespace(
            document_version_id="version-2",
            source_locator="",
            primary_source_ref="publication://issuer/2025/annual",
        )

        grouped, truncated = group_source_tables((first, second, third), max_groups=1)

        self.assertFalse(truncated)
        self.assertEqual(len(grouped), 1)
        self.assertEqual(len(grouped[0].tables), 3)

    def test_repository_answer_keeps_conflicting_publication_values(self):
        first = self.table("sha256:" + "a" * 64, "document-a")
        second = self.table("sha256:" + "b" * 64, "document-b")
        selected = next(
            cell
            for cell in second.cells
            if "Cho vay hoạt động ký quỹ" in " ".join(cell.row_path)
            and "Giá trị ghi sổ" in " ".join(cell.column_path)
            and cell.period == "2025-12-31"
        )
        changed = replace(
            selected,
            raw_value="38616232016647",
            normalized_value="38616232016647",
            scaled_value="38616232016647",
        )
        second = replace(
            second,
            cells=tuple(changed if cell.cell_id == selected.cell_id else cell for cell in second.cells),
        )
        repository = DjangoFinancialNoteKnowledgeRepositoryV2(
            _TypedTableRepository((first, second)),
            corpus_id="source-comparison-test",
        )
        query = "Giá trị ghi sổ cho vay ký quỹ SSI năm 2025 theo hai nguồn đã đối chiếu"
        obligation = Obligation(
            "margin-source",
            "structured_fact",
            ("SSI",),
            concept_id="margin_lending",
            operation="source_arbitration",
            query_text=query,
            requirements=AnswerRequirements(
                metric_keys=("margin_lending",),
                operation="source_arbitration",
                requested_period=date(2025, 12, 31),
                requested_scope="consolidated",
            ),
        )

        answer = repository.answer(
            query,
            ticker="SSI",
            auth=AuthorizationContext("public", "source-comparison-test"),
            obligation=obligation,
        )

        self.assertEqual(answer.state, "partial")
        self.assertEqual(
            {claim["value"] for claim in answer.claims},
            {"38616232016646", "38616232016647"},
        )
        comparison = answer.routing_metadata["source_comparison"]
        self.assertEqual(comparison["status"], "conflict")
        self.assertEqual(comparison["independent_source_count"], 2)
        self.assertEqual(answer.degradation, "source_comparison_real_conflict")
        self.assertIn("chưa chọn nguồn ưu tiên", answer.text)

    def test_repository_source_probe_is_partial_until_source_comparison_is_answered(self):
        first = self.table("sha256:" + "a" * 64, "document-a")
        second = self.table("sha256:" + "b" * 64, "document-b")
        repository = DjangoFinancialNoteKnowledgeRepositoryV2(
            _TypedTableRepository((first, second)),
            corpus_id="source-comparison-test",
        )
        query = "Giá trị ghi sổ cho vay ký quỹ SSI năm 2025 theo hai nguồn đã đối chiếu"
        obligation = Obligation(
            "margin-source",
            "structured_fact",
            ("SSI",),
            concept_id="margin_lending",
            operation="source_arbitration",
            query_text=query,
            requirements=AnswerRequirements(
                metric_keys=("margin_lending",),
                operation="source_arbitration",
                requested_period=date(2025, 12, 31),
                requested_scope="consolidated",
            ),
        )

        probe = repository.probe_coverage_result(obligation)

        self.assertEqual(probe.status, "partial")
        self.assertEqual(probe.reason_code, "financial_document_partial_observation")
        self.assertTrue(probe.discovery_attempted)
        self.assertEqual(probe.candidates_found, 2)

    def test_source_execution_receipt_keeps_canonical_metric_over_generic_measure(self):
        table = self.table("sha256:" + "e" * 64, "document-e")
        plan = self.plan()
        execution = execute_source_groups(
            plan,
            (table,),
            FinancialCoordinateResolver(),
            FinancialTableExecutor(),
        ).results[0]
        cell_id = execution.execution.values[0].source_cell_ids[0]

        class _Renderer:
            @staticmethod
            def render(query, plan, execution, ledger, *, locale):
                return GroundedAnswer(
                    state="full",
                    text="- verified",
                    claims=(
                        {
                            "claim_id": "canonical-metric-claim",
                            "claim_type": "observed",
                            "predicate": "value",
                            "value": "38616232016646",
                            "unit": "VND",
                            "period": "2025-12-31",
                            "scope": "consolidated",
                            "source_cell_ids": [cell_id],
                            "status": "accepted",
                        },
                    ),
                    evidence=(
                        {
                            "evidence_id": "raw-evidence",
                            "source_type": "typed_financial_table_cell",
                            "source_ref": "document-e:cell",
                            "claim_scope": "canonical-metric-claim",
                            "metadata": {
                                "cell_id": cell_id,
                                "metric": "value",
                                "value": "38616232016646",
                                "ticker": "SSI",
                                "period_end": "2025-12-31",
                                "scope": "consolidated",
                                "unit": "VND",
                            },
                        },
                    ),
                )

        repository = DjangoFinancialNoteKnowledgeRepositoryV2(
            _TypedTableRepository((table,)),
            corpus_id="source-comparison-test",
            renderer=_Renderer(),
        )
        claims, receipts, _text = repository._source_execution_claims(
            "Giá trị ghi sổ cho vay ký quỹ SSI năm 2025 theo hai nguồn đã đối chiếu",
            plan,
            execution,
            locale="vi",
            canonical_metrics=("margin_lending",),
        )

        self.assertEqual(claims[0]["metric"], "margin_lending")
        self.assertEqual(receipts[0].metadata["metric"], "margin_lending")
        self.assertEqual(receipts[0].metadata["original_evidence_id"], "raw-evidence")

    def test_source_scoped_evidence_ids_are_bounded_for_long_provenance(self):
        long_version = "ingest-" + "v" * 320
        long_locator = "https://issuer.example/reports/" + "annual-" + "p" * 320 + ".pdf"
        table = replace(
            self.table(long_version, "long-document"),
            source_locator=long_locator,
        )
        repository = DjangoFinancialNoteKnowledgeRepositoryV2(
            _TypedTableRepository((table,)),
            corpus_id="source-comparison-test",
        )
        query = "Giá trị ghi sổ cho vay ký quỹ SSI năm 2025 theo hai nguồn đã đối chiếu"
        obligation = Obligation(
            "margin-source",
            "structured_fact",
            ("SSI",),
            concept_id="margin_lending",
            operation="source_arbitration",
            query_text=query,
            requirements=AnswerRequirements(
                metric_keys=("margin_lending",),
                operation="source_arbitration",
                requested_period=date(2025, 12, 31),
                requested_scope="consolidated",
            ),
        )

        answer = repository.answer(
            query,
            ticker="SSI",
            auth=AuthorizationContext("public", "source-comparison-test"),
            obligation=obligation,
        )

        evidence_ids = {receipt.evidence_id for receipt in answer.evidence}
        self.assertTrue(answer.claims)
        self.assertTrue(evidence_ids)
        self.assertTrue(all(len(value) <= 160 for value in evidence_ids))
        self.assertTrue(
            all(
                set(claim.get("evidence_ids") or ()) <= evidence_ids
                for claim in answer.claims
            )
        )

    def test_service_fallback_merges_r1_anchor_with_partial_source_result(self):
        first = self.table("sha256:" + "a" * 64, "document-a")
        second = self.table("sha256:" + "b" * 64, "document-b")
        query = "Giá trị ghi sổ cho vay ký quỹ SSI năm 2025 theo hai nguồn đã đối chiếu"

        def make_obligation():
            return Obligation(
                "margin-source",
                "structured_fact",
                ("SSI",),
                concept_id="margin_lending",
                operation="source_arbitration",
                query_text=query,
                requirements=AnswerRequirements(
                    metric_keys=("margin_lending",),
                    operation="source_arbitration",
                    requested_period=date(2025, 12, 31),
                    requested_scope="consolidated",
                ),
            )

        r1_repository = DjangoFinancialNoteKnowledgeRepositoryV2(
            _TypedTableRepository((first,)),
            corpus_id="source-comparison-test",
        )
        r2_repository = DjangoFinancialNoteKnowledgeRepositoryV2(
            _TypedTableRepository((first, second)),
            corpus_id="source-comparison-test",
        )
        auth = AuthorizationContext("public", "source-comparison-test")
        r1_answer = r1_repository.answer(
            query,
            ticker="SSI",
            auth=auth,
            obligation=make_obligation(),
        )
        r2_answer = r2_repository.answer(
            query,
            ticker="SSI",
            auth=auth,
            obligation=make_obligation(),
        )
        self.assertTrue(r1_answer.claims)
        self.assertTrue(r2_answer.claims)

        service = ChatApplicationService(
            SimpleNamespace(),
            _FallbackExecutor(r1_answer),
        )
        route = ExecutionPlan(
            "request-execution/v3",
            "automatic",
            (make_obligation(),),
            (ExecutionStep("r1", "margin-source", "R1", "financial_fact"),),
            (
                CandidateRoute(
                    "margin-source",
                    "R1",
                    "financial_fact",
                    "none",
                    0.0,
                    "r1_partial",
                ),
            ),
            confidence=0.5,
        )
        request = TurnRequest(query, "source-fallback", ticker="SSI")

        merged, fallback_candidate = service._document_fallback(
            request,
            auth,
            SimpleNamespace(execution_plan=route),
            r1_answer,
        )

        self.assertIsNotNone(fallback_candidate)
        self.assertTrue(merged.routing_metadata.get("source_fallback_merged"))
        self.assertEqual(
            {claim["value"] for claim in merged.claims},
            {"38616232016646"},
        )
        # R1 and R2 observed the same publication/value; deduplication keeps
        # one exact claim while the source-comparison metadata remains for the
        # final validation pass.
        self.assertEqual(len(merged.claims), 1)

        agreeing_merged, _ = ChatApplicationService(
            SimpleNamespace(),
            _FallbackExecutor(r2_answer),
        )._document_fallback(
            request,
            auth,
            SimpleNamespace(execution_plan=route),
            r1_answer,
        )
        self.assertEqual(agreeing_merged.state, "full")
        self.assertEqual(len(agreeing_merged.claims), 2)

        conflict_repository = DjangoFinancialNoteKnowledgeRepositoryV2(
            _TypedTableRepository((first, second)),
            corpus_id="source-comparison-test",
        )
        changed = next(
            cell
            for cell in second.cells
            if "Cho vay hoạt động ký quỹ" in " ".join(cell.row_path)
            and "Giá trị ghi sổ" in " ".join(cell.column_path)
            and cell.period == "2025-12-31"
        )
        changed_second = replace(
            second,
            cells=tuple(
                replace(
                    cell,
                    raw_value="38616232016647",
                    normalized_value="38616232016647",
                    scaled_value="38616232016647",
                )
                if cell.cell_id == changed.cell_id
                else cell
                for cell in second.cells
            ),
        )
        conflict_answer = DjangoFinancialNoteKnowledgeRepositoryV2(
            _TypedTableRepository((first, changed_second)),
            corpus_id="source-comparison-test",
        ).answer(
            query,
            ticker="SSI",
            auth=auth,
            obligation=make_obligation(),
        )
        conflict_merged, _ = ChatApplicationService(
            SimpleNamespace(),
            _FallbackExecutor(conflict_answer),
        )._document_fallback(
            request,
            auth,
            SimpleNamespace(execution_plan=route),
            r1_answer,
        )
        self.assertEqual(conflict_merged.state, "partial")
        self.assertEqual(
            {claim["value"] for claim in conflict_merged.claims},
            {"38616232016646", "38616232016647"},
        )
