"""Focused borrower-roster presentation contracts.

The document adapter may join several branch observations for one borrower.
These tests exercise the user-facing composer while checking that the visual
projection does not mutate the accepted facts or their evidence references.
"""

from __future__ import annotations

from datetime import date
from unittest import TestCase

from ai_chat.application.answer_composition import compose_answer
from ai_chat.domain.contracts import Answer, AnswerRequirements, EvidenceReceipt, Obligation


def _obligation() -> Obligation:
    return Obligation(
        obligation_id="borrower-roster",
        kind="document_fact",
        entities=("MBB",),
        concept_id="borrower_companies",
        operation="list",
        query_text="MBB cho những doanh nghiệp nào vay vốn?",
        requirements=AnswerRequirements(
            required_concepts=("borrower_companies",),
            operation="list",
            requested_period=date(2026, 3, 31),
            requested_scope="consolidated",
            completeness_required=True,
        ),
    )


def _fact(
    borrower: str,
    *,
    evidence_id: str,
    period: str = "2026-03-31",
    borrower_scope: str = "consolidated_group_reference",
    industry: str | None = None,
    lender: str = "MBB",
) -> dict:
    fact = {
        "kind": "borrower_company",
        "borrower": borrower,
        "relationship": "lender_to_borrower",
        "lender": lender,
        "lender_ticker": "MBB",
        "source_issuer": "MBB",
        "borrower_scope": borrower_scope,
        "exact_legal_borrower_confirmed": False,
        "period_end": period,
        "source_evidence_ids": [evidence_id],
    }
    if industry is not None:
        fact["industry"] = industry
    return fact


def _receipt(evidence_id: str, *, period: str = "2026-03-31") -> EvidenceReceipt:
    return EvidenceReceipt(
        evidence_id=evidence_id,
        source_type="document_chunk",
        source_ref=f"urn:borrower-test:{evidence_id}",
        claim_scope="borrower_companies",
        metadata={
            "ticker": "MBB",
            "period_end": period,
            "scope": "consolidated",
        },
    )


def _compose(facts: list[dict], evidence_ids: list[str]) -> Answer:
    claim = {
        "claim_id": "borrower-observation",
        "obligation_id": "borrower-roster",
        "concept_id": "borrower_companies",
        "topic": "borrower_companies",
        "ticker": "MBB",
        "period_end": "2026-03-31",
        "scope": "consolidated",
        "direct": True,
        "complete": False,
        "claim_type": "observed",
        "verification_status": "verified",
        "verified": True,
        "facts": facts,
        "evidence_ids": evidence_ids,
    }
    return compose_answer(
        Answer(
            state="partial",
            text="",
            capability_id="document_explanation",
            claims=(claim,),
            evidence=tuple(_receipt(evidence_id) for evidence_id in evidence_ids),
        ),
        (_obligation(),),
    )


def _table_rows(text: str) -> list[str]:
    lines = [line for line in text.splitlines() if line.startswith("|")]
    return lines[2:]


class FinancialBorrowerPresentationTests(TestCase):
    def test_duplicate_branch_rows_render_once_and_keep_all_provenance(self):
        facts = [
            _fact("NVL", evidence_id="branch-a"),
            _fact("NVL", evidence_id="branch-b"),
            _fact("NVL", evidence_id="branch-c"),
        ]
        final = _compose(facts, ["branch-a", "branch-b", "branch-c"])

        self.assertEqual(len(_table_rows(final.text)), 1)
        self.assertIn("NVL", final.text)
        self.assertNotIn("Ngành", final.text)
        self.assertNotIn("Chưa trích xuất được", final.text)
        self.assertEqual(final.claims[0]["facts"], facts)
        self.assertEqual(
            final.routing_metadata["presentation"]["blocks"][0]["evidence_ids"],
            ["branch-a", "branch-b", "branch-c"],
        )

    def test_different_borrower_scope_or_period_rows_remain_separate(self):
        facts = [
            _fact("NVL", evidence_id="nvl-group", period="2026-03-31"),
            _fact(
                "NVL",
                evidence_id="nvl-entity",
                period="2025-12-31",
                borrower_scope="reporting_entity_reference",
            ),
            _fact("BAF", evidence_id="baf-group", period="2026-03-31"),
        ]
        final = _compose(facts, ["nvl-group", "nvl-entity", "baf-group"])

        rows = _table_rows(final.text)
        self.assertEqual(len(rows), 3)
        self.assertEqual(sum("NVL" in row for row in rows), 2)
        self.assertEqual(sum("BAF" in row for row in rows), 1)
        self.assertIn("kỳ 2025-12-31", final.text)

    def test_industry_column_remains_when_any_accepted_fact_has_industry(self):
        facts = [
            _fact("NVL", evidence_id="nvl-real-estate", industry="real_estate"),
            _fact("BAF", evidence_id="baf-no-industry"),
        ]
        final = _compose(facts, ["nvl-real-estate", "baf-no-industry"])

        self.assertIn("| Ngành/hoạt động theo nguồn |", final.text)
        self.assertIn("bất động sản", final.text)
        self.assertIn("Chưa trích xuất được", final.text)
