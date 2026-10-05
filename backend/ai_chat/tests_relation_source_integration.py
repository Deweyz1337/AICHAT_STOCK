"""Focused validation/composition contracts for source-bound relations.

These fixtures represent the shape emitted by the document adapter after a
borrower-side report has been joined to a lender-to-borrower row and a
same-document activity observation.  They intentionally do not depend on the
live corpus or on an HTTP server.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date

from django.test import SimpleTestCase

from ai_chat.application.answer_composition import compose_answer, guard_presentation
from ai_chat.application.answer_validation import (
    reconcile_answer_obligations,
    validate_answer_obligations,
)
from ai_chat.domain.contracts import (
    Answer,
    AnswerRequirements,
    EvidenceReceipt,
    Obligation,
    TurnRequest,
)


_PERIOD = "2026-03-31"
_VERSION = "vhm-2026-q1"
_RELATION_CHUNK = "vhm-loan-row-126"
_INDUSTRY_CHUNK = "vhm-activity-row-127"


def _relation_obligation(*, query: str | None = None) -> Obligation:
    query = query or "Tại ngày 31/03/2026, MBB cho những doanh nghiệp bất động sản nào vay vốn?"
    return Obligation(
        obligation_id="borrowers",
        kind="document_fact",
        entities=("MBB",),
        concept_id="borrower_companies",
        operation="list",
        query_text=query,
        requirements=AnswerRequirements(
            required_concepts=("borrower_companies",),
            operation="list",
            requested_period=date(2026, 3, 31),
            requested_scope="consolidated",
            completeness_required=True,
        ),
    )


def _relation_fact(
    *,
    version: str = _VERSION,
    chunk: str = _RELATION_CHUNK,
    source_ticker: str = "VHM",
    lender: str = "MBB",
    borrower_scope: str = "consolidated_group_reference",
    exact_legal_borrower_confirmed: bool = False,
    industry: str = "real_estate",
    industry_ids: tuple[str, ...] = ("industry-evidence",),
    source_ids: tuple[str, ...] = ("loan-evidence",),
    period: str = _PERIOD,
) -> dict:
    return {
        "kind": "borrower_company",
        "borrower": "VHM",
        "relationship": "lender_to_borrower",
        "lender": lender,
        "lender_ticker": lender,
        "source_ticker": source_ticker,
        "borrower_scope": borrower_scope,
        "exact_legal_borrower_confirmed": exact_legal_borrower_confirmed,
        "industry": industry,
        "industry_evidence_scope": "same_document_version_activity",
        "industry_evidence_ids": list(industry_ids),
        "source_evidence_ids": list(source_ids),
        "document_version_id": version,
        "chunk_id": chunk,
        "period_end": period,
    }


def _receipt(
    evidence_id: str,
    *,
    ticker: str = "VHM",
    version: str = _VERSION,
    chunk: str,
    quote: str,
    industry: str | None = None,
    facts: list[dict] | None = None,
    scope: str = "consolidated",
    period: str = _PERIOD,
) -> EvidenceReceipt:
    metadata = {
        "ticker": ticker,
        "source_ticker": ticker,
        "source_issuer_ticker": ticker,
        "document_version_id": version,
        "chunk_id": chunk,
        "period_end": period,
        "scope": scope,
        "quote": quote,
    }
    if industry is not None:
        metadata["industry"] = industry
    if facts is not None:
        metadata["facts"] = facts
    return EvidenceReceipt(
        evidence_id=evidence_id,
        source_type="document_chunk",
        source_ref=f"urn:{version}#{chunk}",
        claim_scope="borrower_companies",
        metadata=metadata,
    )


def _relation_answer(
    *,
    fact: dict | None = None,
    relation_receipt: EvidenceReceipt | None = None,
    industry_receipt: EvidenceReceipt | None = None,
    text: str = "",
) -> Answer:
    fact = fact or _relation_fact()
    relation_receipt = relation_receipt or _receipt(
        "loan-evidence",
        chunk=_RELATION_CHUNK,
        quote="Bên cho vay: Ngân hàng TMCP Quân Đội (MBB) cho VHM vay vốn.",
        facts=[{
            "borrower": "VHM",
            "relationship": "lender_to_borrower",
            "lender_ticker": "MBB",
            "source_ticker": "VHM",
            "period_end": _PERIOD,
        }],
    )
    industry_receipt = industry_receipt or _receipt(
        "industry-evidence",
        chunk=_INDUSTRY_CHUNK,
        quote="VHM hoạt động trong lĩnh vực bất động sản.",
        industry="real_estate",
    )
    return Answer(
        state="full",
        text=text or "MBB ghi nhận quan hệ vay vốn với VHM.",
        capability_id="document_explanation",
        claims=({
            "claim_id": "borrower-observation",
            "obligation_id": "borrowers",
            "concept_id": "borrower_companies",
            "topic": "borrower_companies",
            "ticker": "MBB",
            "period_end": _PERIOD,
            "scope": "consolidated",
            "direct": True,
            "complete": False,
            "claim_type": "observed",
            "verification_status": "verified",
            "facts": [fact],
            "evidence_ids": ["loan-evidence", "industry-evidence"],
        },),
        evidence=(relation_receipt, industry_receipt),
    )


def _bank_side_period_answer(
    periods: tuple[str, ...],
    *,
    claim_period: str = _PERIOD,
) -> Answer:
    """Build one claim whose rows have independently bound report periods."""

    facts = []
    receipts = []
    evidence_ids = []
    for index, period in enumerate(periods, start=1):
        evidence_id = f"loan-period-{index}"
        version = f"mbb-{period}"
        chunk = f"mbb-loan-row-{period}"
        fact = _relation_fact(
            version=version,
            chunk=chunk,
            source_ticker="MBB",
            borrower_scope="legal_entity",
            exact_legal_borrower_confirmed=True,
            industry_ids=(),
            source_ids=(evidence_id,),
            period=period,
        )
        fact["industry_evidence_scope"] = "borrower_row"
        facts.append(fact)
        receipts.append(_receipt(
            evidence_id,
            ticker="MBB",
            version=version,
            chunk=chunk,
            period=period,
            quote=(
                "## Cho vay khách hàng bất động sản\n"
                "| Tên công ty | Ngành nghề | Dư nợ |\n"
                "|---|---|---|\n"
                "| VHM | Bất động sản | 100 |"
            ),
            facts=[{
                "borrower": "VHM",
                "relationship": "lender_to_borrower",
                "lender_ticker": "MBB",
                "source_ticker": "MBB",
                "period_end": period,
            }],
        ))
        evidence_ids.append(evidence_id)

    claim = {
        "claim_id": "borrower-observation-periods",
        "obligation_id": "borrowers",
        "concept_id": "borrower_companies",
        "topic": "borrower_companies",
        "ticker": "MBB",
        "period_end": claim_period,
        "scope": "consolidated",
        "direct": True,
        "complete": False,
        "claim_type": "observed",
        "verification_status": "verified",
        "facts": facts,
        "evidence_ids": evidence_ids,
    }
    return Answer(
        state="full",
        text="MBB ghi nhận các quan hệ vay vốn với VHM.",
        capability_id="document_explanation",
        claims=(claim,),
        evidence=tuple(receipts),
    )


def _latest_relation_obligation() -> Obligation:
    base = _relation_obligation(
        query="MBB hiện đang cho các công ty bất động sản nào vay vốn?",
    )
    assert base.requirements is not None
    return replace(
        base,
        period="latest",
        answer_role="support",
        requirements=replace(
            base.requirements,
            requested_period=None,
            requested_periods=(),
            requested_period_from=None,
            requested_period_to=None,
            completeness_required=False,
            unresolved=("latest_period_unverified",),
        ),
    )


def _run_relation(answer: Answer, obligation: Obligation) -> Answer:
    request = TurnRequest(
        text=obligation.query_text,
        idempotency_key="relation-source-test",
        ticker="MBB",
    )
    validated = validate_answer_obligations(request, answer, obligations=(obligation,))
    reconciled = reconcile_answer_obligations(validated, (obligation,))
    # Exercise the same normalized-answer seam used by the user-facing
    # pipeline: validation/reconciliation retains authority metadata, then
    # composition renders the accepted typed rows.
    return compose_answer(reconciled, (obligation,))


class RelationSourceIntegrationTests(SimpleTestCase):
    def test_latest_mixed_period_rows_use_each_bound_fact_period(self):
        obligation = _latest_relation_obligation()
        final = _run_relation(
            _bank_side_period_answer(("2026-03-31", "2024-12-31")),
            obligation,
        )

        # The latest obligation remains unresolved because freshness is not
        # proven, but the validated claim remains available as reference
        # evidence. A claim-level 2026 summary must not reject the 2024 row.
        self.assertEqual(final.state, "insufficient")
        self.assertEqual(len(final.claims), 1)
        rejected = final.routing_metadata["semantic_validation"]["rejected_claims"]
        self.assertFalse(rejected)

    def test_dated_request_rejects_a_wrong_period_fact_even_with_matching_summary(self):
        obligation = _relation_obligation()
        final = _run_relation(
            _bank_side_period_answer(("2026-03-31", "2024-12-31")),
            obligation,
        )

        self.assertEqual(final.state, "insufficient")
        self.assertEqual(final.claims, ())
        rejected = final.routing_metadata["semantic_validation"]["rejected_claims"]
        self.assertIn("relation_period_mismatch", rejected[0]["reasons"])

    def test_cross_issuer_group_fact_survives_validation_and_is_labeled(self):
        obligation = _relation_obligation()
        final = _run_relation(_relation_answer(), obligation)

        self.assertEqual(final.state, "partial")
        self.assertEqual(len(final.claims), 1)
        self.assertIn("nhóm doanh nghiệp được ghi nhận trong BCTC hợp nhất", final.text)
        self.assertIn("VHM", final.text)
        self.assertIn("MBB cho vay", final.text)
        self.assertIn("chưa xác định được pháp nhân vay cụ thể", final.text)
        self.assertNotIn("consolidated_group_reference", final.text)
        self.assertTrue(guard_presentation(final, final))

    def test_reporting_scope_is_not_rendered_as_consolidated_group(self):
        obligation = _relation_obligation()
        answer = _relation_answer(
            fact=_relation_fact(
                borrower_scope="reporting_entity_reference",
                exact_legal_borrower_confirmed=False,
            ),
        )
        final = _run_relation(answer, obligation)

        self.assertIn("phạm vi đối tượng vay được ghi nhận trong báo cáo", final.text)
        self.assertIn("Phạm vi đơn vị/nhóm được ghi nhận trong báo cáo", final.text)
        self.assertNotIn("BCTC hợp nhất liên quan đến", final.text)
        self.assertNotIn("(nhóm hợp nhất)", final.text)
        self.assertIn("phạm vi đơn vị báo cáo", final.text)

    def test_fact_version_mismatch_rejects_cross_issuer_claim(self):
        obligation = _relation_obligation()
        answer = _relation_answer(fact=_relation_fact(version="wrong-version"))
        final = _run_relation(answer, obligation)

        self.assertEqual(final.claims, ())
        self.assertEqual(final.state, "insufficient")
        rejected = final.routing_metadata["semantic_validation"]["rejected_claims"]
        self.assertIn("relation_source_version_mismatch", rejected[0]["reasons"])

    def test_industry_receipt_from_wrong_issuer_rejects_relation(self):
        obligation = _relation_obligation()
        wrong_industry_receipt = _receipt(
            "industry-evidence",
            ticker="NVL",
            chunk=_INDUSTRY_CHUNK,
            quote="NVL hoạt động trong lĩnh vực bất động sản.",
            industry="real_estate",
        )
        answer = _relation_answer(industry_receipt=wrong_industry_receipt)
        final = _run_relation(answer, obligation)

        self.assertEqual(final.claims, ())
        self.assertEqual(final.state, "insufficient")
        rejected = final.routing_metadata["semantic_validation"]["rejected_claims"]
        self.assertIn("relation_industry_issuer_mismatch", rejected[0]["reasons"])

    def test_second_fact_cannot_reuse_first_fact_receipt(self):
        obligation = _relation_obligation()
        first = _relation_fact()
        second = _relation_fact(
            source_ids=("loan-evidence",),
            chunk="vhm-loan-row-127",
        )
        answer = _relation_answer()
        claim = dict(answer.claims[0])
        claim["facts"] = [first, second]
        answer = Answer(
            answer.state,
            answer.text,
            answer.capability_id,
            claims=(claim,),
            evidence=answer.evidence,
            routing_metadata=answer.routing_metadata,
        )
        final = _run_relation(answer, obligation)

        self.assertEqual(final.claims, ())
        self.assertEqual(final.state, "insufficient")
        rejected = final.routing_metadata["semantic_validation"]["rejected_claims"]
        self.assertIn("relation_source_chunk_mismatch", rejected[0]["reasons"])

    def test_generic_borrower_question_keeps_industry_as_bounded_warning(self):
        obligation = _relation_obligation(query="MBB cho những doanh nghiệp nào vay vốn tại ngày 31/03/2026?")
        final = _run_relation(_relation_answer(), obligation)

        self.assertEqual(len(final.claims), 1)
        self.assertEqual(final.state, "partial")
        self.assertIn("chưa xác nhận được đầy đủ danh sách", final.text)
        self.assertNotIn("doanh nghiệp bất động sản", final.text.lower())

    def test_bank_side_customer_loan_table_uses_issuer_as_lender_anchor(self):
        obligation = _relation_obligation()
        fact = _relation_fact(
            source_ticker="MBB",
            borrower_scope="legal_entity",
            exact_legal_borrower_confirmed=True,
            industry_ids=(),
        )
        fact["industry_evidence_scope"] = "borrower_row"
        receipt = _receipt(
            "loan-evidence",
            ticker="MBB",
            chunk=_RELATION_CHUNK,
            quote=(
                "## Cho vay khách hàng bất động sản\n"
                "| Tên công ty | Ngành nghề | Dư nợ |\n"
                "|---|---|---|\n"
                "| VHM | Bất động sản | 100 |"
            ),
            facts=[{
                "borrower": "VHM",
                "relationship": "lender_to_borrower",
                "lender_ticker": "MBB",
                "source_ticker": "MBB",
                "period_end": _PERIOD,
            }],
        )
        answer = _relation_answer(
            fact=fact,
            relation_receipt=receipt,
        )
        claim = dict(answer.claims[0])
        claim["evidence_ids"] = ["loan-evidence"]
        answer = Answer(
            answer.state,
            answer.text,
            answer.capability_id,
            claims=(claim,),
            evidence=(receipt,),
            routing_metadata=answer.routing_metadata,
        )
        final = _run_relation(answer, obligation)

        self.assertEqual(final.state, "partial")
        self.assertIn("VHM", final.text)
        self.assertIn("MBB cho vay", final.text)
        self.assertNotIn("relation_lender_anchor_unverified", final.text)
        self.assertTrue(guard_presentation(final, final))

    def test_bank_side_generic_borrowing_heading_does_not_prove_lender_anchor(self):
        obligation = _relation_obligation()
        fact = _relation_fact(
            source_ticker="MBB",
            borrower_scope="legal_entity",
            exact_legal_borrower_confirmed=True,
            industry_ids=(),
        )
        fact["industry_evidence_scope"] = "borrower_row"
        receipt = _receipt(
            "loan-evidence",
            ticker="MBB",
            chunk=_RELATION_CHUNK,
            quote=(
                "## Bất động sản: công ty đang vay vốn\n"
                "| Tên công ty | Ngành nghề |\n"
                "|---|---|\n"
                "| VHM | Bất động sản |"
            ),
            facts=[{
                "borrower": "VHM",
                "relationship": "lender_to_borrower",
                "lender_ticker": "MBB",
                "source_ticker": "MBB",
                "period_end": _PERIOD,
            }],
        )
        answer = _relation_answer(fact=fact, relation_receipt=receipt)
        claim = dict(answer.claims[0])
        claim["evidence_ids"] = ["loan-evidence"]
        answer = Answer(
            answer.state,
            answer.text,
            answer.capability_id,
            claims=(claim,),
            evidence=(receipt,),
            routing_metadata=answer.routing_metadata,
        )
        final = _run_relation(answer, obligation)

        self.assertEqual(final.claims, ())
        self.assertEqual(final.state, "insufficient")
        rejected = final.routing_metadata["semantic_validation"]["rejected_claims"]
        self.assertIn("relation_lender_anchor_unverified", rejected[0]["reasons"])


class SourcePreferenceIntegrationTests(SimpleTestCase):
    @staticmethod
    def obligation(*, preference: bool = False) -> Obligation:
        query = (
            "Doanh thu thuần DGW năm 2025 theo hai nguồn đã đối chiếu; "
            "nguồn nào nên được ưu tiên?"
            if preference
            else "Doanh thu thuần DGW năm 2025 theo hai nguồn đã đối chiếu."
        )
        return Obligation(
            obligation_id="revenue-source",
            kind="structured_fact",
            entities=("DGW",),
            concept_id="net_revenue",
            operation="source_arbitration",
            query_text=query,
            requirements=AnswerRequirements(
                metric_keys=("net_revenue",),
                operation="source_arbitration",
                requested_period=date(2025, 12, 31),
                requested_scope="consolidated",
            ),
        )

    @staticmethod
    def answer(*, text: str) -> Answer:
        claim = {
            "claim_id": "revenue-observed",
            "obligation_id": "revenue-source",
            "claim_type": "observed",
            "verification_status": "verified",
            "metric": "net_revenue",
            "ticker": "DGW",
            "period": "FY",
            "period_end": "2025-12-31",
            "scope": "consolidated",
            "unit": "VND",
            "value": "100",
            "evidence_ids": ["revenue-a", "revenue-b"],
        }
        receipts = tuple(
            EvidenceReceipt(
                evidence_id=evidence_id,
                source_type="document_chunk",
                source_ref=f"urn:{evidence_id}",
                claim_scope="net_revenue",
                metadata={
                    "ticker": "DGW",
                    "metric": "net_revenue",
                    "period": "FY",
                    "period_end": "2025-12-31",
                    "scope": "consolidated",
                    "unit": "VND",
                    "value": "100",
                    "primary_source_ref": primary,
                },
            )
            for evidence_id, primary in (
                ("revenue-a", "publication://dgw/2025/a"),
                ("revenue-b", "publication://dgw/2025/b"),
            )
        )
        return Answer(
            state="full",
            text=text,
            capability_id="financial_fact",
            claims=(claim,),
            evidence=receipts,
        )

    @staticmethod
    def run_pipeline(answer: Answer, obligation: Obligation) -> Answer:
        request = TurnRequest(
            text=obligation.query_text,
            idempotency_key="source-preference-test",
            ticker="DGW",
        )
        validated = validate_answer_obligations(request, answer, obligations=(obligation,))
        return reconcile_answer_obligations(validated, (obligation,))

    def test_two_agreeing_sources_without_preference_resolution_stay_partial(self):
        obligation = self.obligation(preference=True)
        final = self.run_pipeline(self.answer(text="Doanh thu thuần DGW là 100 VND."), obligation)

        self.assertEqual(final.state, "partial")
        detail = final.routing_metadata["semantic_validation"]["obligations"][0]
        self.assertIn("source_preference_unresolved", detail["failures"])

    def test_two_agreeing_sources_can_resolve_preference_by_explicit_agreement(self):
        obligation = self.obligation(preference=True)
        final = self.run_pipeline(
            self.answer(
                text=(
                    "Hai nguồn độc lập cùng ghi nhận cùng giá trị; "
                    "không cần ưu tiên nguồn nào. Doanh thu thuần DGW là 100 VND."
                ),
            ),
            obligation,
        )

        self.assertEqual(final.state, "full")
        detail = final.routing_metadata["semantic_validation"]["obligations"][0]
        self.assertNotIn("source_preference_unresolved", detail.get("failures", ()))

    def test_two_source_agreement_without_preference_question_is_full(self):
        obligation = self.obligation(preference=False)
        final = self.run_pipeline(self.answer(text="Doanh thu thuần DGW là 100 VND."), obligation)

        self.assertEqual(final.state, "full")

    def test_conflicting_period_coordinates_are_rejected(self):
        obligation = self.obligation(preference=False)
        for period, year in (("FY", 2024), ("2024-12-31", None)):
            with self.subTest(period=period, year=year):
                answer = self.answer(text="Doanh thu thuần DGW là 100 VND.")
                claim = dict(answer.claims[0])
                claim.update(period=period, period_end="2025-12-31")
                if year is None:
                    claim.pop("year", None)
                else:
                    claim["year"] = year
                answer = Answer(
                    answer.state,
                    answer.text,
                    answer.capability_id,
                    claims=(claim,),
                    evidence=answer.evidence,
                )
                final = self.run_pipeline(answer, obligation)
                self.assertEqual(final.claims, ())
                rejected = final.routing_metadata["semantic_validation"]["rejected_claims"]
                self.assertIn("period_mismatch", rejected[0]["reasons"])


class SourceComparisonPresentationIntegrationTests(SimpleTestCase):
    @staticmethod
    def obligation() -> Obligation:
        query = "Doanh thu thuần DGW năm 2025 theo hai nguồn đã đối chiếu."
        return Obligation(
            obligation_id="revenue-source",
            kind="structured_fact",
            entities=("DGW",),
            concept_id="net_revenue",
            operation="source_arbitration",
            query_text=query,
            requirements=AnswerRequirements(
                metric_keys=("net_revenue",),
                operation="source_arbitration",
                requested_period=date(2025, 12, 31),
                requested_scope="consolidated",
            ),
        )

    @staticmethod
    def answer(*, values: tuple[str, ...]) -> Answer:
        evidence = []
        claims = []
        for index, value in enumerate(values):
            evidence_id = f"source-{index + 1}"
            primary = f"publication://dgw/2025/{chr(ord('a') + index)}"
            claims.append({
                "claim_id": f"revenue-{index + 1}",
                "obligation_id": "revenue-source",
                "claim_type": "observed",
                "verification_status": "verified",
                "verified": True,
                "metric": "net_revenue",
                "ticker": "DGW",
                "period": "FY",
                "period_end": "2025-12-31",
                "scope": "consolidated",
                "unit": "VND",
                "value": value,
                "evidence_ids": [evidence_id],
                "operation": "source_arbitration",
                "source_comparison_source": True,
            })
            evidence.append(EvidenceReceipt(
                evidence_id=evidence_id,
                source_type="document_chunk",
                source_ref=f"urn:{evidence_id}",
                claim_scope="net_revenue",
                metadata={
                    "ticker": "DGW",
                    "metric": "net_revenue",
                    "period": "FY",
                    "period_end": "2025-12-31",
                    "scope": "consolidated",
                    "unit": "VND",
                    "value": value,
                    "primary_source_ref": primary,
                    "table_title": "Báo cáo kết quả kinh doanh",
                    "page_start": 12 + index,
                },
            ))
        return Answer(
            state="partial" if len(values) > 1 else "full",
            text="",
            capability_id="financial_fact",
            claims=tuple(claims),
            evidence=tuple(evidence),
        )

    @classmethod
    def run_pipeline(cls, answer: Answer) -> Answer:
        obligation = cls.obligation()
        request = TurnRequest(
            text=obligation.query_text,
            idempotency_key="source-presentation-test",
            ticker="DGW",
        )
        validated = validate_answer_obligations(
            request,
            answer,
            obligations=(obligation,),
        )
        reconciled = reconcile_answer_obligations(validated, (obligation,))
        return compose_answer(reconciled, (obligation,))

    def test_conflicting_sources_keep_exact_values_and_source_labels(self):
        final = self.run_pipeline(self.answer(values=("100", "101")))

        self.assertEqual(final.state, "partial")
        self.assertIn("100 VND", final.text)
        self.assertIn("101 VND", final.text)
        self.assertIn("publication://dgw/2025/a", final.text)
        self.assertIn("publication://dgw/2025/b", final.text)
        self.assertIn("hai nguồn độc lập ghi nhận các giá trị khác nhau", final.text)
        self.assertTrue(guard_presentation(final, final))

    def test_single_source_remains_visible_with_one_concise_missing_source_limit(self):
        final = self.run_pipeline(self.answer(values=("100",)))

        self.assertIn("100 VND", final.text)
        self.assertIn("publication://dgw/2025/a", final.text)
        self.assertIn("mới có một nguồn đã kiểm chứng; chưa thể hoàn tất đối chiếu hai nguồn", final.text)
        self.assertTrue(guard_presentation(final, final))
