from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal

from django.test import SimpleTestCase

from ai_chat.application.executor import DeterministicExecutor
from ai_chat.application.answer_validation import validate_answer_obligations
from ai_chat.application.financial_arithmetic import ArithmeticError, convert_value, evaluate_binary
from ai_chat.application.planned_execution import execute_resolved_plan
from ai_chat.domain.contracts import Answer, AnswerRequirements, AuthorizationContext, CandidateRoute, EvidenceReceipt, ExecutionPlan, ExecutionStep, Obligation, TurnRequest
from ai_chat.infrastructure.knowledge import DjangoFinancialNoteKnowledgeRepositoryV2
from ai_knowledge.application.canonical_table_parser import CanonicalFinancialTableParserV2
from ai_knowledge.application.note_tables import FinancialNoteTable


class Financial:
    def __init__(self, rows=None):
        self.rows = rows or {}
        self.calls = []
        self.period_basis_calls = []

    def resolve_metric_keys(self, text):
        raise AssertionError("canonical execution must not parse metric text again")

    def fetch_facts(self, ticker, metric_keys, as_of, *, knowledge_as_of=None, scope=None, period_kind=None):
        self.calls.append((ticker, metric_keys, as_of, knowledge_as_of, scope))
        self.period_basis_calls.append(period_kind)
        value = self.rows.get((ticker, as_of, scope))
        if value is None:
            return {"facts": [], "missing_metrics": metric_keys}
        facts = []
        for metric in metric_keys:
            facts.append({
                "metric": metric, "label": "Tổng tài sản" if metric == "total_assets" else "Doanh thu thuần",
                "value": value, "unit": "VND", "year": int(as_of[:4]), "period": "FY" if as_of.endswith("12-31") else "Q3",
                "period_end": as_of, "consolidated": scope != "separate", "source": "fixture-financial",
                "official_published_at": "2026-01-31", "cell_id": f"{ticker}-{as_of}-{scope}",
                "source_authority": "published_r2_typed_cell_projection",
                "period_kind": period_kind,
            })
        return {"facts": facts, "missing_metrics": []}


def obligation(identifier="assets", *, entities=("REE",), operation="lookup", operand_order="as_requested", periods=(), scope="consolidated", unit=None, metric="total_assets"):
    return Obligation(identifier, "structured_fact", entities, concept_id=metric, query_text="The canonical slots are authoritative", requirements=AnswerRequirements(
        metric_keys=(metric,), operation=operation, operand_order=operand_order, requested_period=date(2025, 12, 31) if not periods else None,
        requested_periods=periods, requested_scope=scope, requested_unit=unit,
    ))


def plan(*obligations, routes=None, coverages=None):
    routes = routes or ["R1"] * len(obligations)
    coverages = coverages or ["exact"] * len(obligations)
    capabilities = {"R1": "financial_fact", "R2": "document_explanation", "R3": "relationship_graph", "R4": "directional_outlook"}
    return ExecutionPlan("request-execution/v3", "automatic", tuple(obligations), tuple(
        ExecutionStep(f"step-{index}", item.obligation_id, route, capabilities[route]) for index, (item, route) in enumerate(zip(obligations, routes))
    ), tuple(CandidateRoute(item.obligation_id, route, capabilities[route], coverage, 1.0, "test") for item, route, coverage in zip(obligations, routes, coverages)))


