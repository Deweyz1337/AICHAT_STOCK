from datetime import date

from django.test import SimpleTestCase

from ai_chat.application.answer_validation import _claim_rejections
from ai_chat.domain.contracts import Answer, AnswerRequirements, EvidenceReceipt, Obligation
from ai_chat.infrastructure.knowledge import DjangoFinancialNoteKnowledgeRepositoryV2


VERSION_ID = "public-pdf-sha256-" + "1" * 64
SOURCE_SHA = "2" * 64
CONTENT_SHA = "3" * 64
CONTEXT_CHUNK_ID = "4" * 64
TABLE_ID = "runtime-statement:" + "5" * 64


def _basis(**overrides):
    return {
        "evidence_id": "6" * 64,
        "basis_kind": "explicit_year_ended_annual_period",
        "document_version_id": VERSION_ID,
        "source_sha256": SOURCE_SHA,
        "source_uri": "https://example.invalid/msn-2025.pdf",
        "chunk_id": CONTEXT_CHUNK_ID,
        "content_sha256": CONTENT_SHA,
        "page": 3,
        "line_start": 2,
        "line_end": 2,
        "line_number_basis": "chunk_content_1based",
        "excerpt": "## CHO NĂM KẾT THÚC NGÀY 31 THÁNG 12 NĂM 2025",
        "period": "2025-12-31",
        "basis_year": 2025,
        "report_type": "annual_audited_financial_statement",
        **overrides,
    }


def _receipt(*, column_path=("2025 Triệu VND",), proofs=(), **overrides):
    metadata = {
        "document_version_id": VERSION_ID,
        "table_id": TABLE_ID,
        "parser_version": "canonical-financial-table-parser/v2",
        "source_locator": f"{VERSION_ID}:page:13:lines:8-13",
        "ticker": "MSN",
        "report_type": "",
        "source_report_type": "annual_audited_financial_statement",
        "period": "2025-12-31",
        "scope": "consolidated",
        "unit": "VND",
        "cell_id": "cell-net-revenue",
        "row_path": ["Doanh thu thuần"],
        "column_path": list(column_path),
        "source_line": 11,
        "source_period_basis_evidence": list(proofs),
        **overrides,
    }
    return EvidenceReceipt(
        "receipt-net-revenue",
        "typed_financial_table_cell",
        f"{VERSION_ID}:{TABLE_ID}:line:11",
        "claim-net-revenue",
        metadata,
    )


def _obligation():
    return Obligation(
        "document-1",
        "structured_fact",
        ("MSN",),
        concept_id="net_revenue",
        query_text="Doanh thu thuần năm 2025 của MSN",
        requirements=AnswerRequirements(
            metric_keys=("net_revenue",),
            requested_period=date(2025, 12, 31),
            requested_scope="consolidated",
            period_kind="annual",
        ),
    )


def _claim():
    return {
        "claim_id": "claim-net-revenue",
        "claim_type": "reported",
        "ticker": "MSN",
        "metric": "net_revenue",
        "label": "Doanh thu thuần",
        "value": "81621329000000",
        "unit": "VND",
        "period": "2025-12-31",
        "scope": "consolidated",
        "source_cell_ids": ["cell-net-revenue"],
    }


