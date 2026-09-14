"""Regression contract for the coverage-first automatic router.

These tests intentionally use small fakes.  Routing must be governed by the
published capability/corpus snapshot, not by whichever repository happens to
answer at execution time.
"""
from __future__ import annotations

from django.test import SimpleTestCase

from ai_chat.application.executor import DeterministicExecutor
from ai_chat.application.extended_handlers import CorporateActionHistoryHandler
from ai_chat.application.routing import (
    AutomaticRoutePlanner,
    CoverageResolver,
    EntityResolver,
)
from ai_chat.domain.contracts import AuthorizationContext, TurnRequest
from ai_chat.domain.contracts import Obligation


class _Financial:
    ticker_universe = {"FPT", "OCB", "VNM", "TCB"}

    def resolve_metric_keys(self, text):
        return (["roe"], []) if "ROE" in text.upper() else ([], [])

    def fetch_facts(self, ticker, metric_keys, as_of):
        return {"facts": [{"metric": "roe", "label": "ROE", "value": 16,
                            "unit": "%", "year": 2026, "period": "Q1",
                            "source": "test.financial"}], "missing_metrics": [],
                "period_resolution": {"fallback_applied": False}}


class _Document:
    corpus_id = "accepted-corpus-v1"

    def __init__(self, covered):
        self.covered = covered
        self.answer_calls = 0

    def probe_coverage(self, obligation):
        return self.covered

    def answer(self, text, *, ticker, auth):
        self.answer_calls += 1
        from ai_chat.domain.contracts import Answer, EvidenceReceipt
        return Answer(
            "full",
            "document",
            "document_explanation",
            ({
                "ticker": ticker,
                "metric": "customer_loans",
                "value": "1000000",
                "period": "2026-03-31",
                "unit": "VND",
            },),
            (EvidenceReceipt(
                "doc:1",
                "document",
                "test",
                "customer_loans",
                {"period": "2026-03-31"},
            ),),
        )


