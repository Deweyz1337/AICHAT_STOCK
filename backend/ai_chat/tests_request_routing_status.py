"""Focused contracts for request identity, typed probes, and topic authority."""

from dataclasses import replace
from datetime import date
from unittest import TestCase

from ai_chat.application.answer_composition import compose_answer
from ai_chat.application.answer_composition import PresentationGuardError
from ai_chat.application.executor import DeterministicExecutor
from ai_chat.application.qualitative_documents import ExtractiveDocumentAdapter
from ai_chat.application.answer_validation import (
    reconcile_answer_obligations,
    validate_answer_obligations,
)
from ai_chat.application.planned_execution import _bind_component
from ai_chat.application.request_normalization import normalize_obligations
from ai_chat.application.routing import CoverageResolver, ObligationCompiler, coerce_probe_result
from ai_chat.application.verification import bind_verified_claims
from ai_chat.domain.contracts import (
    Answer,
    AuthorizationContext,
    AnswerRequirements,
    EvidenceReceipt,
    Obligation,
    ProbeResult,
    TurnRequest,
    is_probe_reason_code,
)
from ai_knowledge.application.ports import RetrievedChunk


class _TopicFinancialRepository:
    ticker_universe = {"MBB", "NVL", "TCB"}

    def resolve_metric_keys(self, _text):
        return [], []

    def fetch_facts(self, _ticker, _metric_keys, _as_of, **_kwargs):
        return {"facts": []}


class _TopicSearchRepository:
    def __init__(self, quote: str):
        self.quote = quote
        self.calls = []

    def search_text(self, query, filters, *, limit=10):
        self.calls.append((query, filters, limit))
        return (
            RetrievedChunk(
                chunk_id="topic-chunk",
                document_version_id="topic-version",
                ticker="MBB",
                period_end="2025-12-31",
                report_type="annual",
                consolidated=True,
                page_start=1,
                page_end=1,
                section_path="Note 20",
                section_type="note",
                content=self.quote,
                rank=1.0,
                source_uri="fixture://topic",
                source_file="topic.md",
                metadata={"official_published_at": "2026-02-01"},
            ),
        )


def _run_actual_topic_pipeline(quote: str):
    repository = _TopicSearchRepository(quote)
    adapter = ExtractiveDocumentAdapter(repository, corpus_id="topic-corpus")
    executor = DeterministicExecutor(
        _TopicFinancialRepository(),
        document_repository=adapter,
    )
    request = TurnRequest(
        "MBB các công ty bất động sản đang được MBB cho vay là những ai?",
        "actual-topic",
        ticker="MBB",
    )
    auth = AuthorizationContext("public", "topic-test", service_plan="internal")
    raw = ObligationCompiler().compile(request, tickers=("MBB",))
    obligations = normalize_obligations(request, raw)
    plan = executor._route_planner.plan(
        request,
        has_ticker=True,
        obligations_override=obligations,
    )
    answer = executor.execute(request, auth, execution_plan=plan.execution_plan)
    answer = bind_verified_claims(answer)
    answer = validate_answer_obligations(request, answer, obligations=obligations)
    answer = reconcile_answer_obligations(answer, obligations)
    return compose_answer(answer, obligations, locale="vi"), repository, obligations


def _topic_obligation(
    *,
    topic: str = "borrower_companies",
    operation: str = "list",
    role: str = "direct",
    unresolved: tuple[str, ...] = (),
) -> Obligation:
    return Obligation(
        "topic-1",
        "document_fact",
        ("MBB",),
        concept_id=topic,
        operation=operation,
        evidence_requirement="document",
        query_text="MBB cho các công ty bất động sản vay vốn là những ai?",
        answer_role=role,
        requirements=AnswerRequirements(
            required_concepts=(topic,),
            operation=operation,
            completeness_required=operation in {"list", "ranking", "breakdown"},
            unresolved=unresolved,
        ),
    )