class RawStatementAnnualPeriodBasisTests(SimpleTestCase):
    def test_same_version_explicit_annual_basis_clears_only_period_kind_gap(self):
        proof = _basis()
        receipt = _receipt(proofs=(proof,))
        answer = Answer(
            "full",
            "",
            "document_explanation",
            claims=(_claim(),),
            evidence=(receipt,),
        )
        annotated = DjangoFinancialNoteKnowledgeRepositoryV2._with_period_basis(
            answer, _obligation()
        )

        self.assertEqual(annotated.evidence[0].metadata["period_kind"], "annual")
        self.assertTrue(
            annotated.evidence[0].metadata["period_basis_evidence_verified"]
        )
        reasons = _claim_rejections(
            annotated.claims[0], annotated.evidence, _obligation()
        )
        self.assertNotIn("period_kind_unverified", reasons)
        self.assertNotIn("period_kind_mismatch", reasons)

    def test_missing_or_mismatched_context_never_annotates_annual(self):
        invalid_proofs = (
            (),
            (_basis(document_version_id="another-version"),),
            (_basis(period="2024-12-31", basis_year=2024),),
            (_basis(source_sha256="not-a-sha"),),
            (_basis(page=9),),
            (_basis(line_start=2, line_end=3),),
        )
        for proofs in invalid_proofs:
            with self.subTest(proofs=proofs):
                receipt = _receipt(proofs=proofs)
                answer = Answer("full", "", "document_explanation", evidence=(receipt,))
                annotated = DjangoFinancialNoteKnowledgeRepositoryV2._with_period_basis(
                    answer, _obligation()
                )
                self.assertNotIn("period_kind", annotated.evidence[0].metadata)

    def test_annual_basis_uses_source_report_type_not_request_metadata(self):
        # A request/planner label cannot turn an unknown or quarterly source
        # into an annual statement. The source classification is emitted by
        # the executed table and must agree with the bound context proof.
        cases = (
            _receipt(
                proofs=(_basis(),),
                source_report_type="",
                report_type="annual_audited_financial_statement",
            ),
            _receipt(
                proofs=(_basis(),),
                source_report_type="quarterly_financial_statement",
                report_type="annual_audited_financial_statement",
            ),
            _receipt(
                proofs=(_basis(report_type="quarterly_financial_statement"),),
                source_report_type="annual_audited_financial_statement",
                report_type="annual_audited_financial_statement",
            ),
        )
        for receipt in cases:
            with self.subTest(metadata=receipt.metadata):
                answer = Answer("full", "", "document_explanation", evidence=(receipt,))
                annotated = DjangoFinancialNoteKnowledgeRepositoryV2._with_period_basis(
                    answer, _obligation()
                )
                self.assertNotIn("period_kind", annotated.evidence[0].metadata)

    def test_content_addressed_source_uri_is_allowed_but_unbounded_urn_is_not(self):
        accepted = _receipt(
            proofs=(_basis(source_uri="urn:sha256:" + "7" * 64),)
        )
        rejected = _receipt(proofs=(_basis(source_uri="urn:sha256:source"),))
        for receipt, expected in ((accepted, True), (rejected, False)):
            answer = Answer("full", "", "document_explanation", evidence=(receipt,))
            annotated = DjangoFinancialNoteKnowledgeRepositoryV2._with_period_basis(
                answer, _obligation()
            )
            self.assertEqual(
                "period_kind" in annotated.evidence[0].metadata,
                expected,
            )

    def test_quarter_ytd_and_wrong_cell_period_do_not_borrow_annual_context(self):
        cases = (
            _receipt(column_path=("Quý IV 2025 Triệu VND",), proofs=(_basis(),)),
            _receipt(column_path=("Lũy kế 2025 Triệu VND",), proofs=(_basis(),)),
            _receipt(proofs=(_basis(),), period="2024-12-31"),
        )
        for receipt in cases:
            with self.subTest(column_path=receipt.metadata["column_path"], period=receipt.metadata["period"]):
                answer = Answer("full", "", "document_explanation", evidence=(receipt,))
                annotated = DjangoFinancialNoteKnowledgeRepositoryV2._with_period_basis(
                    answer, _obligation()
                )
                self.assertNotIn("period_kind", annotated.evidence[0].metadata)

    def test_existing_explicit_column_basis_keeps_legacy_behavior(self):
        receipt = _receipt(column_path=("Năm 2025 Triệu VND",))
        answer = Answer("full", "", "document_explanation", evidence=(receipt,))
        annotated = DjangoFinancialNoteKnowledgeRepositoryV2._with_period_basis(
            answer, _obligation()
        )
        self.assertEqual(annotated.evidence[0].metadata["period_kind"], "annual")
        self.assertNotIn(
            "period_basis_evidence_verified",
            annotated.evidence[0].metadata,
        )
