from __future__ import annotations

from django.test import SimpleTestCase

from ai_chat.application.executor import DeterministicExecutor
from ai_chat.application.business_semantics import interpret_business_request
from ai_chat.application.routing import AutomaticRoutePlanner, CoverageResolver
from ai_chat.domain.contracts import AuthorizationContext, TurnRequest
from ai_chat.domain.intent import resolve_temporal_intent
from ai_chat.infrastructure.local_fixtures import (
    LocalFixtureFinancialRepository,
    LocalFixtureValuationRepository,
)


AUTH = AuthorizationContext(tenant_key="public", principal_id="r1-resolution-test")


class R1MetricResolutionRegressionTests(SimpleTestCase):
    def test_novice_source_hint_is_interpreted_by_business_policy(self):
        interpretation = interpret_business_request(
            "vốn hóa của FPT theo BCTC năm 2025"
        )
        self.assertEqual(interpretation.concept_id, "market_cap")
        self.assertEqual(interpretation.source_hint, "financial_statement")
        self.assertEqual(interpretation.source_role, "supporting")
        self.assertIn("không phải là một chỉ tiêu nằm trực tiếp", interpretation.explanation_vi)

    def test_local_fixture_uses_canonical_full_financial_aliases(self):
        repository = LocalFixtureFinancialRepository()
        metrics, unknown = repository.resolve_metric_keys(
            "lợi nhuận sau thuế của FPT quý gần nhất"
        )
        self.assertEqual(metrics, ["net_income_after_tax"])
        self.assertEqual(unknown, [])

        answer = DeterministicExecutor(repository).execute(
            TurnRequest(
                text="lợi nhuận sau thuế của FPT quý gần nhất",
                idempotency_key="full-lnst-alias",
            ),
            AUTH,
        )
        self.assertEqual(answer.state, "full")
        self.assertEqual(answer.capability_id, "financial_fact")
        self.assertIn("Lợi nhuận sau thuế", answer.text)

    def test_market_cap_phrases_route_to_valuation_snapshot(self):
        planner = AutomaticRoutePlanner(CoverageResolver())
        for text in (
            "Vốn hóa của FPT là bao nhiêu?",
            "vốn hóa FPT tại ngày 31/12/2024",
            "Market cap of FPT?",
        ):
            with self.subTest(text=text):
                decision = planner.plan(
                    TurnRequest(text=text, idempotency_key=text),
                    has_ticker=True,
                )
                self.assertEqual(
                    (decision.route_id, decision.capability_id),
                    ("R1", "valuation_snapshot"),
                )

    def test_financial_probe_miss_cannot_reroute_market_cap_to_documents(self):
        planner = AutomaticRoutePlanner(
            CoverageResolver(
                lambda _obligation: True,
                structured_probe=lambda _obligation: False,
            )
        )
        decision = planner.plan(
            TurnRequest(
                text="Vốn hóa của FPT hiện tại là bao nhiêu?",
                ticker="FPT",
                idempotency_key="market-cap-repository-owner",
            ),
            has_ticker=True,
        )

        self.assertEqual(
            (decision.route_id, decision.capability_id),
            ("R1", "valuation_snapshot"),
        )
        self.assertEqual(
            [(item.route_id, item.coverage) for item in decision.execution_plan.candidates],
            [("R1", "exact")],
        )

    def test_definition_plus_market_cap_keeps_both_r1_obligations(self):
        decision = AutomaticRoutePlanner(CoverageResolver()).plan(
            TurnRequest(
                text="What is the market cap of FPT?",
                ticker="FPT",
                idempotency_key="education-plus-market-cap",
            ),
            has_ticker=True,
        )
        self.assertEqual(decision.route_id, "R1")
        self.assertIsNotNone(decision.execution_plan)
        self.assertEqual(
            [step.capability_id for step in decision.execution_plan.steps],
            ["stable_education", "valuation_snapshot"],
        )

    def test_bctc_word_cannot_override_market_cap_data_authority(self):
        decision = AutomaticRoutePlanner(CoverageResolver()).plan(
            TurnRequest(
                text="vốn hóa của FPT theo BCTC là bao nhiêu",
                ticker="FPT",
                idempotency_key="market-cap-authority",
            ),
            has_ticker=True,
        )
        self.assertEqual(
            (decision.route_id, decision.capability_id),
            ("R1", "valuation_snapshot"),
        )
        self.assertEqual(
            [obligation.kind for obligation in decision.execution_plan.obligations],
            ["structured_fact"],
        )

    def test_exact_vietnamese_date_is_a_point_in_time_request(self):
        temporal = resolve_temporal_intent(
            "vốn hóa FPT tại ngày 31/12/2024 là bao nhiêu"
        )
        self.assertEqual(temporal.requested_as_of, "2024-12-31")
        self.assertTrue(temporal.period_explicit)

    def test_current_market_cap_returns_only_requested_metric(self):
        executor = DeterministicExecutor(
            LocalFixtureFinancialRepository(),
            valuation_repository=LocalFixtureValuationRepository(),
        )
        answer = executor.execute(
            TurnRequest(
                text="Vốn hóa của FPT là bao nhiêu?",
                known_as_of="2026-08-30",
                idempotency_key="current-market-cap",
            ),
            AUTH,
        )
        self.assertEqual(answer.state, "full")
        self.assertEqual(answer.capability_id, "valuation_snapshot")
        self.assertIn("Vốn hóa", answer.text)
        self.assertNotIn("P/E TTM", answer.text)
        self.assertEqual(set(answer.claims[0]), {"ticker", "trading_date", "market_cap"})

    def test_historical_fixture_never_returns_a_future_snapshot(self):
        executor = DeterministicExecutor(
            LocalFixtureFinancialRepository(),
            valuation_repository=LocalFixtureValuationRepository(),
        )
        answer = executor.execute(
            TurnRequest(
                text="vốn hóa FPT tại ngày 31/12/2024 là bao nhiêu",
                idempotency_key="historical-market-cap",
            ),
            AUTH,
        )
        self.assertEqual(answer.state, "insufficient")
        self.assertEqual(answer.capability_id, "valuation_snapshot")
        self.assertEqual(answer.degradation, "insufficient_data")

    def test_wrong_bctc_source_hint_gets_a_business_explanation(self):
        answer = DeterministicExecutor(
            LocalFixtureFinancialRepository(),
            valuation_repository=LocalFixtureValuationRepository(),
        ).execute(
            TurnRequest(
                text="vốn hóa của FPT theo BCTC năm 2025",
                idempotency_key="novice-market-cap-source",
            ),
            AUTH,
        )
        self.assertEqual(answer.state, "insufficient")
        self.assertIn("Vốn hóa không phải là một chỉ tiêu nằm trực tiếp trong BCTC", answer.text)
        self.assertEqual(
            answer.routing_metadata["business_interpretation"]["source_role"],
            "supporting",
        )
