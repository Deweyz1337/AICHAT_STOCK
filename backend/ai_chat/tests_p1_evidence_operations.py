from decimal import Decimal
from types import SimpleNamespace

from django.test import SimpleTestCase

from ai_chat.application.answer_validation import validate_answer_obligations
from ai_chat.application.evidence_operations import (
    NumericOperand,
    OperationStatus,
    SetOperand,
    execute_numeric_operation,
    execute_set_intersection,
)
from ai_chat.application.qualitative_documents import ExtractiveDocumentAdapter
from ai_chat.application.verification import bind_verified_claims
from ai_chat.domain.contracts import AuthorizationContext, TurnRequest


AUTH = AuthorizationContext("tenant-p1", "user-p1")


def _number(
    operand_id: str,
    value: str,
    *,
    unit: str = "VND",
    period: str = "2025-12-31",
) -> NumericOperand:
    return NumericOperand.create(
        operand_id,
        operand_id,
        value,
        unit=unit,
        period=period,
        evidence_ids=(f"evidence:{operand_id}",),
        scope="consolidated",
    )


class EvidenceOperationKernelTests(SimpleTestCase):
    def test_maximum_preserves_all_inputs_and_selected_tie(self):
        result = execute_numeric_operation(
            "maximum",
            (_number("a", "35.5", unit="percentage"), _number("b", "49", unit="percentage"), _number("c", "49", unit="percentage")),
        )

        self.assertTrue(result.ready)
        self.assertEqual(result.value, Decimal("49"))
        self.assertEqual(result.selected_operand_ids, ("b", "c"))
        self.assertEqual(len(result.evidence_ids), 3)

    def test_percentage_change_uses_prior_as_denominator(self):
        result = execute_numeric_operation(
            "percentage_change",
            (
                _number("prior", "100", period="2024-12-31"),
                _number("current", "125", period="2025-12-31"),
            ),
        )

        self.assertEqual(result.status, OperationStatus.READY)
        self.assertEqual(result.value, Decimal("25.00"))
        self.assertEqual(result.unit, "percentage")

    def test_ratio_and_temporal_diff_fail_closed(self):
        zero = execute_numeric_operation(
            "ratio",
            (_number("numerator", "10"), _number("denominator", "0")),
        )
        ambiguous = execute_numeric_operation(
            "temporal_diff",
            (_number("first", "10"), _number("second", "12")),
        )

        self.assertEqual(zero.status, OperationStatus.DIVISION_BY_ZERO)
        self.assertEqual(ambiguous.status, OperationStatus.AMBIGUOUS_PERIOD)

    def test_reconciliation_returns_auditable_residual(self):
        result = execute_numeric_operation(
            "reconciliation",
            (
                _number("reported", "100"),
                _number("component-a", "60"),
                _number("component-b", "40"),
            ),
        )

        self.assertEqual(result.value, Decimal("0"))
        self.assertEqual(result.reason, "reconciled")
        self.assertEqual(result.formula, "reported-SUM(components)")

    def test_intersection_requires_complete_same_period_sets(self):
        incomplete = execute_set_intersection(
            (
                SetOperand("board", "board", ("Nguyễn Văn A",), "2025-12-31", ("e1",), False),
                SetOperand("executive", "executive", ("Nguyen Van A",), "2025-12-31", ("e2",), True),
            )
        )
        ready = execute_set_intersection(
            (
                SetOperand("board", "board", ("Nguyễn Văn A", "Bà B"), "2025-12-31", ("e1",), True),
                SetOperand("executive", "executive", ("Nguyen Van A", "Ông C"), "2025-12-31", ("e2",), True),
            )
        )

        self.assertEqual(incomplete.status, OperationStatus.INCOMPLETE_SET)
        self.assertEqual(ready.members, ("Nguyễn Văn A",))


class _OperationRepo:
    def __init__(self, chunks):
        self.chunks = chunks

    def search_text(self, query, filters, *, limit=20):
        value = query.casefold()
        return tuple(
            chunk
            for chunk in self.chunks
            if value in chunk.content.casefold()
        )


