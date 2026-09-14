"""Service-level publication regressions for the final delivery gate.

These tests keep source execution deterministic and exercise the same service
path used by the persisted turn repository.  The recorded planner variants
are intentionally different only in their raw obligation shape; they must
produce the same accepted calculation publication.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase

from ai_chat.application.answer_composition import (
    compose_answer as deterministic_compose,
    guard_presentation,
)
from ai_chat.application.answer_validation import reconcile_answer_obligations
from ai_chat.application.executor import DeterministicExecutor
from ai_chat.application.request_normalization import normalize_obligations
from ai_chat.application.service import ChatApplicationService
from ai_chat.domain.contracts import (
    Answer,
    AuthorizationContext,
    EvidenceReceipt,
    Obligation,
    TurnRequest,
)
from ai_chat.infrastructure.repository import ChatTurnRepository
from ai_chat.tests_planned_execution import Financial


Q207_TEXT = (
    "Hãy tính tỷ lệ tăng trưởng doanh thu thuần hợp nhất của HDC quý 1 năm 2026 "
    "so với quý 1 năm 2025 từ hai số liệu doanh thu, và nêu công thức cùng nguồn."
)
Q325_TEXT = (
    "Giải thích ngắn gọn ROE là gì, đồng thời tính tăng trưởng doanh thu thuần hợp nhất HDC quý 1 năm 2026 "
    "so với quý 1 năm 2025, nêu công thức và nguồn."
)
Q327_TEXT = "DGW doanh thu thuần hợp nhất năm 2025 thay đổi thế nào và công ty giải trình nguyên nhân gì?"
Q207_ROWS = {
    ("HDC", "2026-03-31", "consolidated"): "248696847347",
    ("HDC", "2025-03-31", "consolidated"): "98970808366",
}
AUTH = AuthorizationContext("public", "delivery-publication", "internal", locale="vi")


def _q207_financial_obligation(obligation_id: str = "semantic-1") -> Obligation:
    return Obligation(
        obligation_id,
        "structured_fact",
        ("HDC",),
        concept_id="net_revenue",
        operation="lookup",
        evidence_requirement="structured",
        query_text=Q207_TEXT,
    )


def _raw_q207_plan(*, include_formula_education: bool = False) -> tuple[Obligation, ...]:
    raw = (
        _q207_financial_obligation("semantic-1"),
        replace(_q207_financial_obligation("semantic-2"), period="2025-03-31"),
        replace(_q207_financial_obligation("semantic-3"), period=None, operation="percentage_change"),
    )
    if include_formula_education:
        raw += (
            Obligation(
                "semantic-4",
                "education",
                concept_id="revenue_growth_rate_formula",
                operation="define",
                query_text=Q207_TEXT,
            ),
        )
    return raw


class _Q207Financial(Financial):
    ticker_universe = ("HDC",)

    def probe_coverage(self, obligation):
        return True

    def fetch_facts(self, ticker, metric_keys, as_of, **kwargs):
        payload = super().fetch_facts(ticker, metric_keys, as_of, **kwargs)
        # The shared test source is annual/quarter agnostic.  Q207 deliberately
        # uses quarterly cells, so keep the period label aligned with the
        # requested date before the normal verifier sees the fixture.
        period = f"Q{(int(as_of[5:7]) + 2) // 3}"
        for fact in payload.get("facts", ()):
            fact["period"] = period
            fact["scope"] = kwargs.get("scope") or "consolidated"
        return payload


class _ROEFinancial(_Q207Financial):
    """Annual percentage fixture for the genuine two-goal ROE request."""

    def fetch_facts(self, ticker, metric_keys, as_of, **kwargs):
        payload = super().fetch_facts(ticker, metric_keys, as_of, **kwargs)
        for fact in payload.get("facts", ()):
            fact.update(
                label="ROE",
                unit="%",
                period="FY",
                period_end=as_of,
            )
        return payload


class _RecordedPlanner:
    provider = "fixture"
    model = "recorded-qwen-shape"

    def __init__(self, obligations):
        self.obligations = obligations

    def plan(self, request, *, tickers):
        return SimpleNamespace(
            confidence=0.95,
            usage={},
            clarification=None,
            obligations=self.obligations,
        )


def _run_q207(raw_obligations, *, key: str):
    source = _Q207Financial(Q207_ROWS)
    repository = ChatTurnRepository()
    service = ChatApplicationService(
        repository,
        DeterministicExecutor(source),
        semantic_planner=_RecordedPlanner(raw_obligations),
        semantic_planner_mode="primary",
    )
    turn, _ = service.admit(
        AUTH,
        TurnRequest(Q207_TEXT, key, known_as_of="2026-09-14", locale="vi"),
    )
    service.run(AUTH, turn)
    turn.refresh_from_db()
    return turn, source


class RecordedPlannerPublicationTests(TestCase):
    def test_q207_three_financial_nodes_publish_full_with_formula_and_sources(self):
        turn, source = _run_q207(_raw_q207_plan(), key="q207-financial-only")

        self.assertEqual(turn.status, "completed", turn.error_code)
        self.assertEqual(turn.answer_payload["state"], "full", turn.answer_text)
        self.assertIn("Công thức", turn.answer_text)
        self.assertIn("(248696847347 - 98970808366) / 98970808366 × 100", turn.answer_text)
        self.assertEqual(len(source.calls), 2)
        routing = turn.answer_payload["routing"]
        self.assertTrue(routing["delivery_acceptance"]["valid"], routing["delivery_acceptance"])
        self.assertEqual(routing["presentation"]["state"], "full")
        self.assertEqual(routing["presentation"]["guard"]["status"], "passed")
        self.assertEqual(
            set(routing["answer_authority"]["direct_obligation_ids"]),
            {"semantic-1"},
        )
        self.assertEqual(turn.answer_text.count("Số liệu đầu vào"), 0)
        self.assertEqual(turn.answer_text.count("Doanh thu thuần của HDC là 248,7 tỷ VND."), 1)
        self.assertEqual(turn.answer_text.count("Doanh thu thuần của HDC là 99 tỷ VND."), 1)
        derived_block = next(
            block for block in routing["presentation"]["blocks"]
            if block.get("claim_indices") == [2]
        )
        self.assertNotIn("Số liệu đầu vào", derived_block["text"])
        self.assertEqual(
            [block["claim_indices"] for block in routing["presentation"]["blocks"] if block.get("claim_ids")],
            [[2], [0], [1]],
        )

    def test_q207_financial_plus_formula_education_node_still_publishes_full(self):
        turn, source = _run_q207(
            _raw_q207_plan(include_formula_education=True),
            key="q207-financial-plus-formula-education",
        )

        self.assertEqual(turn.status, "completed", turn.error_code)
        self.assertEqual(turn.answer_payload["state"], "full", turn.answer_text)
        self.assertIn("Công thức", turn.answer_text)
        routing = turn.answer_payload["routing"]
        self.assertTrue(routing["delivery_acceptance"]["valid"], routing["delivery_acceptance"])
        self.assertEqual(routing["presentation"]["state"], "full")
        self.assertEqual(routing["presentation"]["guard"]["status"], "passed")
        self.assertEqual(len(source.calls), 2)

    def test_genuine_roe_education_and_numeric_request_remains_two_goals(self):
        question = "ROE là gì và ROE của HDC năm 2025 là bao nhiêu?"
        raw = (
            Obligation("education", "education", concept_id="roe", operation="define", query_text=question),
            Obligation(
                "numeric",
                "structured_fact",
                ("HDC",),
                concept_id="roe",
                period="2025",
                operation="lookup",
                evidence_requirement="structured",
                query_text=question,
            ),
        )
        # This question does not request a consolidation scope.  Keep the
        # source fixture keyed to the port's unconstrained ``scope=None``
        # lookup while the resulting fact still carries consolidated display
        # metadata through the source adapter.
        source = _ROEFinancial({("HDC", "2025-12-31", None): "16"})
        repository = ChatTurnRepository()
        service = ChatApplicationService(
            repository,
            DeterministicExecutor(source),
            semantic_planner=_RecordedPlanner(raw),
            semantic_planner_mode="primary",
        )
        turn, _ = service.admit(AUTH, TurnRequest(question, "roe-two-goals", locale="vi"))
        service.run(AUTH, turn)
        turn.refresh_from_db()

        self.assertEqual(turn.status, "completed", turn.error_code)
        self.assertEqual(turn.answer_payload["state"], "full", turn.answer_text)
        authority = turn.answer_payload["routing"]["answer_authority"]
        self.assertEqual(
            set(authority["direct_obligation_ids"]),
            {"education", "numeric"},
        )
        self.assertTrue(any(claim.get("output_type") == "education" for claim in turn.answer_payload["claims"]))
        self.assertTrue(any(claim.get("metric") == "roe" for claim in turn.answer_payload["claims"]))


class MixedFallbackCompositionTests(TestCase):
    def test_q325_no_cutoff_fallback_keeps_education_and_scopes_numeric_gap(self):
        raw = (
            Obligation(
                "education-1",
                "education",
                concept_id="roe",
                operation="define",
                query_text=Q325_TEXT,
            ),
            Obligation(
                "document-1",
                "document_fact",
                ("HDC",),
                concept_id="roe",
                period="2026",
                operation="coordinate",
                evidence_requirement="document",
                query_text=Q325_TEXT,
            ),
        )
        request = TurnRequest(Q325_TEXT, "q325-no-cutoff", ticker="HDC", locale="vi")
        obligations = normalize_obligations(request, raw)
        education = next(item for item in obligations if item.obligation_id == "education-1")
        document = next(item for item in obligations if item.obligation_id == "document-1")
        self.assertEqual(education.requirements.metric_keys, ())
        self.assertEqual(document.requirements.metric_keys, ("net_revenue",))
        self.assertEqual(document.requirements.operation, "percentage_change")
        self.assertEqual(
            tuple(period.isoformat() for period in document.requirements.requested_periods),
            ("2026-03-31", "2025-03-31"),
        )

        education_claim = {
            "topic_id": "roe",
            "registry_version": "v1.0.0",
            "content_revision": "2026-08-20.1",
            "output_type": "education",
            "evidence_ids": ["execution:q325-education"],
            "verification_status": "verified",
            "obligation_id": "education-1",
        }
        source_answer = Answer(
            "partial",
            "Chỉ xác nhận được các phần có bằng chứng phù hợp; yêu cầu chưa được đáp ứng đầy đủ.\n"
            "ROE (tỷ suất sinh lời trên vốn chủ)\n"
            "\nChưa tìm được bằng chứng phù hợp cho ROE (HDC).\n"
            "\nChưa hoàn thành được phép tính với các toán hạng đã kiểm chứng.",
            "financial_fact",
            claims=(education_claim,),
            evidence=(
                EvidenceReceipt(
                    "execution:q325-education",
                    "education_registry",
                    "fixture:roe",
                    "roe",
                    {"topic_id": "roe"},
                ),
            ),
            routing_metadata={
                "semantic_validation": {
                    "obligations": [
                        {"obligation_id": "education-1", "passed": True, "failures": []},
                        {
                            "obligation_id": "document-1",
                            "passed": False,
                            "failures": [
                                "obligation_unanswered",
                                "entities_incomplete",
                                "calculation_requires_two_operands:percentage_change:net_revenue",
                            ],
                        },
                    ],
                },
                "operation_failures": [
                    "calculation_requires_two_operands:percentage_change:net_revenue",
                ],
            },
        )
        answer = reconcile_answer_obligations(source_answer, obligations)
        final = deterministic_compose(answer, obligations, locale="vi")

        self.assertEqual(final.state, "partial")
        self.assertTrue(guard_presentation(answer, final))
        blocks = final.routing_metadata["presentation"]["blocks"]
        education = next(block for block in blocks if block["kind"] == "education")
        limitation = next(block for block in blocks if block["kind"] == "limitation")
        self.assertEqual(education["obligation_ids"], ["education-1"])
        self.assertNotIn("Chưa tìm được bằng chứng", education["text"])
        self.assertEqual(limitation["obligation_ids"], ["document-1"])
        self.assertIn("Chưa đủ hai số liệu", limitation["text"])
        self.assertNotIn("ROE (HDC)", limitation["text"])
        self.assertEqual(final.text, "\n\n".join(block["text"] for block in blocks if block.get("text")))

    def test_numeric_missing_data_does_not_acquire_company_explanation_cause(self):
        authority = {
            "residual_reasons": [
                "obligation_unanswered",
                "entities_incomplete",
                "calculation_requires_two_operands:percentage_change:net_revenue",
            ],
            "unresolved_obligation_ids": ["numeric"],
            "obligations": [
                {
                    "obligation_id": "numeric",
                    "kind": "structured_fact",
                    "operation": "percentage_change",
                    "reasons": [
                        "obligation_unanswered",
                        "entities_incomplete",
                        "calculation_requires_two_operands:percentage_change:net_revenue",
                    ],
                },
            ],
        }
        answer = Answer(
            "insufficient",
            "legacy text",
            "financial_fact",
            routing_metadata={"answer_authority": authority},
        )
        final = deterministic_compose(answer, ())
        limitation = next(
            block for block in final.routing_metadata["presentation"]["blocks"]
            if block["kind"] == "limitation"
        )
        self.assertNotIn("tuyên bố giải trình", limitation["text"])
        self.assertIn("hai số liệu", limitation["text"])
        self.assertTrue(guard_presentation(answer, final))

    def test_q327_reconcile_carries_explanation_context_without_broad_gap_merge(self):
        raw = (
            Obligation(
                "explanation-numeric",
                "structured_fact",
                ("DGW",),
                concept_id="net_revenue",
                period="2025",
                operation="period_comparison",
                evidence_requirement="structured",
                query_text=Q327_TEXT,
            ),
            Obligation(
                "document-1",
                "document_fact",
                ("DGW",),
                period="2025",
                operation="coordinate",
                evidence_requirement="document",
                query_text=Q327_TEXT,
            ),
        )
        request = TurnRequest(Q327_TEXT, "q327-explanation", ticker="DGW", locale="vi")
        obligations = normalize_obligations(request, raw)
        source_answer = Answer(
            "partial",
            "legacy text",
            "financial_fact",
            routing_metadata={
                "semantic_validation": {
                    "obligations": [
                        {
                            "obligation_id": "explanation-numeric",
                            "passed": False,
                            "failures": ["comparison_period_unresolved"],
                        },
                        {
                            "obligation_id": "document-1",
                            "passed": False,
                            "failures": [
                                "explanation_claim_missing",
                                "obligation_unanswered",
                                "entities_incomplete",
                            ],
                        },
                    ],
                },
            },
        )
        answer = reconcile_answer_obligations(source_answer, obligations)
        authority_item = next(
            item for item in answer.routing_metadata["answer_authority"]["obligations"]
            if item["obligation_id"] == "document-1"
        )
        self.assertEqual(authority_item["kind"], "document_fact")
        self.assertEqual(authority_item["concept_id"], "issuer_performance_explanation")
        self.assertEqual(authority_item["qualitative_concept"], "issuer_performance_explanation")

        final = deterministic_compose(answer, obligations, locale="vi")
        limitation = next(
            block for block in final.routing_metadata["presentation"]["blocks"]
            if block["kind"] == "limitation"
        )
        self.assertEqual(len(limitation["reason_groups"]), 2)
        explanation_group = next(
            group for group in limitation["reason_groups"]
            if "explanation_claim_missing" in group["reason_codes"]
        )
        self.assertEqual(
            set(explanation_group["reason_codes"]),
            {"explanation_claim_missing", "obligation_unanswered", "entities_incomplete"},
        )
        self.assertIn("giải trình", limitation["text"].casefold())
        self.assertIn("hai kỳ", limitation["text"].casefold())
        self.assertNotIn("document_fact", limitation["text"])
        self.assertTrue(guard_presentation(answer, final))


def _omit_formula(rendered: Answer) -> Answer:
    """Inject the observed Q207 renderer omission while keeping block text coherent."""
    presentation = deepcopy(rendered.routing_metadata.get("presentation") or {})
    blocks = presentation.get("blocks") or []
    for block in blocks:
        if "Công thức:" in str(block.get("text") or ""):
            block["text"] = block["text"].replace(
                " Công thức: (248696847347 - 98970808366) / 98970808366 × 100.",
                "",
            )
            break
    text = "\n\n".join(str(block.get("text") or "") for block in blocks if block.get("text"))
    return replace(
        rendered,
        text=text,
        routing_metadata={**rendered.routing_metadata, "presentation": presentation},
    )


class DeliveryDecisionPublicationTests(TestCase):
    def test_second_render_repair_cannot_publish_stale_delivery_reason(self):
        calls = []

        def compose_once(answer, obligations=(), *, locale=None):
            calls.append(answer)
            rendered = deterministic_compose(answer, obligations, locale=locale)
            return _omit_formula(rendered) if len(calls) == 1 else rendered

        with patch("ai_chat.application.service.compose_answer", side_effect=compose_once):
            turn, _source = _run_q207(_raw_q207_plan(), key="delivery-transient-repair")

        # The second render contains the formula, but the authority helper is
        # monotonic and still carries the first delivery gap.  Publishing that
        # combination would make the text and limitation disagree, so the
        # service fails closed at the final guard boundary.
        self.assertEqual(turn.status, "failed")
        self.assertEqual(turn.error_code, "INTERNAL_ERROR")
        self.assertEqual(turn.error_message, "publication_guard_failed")
        self.assertEqual(turn.answer_payload, {})
        self.assertLessEqual(len(calls), 2)

    def test_post_guard_formula_corruption_fails_closed(self):
        calls = []

        def compose_always_omits(answer, obligations=(), *, locale=None):
            calls.append(answer)
            return _omit_formula(deterministic_compose(answer, obligations, locale=locale))

        with patch("ai_chat.application.service.compose_answer", side_effect=compose_always_omits):
            turn, _source = _run_q207(_raw_q207_plan(), key="delivery-persistent-omission")

        self.assertEqual(turn.status, "failed", (turn.status, turn.error_code, turn.error_message, turn.answer_payload))
        self.assertEqual(turn.error_code, "INTERNAL_ERROR")
        self.assertEqual(turn.error_message, "publication_guard_failed")
        self.assertEqual(turn.answer_payload, {})
        self.assertLessEqual(len(calls), 2)


class SourceBlockedPublicationTests(TestCase):
    def test_source_blocked_formula_keeps_insufficient_status_and_source_reason(self):
        source = _Q207Financial({("HDC", "2026-03-31", "consolidated"): "248696847347"})
        repository = ChatTurnRepository()
        service = ChatApplicationService(
            repository,
            DeterministicExecutor(source),
            semantic_planner=_RecordedPlanner(_raw_q207_plan()),
            semantic_planner_mode="primary",
        )
        turn, _ = service.admit(AUTH, TurnRequest(Q207_TEXT, "delivery-source-blocked", locale="vi"))
        service.run(AUTH, turn)
        turn.refresh_from_db()

        self.assertEqual(turn.answer_payload["state"], "insufficient")
        routing = turn.answer_payload["routing"]
        acceptance = routing["delivery_acceptance"]
        self.assertFalse(acceptance["valid"])
        self.assertFalse(acceptance["retryable"])
        self.assertEqual(acceptance["delivery_missing_reasons"], [])
        self.assertTrue(acceptance["blocked_components"])
        self.assertIn("operation_incomplete", routing["answer_authority"]["residual_reasons"])
        self.assertNotIn("delivery_missing_formula", routing["answer_authority"]["residual_reasons"])
        self.assertEqual(routing["presentation"]["state"], "insufficient")


class PersistedPublicationContractTests(TestCase):
    def test_persisted_text_state_acceptance_and_guard_share_final_decision(self):
        turn, _source = _run_q207(_raw_q207_plan(), key="delivery-persisted-contract")

        payload = turn.answer_payload
        routing = payload["routing"]
        rendered_text = "\n\n".join(
            str(block.get("text") or "")
            for block in routing["presentation"]["blocks"]
            if block.get("text")
        )
        self.assertEqual(turn.answer_text, rendered_text)
        self.assertEqual(payload["state"], routing["presentation"]["state"])
        self.assertEqual(routing["presentation"]["guard"]["status"], "passed")
        self.assertTrue(routing["delivery_acceptance"]["valid"], routing["delivery_acceptance"])