def _topic_answer(
    obligation: Obligation,
    *,
    direct: bool = True,
    facts: tuple[dict, ...] | None = None,
    complete: bool = True,
) -> Answer:
    facts = facts if facts is not None else (
        {
            "kind": "borrower",
            "borrower": "Công ty TNHH Đầu tư A",
            "industry": "real_estate",
            "relationship": "lender_to_borrower",
        },
    )
    claim = {
        "claim_id": "topic-claim",
        "claim_type": "observed",
        "concept_id": obligation.concept_id,
        "topic": obligation.concept_id,
        "ticker": "MBB",
        "period_end": "2025-12-31",
        "facts": list(facts),
        "direct": direct,
        "complete": complete,
        "quote": "Cho vay khách hàng bất động sản",
        "evidence_ids": ["topic-receipt"],
    }
    receipt = EvidenceReceipt(
        "topic-receipt",
        "document_chunk",
        "chunk-topic",
        obligation.concept_id or "topic",
        {
            "ticker": "MBB",
            "period_end": "2025-12-31",
            "scope": "consolidated",
            "source_uri": "fixture://topic",
            "quote": claim["quote"],
        },
    )
    return Answer("full", "Nguồn có đoạn trích.", "document_explanation", (claim,), (receipt,))


def _latest_support_topic_answer(obligation: Obligation) -> Answer:
    """Build the producer-shaped dated observation used by the latest test.

    The test is about preserving the unresolved freshness requirement after a
    useful dated observation is retained as support.  Keep the observation
    bound like the document adapter does: every named row carries its own
    source id, document version, chunk, issuer, and borrower-row industry
    evidence, and each receipt carries the matching row.
    """

    period_end = "2025-12-31"
    document_version_id = "topic-version-2025"
    rows = (
        (
            "topic-source-a",
            "topic-loan-row-a",
            "Công ty TNHH Đầu tư A",
        ),
        (
            "topic-source-b",
            "topic-loan-row-b",
            "Công ty Cổ phần Phát triển B",
        ),
    )
    facts: list[dict] = []
    receipts: list[EvidenceReceipt] = []
    for evidence_id, chunk_id, borrower in rows:
        quote = (
            "| Bên cho vay | Doanh nghiệp vay | Ngành |\n"
            f"| MBB | {borrower} | Bất động sản |"
        )
        fact = {
            "kind": "borrower_company",
            "borrower": borrower,
            "relationship": "lender_to_borrower",
            "lender": "MBB",
            "lender_ticker": "MBB",
            "query_lender": "MBB",
            "source_ticker": "MBB",
            "source_issuer": "MBB",
            "borrower_scope": "legal_entity",
            "exact_legal_borrower_confirmed": True,
            "industry": "real_estate",
            "industry_evidence_scope": "borrower_row",
            "industry_evidence_ids": [evidence_id],
            "industry_evidence": {
                "evidence_id": evidence_id,
                "document_version_id": document_version_id,
                "chunk_id": chunk_id,
                "period_end": period_end,
                "source_ticker": "MBB",
                "source_issuer": "MBB",
                "industry": "real_estate",
                "quote": quote,
            },
            "source_evidence_ids": [evidence_id],
            "document_version_id": document_version_id,
            "chunk_id": chunk_id,
            "period_end": period_end,
        }
        facts.append(fact)
        receipts.append(
            EvidenceReceipt(
                evidence_id,
                "document_chunk",
                chunk_id,
                obligation.concept_id or "borrower_companies",
                {
                    "ticker": "MBB",
                    "source_ticker": "MBB",
                    "source_issuer": "MBB",
                    "lender_ticker": "MBB",
                    "query_anchor": "MBB",
                    "borrower_scope": "legal_entity",
                    "exact_legal_borrower_confirmed": True,
                    "document_version_id": document_version_id,
                    "chunk_id": chunk_id,
                    "period_end": period_end,
                    "scope": "consolidated",
                    "industry": "real_estate",
                    "industry_evidence_ids": [evidence_id],
                    "quote": quote,
                    "facts": [fact],
                },
            )
        )

    evidence_ids = [receipt.evidence_id for receipt in receipts]
    claim = {
        "claim_type": "observed",
        "concept_id": obligation.concept_id,
        "topic": obligation.concept_id,
        "ticker": "MBB",
        "period_end": period_end,
        "scope": "consolidated",
        "facts": facts,
        "quote": "\n".join(receipt.metadata["quote"] for receipt in receipts),
        "complete": False,
        "direct": True,
        "relationship_direction": "lender_to_borrower",
        "source_evidence_ids": evidence_ids,
        "evidence_ids": evidence_ids,
    }
    return Answer(
        "partial",
        "Kỳ báo cáo 2025-12-31: các doanh nghiệp quan sát được gồm A và B.",
        "document_explanation",
        (claim,),
        tuple(receipts),
        degradation="partial",
    )


