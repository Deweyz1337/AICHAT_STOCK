"""DB-free regressions for bounded issuer-ticker selection in R3 questions."""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from ai_chat.application.executor import DeterministicExecutor
from ai_chat.application.routing import EntityResolver, ObligationCompiler
from ai_chat.application.service import ChatApplicationService, _select_request_ticker
from ai_chat.domain.contracts import Answer, AuthorizationContext, EvidenceReceipt, TurnRequest
from ai_chat.infrastructure.clawdata import ClawdataFinancialRepository


class R3TickerSubjectRuntimeTests(unittest.TestCase):
    QUESTION = "Công ty con TNEX của MSB tại ngày 31/12/2024 có tỷ lệ sở hữu bao nhiêu?"
    PC1_QUESTION = "Ban điều hành của PC1 tại ngày 31/12/2025 gồm những ai?"

    def test_possessive_issuer_is_primary_without_rewriting_question(self):
        resolver = EntityResolver()
        resolved = resolver.resolve_tickers(self.QUESTION)
        self.assertEqual(resolved, ("MSB",))
        obligation = ObligationCompiler().compile(
            TurnRequest(self.QUESTION, "r3-msb", ticker=resolved[0]),
            tickers=resolved,
        )[0]
        self.assertEqual(obligation.entities, ("MSB",))
        self.assertEqual(
            _select_request_ticker(
                payload_ticker=None,
                current_text_tickers=resolved,
                text_tickers=["TNEX", "MSB"],
                legacy_text_tickers=["TNEX", "MSB"],
                document_probe_available=True,
                context_ticker=None,
            ),
            "MSB",
        )

    def test_non_possessive_entity_remains_primary(self):
        resolver = EntityResolver({"MSB", "TNEX"})
        self.assertEqual(resolver.resolve_tickers("TNEX là một pháp nhân"), ("TNEX",))

    def test_alphanumeric_possessive_ticker_uses_known_registry(self):
        self.assertEqual(EntityResolver({"PC1"}).resolve_tickers(self.PC1_QUESTION), ("PC1",))
        self.assertEqual(EntityResolver({"FPT"}).resolve_tickers(self.PC1_QUESTION), ())
        # Preserve the bounded empty-universe fallback used when the optional
        # registry lookup is unavailable: only the explicit possessive subject
        # is admitted, not arbitrary alphanumeric words.
        self.assertEqual(EntityResolver().resolve_tickers(self.PC1_QUESTION), ("PC1",))

    def test_pc1_relationship_question_compiles_with_exact_subject(self):
        resolver = EntityResolver({"PC1"})
        ticker = resolver.resolve_tickers(self.PC1_QUESTION)[0]
        obligation = ObligationCompiler().compile(
            TurnRequest(self.PC1_QUESTION, "r3-pc1", ticker=ticker),
            tickers=(ticker,),
        )[0]
        self.assertEqual(obligation.entities, ("PC1",))
        self.assertEqual(obligation.relation_predicates, ("HAS_EXECUTIVE",))
        self.assertEqual(obligation.operation, "complete_set")
        self.assertEqual(obligation.period, "31/12/2025")

    def test_explicit_payload_ticker_still_wins(self):
        self.assertEqual(
            _select_request_ticker(
                payload_ticker="VPD",
                current_text_tickers=("MSB",),
                text_tickers=["MSB"],
                legacy_text_tickers=["MSB"],
                document_probe_available=True,
                context_ticker="HRC",
            ),
            "VPD",
        )

    def test_production_service_passes_msb_subject_to_graph_when_universe_query_fails(self):
        class UnavailableUniverseFinancial(ClawdataFinancialRepository):
            def ticker_universe(self):
                raise RuntimeError("stock_profile_unavailable")

        class RecordingGraph:
            corpus_id = "r3-test"

            def __init__(self):
                self.probes = []
                self.answers = []

            def probe_coverage(self, obligation, *, tenant_key="public"):
                self.probes.append((obligation, tenant_key))
                return True

            def answer(self, text, *, ticker, auth, obligation):
                self.answers.append((ticker, obligation))
                return Answer(
                    state="full",
                    text="MSB có TNEX.",
                    capability_id="relationship_graph",
                    evidence=(EvidenceReceipt("r3-evidence", "graph_relation", "test", "test"),),
                )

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

        class Status:
            COMPLETED = "completed"
            FAILED = "failed"
            CANCELLED = "cancelled"
            CANCEL_REQUESTED = "cancel_requested"

        graph = RecordingGraph()
        service = ChatApplicationService(
            Turns(),
            DeterministicExecutor(
                UnavailableUniverseFinancial(),
                relationship_repository=graph,
            ),
        )
        turn = SimpleNamespace(
            Status=Status,
            status="admitted",
            request_payload={"known_as_of": "2026-09-09"},
            input_text=self.QUESTION,
            idempotency_key="r3-production-wiring",
            conversation_id="conversation",
        )
        result = service.run(AuthorizationContext("public", "guest"), turn)
        self.assertFalse(hasattr(result, "failure"))
        self.assertEqual(graph.probes[0][0].entities, ("MSB",))
        self.assertEqual(graph.probes[0][0].relation_predicates, ("HAS_SUBSIDIARY",))
        self.assertEqual(graph.answers[0][0], "MSB")

        pc1_turn = SimpleNamespace(
            Status=Status,
            status="admitted",
            request_payload={"known_as_of": "2026-09-09"},
            input_text=self.PC1_QUESTION,
            idempotency_key="r3-production-wiring-pc1",
            conversation_id="conversation-pc1",
        )
        pc1_result = service.run(AuthorizationContext("public", "guest"), pc1_turn)
        self.assertFalse(hasattr(pc1_result, "failure"))
        self.assertEqual(graph.probes[1][0].entities, ("PC1",))
        self.assertEqual(graph.probes[1][0].relation_predicates, ("HAS_EXECUTIVE",))
        self.assertEqual(graph.answers[1][0], "PC1")


if __name__ == "__main__":
    unittest.main()
