"""Contract tests at normalization and publication boundaries (no I/O)."""

from dataclasses import replace
from datetime import date
from unittest import TestCase
from unittest.mock import patch

from ai_chat.application.answer_validation import _claim_rejections, validate_answer_obligations
from ai_chat.application.request_normalization import normalize_obligations
from ai_chat.application.financial_arithmetic import convert_value, evaluate_binary
from ai_chat.application.verification import bind_verified_claims
from ai_chat.domain.contracts import (
    Answer, AnswerRequirements, EvidenceReceipt, Obligation, TurnRequest,
)


class RequestObligationTests(TestCase):
    def setUp(self):
        self.request = TurnRequest("Còn riêng lẻ?", "canonical-test", ticker="VNM")
        self.requirements = AnswerRequirements(
            metric_keys=("cash_and_equivalents",),
            requested_period=date(2025, 12, 31),
            requested_scope="separate",
        )
        self.obligation = Obligation("cash", "document_fact", ("VNM",),
                                     requirements=self.requirements)

    def answer(self, *changes):
        claims = []
        receipts = []
        for index, change in enumerate(changes or ({},)):
            claim = {"claim_id": f"claim-{index}", "ticker": "VNM",
                     "metric": "cash_and_equivalents", "label": "Tiền và tương đương tiền",
                     "value": str(123 + index), "unit": "VND", "period": "2025-12-31",
                     "scope": "separate", "evidence_ids": [f"receipt-{index}"]}
            metadata = {"ticker": "VNM", "period": "2025-12-31", "scope": "separate",
                        "official_published_at": "2026-02-01"}
            claim.update({key: value for key, value in change.items() if key != "metadata"})
            metadata.update(change.get("metadata", {}))
            claims.append(claim)
            receipts.append(EvidenceReceipt(f"receipt-{index}", "typed_financial_table_cell",
                                            "fixture", f"claim-{index}", metadata))
        return Answer("full", "Bản thảo có cả giá trị đúng 123 và giá trị sai 999999.",
                      "document_explanation", tuple(claims), tuple(receipts))

    def validate(self, answer, obligation=None):
        return validate_answer_obligations(self.request, answer,
                                          obligations=(obligation or self.obligation,))

    def test_typed_requirements_are_honored_without_reparsing_terse_text(self):
        with patch("ai_chat.application.answer_validation.compile_answer_obligation", side_effect=AssertionError("publication must not parse")):
            result = self.validate(self.answer())
        self.assertEqual(result.state, "full")
        self.assertTrue(result.routing_metadata["semantic_validation"]["passed"])

    def test_wrong_entity_metric_scope_period_and_unit_are_removed(self):
        mutations = (
            {"ticker": "FPT", "metadata": {"ticker": "FPT"}},
            {"metric": "net_revenue"},
            {"scope": "consolidated", "metadata": {"scope": "consolidated"}},
            {"period": "2024-12-31", "metadata": {"period": "2024-12-31"}},
            {"unit": "shares"},
        )
        for mutation in mutations:
            with self.subTest(mutation=mutation):
                result = self.validate(self.answer({**mutation, "value": "999999"}))
                self.assertEqual(result.state, "insufficient")
                self.assertFalse(result.claims)
                self.assertFalse(result.evidence)
                self.assertNotIn("999999", result.text)

    def test_mixed_answer_keeps_only_correct_claim_and_its_evidence(self):
        result = self.validate(self.answer({}, {"value": "999999", "scope": "consolidated",
                                                "metadata": {"scope": "consolidated"}}))
        self.assertEqual(result.state, "partial")
        self.assertEqual([item["value"] for item in result.claims], ["123"])
        self.assertEqual([item.evidence_id for item in result.evidence], ["receipt-0"])
        self.assertIn("123", result.text)
        self.assertNotIn("999999", result.text)

    def test_requested_period_requires_a_known_claim_or_source_period(self):
        result = self.validate(self.answer({"period": None, "metadata": {"period": None}}))
        self.assertEqual(result.state, "insufficient")
        self.assertFalse(result.claims)
        self.assertEqual(self.validate(self.answer()).state, "full")

    def test_numeric_cell_cannot_borrow_a_document_period_when_cell_time_is_missing(self):
        answer = self.answer({"period": None, "metadata": {"period": None, "period_end": "2025-12-31"}})
        self.assertEqual(self.validate(answer).state, "insufficient")
        explicit_cell = self.answer({"period": None, "metadata": {"period": None, "period_end": "2026-03-31", "cell_period": "2025-12-31"}})
        self.assertEqual(self.validate(explicit_cell).state, "full")

    def test_financial_metric_requires_a_finite_numeric_value(self):
        for value in (None, "NaN", "Infinity", "-Infinity", True, "not a number"):
            with self.subTest(value=value):
                result = self.validate(self.answer({"value": value}))
                self.assertEqual(result.state, "insufficient")
                self.assertFalse(result.claims)
        zero = self.validate(self.answer({"value": "0"}))
        self.assertEqual(zero.state, "full")

    def test_matching_structured_metric_field_is_a_valid_numeric_value(self):
        answer = self.answer({"value": None, "cash_and_equivalents": "123"})
        self.assertEqual(self.validate(answer).state, "full")

    def test_same_period_end_does_not_make_ytd_a_quarterly_flow(self):
        req = replace(self.requirements, metric_keys=("net_revenue",), requested_period=date(2025, 9, 30), period_kind="quarter")
        obligation = replace(self.obligation, requirements=req)
        base = {"metric": "net_revenue", "label": "Doanh thu thuần", "period": "2025-09-30",
                "metadata": {"period": "2025-09-30"}}
        for kind, expected in (("quarter", "full"), ("year_to_date", "insufficient"), (None, "insufficient")):
            with self.subTest(kind=kind):
                answer = self.answer({**base, "metadata": {**base["metadata"], "period_kind": kind}})
                self.assertEqual(self.validate(answer, obligation).state, expected)

    def test_annual_flow_requires_annual_basis_not_q4_with_the_same_end_date(self):
        req = replace(self.requirements, metric_keys=("net_revenue",), period_kind="annual")
        obligation = replace(self.obligation, requirements=req)
        for kind, expected in (("annual", "full"), ("quarter", "insufficient"), (None, "insufficient")):
            with self.subTest(kind=kind):
                answer = self.answer({"metric": "net_revenue", "label": "Doanh thu thuần", "metadata": {"period_kind": kind}})
                self.assertEqual(self.validate(answer, obligation).state, expected)

    def test_point_in_time_balance_does_not_need_flow_period_kind(self):
        obligation = replace(self.obligation, requirements=replace(self.requirements, period_kind="quarter"))
        self.assertEqual(self.validate(self.answer(), obligation).state, "full")

    def test_explicit_receipt_attributes_cannot_disagree_with_claim(self):
        mutations = (
            {"period": "2024-12-31"}, {"cell_period": "2024-12-31"},
            {"unit": "shares"}, {"metric": "net_revenue"},
            {"field_code": "isa3"}, {"row_path": ["Doanh thu thuần"]},
        )
        for metadata in mutations:
            with self.subTest(metadata=metadata):
                answer = bind_verified_claims(self.answer({"metadata": metadata}))
                result = self.validate(answer)
                self.assertEqual(result.state, "insufficient")
                self.assertFalse(result.claims)

    def test_document_year_can_differ_from_its_comparative_cell_year(self):
        obligation = replace(self.obligation, requirements=replace(self.requirements, requested_period=date(2024, 12, 31)))
        answer = self.answer({"period": "2024-12-31", "metadata": {
            "period": "2024-12-31", "period_end": "2025-12-31", "unit": "VND", "row_path": ["Tiền và tương đương tiền"]}})
        self.assertEqual(self.validate(answer, obligation).state, "full")

    def test_canonical_financial_prose_is_built_only_from_approved_claims(self):
        result = self.validate(self.answer())
        self.assertEqual(result.state, "full")
        self.assertIn("123", result.text)
        self.assertNotIn("999999", result.text)

    def test_canonical_render_keeps_period_year_and_structured_fallback_disclosure(self):
        obligation = replace(self.obligation, requirements=replace(self.requirements, requested_period=date(2023, 12, 31)))
        answer = self.answer({"period": "Q4", "year": 2023, "period_fallback_applied": True,
                              "metadata": {"period": "Q4", "year": 2023}})
        result = self.validate(answer, obligation)
        self.assertEqual(result.state, "full")
        self.assertIn("Q4/2023", result.text)
        self.assertIn("kỳ gần nhất", result.text)
        self.assertNotIn("999999", result.text)

    def test_financial_rerender_retains_curated_education_content(self):
        from ai_chat.application.education import default_education_resolver
        financial = self.answer()
        education = default_education_resolver().answer("ROE là gì?", "vi")
        answer = bind_verified_claims(replace(financial, claims=financial.claims + education.claims,
                                              evidence=financial.evidence + education.evidence,
                                              text=financial.text + "\n" + education.text))
        result = validate_answer_obligations(self.request, answer, obligations=(self.obligation, Obligation("education", "education")))
        self.assertEqual(result.state, "full")
        self.assertIn("ROE", result.text)
        self.assertNotIn("999999", result.text)

    def test_verified_unit_conversion_allows_source_and_display_scales_to_differ(self):
        original = self.answer({"metadata": {"unit": "VND"}})
        source = dict(original.claims[0])
        converted = convert_value(source["value"], "VND", "billion VND")
        claim = {**source, "value": str(converted.value), "unit": "billion VND", "unit_conversion": {
            "source_claim": source, "source_value": source["value"], "source_unit": "VND",
            "target_unit": "billion VND", "factor": str(converted.factor)}}
        obligation = replace(self.obligation, requirements=replace(self.requirements, requested_unit="billion VND"))
        answer = replace(original, claims=(claim,))
        self.assertEqual(self.validate(answer, obligation).state, "full")
        wrong = replace(answer, claims=({**claim, "value": "999999"},))
        self.assertEqual(self.validate(wrong, obligation).state, "insufficient")

    def test_unknown_financial_requirement_is_not_a_validation_pass(self):
        obligation = replace(self.obligation, requirements=AnswerRequirements(
            unresolved=("financial_requirement_unresolved",)))
        result = self.validate(self.answer(), obligation)
        self.assertEqual(result.state, "insufficient")
        self.assertFalse(result.claims)
        self.assertFalse(result.routing_metadata["semantic_validation"]["passed"])

    def test_explicit_cutoff_requires_publication_date_for_each_claim(self):
        obligation = replace(self.obligation, requirements=replace(self.requirements, knowledge_as_of="2026-03-31"))
        self.assertEqual(self.validate(self.answer(), obligation).state, "full")
        for publication in (None, "2026-04-01"):
            with self.subTest(publication=publication):
                result = self.validate(self.answer({"metadata": {"official_published_at": publication,
                                                                   "available_at": "2026-01-01"}}), obligation)
                self.assertEqual(result.state, "insufficient")
                self.assertFalse(result.claims)

    def test_cutoff_keeps_known_source_and_filters_unknown_source(self):
        obligation = replace(self.obligation, requirements=replace(self.requirements, knowledge_as_of="2026-03-31"))
        result = self.validate(self.answer({}, {"value": "999999", "metadata": {"official_published_at": None}}), obligation)
        self.assertEqual(result.state, "partial")
        self.assertEqual(len(result.claims), 1)
        self.assertNotIn("999999", result.text)

    def test_requested_display_unit_is_not_satisfied_by_unconverted_number(self):
        obligation = replace(self.obligation, requirements=replace(self.requirements, requested_unit="billion VND"))
        self.assertEqual(self.validate(self.answer(), obligation).state, "insufficient")
        self.assertEqual(self.validate(self.answer({"unit": "tỷ đồng"}), obligation).state, "full")

    def test_cache_does_not_skip_changed_requirements_or_changed_claims(self):
        first = self.validate(self.answer())
        different = replace(self.obligation, requirements=replace(self.requirements, requested_scope="consolidated"))
        self.assertEqual(self.validate(first, different).state, "insufficient")
        tampered = replace(first, claims=({**first.claims[0], "metric": "net_revenue"},))
        self.assertEqual(self.validate(tampered).state, "insufficient")
        repeated = self.validate(first)
        self.assertEqual(first, repeated)

    def test_each_requested_discrete_period_is_required(self):
        req = replace(self.requirements, requested_period=None,
                      requested_periods=(date(2024, 12, 31), date(2025, 12, 31)),
                      operation="period_comparison")
        obligation = replace(self.obligation, requirements=req)
        self.assertEqual(self.validate(self.answer(), obligation).state, "partial")
        both = self.answer({}, {"period": "2024-12-31", "metadata": {"period": "2024-12-31"}})
        self.assertEqual(self.validate(both, obligation).state, "full")

    def test_q019_receivable_balance_does_not_satisfy_counterparty_and_risk_facets(self):
        request = TurnRequest("VHM Phải thu khách hàng tăng tập trung ở những đối tác nào? Những khoản đó có quá hạn, không có tài sản bảo đảm, được gia hạn hoặc phải trích lập dự phòng không?", "q019", ticker="VHM")
        obligations = normalize_obligations(request, (Obligation("receivable", "document_fact", ("VHM",), concept_id="receivables"),))
        required = {facet.facet_id for facet in obligations[0].requirements.facets}
        self.assertEqual(required, {"receivable_counterparties", "receivable_overdue", "receivable_unsecured", "receivable_extended", "receivable_provision"})
        answer = self.answer({"ticker": "VHM", "metric": "trade_receivables", "label": "Phải thu khách hàng",
                              "metadata": {"ticker": "VHM"}})
        result = validate_answer_obligations(request, answer, obligations=obligations)
        self.assertEqual(result.state, "partial")
        self.assertIn("missing_facets", result.routing_metadata["semantic_validation"]["failures"])

    def test_derived_percentage_uses_valid_operands_with_financial_units(self):
        source = self.answer({}, {"period": "2024-12-31", "value": "100", "metadata": {"period": "2024-12-31"}})
        derived = {"claim_id": "derived", "ticker": "VNM", "metric": "cash_and_equivalents",
                   "claim_type": "derived", "operation": "percentage_change", "value": "23", "unit": "%",
                   "operands": list(source.claims), "formula": "(123 - 100) / 100 * 100",
                   "evidence_ids": [item.evidence_id for item in source.evidence]}
        req = replace(self.requirements, requested_period=None,
                      requested_periods=(date(2024, 12, 31), date(2025, 12, 31)), operation="percentage_change", operand_order="latest_first")
        answer = replace(source, claims=(derived,), text="Tăng 23%.")
        result = self.validate(answer, replace(self.obligation, requirements=req))
        self.assertEqual(result.state, "full")
        wrong_operands = [{**source.claims[0], "ticker": "FPT"}, source.claims[1]]
        rejected = self.validate(replace(answer, claims=({**derived, "operands": wrong_operands},)),
                                 replace(self.obligation, requirements=req))
        self.assertEqual(rejected.state, "insufficient")
        tampered = replace(answer, claims=({**derived, "value": "999999"},))
        self.assertEqual(self.validate(tampered, replace(self.obligation, requirements=req)).state, "insufficient")
        reversed_operands = list(reversed(source.claims))
        reversed_value = evaluate_binary("percentage_change", reversed_operands).value
        reversed_answer = replace(answer, claims=({**derived, "operands": reversed_operands, "value": str(reversed_value)},))
        self.assertEqual(self.validate(reversed_answer, replace(self.obligation, requirements=req)).state, "insufficient")

    def test_cross_scope_difference_keeps_each_operand_bound_to_its_scope(self):
        source = self.answer({}, {"scope": "consolidated", "metadata": {"scope": "consolidated"}})
        derived = {"claim_id": "derived", "ticker": "VNM", "metric": "cash_and_equivalents",
                   "claim_type": "derived", "operation": "difference", "value": "-1", "unit": "VND",
                   "operands": list(source.claims), "formula": "123 - 124",
                   "evidence_ids": [item.evidence_id for item in source.evidence]}
        separate = replace(self.obligation, requirements=replace(self.requirements, operation="difference"))
        consolidated = replace(separate, obligation_id="cash:consolidated",
                               requirements=replace(separate.requirements, requested_scope="consolidated"))
        result = validate_answer_obligations(self.request, replace(source, claims=(derived,), text="Chênh lệch 1 VND."),
                                            obligations=(separate, consolidated))
        self.assertEqual(result.state, "full")