class CoverageFirstPlannerContractTests(SimpleTestCase):
    def request(self, text, **kwargs):
        return TurnRequest(text=text, idempotency_key="coverage-first", **kwargs)

    def planner(self, covered=True):
        return AutomaticRoutePlanner(CoverageResolver(lambda obligation: covered, "snapshot-1"))

    def assert_plan_invariants(self, decision):
        plan = decision.execution_plan
        self.assertIsNotNone(plan)
        self.assertEqual(plan.mode, "automatic")
        self.assertEqual(len({item.obligation_id for item in plan.obligations}), len(plan.obligations))
        self.assertEqual(len({item.step_id for item in plan.steps}), len(plan.steps))
        obligation_ids = {item.obligation_id for item in plan.obligations}
        candidate_ids = {item.obligation_id for item in plan.candidates}
        for step in plan.steps:
            self.assertIn(step.obligation_id, obligation_ids)
            self.assertIn(step.obligation_id, candidate_ids)

    def test_lowercase_ticker_is_resolved_but_terms_are_not_tickers(self):
        resolver = EntityResolver({"FPT", "OCB"})
        self.assertEqual(resolver.resolve_tickers("ROE của fpt theo BCTC"), ("FPT",))
        self.assertEqual(resolver.resolve_tickers("ROE và BCTC là gì?"), ())

    def test_pe_definition_stays_r1(self):
        decision = self.planner().plan(self.request("P/E là gì?"), has_ticker=False)
        self.assertEqual((decision.route_id, decision.capability_id), ("R1", "stable_education"))
        self.assert_plan_invariants(decision)

    def test_lookup_verb_does_not_add_valid_tra_symbol(self):
        resolver = EntityResolver({"TRA", "DGW"})
        for verb in ("Tra cứu", "tra cuu", "TRA CỨU"):
            with self.subTest(verb=verb):
                self.assertEqual(resolver.resolve_tickers(f"{verb} tài liệu: doanh thu DGW"), ("DGW",))
        self.assertEqual(resolver.resolve_tickers("Tra cứu doanh thu của TRA và DGW"), ("TRA", "DGW"))
        self.assertEqual(resolver.resolve_tickers("Doanh thu của tra?"), ("TRA",))
        self.assertEqual(resolver.resolve_tickers("Tra cứu tài liệu", explicit="TRA"), ("TRA",))

    def test_roe_fpt_is_structured_r1(self):
        decision = self.planner().plan(self.request("ROE của FPT?"), has_ticker=True)
        self.assertEqual((decision.route_id, decision.capability_id), ("R1", "financial_fact"))
        self.assert_plan_invariants(decision)

    def test_exact_date_canonical_roe_remains_r1(self):
        decision = self.planner().plan(self.request("ROE của FPT ngày 31/03/2026?"), has_ticker=True)
        self.assertEqual(decision.route_id, "R1")

    def test_ocb_loans_exact_date_routes_r2_without_bctc_when_covered(self):
        decision = self.planner(True).plan(
            self.request("Tổng dư nợ cho vay khách hàng OCB ngày 31/03/2026 là bao nhiêu?"),
            has_ticker=True,
        )
        self.assertEqual((decision.route_id, decision.capability_id), ("R2", "document_explanation"))
        self.assertEqual(decision.execution_plan.candidates[0].coverage, "exact")

    def test_explicit_bctc_with_no_corpus_fails_closed(self):
        decision = self.planner(False).plan(
            self.request("Tiền mặt VNM trong BCTC 2026 là bao nhiêu?"), has_ticker=True,
        )
        self.assertEqual(decision.execution_plan.candidates[0].coverage, "none")
        self.assertEqual(decision.route_id, "R2")
        # A corpus miss must not dispatch a document lookup and turn it into a full claim.
        document = _Document(False)
        executor = DeterministicExecutor(_Financial(), document_repository=document)
        answer = executor.execute(self.request("Tiền mặt VNM trong BCTC 2026 là bao nhiêu?"), AuthorizationContext("t", "p"))
        self.assertEqual(answer.state, "insufficient")
        self.assertEqual(document.answer_calls, 0)

    def test_proven_absent_document_fallback_does_not_outrank_primary_route(self):
        planner = AutomaticRoutePlanner(CoverageResolver(
            document_probe=lambda _obligation: False,
            structured_probe=lambda _obligation: False,
        ))
        decision = planner.plan(
            self.request("Tra cứu chỉ tiêu chưa được hỗ trợ của FPT"),
            has_ticker=True,
        )

        self.assertEqual(
            [candidate.coverage for candidate in decision.execution_plan.candidates],
            ["none", "none"],
        )
        self.assertEqual(decision.route_id, "R1")

    def test_mixed_education_and_document_plan_keeps_two_distinct_obligations(self):
        decision = self.planner(True).plan(
            self.request("ROE là gì và ROE của OCB theo BCTC 2026?"), has_ticker=True,
        )
        self.assertEqual([step.route_id for step in decision.execution_plan.steps], ["R1", "R2"])
        self.assertEqual(len(decision.execution_plan.obligations), 2)
        self.assert_plan_invariants(decision)

    def test_mixed_execution_preserves_document_and_education_evidence_without_duplicates(self):
        document = _Document(True)
        answer = DeterministicExecutor(_Financial(), document_repository=document).execute(
            self.request("ROE là gì và ROE của OCB theo BCTC 2026?"),
            AuthorizationContext("tenant", "principal"),
        )
        self.assertEqual(document.answer_calls, 1)
        self.assertGreaterEqual(len(answer.evidence), 2)
        self.assertEqual(len({receipt.evidence_id for receipt in answer.evidence}), len(answer.evidence))
        self.assertEqual(len({repr(claim) for claim in answer.claims}), len(answer.claims))

    def test_r3_r4_are_never_selected_automatically(self):
        for text in ("mối quan hệ giữa ROE và tăng trưởng", "nghiên cứu triển vọng FPT"):
            decision = self.planner().plan(self.request(text), has_ticker=True)
            self.assertNotIn(decision.route_id, {"R3", "R4"})
            self.assertFalse({step.route_id for step in decision.execution_plan.steps} & {"R3", "R4"})

    def test_same_snapshot_and_input_produce_same_plan(self):
        request = self.request("Tổng dư nợ OCB ngày 31/03/2026")
        self.assertEqual(self.planner(True).plan(request, has_ticker=True).execution_plan,
                         self.planner(True).plan(request, has_ticker=True).execution_plan)

    def test_explicit_r2_is_an_override_not_an_automatic_r3_or_r4_plan(self):
        decision = self.planner(False).plan(
            self.request("bất kỳ câu nào", capability_id="document_explanation"), has_ticker=True,
        )
        self.assertEqual((decision.route_id, decision.capability_id, decision.mode),
                         ("R2", "document_explanation", "explicit"))
        self.assertIsNotNone(decision.execution_plan)
        self.assertEqual(decision.execution_plan.mode, "explicit_debug")


