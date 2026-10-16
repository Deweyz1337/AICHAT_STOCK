from dataclasses import replace

from django.test import SimpleTestCase

from ai_knowledge.application.grounded_generation import (
    GeneratedAnswerVerifier,
    GroundedAnswerRenderer,
)
from ai_knowledge.application.table_execution import (
    ExecutionCellEvidence,
    ExecutionResult,
    ExecutionStatus,
    ExecutionValue,
    FinancialExecutionTrace,
)
from ai_knowledge.application.typed_query import (
    AnswerShape,
    FinancialOperation,
    FinancialQueryPlanV2,
    FINANCIAL_QUERY_PLAN_SCHEMA_VERSION,
    FINANCIAL_QUERY_PLANNER_VERSION,
)
from ai_knowledge.application.typed_tables import (
    CellRole,
    TypedFinancialCell,
    TypedValueStatus,
)
from ai_knowledge.application.verified_claims import VerifiedClaimLedger


class GroundedAnswerRendererTests(SimpleTestCase):
    def setUp(self):
        self.renderer = GroundedAnswerRenderer()

    def test_lookup_is_deterministic_and_contains_lineage_receipt(self):
        plan = self._plan(FinancialOperation.MATRIX_LOOKUP)
        execution = self._execution()
        ledger = VerifiedClaimLedger.from_execution(execution)

        answer = self.renderer.render(
            "Giá trị còn lại cuối kỳ là bao nhiêu?",
            plan,
            execution,
            ledger,
            locale="vi",
        )

        self.assertEqual(answer.state, "full")
        self.assertIn("3.200.000.000 VND", answer.text)
        self.assertFalse(answer.generator_used)
        self.assertEqual(answer.evidence[0]["metadata"]["table_id"], "table-1")
        self.assertEqual(
            answer.evidence[0]["metadata"]["document_version_id"],
            "anv-q1-2026",
        )
        self.assertEqual(answer.evidence[0]["metadata"]["source_line"], 105)
        self.assertEqual(
            answer.evidence[0]["metadata"].get("table_title"),
            "Tài sản cố định hữu hình",
        )
        self.assertEqual(
            answer.evidence[0]["metadata"].get("period"),
            "2026-03-31",
        )
        self.assertEqual(
            answer.evidence[0]["metadata"].get("position"),
            "closing",
        )
        self.assertEqual(
            answer.evidence[0]["metadata"].get("verification_status"),
            "verified",
        )
        self.assertNotIn(
            "source_period_basis_evidence",
            answer.evidence[0]["metadata"],
        )
        self.assertIn("Đã xác minh", answer.text)

    def test_runtime_annual_basis_is_preserved_in_cell_receipt(self):
        execution = self._execution(period="2025-12-31")
        basis = {
            "evidence_id": "a" * 64,
            "basis_kind": "explicit_year_ended_annual_period",
            "document_version_id": "anv-q1-2026",
            "source_sha256": "b" * 64,
            "chunk_id": "c" * 64,
            "content_sha256": "d" * 64,
            "page": 3,
            "line_start": 2,
            "line_end": 2,
            "excerpt": "CHO NĂM KẾT THÚC NGÀY 31 THÁNG 12 NĂM 2025",
            "period": "2025-12-31",
            "basis_year": 2025,
            "report_type": "annual_audited_financial_statement",
        }
        execution = replace(
            execution,
            evidence=(
                replace(
                    execution.evidence[0],
                    runtime_period_basis_evidence=(basis,),
                ),
            ),
        )
        answer = self.renderer.render(
            "Doanh thu năm 2025",
            replace(
                self._plan(FinancialOperation.MATRIX_LOOKUP),
                periods=("2025-12-31",),
            ),
            execution,
            VerifiedClaimLedger.from_execution(execution),
            locale="vi",
        )
        self.assertEqual(
            answer.evidence[0]["metadata"]["source_period_basis_evidence"],
            [basis],
        )

    def test_clarification_insufficiency_and_review_remain_distinct(self):
        plan = replace(
            self._plan(FinancialOperation.MATRIX_LOOKUP),
            clarification_required=True,
            missing_dimensions=("measure",),
            clarification_prompt=(
                "Bạn muốn tra nguyên giá, hao mòn lũy kế "
                "hay giá trị còn lại?"
            ),
        )
        execution = self._execution()

        clarification = self.renderer.render(
            "Tài sản cố định?",
            plan,
            execution,
            VerifiedClaimLedger.from_execution(execution),
            locale="vi",
        )
        insufficient_execution = replace(
            execution,
            status=ExecutionStatus.INSUFFICIENT_EVIDENCE,
            values=(),
            reason="no_eligible_cells",
        )
        insufficient = self.renderer.render(
            "Tài sản cố định?",
            replace(
                plan,
                clarification_required=False,
                missing_dimensions=(),
                clarification_prompt="",
            ),
            insufficient_execution,
            VerifiedClaimLedger.from_execution(insufficient_execution),
            locale="vi",
        )
        review_execution = replace(
            execution,
            status=ExecutionStatus.REVIEW_REQUIRED,
            values=(),
            reason="dash_is_ambiguous_zero_or_missing",
        )
        review = self.renderer.render(
            "Tài sản cố định?",
            replace(
                plan,
                clarification_required=False,
                missing_dimensions=(),
                clarification_prompt="",
            ),
            review_execution,
            VerifiedClaimLedger.from_execution(review_execution),
            locale="vi",
        )

        self.assertEqual(clarification.state, "clarify")
        self.assertEqual(insufficient.state, "insufficient")
        self.assertEqual(review.state, "review_required")

    def test_comparison_and_aggregation_do_not_call_generator(self):
        generator = _RecordingGenerator("")
        renderer = GroundedAnswerRenderer(generator=generator)
        for operation in (
            FinancialOperation.COMPARISON,
            FinancialOperation.AGGREGATION,
        ):
            execution = self._execution(derived=True)
            renderer.render(
                "Tính toán",
                self._plan(operation),
                execution,
                VerifiedClaimLedger.from_execution(execution),
                locale="vi",
            )

        self.assertEqual(generator.calls, 0)

    def test_derived_claim_is_labeled_as_calculated_from_verified_sources(self):
        execution = self._execution(derived=True)

        answer = self.renderer.render(
            "So sánh",
            self._plan(FinancialOperation.COMPARISON),
            execution,
            VerifiedClaimLedger.from_execution(execution),
            locale="vi",
        )

        self.assertTrue(answer.evidence)
        self.assertEqual(
            answer.evidence[0]["metadata"].get("verification_status"),
            "calculated_from_verified_sources",
        )
        self.assertIn("Được tính từ", answer.text)

    def test_clarification_names_the_conflicting_dimension(self):
        execution = replace(
            self._execution(),
            status=ExecutionStatus.CLARIFICATION_REQUIRED,
            values=(),
            reason="materially_different_summary_tables",
        )

        answer = self.renderer.render(
            "Tóm tắt bảng",
            self._plan(FinancialOperation.TABLE_SUMMARY),
            execution,
            VerifiedClaimLedger.from_execution(execution),
            locale="vi",
        )

        self.assertEqual(answer.state, "clarify")
        self.assertIn("nhiều bảng", answer.text)
        self.assertIn("tên bảng", answer.text)

    def test_optional_generation_rejects_unsupported_numeric_claim(self):
        execution = self._execution(
            value="100000000000",
            predicate="revenue",
        )
        ledger = VerifiedClaimLedger.from_execution(execution)
        claim_id = ledger.publishable[0].claim_id
        generated = (
            f"Doanh thu là 100 tỷ đồng [claim:{claim_id}]. "
            f"Lợi nhuận là 20 tỷ đồng [claim:{claim_id}]."
        )

        verification = GeneratedAnswerVerifier().verify(generated, ledger)

        self.assertFalse(verification.accepted)
        self.assertIn("unsupported_numeric_surface:20 tỷ", verification.reasons)

    def _plan(self, operation: FinancialOperation) -> FinancialQueryPlanV2:
        return FinancialQueryPlanV2(
            schema_version=FINANCIAL_QUERY_PLAN_SCHEMA_VERSION,
            planner_version=FINANCIAL_QUERY_PLANNER_VERSION,
            operation=operation,
            answer_shape=AnswerShape.SCALAR,
            ticker="ANV",
            periods=("2026-03-31",),
            report_type="quarterly_financial_statement",
            consolidated=True,
            table_families=("fixed_assets",),
            table_title_terms=(),
            row_dimensions=(),
            column_dimensions=(),
            measure="carrying_amount",
            position="closing",
            unit_preference="",
            aggregation="",
            required_fields=(),
            missing_dimensions=(),
            clarification_required=False,
            clarification_prompt="",
            confidence=1.0,
            reasons=(),
        )

    def _execution(
        self,
        *,
        value: str = "3200000000",
        predicate: str = "carrying_amount",
        derived: bool = False,
        period: str = "2026-03-31",
    ) -> ExecutionResult:
        cell = TypedFinancialCell(
            cell_id="cell-1",
            row_index=1,
            column_index=4,
            row_path=("Tài sản cố định hữu hình", "Phương tiện vận tải"),
            column_path=("Giá trị còn lại", "Số cuối kỳ"),
            role=CellRole.DATA,
            raw_value="3.200",
            normalized_value="3200",
            scaled_value=value,
            status=TypedValueStatus.NUMERIC,
            measure=predicate,
            period=period,
            position="closing",
            unit="Triệu VND",
            currency="VND",
            source_line=105,
            confidence=1.0,
        )
        output = ExecutionValue(
            value_id="value-1",
            normalized_value=value,
            unit="VND",
            period=period,
            scope="consolidated",
            measure=predicate,
            source_cell_ids=("cell-1",),
            derived=derived,
        )
        trace = FinancialExecutionTrace(
            trace_id="trace-1",
            operation=FinancialOperation.MATRIX_LOOKUP,
            input_table_ids=("table-1",),
            input_cell_ids=("cell-1",),
            steps=(),
            output_value_ids=("value-1",),
            status=ExecutionStatus.READY,
            failure_reason="",
        )
        return ExecutionResult(
            status=ExecutionStatus.READY,
            cells=(cell,),
            values=(output,),
            reason="",
            trace=trace,
            evidence=(
                ExecutionCellEvidence(
                    cell_id="cell-1",
                    table_id="table-1",
                    document_version_id="anv-q1-2026",
                    source_locator="ANV_BCTC_HN_Q1_2026.md",
                    parser_version="canonical-financial-table-parser/v2",
                    source_line=105,
                    row_path=cell.row_path,
                    column_path=cell.column_path,
                    table_title="Tài sản cố định hữu hình",
                    period=period,
                    position="closing",
                ),
            ),
        )


class _RecordingGenerator:
    def __init__(self, text: str):
        self.text = text
        self.calls = 0

    def generate(self, *, query: str, claims: tuple[dict, ...], locale: str) -> str:
        self.calls += 1
        return self.text
