"""Focused delivery checks for composed financial-document fact tables."""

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


_EVIDENCE_ID = "tcb-industry-evidence"
_PERIOD = "2025-12-31"


def _industry_obligation(query: str = "TCB tỷ lệ và giá trị dư nợ cho vay theo ngành?") -> Obligation:
    return Obligation(
        obligation_id="industry-1",
        kind="document_fact",
        entities=("TCB",),
        concept_id="loan_industry_breakdown",
        period=_PERIOD,
        operation="breakdown",
        query_text=query,
        requirements=AnswerRequirements(
            required_concepts=("loan_industry_breakdown",),
            qualitative_concept="loan_industry_breakdown",
            operation="breakdown",
            output_requirements=(
                OutputRequirement(
                    requirement_id="industry-1:result",
                    goal_id="industry-1",
                    component_kind="result",
                    originating_clause="Nêu tỷ lệ và giá trị dư nợ theo ngành.",
                ),
            ),
        ),
    )


def _industry_answer(facts: list[dict[str, object]]) -> Answer:
    return Answer(
        state="partial",
        text="",
        capability_id="document_explanation",
        claims=(
            {
                "claim_id": "industry-claim",
                "obligation_id": "industry-1",
                "claim_type": "observed",
                "concept_id": "loan_industry_breakdown",
                "topic": "loan_industry_breakdown",
                "ticker": "TCB",
                "period_end": _PERIOD,
                "facts": facts,
                "quote": "| Ngành | Dư nợ | Tỷ lệ |",
                "evidence_ids": [_EVIDENCE_ID],
            },
        ),
        evidence=(
            EvidenceReceipt(
                evidence_id=_EVIDENCE_ID,
                source_type="document_chunk",
                source_ref="fixture:tcb:industry",
                claim_scope="industry-claim",
                metadata={"ticker": "TCB", "period_end": _PERIOD},
            ),
        ),
    )


def _fact(
    *,
    industry: str = "Nông nghiệp",
    amount: str = "3497466",
    percentage: str | None = "0.47",
) -> dict[str, object]:
    return {
        "kind": "industry_breakdown",
        "industry": industry,
        "amount": amount,
        "amount_unit": "trieu dong",
        "percentage": percentage,
        "percentage_unit": "%" if percentage is not None else None,
    }


class IndustryFactDeliveryTests(SimpleTestCase):
    def test_same_row_label_amount_unit_and_percentage_are_visible(self):
        text = (
            "Nguồn TCB (kỳ 2025-12-31):\n"
            "| Nông nghiệp | 3.497.466 triệu đồng | 0,47% |"
        )
        answer = _industry_answer([_fact()])
        answer = Answer(
            state=answer.state,
            text=text,
            capability_id=answer.capability_id,
            claims=answer.claims,
            evidence=answer.evidence,
        )

        acceptance = validate_postcompose_delivery(
            answer,
            (_industry_obligation(),),
        )

        self.assertTrue(acceptance.valid, acceptance.as_dict())

    def test_wrong_value_on_the_fact_row_fails(self):
        answer = _industry_answer([_fact()])
        answer = Answer(
            state=answer.state,
            text="| Nông nghiệp | 3.497.467 triệu đồng | 0,47% |",
            capability_id=answer.capability_id,
            claims=answer.claims,
            evidence=answer.evidence,
        )

        acceptance = validate_postcompose_delivery(answer, (_industry_obligation(),))

        self.assertFalse(acceptance.valid)
        self.assertEqual(acceptance.delivery_missing_reasons, ("delivery_missing_result",))

    def test_wrong_currency_on_the_fact_row_fails(self):
        answer = _industry_answer([_fact()])
        answer = Answer(
            state=answer.state,
            text="| Nông nghiệp | 3.497.466 triệu USD | 0,47% |",
            capability_id=answer.capability_id,
            claims=answer.claims,
            evidence=answer.evidence,
        )

        acceptance = validate_postcompose_delivery(answer, (_industry_obligation(),))

        self.assertFalse(acceptance.valid)
        self.assertEqual(acceptance.delivery_missing_reasons, ("delivery_missing_result",))

    def test_number_and_label_in_separate_rows_do_not_satisfy_delivery(self):
        answer = _industry_answer([_fact()])
        answer = Answer(
            state=answer.state,
            text="Nông nghiệp\n3.497.466 triệu đồng; 0,47%",
            capability_id=answer.capability_id,
            claims=answer.claims,
            evidence=answer.evidence,
        )

        acceptance = validate_postcompose_delivery(answer, (_industry_obligation(),))

        self.assertFalse(acceptance.valid)
        self.assertEqual(acceptance.delivery_missing_reasons, ("delivery_missing_result",))

    def test_requested_percentage_must_be_visible_when_fact_has_one(self):
        answer = _industry_answer([_fact()])
        answer = Answer(
            state=answer.state,
            text="| Nông nghiệp | 3.497.466 triệu đồng | chưa có tỷ lệ |",
            capability_id=answer.capability_id,
            claims=answer.claims,
            evidence=answer.evidence,
        )

        acceptance = validate_postcompose_delivery(answer, (_industry_obligation(),))

        self.assertFalse(acceptance.valid)
        self.assertEqual(acceptance.delivery_missing_reasons, ("delivery_missing_result",))

    def test_amount_only_fact_does_not_require_requested_percentage_when_source_lacks_it(self):
        answer = _industry_answer([_fact(percentage=None)])
        answer = Answer(
            state=answer.state,
            text="TCB | Nông nghiệp | 3.497.466 triệu đồng |",
            capability_id=answer.capability_id,
            claims=answer.claims,
            evidence=answer.evidence,
        )

        acceptance = validate_postcompose_delivery(
            answer,
            (_industry_obligation(),),
        )

        self.assertTrue(acceptance.valid, acceptance.as_dict())

    def test_every_typed_fact_row_must_be_visible(self):
        answer = _industry_answer(
            [
                _fact(),
                _fact(industry="Khai khoáng", amount="1888332", percentage="0.25"),
            ]
        )
        answer = Answer(
            state=answer.state,
            text="| Nông nghiệp | 3.497.466 triệu đồng | 0,47% |",
            capability_id=answer.capability_id,
            claims=answer.claims,
            evidence=answer.evidence,
        )

        acceptance = validate_postcompose_delivery(answer, (_industry_obligation(),))

        self.assertFalse(acceptance.valid)
        self.assertEqual(acceptance.delivery_missing_reasons, ("delivery_missing_result",))

    def test_typed_fact_claim_does_not_fall_back_to_an_arbitrary_top_level_number(self):
        answer = _industry_answer([_fact()])
        claim = dict(answer.claims[0])
        claim.update({"amount": "3497466", "amount_unit": "trieu dong"})
        answer = Answer(
            state=answer.state,
            text="TCB\n3.497.466 triệu đồng; dòng ngành bị thiếu",
            capability_id=answer.capability_id,
            claims=(claim,),
            evidence=answer.evidence,
        )

        acceptance = validate_postcompose_delivery(answer, (_industry_obligation(),))

        self.assertFalse(acceptance.valid)
        self.assertEqual(acceptance.delivery_missing_reasons, ("delivery_missing_result",))