class CorporateActionCoverageContractTests(SimpleTestCase):
    def test_dividend_history_requests_both_types_and_is_partial_when_fixture_is_incomplete(self):
        class Repository:
            calls = []
            def fetch_history(self, ticker, as_of, limit=20, *, action_types=(), fetch_all=False):
                self.calls.append((ticker, as_of, limit, action_types, fetch_all))
                return {"rows": [{"action_id": "fixture-1", "action_type": "cash_dividend", "exright_date": "2026-06-10", "source": "fixture"}], "complete": False}

        repository = Repository()
        from ai_chat.domain.intent import resolve_temporal_intent
        answer = CorporateActionHistoryHandler(repository).try_execute(
            "toàn bộ lịch sử cổ tức của FPT", resolve_temporal_intent("", None), "FPT"
        )
        self.assertEqual(repository.calls[0][2:], (200, ("cash_dividend", "stock_dividend"), True))
        self.assertEqual((answer.state, answer.degradation), ("partial", "partial_history"))

    def test_fetch_all_with_more_rows_than_the_rendered_window_is_never_full(self):
        class Repository:
            def fetch_history(self, *_args, **_kwargs):
                return {
                    "complete": True,
                    "rows": [
                        {"action_id": f"id-{index}", "action_type": "cash_dividend",
                         "exright_date": f"202{index % 10}-01-01", "source": "fixture"}
                        for index in range(21)
                    ],
                }

        from ai_chat.domain.intent import resolve_temporal_intent
        answer = CorporateActionHistoryHandler(Repository()).try_execute(
            "toàn bộ lịch sử cổ tức của FPT", resolve_temporal_intent("", None), "FPT"
        )
        self.assertNotEqual(answer.state, "full")
        self.assertIn("Phạm vi", answer.text)


class RoutingMetadataContractTests(SimpleTestCase):
    def _turn_class(self):
        class Turn:
            class Status:
                COMPLETED = "completed"
                FAILED = "failed"
                CANCELLED = "cancelled"
                CANCEL_REQUESTED = "cancel_requested"
            status = "queued"
            request_payload = {}
            input_text = "Tổng dư nợ cho vay OCB ngày 31/03/2026"
            idempotency_key = "metadata"
            conversation_id = "c"
        return Turn

    def _turns(self):
        class Turns:
            def mark_running(self, turn):
                turn.status = "running"
                return turn, True
            def publish(self, turn, answer):
                turn.answer = answer
                return turn
            def fail(self, turn, code, detail, **kwargs):
                turn.failure = (code, detail)
                return turn
            def request_cancel(self, turn):
                return turn
        return Turns()

    def test_service_publishes_complete_routing_metadata_contract(self):
        from ai_chat.application.service import ChatApplicationService

        document = _Document(True)
        service = ChatApplicationService(self._turns(), DeterministicExecutor(_Financial(), document_repository=document))
        turn = service.run(AuthorizationContext("tenant", "principal"), self._turn_class()())
        self.assertEqual(document.answer_calls, 1)
        self.assertEqual(
            set(turn.answer.routing_metadata),
            {
                "plan_version",
                "selected_routes",
                "attempted_routes",
                "coverage_qualified_routes",
                "answering_routes",
                "route_candidates",
                "reason_codes",
                "coverage",
                "confidence",
                "semantic_validation",
                "execution_contract",
                "component_states",
                "obligation_results",
                "operation_failures",
                "answer_authority",
                "presentation",
                "delivery_acceptance",
            },
        )
        self.assertEqual(turn.answer.routing_metadata["selected_routes"], ["R2"])
        self.assertEqual(turn.answer.routing_metadata["attempted_routes"], ["R2"])
        self.assertEqual(turn.answer.routing_metadata["coverage_qualified_routes"], ["R2"])
        self.assertEqual(turn.answer.routing_metadata["answering_routes"], ["R2"])
        self.assertEqual(turn.answer.routing_metadata["coverage"], ["exact"])
        self.assertTrue(turn.answer.routing_metadata["semantic_validation"]["passed"])

    def test_service_passes_uppercase_text_ticker_into_real_coverage_probe(self):
        from ai_chat.application.service import ChatApplicationService

        class RecordingDocument(_Document):
            def __init__(self):
                super().__init__(True)
                self.coverage_entities = []
            def probe_coverage(self, obligation, *, tenant_key="public"):
                self.coverage_entities.append((obligation.entities, tenant_key))
                return bool(obligation.entities and obligation.entities[0] == "OCB")

        document = RecordingDocument()
        service = ChatApplicationService(self._turns(), DeterministicExecutor(_Financial(), document_repository=document))
        turn = service.run(AuthorizationContext("tenant-a", "principal"), self._turn_class()())
        self.assertFalse(hasattr(turn, "failure"))
        self.assertEqual(document.coverage_entities, [(("OCB",), "tenant-a")])
        self.assertEqual(document.answer_calls, 1)