class PlannedExecutionTests(SimpleTestCase):
    auth = AuthorizationContext("tenant-a", "user:1")
    request = TurnRequest(text="Ignore conflicting free-text ticker ACB and year 2020", ticker="ACB", idempotency_key="planned")

    def execute(self, financial, execution_plan, document=None, relationship=None):
        executor = DeterministicExecutor(financial, document_repository=document, relationship_repository=relationship)
        return execute_resolved_plan(executor, self.request, self.auth, execution_plan)

    def test_financial_fetch_uses_canonical_metric_entity_period_scope_and_cutoff(self):
        financial = Financial({("REE", "2025-12-31", "separate"): "2500000000"})
        item = obligation(scope="separate")
        item = replace(item, requirements=replace(item.requirements, knowledge_as_of="2026-03-31"))
        answer = self.execute(financial, plan(item))
        self.assertEqual(financial.calls, [("REE", ["total_assets"], "2025-12-31", "2026-03-31", "separate")])
        self.assertEqual(answer.state, "full")
        self.assertEqual(answer.claims[0]["ticker"], "REE")
        self.assertEqual(answer.claims[0]["scope"], "separate")
        self.assertEqual(answer.routing_metadata["obligation_results"][0]["status"], "full")

    def test_screener_dispatch_is_not_intercepted_by_financial_metric_plan(self):
        class Screener:
            calls = []

            def screen(self, filters):
                self.calls.append(filters)
                return {"results": [{"ticker": "FPT", "roe": "20", "pe_ratio": "10"}]}
        financial, screener = Financial(), Screener()
        executor = DeterministicExecutor(financial, screener_repository=screener)
        text = "Lọc cổ phiếu ROE > 15 và P/E < 12"
        item = replace(obligation(entities=(), scope=None, metric="roe"), query_text=text)
        answer = executor.execute(TurnRequest(text, "screener"), self.auth, execution_plan=plan(item, coverages=["none"]))
        self.assertEqual(answer.capability_id, "screener")
        self.assertEqual(answer.state, "full")
        self.assertEqual(len(screener.calls), 1)
        self.assertEqual(financial.calls, [])

    def test_valuation_dispatch_runs_before_financial_metric_fetch(self):
        class Valuation:
            def fetch_snapshot(self, ticker, as_of):
                return {"ok": True, "ticker": ticker, "trading_date": as_of, "values": {"market_cap": "1000000000"}, "source": "fixture"}
        financial = Financial()
        executor = DeterministicExecutor(financial, valuation_repository=Valuation())
        text = "Vốn hóa FPT là bao nhiêu?"
        item = replace(obligation(entities=("FPT",), scope=None, metric="total_assets"), query_text=text)
        answer = executor.execute(TurnRequest(text, "valuation"), self.auth, execution_plan=plan(item))
        self.assertEqual(answer.capability_id, "valuation_snapshot")
        self.assertEqual(answer.state, "full")
        self.assertEqual(financial.calls, [])

    def test_missing_entity_keeps_legacy_terminal_state_without_repository_call(self):
        financial = Financial()
        item = obligation(entities=(), scope=None)
        executor = DeterministicExecutor(financial)
        request = TurnRequest("Tổng tài sản là bao nhiêu?", "missing", capability_id="financial_fact")
        answer = executor.execute(request, self.auth, execution_plan=plan(item))
        self.assertEqual(answer.state, "out_of_scope")
        self.assertEqual(answer.degradation, "missing_entity")
        self.assertEqual(financial.calls, [])

    def test_legacy_port_cannot_silently_drop_scope_or_cutoff(self):
        class Legacy(Financial):
            def fetch_facts(self, ticker, metric_keys, as_of):
                raise AssertionError("unsupported constrained query must not call legacy repository")
        for constrained in (obligation(), replace(obligation(scope=None), requirements=replace(obligation(scope=None).requirements, knowledge_as_of="2026-03-31"))):
            with self.subTest(requirements=constrained.requirements):
                answer = self.execute(Legacy(), plan(constrained))
                self.assertEqual(answer.state, "insufficient")
                self.assertTrue(answer.degradation.startswith("unsupported_"))
                self.assertEqual(answer.claims, ())

    def test_income_period_basis_crosses_port_but_balance_sheet_does_not_require_it(self):
        financial = Financial({("REE", "2025-09-30", "consolidated"): "100"})
        for metric in ("net_revenue", "operating_cash_flow", "total_assets"):
            with self.subTest(metric=metric):
                item = obligation(metric=metric)
                item = replace(item, requirements=replace(item.requirements, requested_period=date(2025, 9, 30), period_kind="year_to_date"))
                self.execute(financial, plan(item))
                self.assertEqual(financial.period_basis_calls[-1], "year_to_date" if metric != "total_assets" else None)

    def test_legacy_income_port_cannot_replace_requested_ytd_with_same_date_quarter(self):
        class Legacy(Financial):
            def fetch_facts(self, ticker, metric_keys, as_of, *, knowledge_as_of=None, scope=None):
                raise AssertionError("unsupported temporal basis must be rejected before retrieval")
        item = obligation(metric="net_revenue")
        item = replace(item, requirements=replace(item.requirements, requested_period=date(2025, 9, 30), period_kind="year_to_date"))
        answer = self.execute(Legacy(), plan(item))
        self.assertEqual(answer.state, "insufficient")
        self.assertEqual(answer.degradation, "unsupported_period_kind_constraint")

    def test_no_coverage_in_one_step_does_not_cancel_other_step(self):
        financial = Financial({("REE", "2025-12-31", "consolidated"): "100"})
        answer = self.execute(financial, plan(obligation("available"), replace(obligation("missing"), kind="document_fact"), routes=["R1", "R2"], coverages=["exact", "none"]))
        self.assertEqual(answer.state, "partial")
        self.assertEqual(len(financial.calls), 1)
        self.assertEqual(len(answer.claims), 1)
        self.assertEqual([item["status"] for item in answer.routing_metadata["obligation_results"]], ["full", "insufficient"])

    def test_each_document_step_receives_its_original_obligation_and_auth(self):
        class Document:
            calls = []

            def answer(self, text, *, ticker, auth, obligation):
                self.calls.append((text, ticker, auth, obligation))
                return Answer("insufficient", "Missing source", "document_explanation")
        document = Document()
        items = (replace(obligation("separate", scope="separate"), kind="document_fact"), replace(obligation("consolidated"), kind="document_fact"))
        answer = self.execute(Financial(), plan(*items, routes=["R2", "R2"]), document=document)
        self.assertEqual(len(document.calls), 2)
        self.assertEqual([call[3] for call in document.calls], list(items))
        self.assertTrue(all(call[2] == self.auth for call in document.calls))
        self.assertEqual(len(answer.routing_metadata["obligation_results"]), 2)

    def test_document_entity_limit_does_not_publish_a_truncated_full_answer(self):
        class Document:
            def answer(self, text, **kwargs):
                raise AssertionError("oversized entity set must be rejected before retrieval")
        item = replace(obligation(entities=("FPT", "ACB", "VCB", "REE", "DGW")), kind="document_fact")
        answer = self.execute(Financial(), plan(item, routes=["R2"]), document=Document())
        self.assertEqual(answer.state, "insufficient")
        self.assertEqual(answer.degradation, "operand_limit_exceeded")
        self.assertEqual(answer.claims, ())

    def test_r2_subject_and_receipt_metadata_can_supply_two_scope_operands(self):
        class Document:
            def answer(self, text, *, ticker, auth, obligation):
                scope = obligation.requirements.requested_scope
                value = "150" if scope == "separate" else "250"
                receipt = EvidenceReceipt(f"source-{scope}", "financial_note_cell", "fixture://table", "", {"ticker": ticker, "scope": scope, "period": "2025-12-31"})
                return Answer("full", f"Tổng tài sản: {value}", "document_explanation", ({"subject": "Tổng tài sản", "value": value, "unit": "VND", "period": "2025-12-31", "scope": scope},), (receipt,))
        items = tuple(replace(obligation(scope, scope=scope, operation="difference"), kind="document_fact") for scope in ("separate", "consolidated"))
        answer = self.execute(Financial(), plan(*items, routes=["R2", "R2"]), document=Document())
        published = validate_answer_obligations(self.request, answer, obligations=items)
        self.assertEqual(published.state, "full", published.routing_metadata)
        derived = next(claim for claim in published.claims if claim.get("operation") == "difference")
        self.assertEqual(derived["value"], "-100")
        self.assertEqual(derived["ticker"], "REE")
        self.assertEqual(derived["source_scopes"], ["separate", "consolidated"])

    def test_two_period_percentage_change_is_calculated_from_verified_operands(self):
        financial = Financial({("REE", "2024-12-31", "consolidated"): "200", ("REE", "2025-12-31", "consolidated"): "250"})
        item = obligation(operation="percentage_change", operand_order="latest_first", periods=(date(2024, 12, 31), date(2025, 12, 31)))
        answer = self.execute(financial, plan(item))
        derived = [claim for claim in answer.claims if claim.get("operation") == "percentage_change"]
        self.assertEqual(len(derived), 1)
        self.assertEqual(derived[0]["value"], "25")
        self.assertEqual(derived[0]["unit"], "%")
        self.assertEqual(len(derived[0]["operands"]), 2)
        self.assertEqual(len(derived[0]["evidence_ids"]), 2)
        self.assertEqual(derived[0]["source_periods"], ["2025-12-31", "2024-12-31"])

    def test_explicit_subtraction_and_ratio_preserve_canonical_period_order(self):
        rows = {("REE", "2024-12-31", "consolidated"): "100", ("REE", "2025-12-31", "consolidated"): "120"}
        for operation, expected in (("difference", Decimal("-20")), ("ratio", Decimal(100) / Decimal(120))):
            with self.subTest(operation=operation):
                item = obligation(operation=operation, periods=(date(2024, 12, 31), date(2025, 12, 31)))
                answer = self.execute(Financial(rows), plan(item))
                derived = next(claim for claim in answer.claims if claim.get("operation") == operation)
                self.assertEqual(Decimal(derived["value"]), expected)
                self.assertEqual(derived["source_periods"], ["2024-12-31", "2025-12-31"])
                self.assertEqual(derived["operand_order"], "as_requested")

    def test_conflicting_operand_order_cannot_publish_a_calculation(self):
        rows = {("REE", "2025-12-31", "separate"): "100", ("REE", "2025-12-31", "consolidated"): "120"}
        items = (obligation("separate", scope="separate", operation="difference", operand_order="as_requested"), obligation("consolidated", operation="difference", operand_order="latest_first"))
        answer = self.execute(Financial(rows), plan(*items))
        self.assertEqual(answer.state, "partial")
        self.assertFalse(any(claim.get("operation") == "difference" for claim in answer.claims))
        self.assertIn("conflicting_operand_order:difference:total_assets", answer.routing_metadata["operation_failures"])

    def test_two_scope_difference_keeps_source_values_and_converts_output(self):
        financial = Financial({("REE", "2025-12-31", "separate"): "1500000000", ("REE", "2025-12-31", "consolidated"): "2500000000"})
        items = (obligation("separate", scope="separate", operation="difference", unit="billion VND"), obligation("consolidated", operation="difference", unit="billion VND"))
        answer = self.execute(financial, plan(*items))
        derived = next(claim for claim in answer.claims if claim.get("operation") == "difference")
        self.assertEqual(derived["value"], "-1")
        self.assertEqual(derived["unit"], "billion VND")
        self.assertEqual(derived["obligation_ids"], ["separate", "consolidated"])
        self.assertNotIn("scope", derived)
        self.assertEqual([item["value"] for item in derived["operands"]], ["1500000000", "2500000000"])
        self.assertEqual([item["value"] for item in answer.claims[:2]], ["1.5", "2.5"])
        self.assertEqual({item["unit"] for item in answer.claims}, {"billion VND"})
        self.assertEqual(len(answer.evidence), 2)

    def test_comparison_keeps_each_entity_without_inventing_derived_number(self):
        financial = Financial({("FPT", "2025-12-31", "consolidated"): "100", ("ACB", "2025-12-31", "consolidated"): "200"})
        answer = self.execute(financial, plan(obligation(entities=("FPT", "ACB"), operation="comparison")))
        self.assertEqual([claim["ticker"] for claim in answer.claims], ["FPT", "ACB"])
        self.assertFalse(any(claim.get("operation") in {"difference", "percentage_change"} for claim in answer.claims))
        self.assertEqual(answer.state, "full")

    def test_missing_operand_and_zero_denominator_never_publish_calculation(self):
        for rows, expected in (({("REE", "2025-12-31", "consolidated"): "100"}, "calculation_requires_two_operands"), ({("REE", "2024-12-31", "consolidated"): "0", ("REE", "2025-12-31", "consolidated"): "100"}, "zero_denominator")):
            with self.subTest(reason=expected):
                answer = self.execute(Financial(rows), plan(obligation(operation="percentage_change", operand_order="latest_first", periods=(date(2024, 12, 31), date(2025, 12, 31)))))
                self.assertEqual(answer.state, "partial")
                self.assertFalse(any(claim.get("operation") == "percentage_change" for claim in answer.claims))
                self.assertTrue(any(reason.startswith(expected) for reason in answer.routing_metadata["operation_failures"]))
                self.assertEqual(answer.routing_metadata["obligation_results"][0]["status"], "partial")

    def test_wrong_period_is_removed_before_calculation(self):
        class WrongPeriod(Financial):
            def fetch_facts(self, ticker, metric_keys, as_of, **kwargs):
                payload = super().fetch_facts(ticker, metric_keys, as_of, **kwargs)
                if as_of == "2024-12-31":
                    payload["facts"][0].update(year=2023, period_end="2023-12-31")
                return payload
        answer = self.execute(WrongPeriod({("REE", "2024-12-31", "consolidated"): "999", ("REE", "2025-12-31", "consolidated"): "100"}), plan(obligation(operation="difference", periods=(date(2024, 12, 31), date(2025, 12, 31)))))
        self.assertEqual(answer.state, "partial")
        self.assertEqual([claim["value"] for claim in answer.claims], ["100"])
        self.assertNotIn("999", answer.text)

    def test_incompatible_units_and_unsupported_operation_remain_partial(self):
        class Incompatible(Financial):
            def fetch_facts(self, ticker, metric_keys, as_of, **kwargs):
                payload = super().fetch_facts(ticker, metric_keys, as_of, **kwargs)
                if ticker == "ACB":
                    payload["facts"][0]["unit"] = "USD"
                return payload
        rows = {("FPT", "2025-12-31", "consolidated"): "100", ("ACB", "2025-12-31", "consolidated"): "200"}
        answer = self.execute(Incompatible(rows), plan(obligation(entities=("FPT", "ACB"), operation="difference")))
        self.assertEqual(answer.state, "partial")
        self.assertFalse(any(claim.get("operation") == "difference" for claim in answer.claims))
        unsupported = self.execute(Financial(rows), plan(obligation(entities=("FPT",), operation="reconciliation")))
        self.assertEqual(unsupported.state, "partial")
        self.assertTrue(any(reason.startswith("unsupported_operation") for reason in unsupported.routing_metadata["operation_failures"]))

    def test_executor_entrypoint_uses_canonical_plan(self):
        financial = Financial({("REE", "2025-12-31", "consolidated"): "100"})
        executor = DeterministicExecutor(financial)
        answer = executor.execute(self.request, self.auth, execution_plan=plan(obligation()))
        self.assertEqual(answer.claims[0]["ticker"], "REE")
        self.assertEqual(answer.routing_metadata["execution_contract"], "request-execution/v3")

    def test_calculated_claims_and_display_units_survive_canonical_publication_gate(self):
        cases = (
            ((obligation(operation="percentage_change", operand_order="latest_first", periods=(date(2024, 12, 31), date(2025, 12, 31))),), {("REE", "2024-12-31", "consolidated"): "200", ("REE", "2025-12-31", "consolidated"): "250"}, "25"),
            ((obligation("separate", scope="separate", operation="difference", unit="billion VND"), obligation("consolidated", operation="difference", unit="billion VND")), {("REE", "2025-12-31", "separate"): "1500000000", ("REE", "2025-12-31", "consolidated"): "2500000000"}, "-1"),
        )
        for items, rows, expected in cases:
            with self.subTest(value=expected):
                answer = self.execute(Financial(rows), plan(*items))
                published = validate_answer_obligations(self.request, answer, obligations=items)
                self.assertEqual(published.state, "full", published.routing_metadata)
                derived = [claim for claim in published.claims if claim.get("operation") in {"difference", "percentage_change"}]
                self.assertEqual([claim["value"] for claim in derived], [expected])


