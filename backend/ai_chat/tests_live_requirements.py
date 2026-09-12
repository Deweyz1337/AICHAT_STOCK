"""Regression cases from the actual Vietnamese UI turns, without source I/O."""

from dataclasses import replace
from datetime import date
from types import SimpleNamespace
from unittest.mock import Mock

from django.test import SimpleTestCase

from ai_chat.application.executor import DeterministicExecutor
from ai_chat.application.intent_state import build_intent_context, resolve_conversation_request
from ai_chat.application.request_normalization import normalize_obligations
from ai_chat.application.routing import ObligationCompiler
from ai_chat.domain.contracts import AuthorizationContext, TurnRequest
from ai_chat.domain.intent import resolve_temporal_intent


class LiveRequirementsRegressionTests(SimpleTestCase):
    def normalized(self, text, ticker, *, previous=None, resolved_tickers=None):
        request = resolve_conversation_request(TurnRequest(
            text, "live-regression", ticker=ticker,
            context={"intent_context": previous} if previous else {},
        ), resolved_tickers=resolved_tickers if resolved_tickers is not None else (ticker,))
        planning = replace(request, text=request.context["resolved_query_text"])
        obligations = normalize_obligations(request, ObligationCompiler().compile(
            planning, tickers=(request.ticker,) if request.ticker else (),
        ))
        return request, obligations, build_intent_context(request, obligations)

    def test_u02_return_separate_values_keeps_only_consolidated_and_three_metrics(self):
        question = "Trong năm 2025, doanh thu bán hàng và cung cấp dịch vụ, các khoản giảm trừ doanh thu và doanh thu thuần của DGW theo BCTC hợp nhất lần lượt là bao nhiêu? Trả riêng ba chỉ tiêu, kèm tên dòng tương ứng trong nguồn."
        _, obligations, intent = self.normalized(question, "DGW")
        self.assertEqual(len(obligations), 1)
        requirement = obligations[0].requirements
        self.assertEqual(requirement.requested_scope, "consolidated")
        self.assertEqual(requirement.metric_keys, ("net_revenue",))
        self.assertEqual({item.facet_id for item in requirement.facets}, {"gross_revenue", "revenue_deductions"})
        self.assertEqual(intent["scope"], "consolidated")

    def test_u09_standalone_quarter_is_not_standalone_report(self):
        _, obligations, intent = self.normalized(
            "Cho tôi doanh thu thuần riêng quý III/2025 của DGW theo BCTC hợp nhất.", "DGW",
        )
        self.assertEqual(len(obligations), 1)
        requirement = obligations[0].requirements
        self.assertEqual(requirement.requested_scope, "consolidated")
        self.assertEqual(requirement.requested_periods, (date(2025, 9, 30),))
        self.assertEqual(requirement.period_kind, "quarter")
        self.assertEqual(intent["scope"], "consolidated")

    def test_u04_real_two_report_request_still_keeps_both_scopes(self):
        _, obligations, _ = self.normalized(
            "Tiền và các khoản tương đương tiền của REE tại ngày 31/12/2025 trên BCTC riêng và BCTC hợp nhất lần lượt là bao nhiêu? Ghi rõ loại báo cáo bên cạnh từng số.", "REE",
        )
        self.assertEqual([item.requirements.requested_scope for item in obligations], ["separate", "consolidated"])

    def test_u09_to_u12_normalization_and_saved_context_keep_september_ytd(self):
        _, _, intent = self.normalized(
            "Cho tôi doanh thu thuần riêng quý III/2025 của DGW theo BCTC hợp nhất.", "DGW",
        )
        for text, resolved, ticker, scope in (
            ("Còn lũy kế 9 tháng thì sao?", (), "DGW", "consolidated"),
            ("Đổi sang PNJ.", ("PNJ",), "PNJ", "consolidated"),
            ("Dùng báo cáo riêng thay cho hợp nhất.", (), "PNJ", "separate"),
        ):
            with self.subTest(text=text):
                request, obligations, intent = self.normalized(text, intent["ticker"], previous=intent, resolved_tickers=resolved)
                self.assertTrue(request.context["intent_followup_resolved"])
                self.assertEqual(request.ticker, ticker)
                self.assertEqual(len(obligations), 1)
                requirement = obligations[0].requirements
                self.assertEqual(requirement.metric_keys, ("net_revenue",))
                self.assertEqual(requirement.requested_periods, (date(2025, 9, 30),))
                self.assertEqual(requirement.requested_period, date(2025, 9, 30))
                self.assertEqual(requirement.period_kind, "year_to_date")
                self.assertEqual(requirement.requested_scope, scope)
                self.assertEqual(intent["period"], "2025-09-30")
                self.assertEqual(intent["periods"], ["2025-09-30"])
                self.assertIn("lũy kế 9 tháng năm 2025", intent["query_text"])

    def test_u05_publication_cutoff_and_parent_income_are_not_observation_or_total_income(self):
        question = "Chỉ sử dụng tài liệu đã công bố đến hết ngày 31/03/2026, hãy trả lợi nhuận sau thuế thuộc cổ đông công ty mẹ năm 2025 của FPT theo BCTC hợp nhất. Nêu ngày công bố của nguồn được sử dụng."
        request, obligations, intent = self.normalized(question, "FPT")
        self.assertEqual(len(obligations), 1)
        requirement = obligations[0].requirements
        self.assertEqual(requirement.metric_keys, ("net_income_attributable",))
        self.assertEqual(requirement.knowledge_as_of, "2026-03-31")
        self.assertEqual(requirement.requested_periods, (date(2025, 12, 31),))
        self.assertEqual(requirement.period_kind, "annual")
        self.assertEqual(request.known_as_of, "2026-03-31")
        self.assertEqual(intent["period"], "2025-12-31")
        self.assertEqual(intent["known_as_of"], "2026-03-31")
        temporal = resolve_temporal_intent(question)
        self.assertEqual(temporal.requested_as_of, "2025-12-31")
        self.assertEqual(temporal.knowledge_as_of, "2026-03-31")

    def test_total_after_tax_income_keeps_its_distinct_metric(self):
        _, obligations, _ = self.normalized("Lợi nhuận sau thuế toàn doanh nghiệp năm 2025 của FPT theo BCTC hợp nhất là bao nhiêu?", "FPT")
        self.assertEqual(obligations[0].requirements.metric_keys, ("net_income_after_tax",))

    def test_explicit_total_and_attributable_income_keep_both_metrics(self):
        for question in (
            "Lợi nhuận sau thuế toàn doanh nghiệp và lợi nhuận sau thuế thuộc cổ đông công ty mẹ năm 2025 của FPT theo BCTC hợp nhất lần lượt là bao nhiêu?",
            "Lợi nhuận sau thuế thuộc cổ đông công ty mẹ và lợi nhuận sau thuế toàn doanh nghiệp năm 2025 của FPT theo BCTC hợp nhất lần lượt là bao nhiêu?",
        ):
            with self.subTest(question=question):
                _, obligations, _ = self.normalized(question, "FPT")
                self.assertEqual(
                    {metric for item in obligations for metric in item.requirements.metric_keys},
                    {"net_income_after_tax", "net_income_attributable"},
                )

    def test_u08_future_quarter_has_only_observation_date_and_explicit_source_horizon(self):
        _, obligations, _ = self.normalized(
            "Tại thời điểm 12/09/2026, doanh thu thuần thực tế riêng quý IV/2026 của FPT là bao nhiêu? Chỉ dùng BCTC đã công bố đến thời điểm này; không trả dự báo hoặc số của quý khác.", "FPT",
        )
        requirement = obligations[0].requirements
        self.assertEqual(requirement.requested_periods, (date(2026, 12, 31),))
        self.assertEqual(requirement.knowledge_as_of, "2026-09-12")
        self.assertIsNone(requirement.requested_scope)

    def test_unresolved_ticker_clarifies_without_fetch_or_replacing_original_intent(self):
        _, _, original = self.normalized(
            "Tổng tài sản của VCB tại ngày 31/12/2025 theo BCTC hợp nhất là bao nhiêu?", "VCB",
        )
        financial = SimpleNamespace(fetch_facts=Mock(side_effect=AssertionError("must not fetch the previous ticker")))
        executor = DeterministicExecutor(financial)
        unresolved = resolve_conversation_request(TurnRequest(
            "Của ZZZZ thì sao?", "unknown-ticker", ticker="VCB", context={"intent_context": original},
        ), resolved_tickers=())
        answer = executor.execute(unresolved, AuthorizationContext("tenant-a", "reviewer"))
        self.assertEqual(answer.state, "clarify")
        self.assertFalse(answer.claims)
        financial.fetch_facts.assert_not_called()
        retained = build_intent_context(unresolved)
        self.assertEqual(retained, original)
        self.assertEqual(retained["original_intent_context"], original["original_intent_context"])
        restored, obligations, _ = self.normalized(
            "Quay lại VCB, đúng ngày và loại báo cáo ban đầu.", "VCB", previous=retained, resolved_tickers=("VCB",),
        )
        self.assertEqual(restored.context["resolved_query_text"], original["query_text"])
        self.assertEqual(obligations[0].requirements.metric_keys, ("total_assets",))
        self.assertEqual(obligations[0].requirements.requested_period, date(2025, 12, 31))
        self.assertEqual(obligations[0].requirements.requested_scope, "consolidated")