class SemanticCoverageProbeContractTests(SimpleTestCase):
    def test_qualitative_coverage_uses_page_chunks_not_typed_tables(self):
        from ai_chat.infrastructure.knowledge import DjangoFinancialNoteKnowledgeRepositoryV2

        class Chunks:
            def __init__(self):
                self.searches = []

            def search_text(self, query, filters, *, limit=10):
                self.searches.append((query, filters, limit))
                return (object(),)

            def iter_typed_tables(self, *_args, **_kwargs):
                raise AssertionError("qualitative coverage must not use typed tables")

        chunks = Chunks()
        repository = DjangoFinancialNoteKnowledgeRepositoryV2(
            chunks,
            corpus_id="corpus-v1",
        )
        covered = repository.probe_coverage(
            Obligation(
                "document-1",
                "document_fact",
                ("ACB",),
                concept_id="board_of_directors",
                query_text="Hội đồng quản trị của ACB gồm những ai?",
            ),
            tenant_key="tenant-a",
        )

        self.assertTrue(covered)
        self.assertEqual(chunks.searches[0][1].tenant_key, "tenant-a")
        self.assertEqual(chunks.searches[0][1].ticker, "ACB")
        self.assertTrue(chunks.searches[0][1].answer_eligible_only)

    def test_unrelated_table_does_not_count_as_exact_loans_coverage(self):
        """A same-ticker/same-period inventory table cannot cover a loans query."""
        from ai_chat.infrastructure.knowledge import DjangoFinancialNoteKnowledgeRepositoryV2

        class Tables:
            calls = []
            def iter_typed_tables(self, filters, *, limit=10, table_families=(), table_title_terms=()):
                self.calls.append((filters, limit, table_families, table_title_terms))
                # Simulate a corpus which has only an inventory table.  It must
                # not become exact coverage for an OCB loans obligation.
                return (object(),) if not table_families or "inventory" in table_families else ()

        tables = Tables()
        repository = DjangoFinancialNoteKnowledgeRepositoryV2(tables, corpus_id="corpus-v1")
        covered = repository.probe_coverage(
            Obligation("document-1", "document_fact", ("OCB",), concept_id="loans", period="31/03/2026"),
            tenant_key="tenant-a",
        )
        self.assertFalse(covered)
        self.assertEqual(tables.calls[0][2], ("loans_and_credit_quality",))

    def test_year_only_or_unknown_concept_is_not_exact_coverage(self):
        from ai_chat.infrastructure.knowledge import DjangoFinancialNoteKnowledgeRepositoryV2

        class Tables:
            def iter_typed_tables(self, *_args, **_kwargs):
                return (object(),)

        repository = DjangoFinancialNoteKnowledgeRepositoryV2(Tables(), corpus_id="corpus-v1")
        for obligation in (
            Obligation("year", "document_fact", ("OCB",), concept_id="loans", period="2026"),
            Obligation("unknown", "document_fact", ("OCB",), concept_id=None, period="31/03/2026"),
        ):
            self.assertFalse(repository.probe_coverage(obligation, tenant_key="tenant-a"))

    def test_year_with_closing_cue_probes_the_annual_document(self):
        from ai_chat.infrastructure.knowledge import DjangoFinancialNoteKnowledgeRepositoryV2

        class Tables:
            calls = []

            def iter_typed_tables(self, filters, *, limit=10, table_families=(), table_title_terms=()):
                self.calls.append((filters, table_families, table_title_terms))
                return (object(),)

        tables = Tables()
        repository = DjangoFinancialNoteKnowledgeRepositoryV2(tables, corpus_id="corpus-v1")
        covered = repository.probe_coverage(
            Obligation(
                "year-end",
                "document_fact",
                ("VNG",),
                query_text="Số cuối năm vay ngân hàng ngắn hạn của VNG trong 2025",
            ),
            tenant_key="tenant-a",
        )

        self.assertTrue(covered)
        self.assertEqual(str(tables.calls[0][0].period_end), "2025-12-31")
        self.assertIn("borrowings_and_debt", tables.calls[0][1])