class NormalizationTests(TestCase):
    def test_financial_metrics_do_not_leak_into_education_obligation(self):
        request = TurnRequest("Tiền và tương đương tiền của VNM năm 2025 bao nhiêu? Giải thích khái niệm này.", "education")
        normalized = normalize_obligations(request, (Obligation("definition", "education"),
            Obligation("cash", "document_fact", ("VNM",), concept_id="cash")))
        education_requirements = normalized[0].requirements
        self.assertIsNotNone(education_requirements)
        self.assertFalse(education_requirements.metric_keys)
        self.assertFalse(education_requirements.facets)
        self.assertFalse(education_requirements.required_concepts)
        self.assertFalse(education_requirements.requested_periods)
        self.assertIsNone(education_requirements.requested_period)
        self.assertTrue(education_requirements.output_requirements)
        self.assertTrue(all(component.component_kind == "education"
                            for component in education_requirements.output_requirements))
        self.assertEqual(normalized[1].requirements.metric_keys, ("cash_and_equivalents",))

    def test_two_scopes_become_two_explicit_requirements(self):
        request = TurnRequest("Tiền và tương đương tiền VNM hợp nhất và riêng lẻ tại 31/12/2025", "scopes")
        normalized = normalize_obligations(request, (Obligation("cash", "document_fact", ("VNM",)),))
        self.assertEqual([item.requirements.requested_scope for item in normalized], ["consolidated", "separate"])
        self.assertEqual(len({item.obligation_id for item in normalized}), 2)

    def test_metrics_are_assigned_to_matching_obligations(self):
        request = TurnRequest("Tiền và tương đương tiền và doanh thu thuần VNM năm 2025", "two-metrics")
        normalized = normalize_obligations(request, (
            Obligation("cash", "document_fact", ("VNM",), concept_id="cash"),
            Obligation("revenue", "structured_fact", ("VNM",), concept_id="net_revenue"),
        ))
        self.assertEqual(normalized[0].requirements.metric_keys, ("cash_and_equivalents",))
        self.assertEqual(normalized[1].requirements.metric_keys, ("net_revenue",))

    def test_resolved_followup_text_is_compiled_at_normalization_boundary(self):
        request = TurnRequest("Còn riêng lẻ?", "followup", context={"resolved_query_text": "Tiền và tương đương tiền của VNM riêng lẻ tại 31/12/2025"})
        normalized = normalize_obligations(request, (Obligation("cash", "document_fact", ("VNM",)),))
        self.assertEqual(normalized[0].requirements.metric_keys, ("cash_and_equivalents",))
        self.assertEqual(normalized[0].requirements.requested_scope, "separate")

    def test_semantic_operation_and_discrete_years_are_preserved(self):
        request = TurnRequest("So sánh doanh thu thuần FPT năm 2024 và 2025", "comparison")
        normalized = normalize_obligations(request, (Obligation("revenue", "comparison", ("FPT",), operation="difference"),))
        self.assertEqual(normalized[0].operation, "difference")
        self.assertEqual(normalized[0].requirements.operation, "difference")
        self.assertEqual(normalized[0].requirements.requested_periods, (date(2024, 12, 31), date(2025, 12, 31)))
        self.assertIsNone(normalized[0].requirements.requested_period)

    def test_quarter_and_ytd_ambiguity_is_retained(self):
        request = TurnRequest("Doanh thu thuần MWG quý 3/2025 và lũy kế năm 2025", "period-kind")
        normalized = normalize_obligations(request, (Obligation("revenue", "document_fact", ("MWG",)),))
        self.assertIn("quarter_and_ytd_semantics_unresolved", normalized[0].requirements.unresolved)

    def test_explicit_period_kind_overrides_stale_annual_intent_and_semantic_gate(self):
        annual_claim = {
            "claim_id": "msn-revenue-2025",
            "claim_type": "reported",
            "ticker": "MSN",
            "metric": "net_revenue",
            "label": "Doanh thu thuần",
            "value": "81621329000000",
            "unit": "VND",
            "period": "2025-12-31",
            "scope": "consolidated",
            "evidence_ids": ["annual-revenue-cell"],
        }
        annual_receipt = EvidenceReceipt(
            "annual-revenue-cell",
            "typed_financial_table_cell",
            "sha256:msn-2025:cell",
            "msn-revenue-2025",
            {
                "ticker": "MSN",
                "period": "2025-12-31",
                "period_kind": "annual",
                "scope": "consolidated",
                "unit": "VND",
            },
        )
        cases = (
            ("Doanh thu thuần quý 4 năm 2025 của MSN", "quarter", date(2025, 12, 31), "annual"),
            ("Doanh thu thuần quý 1 năm 2025 của MSN", "quarter", date(2025, 3, 31), "annual"),
            ("Doanh thu thuần năm 2025 của MSN", "annual", date(2025, 12, 31), "quarter"),
            ("Doanh thu thuần lũy kế năm 2025 của MSN", "year_to_date", date(2025, 12, 31), "annual"),
        )
        for text, expected_kind, expected_period, inherited_kind in cases:
            with self.subTest(text=text):
                request = TurnRequest(text, "period-kind-precedence", ticker="MSN")
                stale_requirements = AnswerRequirements(
                    metric_keys=("net_revenue",),
                    requested_period=date(2025, 12, 31),
                    requested_scope="consolidated",
                    period_kind=inherited_kind,
                )
                normalized, = normalize_obligations(
                    request,
                    (Obligation(
                        "revenue",
                        "document_fact",
                        ("MSN",),
                        concept_id="net_revenue",
                        requirements=stale_requirements,
                    ),),
                )
                self.assertEqual(normalized.requirements.period_kind, expected_kind)
                self.assertEqual(normalized.requirements.requested_period, expected_period)
                reasons = _claim_rejections(
                    annual_claim, (annual_receipt,), normalized
                )
                if expected_kind == "annual":
                    self.assertNotIn("period_kind_unverified", reasons)
                    self.assertNotIn("period_kind_mismatch", reasons)
                else:
                    self.assertIn("period_kind_mismatch", reasons)

    def test_mixed_explicit_period_kinds_fail_closed_without_inherited_kind(self):
        prior = AnswerRequirements(
            metric_keys=("net_revenue",),
            requested_period=date(2025, 12, 31),
            period_kind="annual",
        )

        q4, = normalize_obligations(
            TurnRequest("Doanh thu thuần quý 4 năm 2025 của MSN", "q4-year-qualifier", ticker="MSN"),
            (Obligation("revenue", "document_fact", ("MSN",), concept_id="net_revenue", requirements=prior),),
        )
        self.assertEqual(q4.requirements.period_kind, "quarter")
        self.assertEqual(q4.requirements.requested_period, date(2025, 12, 31))
        self.assertNotIn("mixed_period_kinds_unresolved", q4.requirements.unresolved)

        mixed, = normalize_obligations(
            TurnRequest("Doanh thu thuần năm 2025 và quý 1 năm 2026 của MSN", "mixed-year-quarter", ticker="MSN"),
            (Obligation("revenue", "document_fact", ("MSN",), concept_id="net_revenue", requirements=prior),),
        )
        self.assertIsNone(mixed.requirements.period_kind)
        self.assertIsNone(mixed.requirements.requested_period)
        self.assertEqual(
            mixed.requirements.requested_periods,
            (date(2025, 12, 31), date(2026, 3, 31)),
        )
        self.assertIn("mixed_period_kinds_unresolved", mixed.requirements.unresolved)

        quarter_ytd, = normalize_obligations(
            TurnRequest("Doanh thu thuần quý 4 năm 2025 và lũy kế năm 2025 của MSN", "mixed-quarter-ytd", ticker="MSN"),
            (Obligation("revenue", "document_fact", ("MSN",), concept_id="net_revenue", requirements=prior),),
        )
        self.assertIsNone(quarter_ytd.requirements.period_kind)
        self.assertIn("mixed_period_kinds_unresolved", quarter_ytd.requirements.unresolved)
        self.assertIn("quarter_and_ytd_semantics_unresolved", quarter_ytd.requirements.unresolved)

    def test_unknown_metric_is_recorded_instead_of_empty_success(self):
        normalized = normalize_obligations(TurnRequest("Chỉ tiêu chưa ánh xạ", "unknown"),
            (Obligation("unknown", "document_fact", ("SSI",)),))
        self.assertIn("financial_requirement_unresolved", normalized[0].requirements.unresolved)

    def test_governed_semantic_metric_survives_unknown_parser_wording(self):
        normalized = normalize_obligations(TurnRequest("Quy mô phần sở hữu được ghi nhận của công ty?", "semantic-alias"),
            (Obligation("assets", "structured_fact", ("FPT",), concept_id="total_assets"),))
        self.assertEqual(normalized[0].requirements.metric_keys, ("total_assets",))
        self.assertNotIn("financial_requirement_unresolved", normalized[0].requirements.unresolved)

    def test_semantic_and_explicit_metric_conflict_is_not_silently_overridden(self):
        normalized = normalize_obligations(TurnRequest("Doanh thu thuần FPT năm 2025", "metric-conflict"),
            (Obligation("assets", "structured_fact", ("FPT",), concept_id="total_assets"),))
        self.assertIn("semantic_metric_conflict", normalized[0].requirements.unresolved)

    def test_roman_and_numeric_quarters_have_same_period_semantics(self):
        variants = []
        for quarter in ("quý III/2025", "quý 3/2025", "Q3/2025"):
            normalized = normalize_obligations(TurnRequest(f"Doanh thu thuần MWG {quarter}", "quarter"),
                (Obligation("revenue", "document_fact", ("MWG",)),))
            variants.append(normalized[0].requirements)
        self.assertTrue(all(item.requested_periods == (date(2025, 9, 30),) for item in variants))
        self.assertTrue(all(item.period_kind == "quarter" for item in variants))

    def test_scope_order_preserves_requested_subtraction_direction(self):
        normalized = normalize_obligations(TurnRequest("Tiền và tương đương tiền VNM riêng lẻ trừ hợp nhất năm 2025", "scope-order"),
            (Obligation("cash", "document_fact", ("VNM",)),))
        self.assertEqual([item.requirements.requested_scope for item in normalized], ["separate", "consolidated"])
        self.assertTrue(all(item.requirements.operation == "difference" for item in normalized))

    def test_dgw_three_revenue_fields_do_not_collapse_to_net_revenue(self):
        normalized = normalize_obligations(TurnRequest("DGW doanh thu bán hàng và cung cấp dịch vụ, các khoản giảm trừ doanh thu và doanh thu thuần năm 2025", "dgw"),
            (Obligation("revenue", "document_fact", ("DGW",)),))
        self.assertIn("net_revenue", normalized[0].requirements.metric_keys)
        self.assertEqual({facet.facet_id for facet in normalized[0].requirements.facets}, {"gross_revenue", "revenue_deductions"})

    def test_explicit_subtraction_preserves_the_requested_year_order(self):
        normalized = normalize_obligations(TurnRequest("Doanh thu thuần FPT năm 2024 trừ năm 2025", "ordered-difference"),
            (Obligation("revenue", "comparison", ("FPT",)),))
        req = normalized[0].requirements
        self.assertEqual(req.operation, "difference")
        self.assertEqual(req.operand_order, "as_requested")
        self.assertEqual(req.requested_periods, (date(2024, 12, 31), date(2025, 12, 31)))

    def test_ratio_keeps_operand_order_and_mixed_date_formats_keep_text_order(self):
        normalized = normalize_obligations(TurnRequest("Tỷ lệ tổng tài sản FPT 2024-12-31 trên 31/12/2025", "ordered-ratio"),
            (Obligation("assets", "comparison", ("FPT",), operation="ratio"),))
        req = normalized[0].requirements
        self.assertEqual(req.operand_order, "as_requested")
        self.assertEqual(req.requested_periods, (date(2024, 12, 31), date(2025, 12, 31)))

    def test_temporal_percentage_change_explicitly_requests_latest_first(self):
        normalized = normalize_obligations(TurnRequest("Doanh thu thuần FPT năm 2024 và 2025 thay đổi bao nhiêu phần trăm?", "temporal-change"),
            (Obligation("revenue", "comparison", ("FPT",), operation="percentage_change"),))
        self.assertEqual(normalized[0].requirements.operand_order, "latest_first")
