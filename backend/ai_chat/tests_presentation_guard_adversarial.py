from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from ai_chat.application.answer_composition import (
    PresentationGuardError,
    compose_answer,
    guard_presentation,
)
from ai_chat.application.presenter import format_claim_value
from ai_chat.domain.contracts import Answer, AnswerRequirements, EvidenceReceipt, Obligation


def _receipt(evidence_id: str, *, period_end: str = "2025-12-31", scope: str = "consolidated") -> EvidenceReceipt:
    return EvidenceReceipt(
        evidence_id=evidence_id,
        source_type="structured_financial",
        source_ref=f"fixture:{evidence_id}",
        claim_scope=evidence_id,
        metadata={"period_end": period_end, "scope": scope},
    )


def _obligation(obligation_id: str = "loss", metric: str = "net_income_after_tax") -> Obligation:
    return Obligation(
        obligation_id,
        "structured_fact",
        operation="lookup",
        requirements=AnswerRequirements(metric_keys=(metric,)),
    )


def _claim(
    claim_id: str = "loss-1",
    evidence_id: str = "e-loss",
    *,
    value: str = "-500000000",
    period: str = "2025-12-31",
    scope: str = "consolidated",
    metric: str = "net_income_after_tax",
    label: str = "Lợi nhuận sau thuế",
) -> dict[str, object]:
    return {
        "claim_id": claim_id,
        "obligation_id": claim_id.split("-", 1)[0],
        "metric": metric,
        "label": label,
        "ticker": "MSN",
        "value": value,
        "unit": "VND",
        "period": period,
        "scope": scope,
        "evidence_ids": [evidence_id],
    }


def _answer(*, claims: tuple[dict[str, object], ...] | None = None, evidence: tuple[EvidenceReceipt, ...] | None = None,
            state: str = "full", routing_metadata: dict[str, object] | None = None) -> Answer:
    return Answer(
        state,
        "",
        "financial_fact",
        claims=claims or (_claim(),),
        evidence=evidence or (_receipt("e-loss"),),
        routing_metadata=routing_metadata or {},
    )


def _composed_loss() -> Answer:
    return compose_answer(_answer(), (_obligation(),))


def _mutated_first_block(final: Answer, mutate) -> Answer:
    routing = deepcopy(final.routing_metadata)
    blocks = routing["presentation"]["blocks"]
    original_text = blocks[0]["text"]
    mutate(blocks[0])
    if blocks[0]["text"] == original_text:
        raise AssertionError("adversarial mutation did not change the presentation block")
    rendered_text = "\n\n".join(str(block.get("text") or "") for block in blocks if block.get("text"))
    return replace(final, text=rendered_text, routing_metadata=routing)