class ProductionUniverseAndOverrideContractTests(SimpleTestCase):
    def test_clawdata_financial_adapter_injects_live_universe_for_lowercase_ticker(self):
        from unittest.mock import patch
        from ai_chat.application.routing import EntityResolver
        from ai_chat.infrastructure.clawdata import ClawdataFinancialRepository

        adapter = ClawdataFinancialRepository()
        self.assertTrue(callable(adapter.ticker_universe))
        with patch.object(adapter, "ticker_universe", return_value={"FPT", "OCB"}) as universe:
            resolver = EntityResolver(adapter.ticker_universe)
            self.assertEqual(resolver.resolve_tickers("lịch sử cổ tức của fpt"), ("FPT",))
            self.assertEqual(resolver.resolve_tickers("roe bctc và lịch sử"), ())
            universe.assert_called()

    def test_explicit_document_has_a_debug_plan_and_fails_closed_on_no_coverage(self):
        decision = AutomaticRoutePlanner(CoverageResolver(lambda _obligation: False)).plan(
            TurnRequest("Tiền mặt VNM", "override", capability_id="document_explanation", ticker="VNM"),
            has_ticker=True,
        )
        self.assertEqual(decision.mode, "explicit")
        self.assertIsNotNone(decision.execution_plan)
        self.assertEqual(decision.execution_plan.mode, "explicit_debug")
        self.assertEqual(decision.execution_plan.candidates[0].coverage, "none")

    def test_explicit_r3_r4_are_unavailable_not_silently_reclassified(self):
        executor = DeterministicExecutor(_Financial())
        auth = AuthorizationContext("tenant", "principal")
        for capability in ("directional_outlook", "current_news"):
            answer = executor.execute(TurnRequest("triển vọng FPT", capability, capability_id=capability), auth)
            self.assertEqual(answer.state, "out_of_scope")
            self.assertEqual(answer.capability_id, capability)

    def test_composition_deduplicates_claim_and_evidence_collisions(self):
        from ai_chat.domain.contracts import Answer, EvidenceReceipt

        executor = DeterministicExecutor(_Financial())
        receipt = EvidenceReceipt("shared:1", "test", "source", "scope")
        class Education:
            def to_answer(self, _resolution):
                return Answer("full", "education", "stable_education", ({"metric": "roe"},), (receipt,))
        class Resolution:
            locale = "vi"
            text = "ROE là gì"

        executor._education = Education()
        result = executor._compose_education(
            Answer("full", "document", "document_explanation", ({"metric": "roe"},), (receipt,)),
            Resolution(),
        )
        self.assertEqual(len(result.claims), 1)
        self.assertEqual(len(result.evidence), 1)
