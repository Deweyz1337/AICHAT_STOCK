"""API service integration with real turn persistence and controlled data ports.

Amounts are synthetic test data. These tests exercise the complete request,
execution, validation and publication path without calling an LLM/provider.
"""
from datetime import date

from django.test import TestCase

from ai_chat.application.executor import DeterministicExecutor
from ai_chat.application.service import ChatApplicationService
from ai_chat.domain.contracts import Answer, AuthorizationContext, EvidenceReceipt, TurnRequest
from ai_chat.infrastructure.repository import ChatTurnRepository
from clawdata.financial_facts import METRICS, resolve_metric_keys


_LABELS = {item.key: item.label for item in METRICS}


class _Financial:
    ticker_universe = {"ACB", "VCB", "MWG", "REE", "FPT"}

    def __init__(self):
        self.calls = []
        self.empty = False
        self.empty_scopes = set()
        self.published = "2026-02-01"

    def resolve_metric_keys(self, text):
        return resolve_metric_keys(None, user_message=text)

    def fetch_facts(self, ticker, metric_keys, as_of, *, knowledge_as_of=None, scope=None, period_kind=None):
        self.calls.append((ticker, tuple(metric_keys), as_of, knowledge_as_of, scope))
        facts = [] if self.empty or scope in self.empty_scopes else [
            {
                "metric": metric, "label": _LABELS[metric], "value": "1000000",
                "unit": "%" if metric in {"roe", "roa"} else "VND",
                "year": int(as_of[:4]), "period": f"Q{(date.fromisoformat(as_of).month + 2) // 3}",
                "period_end": as_of, "scope": scope or "consolidated",
                "period_kind": period_kind,
                "source": "synthetic.pipeline", "official_published_at": self.published,
            } for metric in metric_keys
        ]
        return {"facts": facts, "missing_metrics": list(metric_keys) if self.empty else [], "period_resolution": {"fallback_applied": False}}


class _Document:
    corpus_id = "synthetic-pipeline"

    def __init__(self):
        self.calls = []
        self.empty = False

    def probe_coverage(self, obligation, *, tenant_key="public"):
        return True

    def answer(self, text, *, ticker, auth, obligation=None):
        self.calls.append(obligation)
        if self.empty:
            return Answer("insufficient", "Không có dữ liệu thử.", "document_explanation")
        req = obligation.requirements
        claims, receipts = [], []
        for metric in req.metric_keys:
            key = f"{obligation.obligation_id}:{metric}"
            unit = "%" if metric in {"roe", "roa"} else "VND"
            period = str(req.requested_period or date(2025, 12, 31))
            scope = req.requested_scope or "consolidated"
            claims.append({
                "ticker": ticker, "metric": metric, "subject": _LABELS[metric],
                "value": "1000000", "unit": unit, "period": period, "scope": scope,
                "evidence_ids": [key],
            })
            receipts.append(EvidenceReceipt(key, "document", "synthetic.fixture", key, {
                "ticker": ticker, "metric": metric, "period": period, "scope": scope,
                "unit": unit, "official_published_at": "2026-02-01",
            }))
        return Answer("full", "Dữ liệu thử đã lấy đủ.", "document_explanation", tuple(claims), tuple(receipts))


