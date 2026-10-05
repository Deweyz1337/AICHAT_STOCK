"""Regression checks for the SSI margin-loan post-compose delivery gate."""

from __future__ import annotations

from django.test import SimpleTestCase

from ai_chat.application.answer_delivery import validate_postcompose_delivery
from ai_chat.domain.contracts import (
    Answer,
    AnswerRequirements,
    EvidenceReceipt,
    Obligation,
    OutputRequirement,
)


_VALUE = "38616232016646"
_PERIOD = "2025-12-31"


def _obligation() -> Obligation:
    return Obligation(
        obligation_id="semantic-1",
        kind="structured_fact",
        entities=("SSI",),
        concept_id="margin_lending",
        period=_PERIOD,
        operation="lookup",
        query_text="Dư nợ cho vay ký quỹ SSI tại 31/12/2025 theo giá trị ghi sổ là bao nhiêu?",
        requirements=AnswerRequirements(
            metric_keys=("margin_lending",),
            operation="lookup",
            output_requirements=(
                OutputRequirement(
                    requirement_id="semantic-1:result",
                    goal_id="semantic-1",
                    component_kind="result",
                    originating_clause="Nêu kết quả dư nợ cho vay ký quỹ SSI.",
                ),
            ),
        ),
    )


def _answer(text: str) -> Answer:
    evidence_id = "ssi-margin-evidence"
    return Answer(
        state="full",
        text=text,
        capability_id="document_explanation",
        claims=(
            {
                "claim_id": "ssi-margin-claim",
                "obligation_id": "semantic-1",
                "claim_type": "observed",
                "metric": "margin_lending",
                "label": "Dư nợ cho vay ký quỹ",
                "subject": "Cho vay hoạt động ký quỹ (1)",
                "ticker": "SSI",
                "period": _PERIOD,
                "value": _VALUE,
                "unit": "VND",
                "evidence_ids": [evidence_id],
            },
        ),
        evidence=(
            EvidenceReceipt(
                evidence_id=evidence_id,
                source_type="typed_financial_table_cell",
                source_ref="fixture:ssi:margin",
                claim_scope="ssi-margin-claim",
                metadata={"ticker": "SSI", "period": _PERIOD, "unit": "VND"},
            ),
        ),
    )


class MarginLoanDeliveryTests(SimpleTestCase):
    def test_rendered_margin_alias_and_scaled_vnd_value_are_accepted(self):
        acceptance = validate_postcompose_delivery(
            _answer("Cho vay margin của SSI là 38.616,2 tỷ VND. (kỳ 2025-12-31, hợp nhất)"),
            (_obligation(),),
        )

        self.assertTrue(acceptance.valid, acceptance.as_dict())
        self.assertEqual(acceptance.delivery_missing_reasons, ())

    def test_wrong_value_is_still_a_delivery_failure(self):
        acceptance = validate_postcompose_delivery(
            _answer("Cho vay margin của SSI là 38.616,3 tỷ VND. (kỳ 2025-12-31, hợp nhất)"),
            (_obligation(),),
        )

        self.assertFalse(acceptance.valid)
        self.assertEqual(acceptance.delivery_missing_reasons, ("delivery_missing_result",))

    def test_wrong_currency_is_still_a_delivery_failure(self):
        acceptance = validate_postcompose_delivery(
            _answer("Cho vay margin của SSI là 38.616,2 tỷ USD. (kỳ 2025-12-31, hợp nhất)"),
            (_obligation(),),
        )

        self.assertFalse(acceptance.valid)
        self.assertEqual(acceptance.delivery_missing_reasons, ("delivery_missing_result",))
