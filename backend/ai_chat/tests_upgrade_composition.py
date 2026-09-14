from __future__ import annotations

from unittest import TestCase

from ai_chat.application.answer_composition import compose_answer, guard_presentation
from ai_chat.domain.contracts import Answer, AnswerRequirements, EvidenceReceipt, Obligation


def _claim(
    *,
    claim_id: str,
    obligation_id: str,
    evidence_id: str,
    source_cell_id: str,
    metric: str = "gross_profit",
    value: str = "2310995057427",
    period: str = "2025-12-31",
    basis: str | None = None,
) -> dict:
    claim = {
        "claim_type": "observed",
        "claim_id": claim_id,
        "obligation_id": obligation_id,
        "ticker": "DGW",
        "metric": metric,
        "value": value,
        "unit": "VND",
        "period": period,
        "scope": "consolidated",
        "evidence_ids": [evidence_id],
        "source_cell_ids": [source_cell_id],
    }
    if basis is not None:
        claim["comparability_basis"] = basis
    return claim


def _answer(claims: tuple[dict, ...]) -> tuple[Answer, tuple[Obligation, ...]]:
    evidence = tuple(
        EvidenceReceipt(
            claim["evidence_ids"][0],
            "financial_note_cell",
            f"urn:{claim['evidence_ids'][0]}",
            claim["claim_id"],
            {
                "ticker": claim["ticker"],
                "period_end": claim["period"],
                "scope": claim["scope"],
            },
        )
        for claim in claims
    )
    obligation_ids = tuple(dict.fromkeys(claim["obligation_id"] for claim in claims))
    obligations = tuple(
        Obligation(
            obligation_id,
            "structured_fact",
            entities=("DGW",),
            requirements=AnswerRequirements(metric_keys=("gross_profit",)),
        )
        for obligation_id in obligation_ids
    )
    return Answer("full", "", "financial_fact", claims=claims, evidence=evidence), obligations


class PresentationDedupeUpgradeTests(TestCase):
    def test_identical_source_fact_merges_and_unions_provenance(self):
        claims = (
            _claim(claim_id="gross", obligation_id="o1", evidence_id="e1", source_cell_id="cell-2025"),
            _claim(claim_id="gross", obligation_id="o2", evidence_id="e2", source_cell_id="cell-2025"),
        )
        answer, obligations = _answer(claims)

        rendered = compose_answer(answer, obligations)

        blocks = rendered.routing_metadata["presentation"]["blocks"]
        self.assertEqual(len(blocks), 1)
        block = blocks[0]
        self.assertEqual(block["claim_indices"], [0, 1])
        self.assertEqual(block["evidence_ids"], ["e1", "e2"])
        self.assertEqual(block["obligation_ids"], ["o1", "o2"])
        self.assertEqual(block["provenance"], {"claim_indices": [0, 1], "evidence_ids": ["e1", "e2"]})
        self.assertEqual(rendered.claims, answer.claims)
        self.assertEqual(rendered.evidence, answer.evidence)
        self.assertEqual(rendered.text.count("Lợi nhuận gộp của DGW"), 1)
        self.assertTrue(guard_presentation(answer, rendered))

    def test_same_value_different_period_metric_or_basis_stays_separate(self):
        claims = (
            _claim(claim_id="period-2025", obligation_id="period", evidence_id="e1", source_cell_id="cell-period-2025", period="2025-12-31"),
            _claim(claim_id="period-2024", obligation_id="period", evidence_id="e2", source_cell_id="cell-period-2024", period="2024-12-31"),
            _claim(claim_id="revenue", obligation_id="metric", evidence_id="e3", source_cell_id="cell-revenue", metric="net_revenue"),
            _claim(claim_id="reported", obligation_id="basis", evidence_id="e4", source_cell_id="cell-basis", basis="reported"),
            _claim(claim_id="restated", obligation_id="basis", evidence_id="e5", source_cell_id="cell-basis", basis="restated"),
        )
        answer, obligations = _answer(claims)

        rendered = compose_answer(answer, obligations)

        blocks = rendered.routing_metadata["presentation"]["blocks"]
        self.assertEqual(len(blocks), 5)
        self.assertEqual(
            [block["claim_indices"] for block in blocks],
            [[0], [1], [2], [3], [4]],
        )
        self.assertTrue(guard_presentation(answer, rendered))

    def test_equal_fields_from_different_source_cells_are_not_coalesced(self):
        claims = (
            _claim(claim_id="gross-a", obligation_id="o1", evidence_id="e1", source_cell_id="cell-a"),
            _claim(claim_id="gross-b", obligation_id="o2", evidence_id="e2", source_cell_id="cell-b"),
        )
        answer, obligations = _answer(claims)

        rendered = compose_answer(answer, obligations)

        blocks = rendered.routing_metadata["presentation"]["blocks"]
        self.assertEqual(len(blocks), 2)
        self.assertEqual([block["claim_indices"] for block in blocks], [[0], [1]])
        self.assertTrue(guard_presentation(answer, rendered))