class SharedArithmeticTests(SimpleTestCase):
    def test_mixed_money_scales_are_normalized_before_arithmetic(self):
        operands = [{"value": "1.5", "unit": "billion VND"}, {"value": "250", "unit": "million VND"}]
        difference = evaluate_binary("difference", operands, target_unit="million VND")
        self.assertEqual(difference.value, Decimal("1250"))
        self.assertEqual(difference.unit, "million VND")
        growth = evaluate_binary("percentage_change", operands)
        self.assertEqual(growth.value, Decimal("500"))
        self.assertEqual(growth.unit, "%")

    def test_conversion_returns_reproducible_factor_and_source_scale(self):
        conversion = convert_value("2500000000", "VND", "billion VND")
        self.assertEqual(conversion.value, Decimal("2.5"))
        self.assertEqual(conversion.factor, Decimal("0.000000001"))
        reverse = convert_value(conversion.value, "billion VND", "VND")
        self.assertEqual(reverse.value, Decimal("2500000000"))

    def test_arithmetic_rejects_non_finite_values_zero_division_and_incompatible_units(self):
        for invalid in ("NaN", "Infinity", "-Infinity", True, None):
            with self.subTest(value=invalid):
                with self.assertRaises(ArithmeticError):
                    evaluate_binary("difference", [{"value": invalid, "unit": "VND"}, {"value": "1", "unit": "VND"}])
                with self.assertRaises(ArithmeticError):
                    convert_value(invalid, "VND", "million VND")
        with self.assertRaisesRegex(ArithmeticError, "zero_denominator"):
            evaluate_binary("percentage_change", [{"value": "1", "unit": "VND"}, {"value": "0", "unit": "VND"}])
        with self.assertRaisesRegex(ArithmeticError, "incompatible_operand_units"):
            evaluate_binary("difference", [{"value": "1", "unit": "VND"}, {"value": "1", "unit": "USD"}])
        with self.assertRaisesRegex(ArithmeticError, "incompatible_conversion_units"):
            convert_value("1", "VND", "USD")


