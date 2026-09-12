"""Actual DGW wording must survive execution and the final publication gate."""
from dataclasses import replace
from datetime import date
from types import SimpleNamespace

from django.test import SimpleTestCase, TestCase

from ai_chat.application.answer_validation import validate_answer_obligations
from ai_chat.application.executor import DeterministicExecutor
from ai_chat.application.service import ChatApplicationService
from ai_chat.application.request_normalization import normalize_obligations
from ai_chat.domain.contracts import Answer, AuthorizationContext, EvidenceReceipt, Obligation, TurnRequest
from ai_chat.infrastructure.repository import ChatTurnRepository
from ai_chat.tests_planned_execution import Financial, obligation, plan


QUESTION = "Doanh thu thuần hợp nhất của DGW năm 2025 tăng bao nhiêu phần trăm so với năm 2024? Trả hai số đầu vào, đơn vị gốc, nguồn từng số và công thức."
AUTH = AuthorizationContext("public", "calculation-contract", "internal")
ROWS = {("DGW", "2024-12-31", "consolidated"): "200", ("DGW", "2025-12-31", "consolidated"): "250"}


def growth():
    item = replace(obligation(entities=("DGW",), metric="net_revenue", operation="percentage_change",
                              operand_order="latest_first", periods=(date(2025, 12, 31), date(2024, 12, 31))), query_text=QUESTION)
    return replace(item, requirements=replace(item.requirements, period_kind="annual"))