class PresentationGuardAdversarialTests(TestCase):
    def test_guard_rejects_display_value_loss_and_numeric_context_mutations(self):
        final = _composed_loss()
        block = final.routing_metadata["presentation"]["blocks"][0]
        formatted_value = format_claim_value("-500000000", "VND")
        self.assertIn(formatted_value, block["text"])
        self.assertIn("2025-12-31", block["text"])

        mutations = (
            # The period remains, but the accepted display value disappears.
            ("display-value", lambda value: value.update(text=value["text"].replace(formatted_value, "không nêu giá trị"))),
            ("sign", lambda value: value.update(text=value["text"].replace("-", ""))),
            ("unit", lambda value: value.update(text=value["text"].replace("VND", "USD"))),
            # Keep the VND token while changing the scale label.
            ("unit-scale", lambda value: value.update(text=value["text"].replace("VND", "triệu VND"))),
            ("period-year", lambda value: value.update(text=value["text"].replace("2025-12-31", "2024-12-31"))),
            # Keep the same year and numeric date tokens but change their
            # coordinate order, which must not be accepted as the requested period.
            ("period-coordinate", lambda value: value.update(text=value["text"].replace("2025-12-31", "2025-31-12"))),
            ("scope", lambda value: value.update(text=value["text"].replace("hợp nhất", "riêng lẻ"))),
            ("extra-number", lambda value: value.update(text=value["text"] + " Mã kiểm tra 999999999999.")),
        )
        for name, mutate in mutations:
            with self.subTest(mutate=name):
                self.assertFalse(guard_presentation(final, _mutated_first_block(final, mutate)))

    def test_guard_rejects_state_claim_evidence_and_text_mutation(self):
        final = _composed_loss()
        self.assertFalse(guard_presentation(final, replace(final, state="insufficient")))
        self.assertFalse(guard_presentation(final, replace(final, claims=())))
        self.assertFalse(guard_presentation(final, replace(final, evidence=())))
        self.assertFalse(guard_presentation(final, replace(final, text=final.text + " Nội dung ngoài bản trình bày.")))

    def test_guard_rejects_swapping_authoritative_reference_role(self):
        direct = _claim("direct-1", "e-direct", value="100000000", label="Doanh thu thuần")
        reference = _claim("reference-1", "e-reference", value="200000000", label="Tổng tài sản")
        answer = _answer(
            claims=(direct, reference),
            evidence=(_receipt("e-direct"), _receipt("e-reference")),
            routing_metadata={"answer_authority": {"reference_claim_indices": [1]}},
        )
        final = compose_answer(answer, (_obligation("direct", "net_income_after_tax"), _obligation("reference", "net_income_after_tax")))
        blocks = final.routing_metadata["presentation"]["blocks"]
        self.assertEqual([block["kind"] for block in blocks], ["result", "reference"])

        swapped_routing = deepcopy(final.routing_metadata)
        swapped_blocks = swapped_routing["presentation"]["blocks"]
        swapped_blocks[0]["kind"] = "reference"
        swapped_blocks[0]["related_only"] = True
        swapped_blocks[1]["kind"] = "result"
        swapped_blocks[1].pop("related_only", None)
        self.assertFalse(guard_presentation(final, replace(final, routing_metadata=swapped_routing)))

    def test_formatter_failure_uses_independent_minimal_path_and_keeps_claims_evidence_and_limitations(self):
        claim = _claim()
        answer = _answer(
            claims=(claim,),
            evidence=(_receipt("e-loss"),),
            state="partial",
            routing_metadata={
                "answer_authority": {
                    "residual_reasons": ["operation_incomplete", "entity_contribution_analysis_unsupported"],
                    "unresolved_obligation_ids": ["loss", "contribution"],
                },
            },
        )
        with patch("ai_chat.application.answer_composition.format_claim_value", side_effect=RuntimeError("primary formatter failed")):
            fallback = compose_answer(answer, (_obligation(),))

        self.assertEqual(fallback.state, answer.state)
        self.assertEqual(fallback.claims, answer.claims)
        self.assertEqual(fallback.evidence, answer.evidence)
        presentation = fallback.routing_metadata["presentation"]
        self.assertEqual(
            {"operation_incomplete", "entity_contribution_analysis_unsupported"},
            set(presentation.get("residual_reasons", ())),
        )
        self.assertTrue(presentation.get("guard_fallback"))
        limitation_blocks = [block for block in presentation["blocks"] if block.get("kind") == "limitation"]
        self.assertEqual(len(limitation_blocks), 1)
        self.assertEqual(
            {"operation_incomplete", "entity_contribution_analysis_unsupported"},
            set(limitation_blocks[0].get("reason_codes", ())),
        )
        self.assertIn("Chưa có kết quả đã được kiểm chứng", fallback.text)
        self.assertIn("mức đóng góp", fallback.text)

    def test_failed_minimal_guard_is_not_published(self):
        answer = _answer()
        with patch(
            "ai_chat.application.answer_composition.guard_presentation",
            return_value=False,
        ):
            with self.assertRaises(PresentationGuardError):
                compose_answer(answer, (_obligation(),))

    def test_replays_reference_blocks_with_coalesced_residual_reasons(self):
        claims = (
            {
                "obligation_id": "semantic-1:subsidiaries",
                "concept_id": "subsidiaries",
                "ticker": "MSN",
                "quote": "| Công ty con | SHERPA |",
                "evidence_ids": ["e-subs"],
                "period": "2026-03-31",
                "scope": "consolidated",
            },
            {
                "obligation_id": "semantic-1:associates",
                "concept_id": "associates",
                "ticker": "MSN",
                "quote": "| Công ty liên kết | Techcombank |",
                "evidence_ids": ["e-assoc"],
                "period": "2026-03-31",
                "scope": "consolidated",
            },
        )
        authority = {
            "version": "answer-authority/v1",
            "final_state": "insufficient",
            "reference_claim_indices": [0, 1],
            "direct_obligation_ids": [],
            "partial_obligation_ids": ["semantic-1:subsidiaries", "semantic-1:associates"],
            "unresolved_obligation_ids": ["semantic-2", "unexecuted-analysis"],
            "residual_reasons": [
                "completeness_unverified",
                "obligation_unanswered",
                "entity_contribution_analysis_unsupported",
            ],
            "obligations": [
                {"obligation_id": "semantic-1:subsidiaries", "reference_claim_indices": [0]},
                {"obligation_id": "semantic-1:associates", "reference_claim_indices": [1]},
                {"obligation_id": "semantic-2", "reference_claim_indices": []},
                {"obligation_id": "unexecuted-analysis", "reference_claim_indices": []},
            ],
        }
        answer = Answer(
            "insufficient",
            "legacy source text",
            "document_explanation",
            claims=claims,
            evidence=(_receipt("e-subs"), _receipt("e-assoc")),
            routing_metadata={"answer_authority": authority},
        )
        obligations = (
            _obligation("semantic-1:subsidiaries"),
            _obligation("semantic-1:associates"),
            _obligation("semantic-2"),
            _obligation("unexecuted-analysis"),
        )

        final = compose_answer(answer, obligations)
        self.assertTrue(guard_presentation(final, final))
        self.assertEqual(
            ["reference", "reference", "limitation"],
            [block["kind"] for block in final.routing_metadata["presentation"]["blocks"]],
        )
        self.assertNotIn("một phần yêu cầu", final.routing_metadata["presentation"]["blocks"][-1]["text"].casefold())

        with patch(
            "ai_chat.application.answer_composition._build_presentation",
            side_effect=RuntimeError("primary composition failed"),
        ):
            fallback = compose_answer(answer, obligations)
        self.assertTrue(guard_presentation(fallback, fallback))
        self.assertEqual(
            ["reference", "reference", "limitation"],
            [block["kind"] for block in fallback.routing_metadata["presentation"]["blocks"]],
        )

    def test_reference_quote_is_summarized_without_promoting_its_claim(self):
        quote = "SK không còn là cổ đông lớn của Công ty."
        answer = Answer(
            "insufficient",
            quote,
            "document_explanation",
            claims=(
                {
                    "claim_id": "shareholders-quote",
                    "obligation_id": "shareholders",
                    "concept_id": "ownership_shareholders",
                    "quote": quote,
                    "period": "2025-12-31",
                    "scope": "consolidated",
                    "evidence_ids": ["e-shareholders"],
                },
            ),
            evidence=(_receipt("e-shareholders"),),
            routing_metadata={
                "answer_authority": {
                    "reference_claim_indices": [0],
                    "residual_reasons": ["operation_incomplete"],
                },
            },
        )
        final = compose_answer(answer, (_obligation("shareholders"),))
        block = final.routing_metadata["presentation"]["blocks"][0]
        self.assertEqual(block["kind"], "reference")
        self.assertIn("Tài liệu có thông tin liên quan về cổ đông", block["text"])
        self.assertNotIn("không còn", block["text"])
        self.assertEqual(final.claims[0]["quote"], quote)
        self.assertTrue(guard_presentation(final, final))