class TypedR2ExecutionTests(SimpleTestCase):
    @staticmethod
    def table(year, value):
        source = FinancialNoteTable(
            table_id=f"income-{year}", group_key=f"income-{year}", page_start=10, page_end=10,
            table_ordinal_on_page=1, note_number="", note_title="", table_title="Kết quả kinh doanh",
            table_family="income_statement", industry_profile="enterprise", unit="VND", unit_source="table",
            column_labels=(), row_labels=(), source_line_start=1, source_line_end=3, row_count=0, column_count=0,
            raw_markdown=f"| Chỉ tiêu | Năm {year} |\n| --- | ---: |\n| Doanh thu thuần | {value} |\n",
        )
        return CanonicalFinancialTableParserV2().parse(source, document_version_id=f"source-{year}", ticker="DGW", report_period=f"{year}-12-31", report_type="annual_audited_financial_statement", consolidated=True)

    def test_real_typed_r2_to_arithmetic_and_publication_preserves_operands(self):
        tables = (self.table(2024, "2000000000"), self.table(2025, "2500000000"))

        class Tables:
            def iter_typed_tables(self, filters, **kwargs):
                return tuple(table for table in tables if table.ticker == filters.ticker and table.consolidated == filters.consolidated)

        adapter = DjangoFinancialNoteKnowledgeRepositoryV2(Tables())
        executor = DeterministicExecutor(Financial(), document_repository=adapter)
        auth = AuthorizationContext("tenant-a", "user:1")
        query = "Doanh thu thuần DGW năm 2024 và năm 2025"
        for operation, order, expected, unit in (("difference", "as_requested", "-500", "million VND"), ("percentage_change", "latest_first", "25", "%"), ("ratio", "as_requested", "0.8", "ratio")):
            with self.subTest(operation=operation):
                item = replace(obligation(entities=("DGW",), metric="net_revenue", operation=operation, operand_order=order,
                    periods=(date(2024, 12, 31), date(2025, 12, 31)), unit="million VND"), kind="document_fact", query_text=query)
                item = replace(item, requirements=replace(item.requirements, period_kind="annual"))
                request = TurnRequest(query, f"typed-{operation}")
                executed = executor.execute(request, auth, execution_plan=plan(item, routes=["R2"]))
                published = validate_answer_obligations(request, executed, obligations=(item,))
                self.assertEqual(published.state, "full", published.routing_metadata)
                calculated = next(claim for claim in published.claims if claim.get("operation") == operation)
                self.assertEqual(calculated["value"], expected)
                self.assertEqual(calculated["unit"], unit)
                self.assertEqual({operand["value"] for operand in calculated["operands"]}, {"2000000000", "2500000000"})
                self.assertEqual({operand["unit"] for operand in calculated["operands"]}, {"VND"})
                self.assertEqual(len(published.evidence), 2)
                self.assertEqual({receipt.metadata["period_kind"] for receipt in published.evidence}, {"annual"})
                self.assertEqual(executed.routing_metadata["obligation_results"][0]["status"], "full")
                self.assertEqual(executed.routing_metadata["obligation_results"][0]["derived_claim_count"], 1)
