from __future__ import annotations

from unittest import TestCase

from ai_chat.application.answer_composition import compose_answer, guard_presentation
from ai_chat.domain.contracts import Answer, EvidenceReceipt, Obligation


def _receipt(evidence_id: str, *, period_end: str, scope: str = "consolidated") -> EvidenceReceipt:
    return EvidenceReceipt(
        evidence_id=evidence_id,
        source_type="document_chunk",
        source_ref=f"urn:{evidence_id}",
        claim_scope="financial-topic",
        metadata={
            "period_end": period_end,
            "scope": scope,
            "page_start": 43,
            "page_end": 43,
        },
    )


class FinancialTopicCompositionTests(TestCase):
    def test_amount_and_percentage_observation_is_rendered_as_a_table(self):
        answer = Answer(
            "partial",
            "",
            "document_explanation",
            claims=(
                {
                    "claim_id": "industry-observation",
                    "obligation_id": "industry",
                    "concept_id": "loan_industry_breakdown",
                    "topic": "loan_industry_breakdown",
                    "ticker": "TCB",
                    "period_end": "2026-03-31",
                    "scope": "consolidated",
                    "direct": False,
                    "complete": False,
                    "claim_type": "observed",
                    "verification_status": "verified",
                    "facts": [
                        {
                            "kind": "industry_breakdown",
                            "industry": "Hoạt động kinh doanh bất động sản",
                            "amount": "198854113",
                            "amount_raw": "198.854.113",
                            "amount_unit": "trieu dong",
                            "percentage": "26.44",
                            "percentage_raw": "26,44",
                            "percentage_unit": "%",
                            "period": "2026-03-31",
                        },
                    ],
                    "evidence_ids": ["industry-source"],
                },
            ),
            evidence=(_receipt("industry-source", period_end="2026-03-31"),),
            routing_metadata={
                "answer_authority": {
                    "reference_claim_indices": [0],
                    "residual_reasons": ["latest_period_unverified"],
                    "obligations": [{
                        "obligation_id": "industry",
                        "concept_id": "loan_industry_breakdown",
                        "kind": "document_fact",
                        "status": "partial",
                        "reasons": ["latest_period_unverified"],
                        "reference_claim_indices": [0],
                        "direct_claim_indices": [],
                    }],
                },
            },
        )
        obligation = Obligation(
            "industry",
            "document_fact",
            entities=("TCB",),
            concept_id="loan_industry_breakdown",
            operation="breakdown",
        )

        final = compose_answer(answer, (obligation,))

        self.assertIn("cơ cấu dư nợ cho vay theo ngành của TCB", final.text)
        self.assertIn("kỳ 2026-03-31", final.text)
        self.assertIn("hợp nhất", final.text)
        self.assertIn("| Ngành/nhóm cho vay | Giá trị | Tỷ trọng |", final.text)
        self.assertIn("Hoạt động kinh doanh bất động sản", final.text)
        self.assertIn("198.854.113 triệu đồng", final.text)
        self.assertIn("26,44%", final.text)
        self.assertIn("tỷ trọng chỉ hiển thị khi nguồn ghi rõ", final.text)
        self.assertIn("Không cộng nhóm tổng hợp với nhóm con", final.text)
        self.assertIn("Đã xác nhận các giá trị và tỷ trọng trong bảng", final.text)
        self.assertIn("Chưa xác nhận được đây là dữ liệu mới nhất đã công bố", final.text)
        self.assertNotIn("Chưa có kết quả đã được kiểm chứng", final.text)
        self.assertNotIn("Chưa hoàn tất yêu cầu", final.text)
        self.assertNotIn("mục tiêu: phần tài liệu", final.text)
        self.assertNotIn("mục tiêu:", final.text)
        self.assertNotIn("Đã đối chiếu thông tin về Kết quả", final.text)
        self.assertNotIn("industry_breakdown", final.text)
        self.assertTrue(guard_presentation(final, final))

    def test_collateral_reference_keeps_typed_asset_and_source_period(self):
        answer = Answer(
            "insufficient",
            "",
            "document_explanation",
            claims=(
                {
                    "claim_id": "collateral-observation",
                    "obligation_id": "collateral",
                    "concept_id": "collateral_assets",
                    "topic": "collateral_assets",
                    "ticker": "HPG",
                    "period_end": "2025-12-31",
                    "scope": "consolidated",
                    "direct": True,
                    "complete": False,
                    "claim_type": "observed",
                    "facts": [{
                        "kind": "collateral",
                        "asset_or_project": "bất động sản đầu tư",
                        "relationship": "collateral_for_debt",
                        "amount": "3.6",
                        "amount_raw": "3,6 tỷ VND",
                        "amount_unit": "ty vnd",
                        "period": "2025-12-31",
                    }],
                    "quote": "Bất động sản đầu tư được dùng để thế chấp cho khoản vay.",
                    "evidence_ids": ["collateral-source"],
                },
            ),
            evidence=(_receipt("collateral-source", period_end="2025-12-31"),),
            routing_metadata={
                "answer_authority": {
                    "reference_claim_indices": [0],
                    "residual_reasons": ["latest_period_unverified"],
                    "obligations": [{
                        "obligation_id": "collateral",
                        "concept_id": "collateral_assets",
                        "kind": "document_fact",
                        "status": "partial",
                        "reasons": ["latest_period_unverified"],
                        "reference_claim_indices": [0],
                        "direct_claim_indices": [],
                    }],
                },
            },
        )
        obligation = Obligation(
            "collateral",
            "document_fact",
            entities=("HPG",),
            concept_id="collateral_assets",
            operation="list",
        )

        final = compose_answer(answer, (obligation,))

        self.assertIn("tài sản hoặc dự án dùng làm tài sản bảo đảm của HPG", final.text)
        self.assertIn("kỳ 2025-12-31", final.text)
        self.assertIn("hợp nhất", final.text)
        self.assertIn("| Tài sản/dự án | Giá trị ghi nhận |", final.text)
        self.assertIn("bất động sản đầu tư", final.text)
        self.assertIn("3,6 tỷ VND", final.text)
        self.assertIn("Chưa xác nhận được đây là dữ liệu mới nhất đã công bố", final.text)
        self.assertNotIn("Chưa có kết quả đã được kiểm chứng", final.text)
        self.assertNotIn("Chưa hoàn tất yêu cầu", final.text)
        self.assertNotIn("mục tiêu: phần tài liệu", final.text)
        self.assertNotIn("mục tiêu:", final.text)
        self.assertNotIn("collateral_for_debt", final.text)
        self.assertNotIn("Tài liệu có thông tin liên quan về nội dung liên quan", final.text)
        self.assertTrue(guard_presentation(final, final))

    def test_industry_amount_only_limitation_keeps_claims_and_reason_ledger(self):
        reasons = [
            "operation_incomplete",
            "topic_observation_support_only",
            "completeness_unverified",
            "industry_amount_or_percentage_unverified",
        ]
        authority = {
            "residual_reasons": list(reasons),
            "direct_obligation_ids": [],
            "partial_obligation_ids": ["industry"],
            "unresolved_obligation_ids": [],
            "reference_claim_indices": [],
            "obligations": [{
                "obligation_id": "industry",
                "concept_id": "loan_industry_breakdown",
                "status": "partial",
                "reasons": list(reasons),
                "unresolved": [],
                "direct_claim_indices": [0],
                "reference_claim_indices": [],
            }],
        }
        answer = Answer(
            "partial",
            "",
            "document_explanation",
            claims=(
                {
                    "claim_id": "vcb-industry",
                    "obligation_id": "industry",
                    "concept_id": "loan_industry_breakdown",
                    "ticker": "VCB",
                    "period_end": "2025-12-31",
                    "scope": "consolidated",
                    "direct": False,
                    "complete": False,
                    "claim_type": "observed",
                    "facts": [{
                        "kind": "industry_breakdown",
                        "industry": "Sản xuất và gia công chế biến",
                        "amount": "361087402",
                        "amount_raw": "361.087.402",
                        "amount_unit": "trieu vnd",
                        "percentage": None,
                        "percentage_raw": None,
                        "percentage_unit": None,
                        "period": "2025-12-31",
                    }],
                    "evidence_ids": ["vcb-industry-source"],
                },
            ),
            evidence=(_receipt("vcb-industry-source", period_end="2025-12-31"),),
            routing_metadata={"answer_authority": authority},
        )
        obligation = Obligation(
            "industry",
            "document_fact",
            entities=("VCB",),
            concept_id="loan_industry_breakdown",
            operation="breakdown",
        )

        final = compose_answer(answer, (obligation,))

        self.assertIn("361.087.402 triệu VND", final.text)
        self.assertIn("Đã xác nhận các giá trị trong bảng", final.text)
        self.assertIn("Chưa trích xuất được tỷ trọng tương ứng", final.text)
        self.assertIn("Chưa xác nhận đầy đủ toàn bộ cơ cấu theo yêu cầu", final.text)
        self.assertNotIn("Chưa có kết quả đã được kiểm chứng", final.text)
        self.assertNotIn("Chưa hoàn tất yêu cầu", final.text)
        self.assertNotIn("mục tiêu:", final.text)
        self.assertEqual(
            final.routing_metadata["answer_authority"],
            authority,
        )
        limitation = next(
            block
            for block in final.routing_metadata["presentation"]["blocks"]
            if block.get("kind") == "limitation"
        )
        self.assertEqual(limitation["reason_codes"], reasons)
        self.assertTrue(guard_presentation(final, final))

    def test_fixed_period_collateral_limitation_is_one_natural_sentence(self):
        reason = "completeness_unverified"
        authority = {
            "residual_reasons": [reason],
            "direct_obligation_ids": [],
            "partial_obligation_ids": ["collateral"],
            "unresolved_obligation_ids": [],
            "reference_claim_indices": [],
            "obligations": [{
                "obligation_id": "collateral",
                "concept_id": "collateral_assets",
                "status": "partial",
                "reasons": [reason],
                "unresolved": [],
                "direct_claim_indices": [0],
                "reference_claim_indices": [],
            }],
        }
        answer = Answer(
            "partial",
            "",
            "document_explanation",
            claims=({
                "claim_id": "asset-fixed-period",
                "obligation_id": "collateral",
                "concept_id": "collateral_assets",
                "ticker": "NVL",
                "period_end": "2025-12-31",
                "scope": "consolidated",
                "direct": True,
                "complete": False,
                "facts": [{
                    "kind": "collateral",
                    "asset_or_project": "tài sản cố định hữu hình",
                    "relationship": "collateral_for_debt",
                    "amount": "1176.2",
                    "amount_raw": "1.176,2 tỷ Đồng",
                    "amount_unit": "ty dong",
                    "period": "2025-12-31",
                }],
                "evidence_ids": ["asset-fixed-source"],
            },),
            evidence=(_receipt("asset-fixed-source", period_end="2025-12-31"),),
            routing_metadata={"answer_authority": authority},
        )
        obligation = Obligation(
            "collateral",
            "document_fact",
            entities=("NVL",),
            concept_id="collateral_assets",
            operation="list",
        )

        final = compose_answer(answer, (obligation,))

        self.assertIn(
            "Đây là phần tài sản tìm được trong báo cáo; chưa xác nhận được toàn bộ danh sách.",
            final.text,
        )
        self.assertEqual(final.text.count("chưa xác nhận được toàn bộ danh sách"), 1)
        self.assertNotIn("Chưa hoàn tất yêu cầu", final.text)
        self.assertNotIn("mục tiêu:", final.text)
        self.assertTrue(guard_presentation(final, final))

    def test_missing_borrower_and_lender_names_use_topic_specific_limitations(self):
        cases = (
            (
                "borrower_companies",
                "named_real_estate_borrowers_unverified",
                "Chưa xác nhận được tên từng doanh nghiệp bất động sản vay vốn từ phần tài liệu đã đọc.",
            ),
            (
                "lender_debt_ranking",
                "lender_column_unverified",
                "Chưa trích xuất được số dư theo từng ngân hàng để xác định bên cho vay lớn nhất.",
            ),
        )
        for index, (concept, reason, expected) in enumerate(cases):
            with self.subTest(concept=concept):
                obligation_id = f"missing-{index}"
                authority = {
                    "residual_reasons": [reason],
                    "direct_obligation_ids": [],
                    "partial_obligation_ids": [],
                    "unresolved_obligation_ids": [obligation_id],
                    "reference_claim_indices": [],
                    "obligations": [{
                        "obligation_id": obligation_id,
                        "concept_id": concept,
                        "status": "insufficient",
                        "reasons": [reason],
                        "unresolved": [],
                        "direct_claim_indices": [],
                        "reference_claim_indices": [],
                    }],
                }
                answer = Answer(
                    "insufficient",
                    "",
                    "document_explanation",
                    routing_metadata={"answer_authority": authority},
                )

                final = compose_answer(answer, ())

                self.assertIn(expected, final.text)
                self.assertNotIn("Chưa hoàn tất yêu cầu", final.text)
                self.assertNotIn("mục tiêu:", final.text)
                self.assertTrue(guard_presentation(final, final))

    def test_lender_aggregate_caption_describes_name_grouping(self):
        authority = {
            "residual_reasons": ["completeness_unverified"],
            "direct_obligation_ids": ["lender"],
            "partial_obligation_ids": ["lender"],
            "unresolved_obligation_ids": [],
            "reference_claim_indices": [],
            "obligations": [{
                "obligation_id": "lender",
                "concept_id": "lender_debt_ranking",
                "status": "partial",
                "reasons": ["completeness_unverified"],
                "unresolved": [],
                "direct_claim_indices": [0],
                "reference_claim_indices": [],
            }],
        }
        answer = Answer(
            "partial",
            "",
            "document_explanation",
            claims=(
                {
                    "claim_id": "lender-aggregate",
                    "obligation_id": "lender",
                    "concept_id": "lender_debt_ranking",
                    "topic": "lender_debt_ranking",
                    "ticker": "NVL",
                    "period_end": "2025-12-31",
                    "scope": "consolidated",
                    "direct": True,
                    "complete": False,
                    "claim_type": "observed",
                    "facts": [{
                        "kind": "lender_debt",
                        "lender": "Ngân hàng A",
                        "amount": "150000000",
                        "amount_unit": "vnd",
                        "period": "2025-12-31",
                        "aggregated_amount": True,
                        "aggregated_from": 2,
                    }],
                    "evidence_ids": ["lender-source"],
                },
            ),
            evidence=(_receipt("lender-source", period_end="2025-12-31"),),
            routing_metadata={"answer_authority": authority},
        )
        obligation = Obligation(
            "lender",
            "document_fact",
            entities=("NVL",),
            concept_id="lender_debt_ranking",
            operation="ranking",
        )

        final = compose_answer(answer, (obligation,))

        self.assertIn(
            "Các khoản vay được cộng theo tên bên cho vay; các chi nhánh cùng tên ngân hàng được cộng chung.",
            final.text,
        )
        self.assertIn("150.000.000 VND", final.text)
        self.assertTrue(guard_presentation(final, final))

    def test_financial_limitation_does_not_absorb_latest_gap_from_cash_goal(self):
        authority = {
            "residual_reasons": ["completeness_unverified", "latest_period_unverified"],
            "direct_obligation_ids": [],
            "partial_obligation_ids": ["collateral", "cash"],
            "unresolved_obligation_ids": [],
            "reference_claim_indices": [],
            "obligations": [
                {
                    "obligation_id": "collateral",
                    "concept_id": "collateral_assets",
                    "status": "partial",
                    "reasons": ["completeness_unverified"],
                    "unresolved": [],
                    "direct_claim_indices": [0],
                    "reference_claim_indices": [],
                },
                {
                    "obligation_id": "cash",
                    "concept_id": "cash_and_equivalents",
                    "status": "partial",
                    "reasons": ["latest_period_unverified"],
                    "unresolved": [],
                    "direct_claim_indices": [1],
                    "reference_claim_indices": [],
                },
            ],
        }
        answer = Answer(
            "partial",
            "",
            "document_explanation",
            claims=(
                {
                    "claim_id": "asset",
                    "obligation_id": "collateral",
                    "concept_id": "collateral_assets",
                    "ticker": "NVL",
                    "period_end": "2025-12-31",
                    "scope": "consolidated",
                    "direct": True,
                    "complete": False,
                    "facts": [{
                        "kind": "collateral",
                        "asset_or_project": "tài sản cố định hữu hình",
                        "relationship": "collateral_for_debt",
                    }],
                    "evidence_ids": ["asset-source"],
                },
                {
                    "claim_id": "cash",
                    "obligation_id": "cash",
                    "concept_id": "cash_and_equivalents",
                    "ticker": "NVL",
                    "label": "Tiền và tương đương tiền",
                    "value": "100",
                    "unit": "tỷ VND",
                    "period": "2025-12-31",
                    "evidence_ids": ["cash-source"],
                },
            ),
            evidence=(
                _receipt("asset-source", period_end="2025-12-31"),
                _receipt("cash-source", period_end="2025-12-31"),
            ),
            routing_metadata={"answer_authority": authority},
        )
        obligations = (
            Obligation("collateral", "document_fact", entities=("NVL",), concept_id="collateral_assets", operation="list"),
            Obligation("cash", "structured_fact", entities=("NVL",), concept_id="cash_and_equivalents"),
        )

        final = compose_answer(answer, obligations)

        self.assertIn(
            "Đây là phần tài sản tìm được trong báo cáo; chưa xác nhận được toàn bộ danh sách.",
            final.text,
        )
        self.assertIn("Chưa xác minh được dữ liệu mới nhất", final.text)
        self.assertNotIn(
            "Đây là phần tài sản tìm được trong báo cáo; chưa xác nhận được toàn bộ danh sách. Chưa xác nhận được đây là dữ liệu mới nhất đã công bố.",
            final.text,
        )
        self.assertTrue(guard_presentation(final, final))

    def test_same_topic_limitations_keep_latest_reason_with_its_issuer(self):
        authority = {
            "residual_reasons": ["completeness_unverified", "latest_period_unverified"],
            "direct_obligation_ids": [],
            "partial_obligation_ids": ["asset-a", "asset-b"],
            "unresolved_obligation_ids": [],
            "reference_claim_indices": [],
            "obligations": [
                {
                    "obligation_id": "asset-a",
                    "concept_id": "collateral_assets",
                    "status": "partial",
                    "reasons": ["completeness_unverified"],
                    "unresolved": [],
                    "direct_claim_indices": [0],
                    "reference_claim_indices": [],
                },
                {
                    "obligation_id": "asset-b",
                    "concept_id": "collateral_assets",
                    "status": "partial",
                    "reasons": ["latest_period_unverified"],
                    "unresolved": [],
                    "direct_claim_indices": [1],
                    "reference_claim_indices": [],
                },
            ],
        }
        claims = (
            {
                "claim_id": "asset-a-claim",
                "obligation_id": "asset-a",
                "concept_id": "collateral_assets",
                "ticker": "NVL",
                "period_end": "2025-12-31",
                "direct": True,
                "complete": False,
                "facts": [{
                    "kind": "collateral",
                    "asset_or_project": "bất động sản đầu tư",
                    "relationship": "collateral_for_debt",
                }],
                "evidence_ids": ["asset-a-source"],
            },
            {
                "claim_id": "asset-b-claim",
                "obligation_id": "asset-b",
                "concept_id": "collateral_assets",
                "ticker": "HPG",
                "period_end": "2025-12-31",
                "direct": True,
                "complete": False,
                "facts": [{
                    "kind": "collateral",
                    "asset_or_project": "tài sản cố định hữu hình",
                    "relationship": "collateral_for_debt",
                }],
                "evidence_ids": ["asset-b-source"],
            },
        )
        answer = Answer(
            "partial",
            "",
            "document_explanation",
            claims=claims,
            evidence=(
                _receipt("asset-a-source", period_end="2025-12-31"),
                _receipt("asset-b-source", period_end="2025-12-31"),
            ),
            routing_metadata={"answer_authority": authority},
        )
        obligations = (
            Obligation("asset-a", "document_fact", entities=("NVL",), concept_id="collateral_assets", operation="list"),
            Obligation("asset-b", "document_fact", entities=("HPG",), concept_id="collateral_assets", operation="list"),
        )

        final = compose_answer(answer, obligations)
        limitation = next(
            block["text"]
            for block in final.routing_metadata["presentation"]["blocks"]
            if block.get("kind") == "limitation"
        )

        self.assertIn("NVL — tài sản hoặc dự án dùng làm tài sản bảo đảm", limitation)
        self.assertIn("HPG — tài sản hoặc dự án dùng làm tài sản bảo đảm", limitation)
        self.assertIn(
            "HPG — tài sản hoặc dự án dùng làm tài sản bảo đảm: Đây là phần tài sản tìm được trong báo cáo; chưa xác nhận được toàn bộ danh sách. Chưa xác nhận được đây là dữ liệu mới nhất đã công bố.",
            limitation,
        )
        self.assertNotIn(
            "NVL — tài sản hoặc dự án dùng làm tài sản bảo đảm: Đây là phần tài sản tìm được trong báo cáo; chưa xác nhận được toàn bộ danh sách. Chưa xác nhận được đây là dữ liệu mới nhất đã công bố.",
            limitation,
        )
        self.assertTrue(guard_presentation(final, final))

    def test_shared_latest_reason_is_retained_for_financial_and_cash_goals(self):
        reason = "latest_period_unverified"
        authority = {
            "residual_reasons": [reason],
            "direct_obligation_ids": [],
            "partial_obligation_ids": [],
            "unresolved_obligation_ids": ["asset", "cash"],
            "reference_claim_indices": [],
            "obligations": [
                {
                    "obligation_id": "asset",
                    "concept_id": "collateral_assets",
                    "status": "insufficient",
                    "reasons": [reason],
                    "unresolved": [],
                    "direct_claim_indices": [],
                    "reference_claim_indices": [],
                },
                {
                    "obligation_id": "cash",
                    "concept_id": "cash_and_equivalents",
                    "operation": "lookup",
                    "status": "insufficient",
                    "reasons": [reason],
                    "unresolved": [],
                    "direct_claim_indices": [],
                    "reference_claim_indices": [],
                },
            ],
        }
        answer = Answer(
            "insufficient",
            "",
            "document_explanation",
            routing_metadata={"answer_authority": authority},
        )
        obligations = (
            Obligation("asset", "document_fact", concept_id="collateral_assets", operation="list"),
            Obligation("cash", "structured_fact", concept_id="cash_and_equivalents"),
        )

        final = compose_answer(answer, obligations)
        limitation = next(
            block["text"]
            for block in final.routing_metadata["presentation"]["blocks"]
            if block.get("kind") == "limitation"
        )

        self.assertEqual(limitation.count("dữ liệu mới nhất"), 2)
        self.assertIn("tài sản hoặc dự án dùng làm tài sản bảo đảm: Chưa xác nhận được đây là dữ liệu mới nhất đã công bố.", limitation)
        self.assertIn("(mục tiêu: tra cứu số liệu)", limitation)
        self.assertTrue(guard_presentation(final, final))