class RequestPipelineTests(TestCase):
    def setUp(self):
        self.auth = AuthorizationContext("public", "pipeline-test", "internal")
        self.financial = _Financial()
        self.repository = ChatTurnRepository()
        self.service = ChatApplicationService(self.repository, DeterministicExecutor(self.financial))
        self.sequence = 0

    def run_turn(self, text, *, conversation_id=None, capability_id=None, known_as_of=None):
        self.sequence += 1
        request = TurnRequest(text, f"pipeline-{self.sequence}", conversation_id=conversation_id,
                              capability_id=capability_id, known_as_of=known_as_of)
        turn, _ = self.service.admit(self.auth, request)
        self.service.run(self.auth, turn)
        turn.refresh_from_db()
        return turn

    def test_roman_quarter_reaches_financial_port_as_correct_entity_and_date(self):
        turn = self.run_turn("Tổng tài sản MWG quý III/2025 là bao nhiêu?", capability_id="financial_fact")
        self.assertEqual(self.financial.calls[0][:3], ("MWG", ("total_assets",), "2025-09-30"))
        self.assertEqual(turn.answer_payload["state"], "full")

    def test_insufficient_turn_keeps_intent_for_real_followup_execution(self):
        self.financial.empty = True
        first = self.run_turn("Tổng tài sản hợp nhất VCB năm 2025 là bao nhiêu?", capability_id="financial_fact")
        self.assertEqual(first.answer_payload["state"], "insufficient")
        self.assertEqual(first.request_payload["intent_context"]["metric_keys"], ["total_assets"])
        self.financial.empty = False
        second = self.run_turn("Đổi sang ACB", conversation_id=str(first.conversation_id), capability_id="financial_fact")
        self.assertEqual(self.financial.calls[-1], ("ACB", ("total_assets",), "2025-12-31", None, "consolidated"))
        self.assertEqual(second.input_text, "Đổi sang ACB")
        self.assertEqual(second.answer_payload["state"], "full")
        self.assertTrue(all(claim["ticker"] == "ACB" for claim in second.answer_payload["claims"]))

    def test_each_scope_is_executed_and_retained_through_publication(self):
        document = _Document()
        self.service = ChatApplicationService(self.repository, DeterministicExecutor(self.financial, document_repository=document))
        turn = self.run_turn("Tổng tài sản riêng và hợp nhất REE ngày 31/12/2025 là bao nhiêu?", capability_id="document_explanation")
        self.assertEqual({item.requirements.requested_scope for item in document.calls}, {"separate", "consolidated"})
        self.assertEqual({claim["scope"] for claim in turn.answer_payload["claims"]}, {"separate", "consolidated"})
        self.assertEqual(turn.answer_payload["state"], "full")

    def test_fallback_preserves_all_required_metrics_and_identity(self):
        document = _Document()
        self.financial.empty = True
        self.service = ChatApplicationService(self.repository, DeterministicExecutor(self.financial, document_repository=document))
        turn = self.run_turn("ROE và ROA của FPT năm 2025 là bao nhiêu?")
        self.assertEqual(len(document.calls), 1)
        obligation = document.calls[0]
        self.assertEqual(set(obligation.requirements.metric_keys), {"roe", "roa"})
        self.assertEqual(obligation.requirements.requested_period, date(2025, 12, 31))
        self.assertNotEqual(obligation.obligation_id, "fallback-document-1")
        self.assertEqual(turn.answer_payload["state"], "full")
        self.assertEqual(set(turn.answer_payload["routing"]["attempted_routes"]), {"R1", "R2"})

    def test_cutoff_reaches_repository_and_rejects_later_source(self):
        self.financial.published = "2026-06-01"
        turn = self.run_turn("Tổng tài sản VCB năm 2025 là bao nhiêu?", capability_id="financial_fact", known_as_of="2026-03-31")
        self.assertEqual(self.financial.calls[0][3], "2026-03-31")
        self.assertNotEqual(turn.answer_payload["state"], "full")
        self.assertEqual(turn.answer_payload["claims"], [])
        self.assertNotIn("1.000.000", turn.answer_text)

    def test_cutoff_positive_control_publishes_source_before_limit(self):
        turn = self.run_turn("Tổng tài sản VCB năm 2025 là bao nhiêu?", capability_id="financial_fact", known_as_of="2026-03-31")
        self.assertEqual(turn.answer_payload["state"], "full")
        self.assertEqual(len(turn.answer_payload["claims"]), 1)

    def test_uppercase_metric_followup_keeps_known_company_without_inventing_a_symbol(self):
        document = _Document()
        self.service = ChatApplicationService(self.repository, DeterministicExecutor(self.financial, document_repository=document))
        first = self.run_turn("Tổng tài sản VCB năm 2025", capability_id="financial_fact")
        second = self.run_turn("DOI SANG DOANH THU", conversation_id=str(first.conversation_id), capability_id="financial_fact")
        self.assertEqual(second.request_payload["intent_context"]["ticker"], "VCB")
        self.assertEqual(self.financial.calls[-1][0], "VCB")
        self.assertNotIn("total_assets", self.financial.calls[-1][1])

    def test_partial_fallback_retains_education_and_completes_only_financial_obligation(self):
        document = _Document()
        self.financial.empty = True
        self.service = ChatApplicationService(self.repository, DeterministicExecutor(self.financial, document_repository=document))
        turn = self.run_turn("ROE là gì và ROE của FPT năm 2025 là bao nhiêu?")
        self.assertEqual(len(document.calls), 1)
        self.assertEqual(turn.answer_payload["state"], "full")
        self.assertTrue(any(item.get("output_type") == "education" for item in turn.answer_payload["claims"]))
        self.assertTrue(any(item.get("ticker") == "FPT" for item in turn.answer_payload["claims"]))
        self.assertEqual(set(turn.answer_payload["routing"]["answering_routes"]), {"R1", "R2"})

    def test_partial_fallback_preserves_successful_scope_and_retrieves_missing_scope(self):
        document = _Document()
        self.financial.empty_scopes = {"separate"}
        self.service = ChatApplicationService(self.repository, DeterministicExecutor(self.financial, document_repository=document))
        turn = self.run_turn("Tổng tài sản riêng và hợp nhất REE năm 2025 là bao nhiêu?")
        self.assertEqual([item.requirements.requested_scope for item in document.calls], ["separate"])
        self.assertEqual(turn.answer_payload["state"], "full")
        self.assertEqual({item["scope"] for item in turn.answer_payload["claims"]}, {"separate", "consolidated"})
        outcomes = turn.answer_payload["routing"]["obligation_results"]
        self.assertEqual({item["route_id"] for item in outcomes}, {"R1", "R2"})

    def test_failed_partial_fallback_keeps_already_verified_scope(self):
        document = _Document()
        document.empty = True
        self.financial.empty_scopes = {"separate"}
        self.service = ChatApplicationService(self.repository, DeterministicExecutor(self.financial, document_repository=document))
        turn = self.run_turn("Tổng tài sản riêng và hợp nhất REE năm 2025 là bao nhiêu?")
        self.assertEqual(len(document.calls), 1)
        self.assertEqual(turn.answer_payload["state"], "partial")
        self.assertEqual([item["scope"] for item in turn.answer_payload["claims"]], ["consolidated"])
        self.assertEqual(turn.answer_payload["routing"]["fallback_resolved_obligation_ids"], [])