def _chunk(chunk_id: str, content: str):
    return SimpleNamespace(
        chunk_id=chunk_id,
        document_version_id=f"sha256:{chunk_id}",
        ticker="REE",
        period_end="2025-12-31",
        page_start=10,
        page_end=10,
        content=content,
        report_type="annual_audited_financial_statement",
        consolidated=True,
        source_uri=f"fixture://{chunk_id}",
        source_file=f"{chunk_id}.md",
        section_path="fixture",
        metadata={"audit_status": "audited"},
    )


class QualitativeOperationIntegrationTests(SimpleTestCase):
    def test_associate_maximum_is_calculated_from_complete_table(self):
        repo = _OperationRepo(
            (
                _chunk(
                    "associates",
                    (
                        "## Danh sách công ty liên kết\n"
                        "| Tên công ty liên kết | Tỷ lệ sở hữu (%) |\n"
                        "|---|---|\n"
                        "| Công ty A | 35,50% |\n"
                        "| Công ty B | 49,00% |\n"
                        "| TỔNG CỘNG | 84,50% |"
                    ),
                ),
            )
        )

        answer = ExtractiveDocumentAdapter(repo, corpus_id="c").answer(
            "Công ty liên kết nào của REE có tỷ lệ sở hữu lớn nhất?",
            ticker="REE",
            auth=AUTH,
        )
        validated = validate_answer_obligations(
            TurnRequest(
                "Công ty liên kết nào của REE có tỷ lệ sở hữu lớn nhất?",
                "p1-max",
            ),
            answer,
        )

        self.assertEqual(answer.state, "full")
        self.assertIn("Công ty B", answer.text)
        self.assertIn("49,00", answer.text)
        self.assertEqual(answer.claims[-1]["operation"], "maximum")
        self.assertEqual(validated.state, "full")

    def test_board_management_intersection_uses_two_complete_evidence_blocks(self):
        repo = _OperationRepo(
            (
                _chunk(
                    "board",
                    (
                        "| **Hội đồng Quản trị** | Ông Nguyễn Văn A | Chủ tịch |\n"
                        "| | Bà Trần Thị B | Thành viên |\n"
                        "| **Ban Kiểm soát** | Ông X | Trưởng ban |"
                    ),
                ),
                _chunk(
                    "executive",
                    (
                        "| **Ban Tổng Giám đốc** | Ông Nguyễn Văn A | Tổng Giám đốc |\n"
                        "| | Ông Lê Văn C | Phó Tổng Giám đốc |\n"
                        "| **Kế toán trưởng** | Bà Y | Kế toán trưởng |"
                    ),
                ),
            )
        )

        answer = ExtractiveDocumentAdapter(repo, corpus_id="c").answer(
            "Ai vừa đồng thời nằm trong HĐQT và ban điều hành của REE?",
            ticker="REE",
            auth=AUTH,
        )
        validated = validate_answer_obligations(
            TurnRequest(
                "Ai vừa đồng thời nằm trong HĐQT và ban điều hành của REE?",
                "p1-intersection",
            ),
            answer,
        )

        self.assertEqual(answer.state, "full")
        self.assertIn("Nguyễn Văn A", answer.text)
        self.assertEqual(len(answer.evidence), 2)
        self.assertEqual(answer.claims[-1]["operation"], "set_intersection")
        self.assertEqual(
            len(bind_verified_claims(answer).claims[-1]["evidence_ids"]),
            2,
        )
        self.assertEqual(validated.state, "full")

    def test_intersection_does_not_publish_when_one_roster_is_open(self):
        repo = _OperationRepo(
            (
                _chunk(
                    "board-open",
                    "| **Hội đồng Quản trị** | Ông Nguyễn Văn A | Chủ tịch |",
                ),
                _chunk(
                    "executive",
                    (
                        "| **Ban Tổng Giám đốc** | Ông Nguyễn Văn A | Tổng Giám đốc |\n"
                        "| **Kế toán trưởng** | Bà Y | Kế toán trưởng |"
                    ),
                ),
            )
        )

        answer = ExtractiveDocumentAdapter(repo, corpus_id="c").answer(
            "Ai vừa đồng thời nằm trong HĐQT và ban điều hành của REE?",
            ticker="REE",
            auth=AUTH,
        )

        self.assertEqual(answer.state, "partial")
        self.assertEqual(answer.degradation, "incomplete_set")
