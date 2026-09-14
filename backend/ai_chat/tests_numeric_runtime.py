"""Focused regressions for deterministic scalar display and arithmetic."""

from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_FLOOR, ROUND_HALF_EVEN, ROUND_HALF_UP, localcontext

from django.test import SimpleTestCase

from ai_chat.application.answer_composition import compose_answer, guard_presentation
from ai_chat.application.answer_validation import reconcile_answer_obligations, validate_answer_obligations
from ai_chat.application.financial_arithmetic import (
    ArithmeticError,
    canonical_unit,
    convert_value,
    display_unit,
    evaluate_binary,
    unit_spec,
)
from ai_chat.application.presenter import format_claim_value
from ai_chat.domain.contracts import Answer, AnswerRequirements, EvidenceReceipt, Obligation, TurnRequest


def _percentage_receipt(evidence_id: str, period_end: str) -> EvidenceReceipt:
    return EvidenceReceipt(
        evidence_id=evidence_id,
        source_type="document_chunk",
        source_ref=f"urn:{evidence_id}",
        claim_scope=evidence_id,
        metadata={
            "metric": "gross_margin",
            "period_end": period_end,
            "scope": "consolidated",
            "ticker": "MSN",
            "unit": "%",
        },
    )


class NumericRuntimeRegressionTests(SimpleTestCase):
    def test_margin_coordinate_requests_use_canonical_note_route(self):
        """R1's scalar projection must not hide the requested note basis."""
        from ai_chat.application.routing import CoverageResolver
        from ai_chat.infrastructure.local_structured import LocalStructuredFinancialRepository

        obligation = Obligation(
            "margin-coordinate",
            "structured_fact",
            entities=("SSI",),
            concept_id="margin_lending",
            query_text="Giá trị ghi sổ cho vay ký quỹ SSI cuối năm 2025",
            requirements=AnswerRequirements(
                metric_keys=("margin_lending",),
                requested_period=date(2025, 12, 31),
            ),
        )
        repository = LocalStructuredFinancialRepository(corpus_id="unused")
        resolver = CoverageResolver(
            document_probe=lambda _document: True,
            structured_probe=repository.probe_coverage,
        )

        candidates = resolver.candidates(obligation)

        self.assertEqual([candidate.route_id for candidate in candidates], ["R1", "R2"])
        self.assertEqual([candidate.coverage for candidate in candidates], ["none", "exact"])
        self.assertEqual(
            max(candidates, key=lambda candidate: {"none": 0, "exact": 3}[candidate.coverage]).route_id,
            "R2",
        )

    def test_negative_fraction_keeps_sign_after_grouping(self):
        self.assertEqual(format_claim_value("-0.5", "%"), "-0,5 %")
        self.assertEqual(format_claim_value("-1234.5", "%"), "-1.234,5 %")

    def test_rounding_is_independent_of_ambient_decimal_context(self):
        rendered = []
        for rounding, precision in ((ROUND_HALF_EVEN, 28), (ROUND_HALF_UP, 3), (ROUND_FLOOR, 2)):
            with localcontext() as context:
                context.prec = precision
                context.rounding = rounding
                rendered.append(format_claim_value("2.345", "%"))
        self.assertEqual(rendered, ["2,34 %", "2,34 %", "2,34 %"])

    def test_formatter_quantizer_does_not_use_ambient_traps_or_exponents(self):
        with localcontext() as context:
            context.prec = 1
            context.Emin = -1
            context.Emax = 1
            context.traps[InvalidOperation] = True
            self.assertEqual(format_claim_value("2.345", "%"), "2,34 %")

    def test_huge_finite_scalar_falls_back_to_safe_string(self):
        value = "99999999999999999999999999999999999999.99"
        rendered = format_claim_value(value, "%")
        self.assertIsInstance(rendered, str)
        self.assertEqual(
            rendered,
            "99.999.999.999.999.999.999.999.999.999.999.999.999,99 %",
        )

    def test_very_long_finite_scalar_does_not_depend_on_int_string_limit(self):
        rendered = format_claim_value("9" * 5001, "%")
        self.assertTrue(rendered.endswith(" %"))
        self.assertEqual(rendered.count("."), 1666)
        self.assertTrue(rendered.startswith("999.999."))

    def test_tiny_nonzero_scalar_keeps_detail_instead_of_exact_zero(self):
        self.assertEqual(format_claim_value("0.0001", "%"), "0,0001 %")
        self.assertEqual(format_claim_value("-0.0001", "%"), "-0,0001 %")

    def test_missing_dash_and_boolean_remain_non_numeric(self):
        self.assertEqual(format_claim_value(None, "%"), "None")
        self.assertEqual(format_claim_value("-", "%"), "-")
        self.assertEqual(format_claim_value(True, "%"), "True")
        self.assertEqual(format_claim_value("0", "%"), "0 %")

    def test_vnd_display_scale_is_stable(self):
        self.assertEqual(format_claim_value("38616232016646", "VND"), "38.616,2 tỷ VND")
        self.assertEqual(format_claim_value("38616232016646", "dong"), "38.616,2 tỷ VND")

    def test_percentage_difference_is_percentage_points(self):
        result = evaluate_binary(
            "difference",
            ({"value": "5", "unit": "%"}, {"value": "3", "unit": "%"}),
        )
        self.assertEqual(result.value, Decimal("2"))
        self.assertEqual(result.unit, "percentage points")
        self.assertEqual(result.formula, "5 - 3")
        self.assertEqual(
            evaluate_binary(
                "difference",
                ({"value": "5", "unit": "%"}, {"value": "3", "unit": "%"}),
                target_unit="pp",
            ).unit,
            "percentage points",
        )

    def test_percentage_points_are_distinct_from_percent_in_registry(self):
        self.assertEqual(unit_spec("%"), ("%", Decimal("1")))
        self.assertEqual(unit_spec("điểm phần trăm"), ("percentage points", Decimal("1")))
        self.assertEqual(canonical_unit("pp"), "percentage points")
        self.assertEqual(canonical_unit("percentage-point"), "percentage points")
        self.assertEqual(display_unit("percentage points"), "điểm phần trăm")
        self.assertEqual(format_claim_value("2", "percentage points"), "2 điểm phần trăm")
        self.assertEqual(format_claim_value("2", "pp"), "2 điểm phần trăm")
        with self.assertRaisesRegex(ArithmeticError, "incompatible_conversion_units"):
            convert_value("2", "percentage points", "%")
        with self.assertRaisesRegex(ArithmeticError, "incompatible_operand_units"):
            evaluate_binary(
                "difference",
                ({"value": "5", "unit": "%"}, {"value": "3", "unit": "pp"}),
            )

    def test_large_subtraction_is_exact_under_low_ambient_precision(self):
        with localcontext() as context:
            context.prec = 3
            context.rounding = ROUND_FLOOR
            context.Emin = -1
            context.Emax = 1
            context.traps[InvalidOperation] = True
            result = evaluate_binary(
                "difference",
                ({"value": "1e30", "unit": "VND"}, {"value": "0.1", "unit": "VND"}),
            )
        self.assertEqual(result.value, Decimal("999999999999999999999999999999.9"))

    def test_division_keeps_stable_precision_under_ambient_context(self):
        values = []
        for rounding, precision in ((ROUND_HALF_EVEN, 28), (ROUND_HALF_UP, 3), (ROUND_FLOOR, 2)):
            with localcontext() as context:
                context.prec = precision
                context.rounding = rounding
                values.append(
                    evaluate_binary(
                        "ratio",
                        ({"value": "1", "unit": "VND"}, {"value": "3", "unit": "VND"}),
                    ).value
                )
        self.assertEqual(values, [Decimal("0.3333333333333333333333333333")] * 3)

    def test_conversion_keeps_stable_precision_under_ambient_context(self):
        with localcontext() as context:
            context.prec = 2
            context.rounding = ROUND_FLOOR
            result = convert_value("38616232016646", "VND", "billion VND")
        self.assertEqual(result.value, Decimal("38616.232016646"))
        self.assertEqual(result.factor, Decimal("1E-9"))

    def test_percentage_difference_contract_runs_validate_reconcile_compose(self):
        obligation = Obligation(
            "margin-difference",
            "comparison",
            entities=("MSN",),
            operation="difference",
            requirements=AnswerRequirements(
                metric_keys=("gross_margin",),
                operation="difference",
                requested_periods=(date(2024, 12, 31), date(2025, 12, 31)),
            ),
        )
        operands = [
            {
                "claim_type": "source",
                "metric": "gross_margin",
                "ticker": "MSN",
                "value": "5",
                "unit": "%",
                "period": "2024-12-31",
                "scope": "consolidated",
                "evidence_ids": ["e-margin-2024"],
            },
            {
                "claim_type": "source",
                "metric": "gross_margin",
                "ticker": "MSN",
                "value": "3",
                "unit": "%",
                "period": "2025-12-31",
                "scope": "consolidated",
                "evidence_ids": ["e-margin-2025"],
            },
        ]
        evidence = (
            _percentage_receipt("e-margin-2024", "2024-12-31"),
            _percentage_receipt("e-margin-2025", "2025-12-31"),
        )

        def answer(result_unit: str) -> Answer:
            return Answer(
                "full",
                "",
                "financial_fact",
                claims=(
                    {
                        "claim_id": "margin-difference-1",
                        "obligation_id": "margin-difference",
                        "claim_type": "derived",
                        "operation": "difference",
                        "metric": "gross_margin",
                        "ticker": "MSN",
                        "value": "2",
                        "unit": result_unit,
                        "period": "2025-12-31",
                        "scope": "consolidated",
                        "operands": operands,
                        "evidence_ids": ["e-margin-2024", "e-margin-2025"],
                    },
                ),
                evidence=evidence,
            )

        request = TurnRequest(
            "Biên lợi nhuận gộp năm 2024 trừ năm 2025",
            "numeric-runtime-pp",
        )
        valid = validate_answer_obligations(request, answer("percentage points"), obligations=(obligation,))
        self.assertEqual(valid.state, "full")
        reconciled = reconcile_answer_obligations(valid, (obligation,))
        composed = compose_answer(reconciled, (obligation,))
        self.assertEqual(composed.state, "full")
        self.assertIn("2 điểm phần trăm", composed.text)
        self.assertTrue(guard_presentation(composed, composed))

        wrong_dimension = validate_answer_obligations(request, answer("%"), obligations=(obligation,))
        self.assertEqual(wrong_dimension.state, "insufficient")
        self.assertIn(
            "claims_rejected",
            wrong_dimension.routing_metadata["semantic_validation"]["failures"],
        )