class RequestRoutingStatusTests(TestCase):
    def test_completeness_alone_does_not_create_semantic_identity(self):
        self.assertFalse(AnswerRequirements(completeness_required=True).applicable)
        self.assertTrue(
            AnswerRequirements(required_concepts=("borrower_companies",), completeness_required=True).applicable
        )

    def test_legacy_probe_values_do_not_invent_search_or_candidate_counts(self):
        self.assertEqual(coerce_probe_result(True, exact_reason="covered"), ProbeResult("exact", "covered"))
        self.assertEqual(
            coerce_probe_result(False, exact_reason="covered"),
            ProbeResult("none", "source_probe_negative"),
        )
        self.assertEqual(
            coerce_probe_result(None, exact_reason="covered"),
            ProbeResult("unknown", "discovery_not_run"),
        )
        self.assertTrue(is_probe_reason_code("industry_loan_source_anchor_unverified"))

    def test_probe_status_and_reason_are_preserved_by_coverage_resolver(self):
        obligation = _topic_obligation()
        for result in (
            ProbeResult("none", "searched_but_no_support", True, 0, "corpus-v1"),
            ProbeResult("error", "financial_discovery_error:TimeoutError", True, None, "corpus-v1"),
        ):
            with self.subTest(status=result.status):
                candidate = CoverageResolver(document_probe=lambda _item, result=result: result).candidates(obligation)[0]
                self.assertEqual(candidate.coverage, result.status)
                self.assertEqual(candidate.reason_code, result.reason_code)
                self.assertEqual(candidate.corpus_snapshot, "corpus-v1")

    def test_latest_constraint_allows_bounded_probe_but_unresolved_identity_blocks(self):
        calls = []
        probe = lambda item: calls.append(item.obligation_id) or ProbeResult("partial", "financial_document_partial_observation", True, 1)
        latest = replace(
            _topic_obligation(),
            requirements=replace(_topic_obligation().requirements, unresolved=("latest_period_unverified",)),
        )
        candidate = CoverageResolver(document_probe=probe).candidates(latest)[0]
        self.assertEqual(candidate.coverage, "partial")
        self.assertEqual(calls, ["topic-1"])
        unresolved = replace(
            _topic_obligation(),
            concept_id=None,
            requirements=AnswerRequirements(unresolved=("semantic_concept_unassigned",)),
        )
        candidate = CoverageResolver(document_probe=lambda _item: self.fail("probe must not run")).candidates(unresolved)[0]
        self.assertEqual(candidate.coverage, "none")
        self.assertEqual(candidate.reason_code, "semantic_concept_unassigned")

    def test_document_topic_variants_and_current_metric_control_keep_identity(self):
        variants = {
            "TCB phân tích cơ cấu dư nợ cho vay theo ngành": "loan_industry_breakdown",
            "MBB các công ty bất động sản đang được MBB cho vay là những ai": "borrower_companies",
            "NVL hiện đang vay ngân hàng nào nhiều nhất": "lender_debt_ranking",
            "NVL tài sản hoặc dự án đang được dùng để thế chấp là gì": "collateral_assets",
        }
        compiler = ObligationCompiler()
        for text, topic in variants.items():
            with self.subTest(text=text):
                obligations = compiler.compile(TurnRequest(text, "topic-variant", ticker=text[:3]))
                self.assertIn(topic, {item.concept_id for item in obligations})
        control = compiler.compile(TurnRequest("SSI current assets", "current-control", ticker="SSI"))
        self.assertNotIn("collateral_assets", {item.concept_id for item in control})
        self.assertNotIn("loan_industry_breakdown", {item.concept_id for item in control})

    def test_mixed_topics_do_not_overwrite_an_explicit_unrelated_document_goal(self):
        request = TurnRequest(
            "VHM phải thu khách hàng ở những đối tác nào; đồng thời NVL có những công ty bất động sản nào vay vốn và tài sản nào thế chấp?",
            "mixed-explicit-goal",
            ticker="VHM",
        )
        explicit = Obligation(
            "receivable",
            "document_fact",
            ("VHM",),
            concept_id="receivables",
            query_text=request.text,
        )
        obligations = normalize_obligations(request, (explicit,))
        self.assertEqual(len(obligations), 1)
        self.assertEqual(obligations[0].concept_id, "receivables")
        self.assertNotIn("borrower_companies", obligations[0].requirements.required_concepts)
        self.assertNotIn("collateral_assets", obligations[0].requirements.required_concepts)

    def test_supporting_topic_quote_cannot_discharge_list_through_final_composer(self):
        obligation = _topic_obligation()
        answer = _topic_answer(obligation, direct=False, facts=())
        validated = validate_answer_obligations(
            TurnRequest(obligation.query_text, "topic-support", ticker="MBB"),
            answer,
            obligations=(obligation,),
        )
        self.assertEqual(validated.state, "insufficient")
        self.assertFalse(validated.claims)

        # A malformed legacy answer can bypass semantic filtering in an
        # integration boundary; final authority must still reject it.
        malformed = _topic_answer(obligation, direct=False, facts=())
        reconciled = reconcile_answer_obligations(malformed, (obligation,))
        self.assertNotEqual(reconciled.routing_metadata["answer_authority"]["final_state"], "full")
        with self.assertRaises(PresentationGuardError):
            compose_answer(reconciled, (obligation,), locale="vi")

    def test_partial_industry_fact_is_retained_without_becoming_a_complete_breakdown(self):
        obligation = _topic_obligation(
            topic="loan_industry_breakdown",
            operation="breakdown",
        )
        facts = (
            {
                "kind": "industry_breakdown",
                "industry": "Công nghiệp",
                "amount": "1234",
                "amount_unit": "triệu VND",
            },
        )
        answer = _topic_answer(obligation, direct=False, facts=facts, complete=False)
        request = TurnRequest("TCB cơ cấu dư nợ cho vay theo ngành", "topic-partial", ticker="MBB")
        validated = validate_answer_obligations(request, answer, obligations=(obligation,))
        self.assertEqual(validated.state, "partial")
        self.assertEqual(len(validated.claims), 1)
        reconciled = reconcile_answer_obligations(validated, (obligation,))
        self.assertEqual(reconciled.routing_metadata["answer_authority"]["final_state"], "partial")
        self.assertFalse(reconciled.routing_metadata["answer_authority"]["passed"])

    def test_unsupported_industry_field_cannot_hide_behind_complete_quote_marker(self):
        obligation = _topic_obligation(
            topic="loan_industry_breakdown",
            operation="breakdown",
        )
        answer = _topic_answer(
            obligation,
            direct=False,
            complete=True,
            facts=(
                {
                    "kind": "industry_breakdown",
                    "industry": "Công nghiệp",
                    "amount": "1234",
                    "amount_unit": "triệu VND",
                },
            ),
        )
        request = TurnRequest("TCB cơ cấu dư nợ cho vay theo ngành", "topic-marker", ticker="MBB")
        validated = validate_answer_obligations(request, answer, obligations=(obligation,))
        self.assertEqual(validated.state, "partial")
        self.assertIn(
            "topic_observation_support_only",
            validated.routing_metadata["semantic_validation"]["failures"],
        )
        reconciled = reconcile_answer_obligations(validated, (obligation,))
        self.assertNotEqual(reconciled.routing_metadata["answer_authority"]["final_state"], "full")

    def test_latest_support_reference_keeps_original_freshness_gap(self):
        obligation = _topic_obligation(
            role="support",
            unresolved=("latest_period_unverified",),
        )
        request = TurnRequest(obligation.query_text, "latest-support", ticker="MBB")
        answer = bind_verified_claims(_latest_support_topic_answer(obligation))
        validated = validate_answer_obligations(request, answer, obligations=(obligation,))
        self.assertTrue(validated.claims)
        reconciled = reconcile_answer_obligations(validated, (obligation,))
        authority = reconciled.routing_metadata["answer_authority"]
        self.assertNotEqual(authority["final_state"], "full")
        item = authority["obligations"][0]
        self.assertEqual(item["answer_role"], "support")
        self.assertEqual(item["unresolved"], ["latest_period_unverified"])
        self.assertTrue(item["reference_only"])
        self.assertIn("latest_period_unverified", authority["residual_reasons"])

    def test_component_binding_keeps_typed_relation_provenance_bound(self):
        obligation = _topic_obligation()
        original = replace(
            _latest_support_topic_answer(obligation),
            routing_metadata={
                "source_comparison": {
                    "evidence_ids": ["topic-source-a"],
                    "duplicate_evidence_ids": ["topic-source-b"],
                    "conflicting_evidence_ids": ["topic-source-a"],
                },
            },
        )
        original_source_by_borrower = {
            fact["borrower"]: fact["source_evidence_ids"][0]
            for fact in original.claims[0]["facts"]
        }
        bound = _bind_component(original, "topic-step", obligation.obligation_id)

        receipt_by_active_id = {
            receipt.evidence_id: receipt
            for receipt in bound.evidence
        }
        self.assertEqual(len(receipt_by_active_id), 2)
        self.assertEqual(
            {
                receipt.metadata["source_evidence_id"]
                for receipt in bound.evidence
            },
            {"topic-source-a", "topic-source-b"},
        )
        claim = bound.claims[0]
        self.assertEqual(
            set(claim["evidence_ids"]),
            {receipt.evidence_id for receipt in bound.evidence},
        )
        self.assertEqual(
            set(claim["source_evidence_ids"]),
            {receipt.evidence_id for receipt in bound.evidence},
        )
        active_by_original = {
            receipt.metadata["source_evidence_id"]: receipt.evidence_id
            for receipt in bound.evidence
        }
        comparison = bound.routing_metadata["source_comparison"]
        self.assertEqual(
            comparison["evidence_ids"],
            [active_by_original["topic-source-a"]],
        )
        self.assertEqual(
            comparison["duplicate_evidence_ids"],
            [active_by_original["topic-source-b"]],
        )
        self.assertEqual(
            comparison["conflicting_evidence_ids"],
            [active_by_original["topic-source-a"]],
        )
        for fact in claim["facts"]:
            source_id = fact["source_evidence_ids"][0]
            receipt = receipt_by_active_id[source_id]
            self.assertEqual(fact["industry_evidence_ids"], [receipt.evidence_id])
            self.assertEqual(
                fact["industry_evidence"]["evidence_id"],
                receipt.evidence_id,
            )
            self.assertEqual(fact["document_version_id"], "topic-version-2025")
            self.assertEqual(fact["chunk_id"], receipt.metadata["chunk_id"])
            self.assertEqual(fact["source_issuer"], "MBB")
            self.assertEqual(
                receipt.metadata["facts"][0]["source_evidence_ids"],
                [receipt.evidence_id],
            )
            self.assertEqual(
                receipt.metadata["facts"][0]["industry_evidence"]["evidence_id"],
                receipt.evidence_id,
            )
            self.assertEqual(
                receipt.metadata["source_evidence_id"],
                original_source_by_borrower[fact["borrower"]],
            )

    def test_latest_topic_support_keeps_only_freshness_as_requirement_gap(self):
        obligation = _topic_obligation(
            topic="borrower_companies",
            role="support",
            unresolved=("latest_period_unverified",),
        )
        answer = replace(
            _topic_answer(obligation),
            routing_metadata={
                "financial_document_topic": "borrower_companies",
                "observation_status": "direct",
                "route_candidates": [{
                    "obligation_id": obligation.obligation_id,
                    "reason_code": "financial_document_partial_observation",
                }],
            },
        )
        request = TurnRequest(obligation.query_text, "latest-topic-support", ticker="MBB")
        validated = validate_answer_obligations(request, answer, obligations=(obligation,))
        reconciled = reconcile_answer_obligations(validated, (obligation,))
        authority = reconciled.routing_metadata["answer_authority"]
        item = authority["obligations"][0]
        self.assertFalse(authority["passed"])
        self.assertIn("latest_period_unverified", authority["residual_reasons"])
        self.assertNotIn("financial_requirement_unresolved", authority["residual_reasons"])
        self.assertNotIn("financial_requirement_unresolved", item["reasons"])
        self.assertEqual(item["unresolved"], ["latest_period_unverified"])

    def test_positive_partial_probe_is_not_left_as_a_residual_gap(self):
        obligation = _topic_obligation(
            topic="borrower_companies",
            role="support",
            unresolved=("latest_period_unverified",),
        )
        answer = replace(
            _topic_answer(obligation),
            routing_metadata={
                "financial_document_topic": "borrower_companies",
                "route_candidates": [{
                    "obligation_id": obligation.obligation_id,
                    "route_id": "R2",
                    "coverage": "partial",
                    "reason_code": "partial_evidence_found",
                }],
            },
        )
        reconciled = reconcile_answer_obligations(
            validate_answer_obligations(
                TurnRequest(obligation.query_text, "partial-probe", ticker="MBB"),
                answer,
                obligations=(obligation,),
            ),
            (obligation,),
        )
        authority = reconciled.routing_metadata["answer_authority"]
        self.assertIn("latest_period_unverified", authority["residual_reasons"])
        self.assertNotIn("partial_evidence_found", authority["residual_reasons"])
        self.assertNotIn("financial_document_partial_observation", authority["residual_reasons"])

    def test_successful_fallback_claim_ignores_earlier_negative_probe(self):
        obligation = Obligation(
            "margin-1",
            "structured_fact",
            ("SSI",),
            concept_id="margin_lending",
            operation="lookup",
            requirements=AnswerRequirements(
                required_concepts=("margin_lending",),
                operation="lookup",
            ),
        )
        claim = {
            "claim_id": "margin-claim",
            "claim_type": "observed",
            "concept_id": "margin_lending",
            "metric": "margin_lending",
            "label": "Dư nợ cho vay ký quỹ",
            "subject": "Cho vay ký quỹ",
            "ticker": "SSI",
            "period_end": "2025-12-31",
            "value": "38616232016646",
            "unit": "VND",
            "direct": True,
            "evidence_ids": ["margin-receipt"],
        }
        receipt = EvidenceReceipt(
            "margin-receipt",
            "document_chunk",
            "fixture://margin",
            "margin_lending",
            {"ticker": "SSI", "period_end": "2025-12-31"},
        )
        answer = Answer(
            "full",
            "Dư nợ cho vay ký quỹ của SSI là 38.616,2 tỷ đồng.",
            "financial_fact",
            (claim,),
            (receipt,),
            routing_metadata={
                "obligation_results": [
                    {
                        "obligation_id": "margin-1",
                        "status": "none",
                        "reason": "source_probe_negative",
                    },
                    {
                        "obligation_id": "margin-1",
                        "status": "full",
                        "reason": "semantic_validation_full",
                    },
                ],
                "source_status_reason": "source_probe_negative",
                "route_candidates": [
                    {
                        "obligation_id": "margin-1",
                        "route_id": "R1",
                        "coverage": "none",
                        "reason_code": "source_probe_negative",
                    },
                    {
                        "obligation_id": "margin-1",
                        "route_id": "R2",
                        "coverage": "exact",
                        "reason_code": "structured_cell_covered",
                    },
                ],
            },
        )
        reconciled = reconcile_answer_obligations(answer, (obligation,))
        authority = reconciled.routing_metadata["answer_authority"]
        self.assertTrue(authority["passed"])
        self.assertEqual(authority["final_state"], "full")
        self.assertNotIn("source_probe_negative", authority["residual_reasons"])
        self.assertNotIn("source_probe_negative", authority["obligations"][0]["reasons"])

    def test_typed_topic_rows_are_direct_partial_results_without_fullness(self):
        cases = (
            (
                "loan_industry_breakdown",
                "breakdown",
                {
                    "kind": "industry_breakdown",
                    "industry": "Công nghiệp",
                    "amount": "1234",
                    "amount_unit": "triệu VND",
                },
            ),
            (
                "collateral_assets",
                "list",
                {
                    "kind": "collateral",
                    "asset_or_project": "Dự án A",
                    "relationship": "collateral_for_debt",
                    "amount": "1176.2",
                    "amount_unit": "tỷ đồng",
                },
            ),
        )
        for topic, operation, fact in cases:
            with self.subTest(topic=topic):
                obligation = _topic_obligation(topic=topic, operation=operation)
                answer = _topic_answer(
                    obligation,
                    facts=(fact,),
                    complete=False,
                )
                request = TurnRequest(obligation.query_text, f"typed-partial-{topic}", ticker="MBB")
                validated = validate_answer_obligations(
                    request,
                    answer,
                    obligations=(obligation,),
                )
                self.assertEqual(validated.state, "partial")
                detail = validated.routing_metadata["semantic_validation"]["obligations"][0]
                self.assertIn("completeness_unverified", detail["failures"])
                self.assertNotIn("operation_incomplete", detail["failures"])
                reconciled = reconcile_answer_obligations(validated, (obligation,))
                authority_item = reconciled.routing_metadata["answer_authority"]["obligations"][0]
                self.assertEqual(authority_item["direct_claim_indices"], [0])
                self.assertEqual(authority_item["reference_claim_indices"], [])
                self.assertEqual(authority_item["status"], "partial")
                self.assertIn("completeness_unverified", authority_item["reasons"])

    def test_unsupported_direct_flag_keeps_typed_fact_partial_even_with_complete_marker(self):
        obligation = _topic_obligation(
            topic="loan_industry_breakdown",
            operation="breakdown",
        )
        answer = _topic_answer(
            obligation,
            direct=False,
            complete=True,
            facts=(
                {
                    "kind": "industry_breakdown",
                    "industry": "Công nghiệp",
                    "amount": "1234",
                    "amount_unit": "triệu VND",
                },
            ),
        )
        request = TurnRequest(obligation.query_text, "typed-direct-flag", ticker="MBB")
        validated = validate_answer_obligations(request, answer, obligations=(obligation,))
        detail = validated.routing_metadata["semantic_validation"]["obligations"][0]
        self.assertIn("topic_observation_support_only", detail["failures"])
        reconciled = reconcile_answer_obligations(validated, (obligation,))
        authority = reconciled.routing_metadata["answer_authority"]
        self.assertNotEqual(authority["final_state"], "full")
        self.assertIn("topic_observation_support_only", authority["residual_reasons"])

    def test_topic_observation_reason_survives_empty_fact_filter(self):
        cases = (
            ("borrower_companies", "named_real_estate_borrowers_unverified"),
            ("lender_debt_ranking", "lender_column_unverified"),
        )
        for topic, observation_reason in cases:
            with self.subTest(topic=topic):
                obligation = _topic_obligation(topic=topic, operation="list" if topic == "borrower_companies" else "ranking")
                answer = replace(
                    _topic_answer(obligation, direct=False, facts=(), complete=False),
                    routing_metadata={
                        "financial_document_topic": topic,
                        "observation_status": "supporting",
                        "observation_reason": observation_reason,
                    },
                )
                request = TurnRequest(obligation.query_text, f"topic-reason-{topic}", ticker="MBB")
                validated = validate_answer_obligations(request, answer, obligations=(obligation,))
                reconciled = reconcile_answer_obligations(validated, (obligation,))
                authority = reconciled.routing_metadata["answer_authority"]
                item = authority["obligations"][0]
                self.assertEqual(item["reasons"], [observation_reason])
                self.assertIn(observation_reason, authority["residual_reasons"])
                self.assertNotIn("obligation_unanswered", authority["residual_reasons"])
                self.assertNotIn("entities_incomplete", authority["residual_reasons"])

    def test_actual_adapter_executor_and_composer_keep_observed_rows_partial(self):
        quote = (
            "## Cho vay khách hàng bất động sản\n"
            "| Tên công ty | Ngành nghề |\n"
            "|---|---|\n"
            "| Công ty TNHH Đầu tư A | Bất động sản |\n"
            "| Công ty CP Phát triển B | Bất động sản |\n"
        )
        answer, repository, obligations = _run_actual_topic_pipeline(quote)
        self.assertTrue(repository.calls)
        self.assertEqual(obligations[0].concept_id, "borrower_companies")
        self.assertNotEqual(answer.routing_metadata["answer_authority"]["final_state"], "full")
        self.assertIn("Công ty TNHH Đầu tư A", answer.text)
        self.assertIn("Công ty CP Phát triển B", answer.text)
        self.assertIn("chưa xác nhận", answer.text.lower())
        self.assertIn("đầy đủ", answer.text.lower())

    def test_actual_adapter_direction_guard_blocks_unrelated_borrowing_table(self):
        quote = (
            "## Bất động sản: công ty đang vay vốn\n"
            "| Tên công ty | Ngành nghề |\n"
            "|---|---|\n"
            "| Công ty TNHH Đầu tư A | Bất động sản |\n"
            "| Công ty CP Phát triển B | Bất động sản |\n"
        )
        answer, repository, obligations = _run_actual_topic_pipeline(quote)
        self.assertTrue(repository.calls)
        self.assertEqual(obligations[0].concept_id, "borrower_companies")
        self.assertNotEqual(answer.routing_metadata["answer_authority"]["final_state"], "full")
        self.assertNotIn("Công ty TNHH Đầu tư A", answer.text)