class CalculationContractTests(SimpleTestCase):
    def execute(self, financial, *, coverage="exact"):
        item = growth()
        request = TurnRequest(QUESTION, "growth", ticker="DGW")
        answer = DeterministicExecutor(financial).execute(request, AUTH, execution_plan=plan(item, coverages=[coverage]))
        return validate_answer_obligations(request, answer, obligations=(item,))

    def test_actual_growth_wording_produces_two_operands_and_verified_percentage(self):
        financial = Financial(ROWS)
        answer = self.execute(financial)
        self.assertEqual(answer.state, "full", answer)
        self.assertNotEqual(answer.capability_id, "stable_education")
        derived = next(c for c in answer.claims if c.get("operation") == "percentage_change")
        self.assertEqual(derived["value"], "25")
        self.assertEqual(derived["formula"], "(250 - 200) / 200 × 100")
        self.assertEqual([c["value"] for c in derived["operands"]], ["250", "200"])
        self.assertEqual(len(derived["evidence_ids"]), 2)
        self.assertEqual([call[2] for call in financial.calls], ["2025-12-31", "2024-12-31"])
        self.assertEqual(financial.period_basis_calls, ["annual", "annual"])

    def test_qwen_two_lookups_and_calculation_execute_one_complete_requirement(self):
        request = TurnRequest(QUESTION, "split-growth", ticker="DGW")
        raw = tuple(Obligation(f"semantic-{i}", "structured_fact", ("DGW",), concept_id="net_revenue", period=period, operation=operation, query_text=QUESTION)
                    for i, (period, operation) in enumerate((("2025", "lookup"), ("2024", "lookup"), ("2025", "percentage_change"))))
        items = normalize_obligations(request, raw)
        self.assertEqual(len(items), 1)
        financial = Financial(ROWS)
        answer = DeterministicExecutor(financial).execute(request, AUTH, execution_plan=plan(*items))
        answer = validate_answer_obligations(request, answer, obligations=items)
        self.assertEqual(answer.state, "full", answer)
        self.assertEqual(len(financial.calls), 2)
        self.assertEqual(len(answer.claims), 3)
        self.assertEqual(next(c["value"] for c in answer.claims if c.get("operation")=="percentage_change"), "25")

    def test_no_coverage_explains_both_missing_periods_without_fetch_or_education(self):
        financial = Financial(ROWS)
        answer = self.execute(financial, coverage="none")
        self.assertEqual(answer.state, "insufficient")
        self.assertEqual(financial.calls, [])
        self.assertNotEqual(answer.capability_id, "stable_education")
        self.assertEqual(answer.claims, ())
        for text in ("DGW", "Doanh thu thuần", "2025-12-31", "2024-12-31", "hợp nhất"):
            self.assertIn(text, answer.text)

    def test_missing_prior_year_survives_publication_as_partial_without_growth(self):
        answer = self.execute(Financial({("DGW", "2025-12-31", "consolidated"): "250"}))
        self.assertEqual(answer.state, "partial", answer)
        self.assertEqual([c["value"] for c in answer.claims], ["250"])
        self.assertIn("2024-12-31", answer.text)
        self.assertIn("Chưa thể tính", answer.text)
        self.assertFalse(any(c.get("operation") == "percentage_change" for c in answer.claims))

    def test_invalid_source_operands_are_removed_before_arithmetic(self):
        for change in ({"period_end": "2023-12-31", "year": 2023}, {"consolidated": False},
                       {"official_published_at": "2026-04-01"}):
            with self.subTest(change=change):
                class InvalidSource(Financial):
                    def fetch_facts(self, ticker, metric_keys, as_of, **kwargs):
                        payload = super().fetch_facts(ticker, metric_keys, as_of, **kwargs)
                        if as_of == "2024-12-31":
                            payload["facts"][0].update(change)
                        return payload
                item = growth()
                item = replace(item, requirements=replace(item.requirements, knowledge_as_of="2026-03-31"))
                request = TurnRequest(QUESTION, "invalid", ticker="DGW")
                answer = DeterministicExecutor(InvalidSource(ROWS)).execute(request, AUTH, execution_plan=plan(item))
                answer = validate_answer_obligations(request, answer, obligations=(item,))
                self.assertEqual(answer.state, "partial", answer)
                self.assertEqual([c["value"] for c in answer.claims], ["250"])
                self.assertIn("2024-12-31", answer.text)

    def test_zero_denominator_does_not_create_percentage(self):
        answer = self.execute(Financial({**ROWS, ("DGW", "2024-12-31", "consolidated"): "0"}))
        self.assertEqual(answer.state, "partial", answer)
        self.assertFalse(any(c.get("operation") == "percentage_change" for c in answer.claims))

    def test_explicit_education_obligation_still_works_alongside_calculation(self):
        question = "ROE là gì? " + QUESTION
        item = replace(growth(), query_text=question)
        education = Obligation("education", "education", concept_id="roe", operation="define", query_text="ROE là gì?")
        request = TurnRequest(question, "combined", ticker="DGW")
        answer = DeterministicExecutor(Financial(ROWS)).execute(request, AUTH, execution_plan=plan(education, item))
        answer = validate_answer_obligations(request, answer, obligations=(education, item))
        self.assertEqual(answer.state, "full", answer)
        self.assertTrue(any(c.get("output_type") == "education" for c in answer.claims))
        self.assertTrue(any(c.get("operation") == "percentage_change" for c in answer.claims))

    def test_two_current_year_cells_cannot_replace_current_and_prior_year(self):
        class Document:
            def answer(self, text, *, ticker, auth, obligation):
                claims = tuple({"ticker": ticker, "metric": "net_revenue", "value": "250", "unit": "VND",
                                "period": "2025-12-31", "scope": "consolidated", "evidence_ids": [key]}
                               for key in ("first-copy", "second-copy"))
                evidence = tuple(EvidenceReceipt(key, "document", "fixture", "", {"ticker": ticker, "period": "2025-12-31", "scope": "consolidated", "period_kind": "annual"})
                                 for key in ("first-copy", "second-copy"))
                return Answer("full", "Two copies of the same period", "document_explanation", claims, evidence)
        item = replace(growth(), kind="document_fact")
        request = TurnRequest(QUESTION, "duplicate", ticker="DGW")
        answer = DeterministicExecutor(Financial(), document_repository=Document()).execute(request, AUTH, execution_plan=plan(item, routes=["R2"]))
        self.assertFalse(any(c.get("operation") == "percentage_change" for c in answer.claims))
        self.assertIn("duplicate_operand_coordinates:percentage_change:net_revenue", answer.routing_metadata["operation_failures"])
        # The final gate also rejects an injected mathematically valid 0%
        # calculated using two copies of 2025, independently of execution.
        derived = {"ticker": "DGW", "metric": "net_revenue", "claim_type": "derived", "operation": "percentage_change",
                   "value": "0", "unit": "%", "operands": list(answer.claims), "evidence_ids": [e.evidence_id for e in answer.evidence]}
        published = validate_answer_obligations(request, replace(answer, state="full", claims=(derived,), text="0%"), obligations=(item,))
        self.assertEqual(published.claims, ())
        self.assertEqual(published.state, "insufficient")

    def test_document_values_without_evidence_never_reach_arithmetic(self):
        class Document:
            def answer(self, *args, **kwargs):
                return Answer("full", "Unverified numbers", "document_explanation", ({"metric": "net_revenue", "value": "250", "unit": "VND"},))
        item = replace(growth(), kind="document_fact")
        answer = DeterministicExecutor(Financial(), document_repository=Document()).execute(
            TurnRequest(QUESTION, "unverified", ticker="DGW"), AUTH, execution_plan=plan(item, routes=["R2"]))
        self.assertEqual(answer.state, "insufficient")
        self.assertEqual(answer.claims, ())
        self.assertIn("2024-12-31", answer.text)

    def test_non_calculation_financial_request_does_not_fall_into_education(self):
        text = "Tại thời điểm 12/09/2026, doanh thu thuần thực tế riêng quý IV/2026 của FPT là bao nhiêu? Chỉ dùng BCTC đã công bố đến thời điểm này; không trả dự báo hoặc số của quý khác."
        item = replace(obligation(entities=("FPT",), metric="net_revenue"), query_text=text)
        item = replace(item, requirements=replace(item.requirements, requested_period=date(2026, 12, 31), period_kind="quarter", knowledge_as_of="2026-09-12"))
        financial = Financial()
        answer = DeterministicExecutor(financial).execute(TurnRequest(text, "future", ticker="FPT"), AUTH, execution_plan=plan(item, coverages=["none"]))
        self.assertEqual(answer.state, "insufficient")
        self.assertNotEqual(answer.capability_id, "stable_education")
        self.assertEqual(financial.calls, [])
        self.assertIn("quý 4/2026 chưa bắt đầu", answer.text)
        self.assertIn("2026-10-01", answer.text)


class CalculationPublicationTests(TestCase):
    def test_recorded_planner_shape_passes_through_service_to_published_answer(self):
        class Source(Financial):
            ticker_universe = ("DGW",)
            def probe_coverage(self, obligation):
                return True
        class Planner:
            model = "recorded-qwen-shape"
            provider = "fixture"
            def plan(self, request, *, tickers):
                return SimpleNamespace(confidence=0.95, usage={}, clarification=None, obligations=(
                    Obligation("semantic-1", "structured_fact", ("DGW",), concept_id="net_revenue", period="2025",
                               operation="percentage_change", query_text=QUESTION),))
        source = Source(ROWS)
        repository = ChatTurnRepository()
        service = ChatApplicationService(repository, DeterministicExecutor(source), semantic_planner=Planner(), semantic_planner_mode="primary")
        turn, _ = service.admit(AUTH, TurnRequest(QUESTION, "publication"))
        service.run(AUTH, turn)
        turn.refresh_from_db()
        self.assertEqual(turn.status, "completed", turn.error_code)
        self.assertEqual(turn.answer_payload["state"], "full", turn.answer_text)
        self.assertTrue(any(c.get("value") == "25" and c.get("operation") == "percentage_change" for c in turn.answer_payload["claims"]))
