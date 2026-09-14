from datetime import date
from decimal import Decimal

from django.test import TestCase, override_settings

from ai_chat.infrastructure.local_structured import (
    LocalStructuredFinancialRepository,
    project_typed_contract,
)
from ai_chat.domain.contracts import Obligation
from ai_chat.models import LocalStructuredFinancialFact


def _contract(*, unit="VND", cells=None):
    return {
        "searchable": True,
        "validation_issues": [],
        "table_family": "income_statement",
        "table_id": "table-1",
        "unit": unit,
        "currency": "VND",
        "source_locator": "sha256:source:page:4:lines:10-20",
        "cells": cells or [],
    }


def _cell(*, row="Lợi nhuận sau thuế TNDN", column="Quý 4 năm 2024", value="1200000000", unit="VND"):
    return {
        "role": "data",
        "status": "numeric",
        "confidence": 1.0,
        "position": "",
        "row_path": [row],
        "column_path": [column],
        "period": "2025-12-31",  # column label must win over a bad parser period
        "normalized_value": value,
        "unit": unit,
        "currency": "VND",
        "cell_id": f"cell-{row}-{column}"[:64],
    }


class LocalProjectionContractTests(TestCase):
    def _project(self, contract):
        return project_typed_contract(
            contract=contract,
            tenant_key="public",
            corpus_id="corpus-v1",
            ticker="FPT",
            document_period_end=date(2024, 12, 31),
            report_type="annual_audited_financial_statement",
            consolidated=True,
            document_version_id="sha256:version",
            source_uri="file:///fpt-2024.pdf",
            source_file="fpt-2024.pdf",
            source_sha256="a" * 64,
            chunk_id="b" * 64,
            page_start=4,
            page_end=4,
        )

    def test_projects_numeric_cell_with_governed_metric_and_column_period(self):
        facts = self._project(_contract(cells=[_cell()]))

        self.assertEqual(len(facts), 1)
        self.assertEqual(facts[0].metric_key, "net_income_after_tax")
        self.assertEqual(facts[0].period_end, date(2024, 12, 31))
        self.assertEqual(facts[0].value, Decimal("1200000000"))
        self.assertEqual(facts[0].cell_id[:5], "cell-")

    def test_rejects_comparison_column_and_monetary_percent_type_mismatch(self):
        comparison = self._project(_contract(cells=[_cell(column="So sánh Q4/2024 với Q4/2023 (Chênh lệch)")]))
        wrong_unit = self._project(_contract(unit="%", cells=[_cell(unit="%")]))

        self.assertEqual(comparison, [])
        self.assertEqual(wrong_unit, [])


@override_settings(AI_KNOWLEDGE_CORPUS_ID="corpus-v1")
class LocalStructuredRepositoryTests(TestCase):
    def setUp(self):
        self.fact = LocalStructuredFinancialFact.objects.create(
            tenant_key="public",
            corpus_id="corpus-v1",
            ticker="FPT",
            metric_key="net_income_after_tax",
            period_end=date(2024, 12, 31),
            document_period_end=date(2024, 12, 31),
            value=Decimal("1200000000"),
            unit="VND",
            currency="VND",
            consolidated=True,
            report_type="annual_audited_financial_statement",
            table_family="income_statement",
            row_label="Lợi nhuận sau thuế TNDN",
            column_label="Năm 2024",
            confidence=Decimal("1"),
            document_version_id="sha256:version",
            chunk_id="b" * 64,
            table_id="c" * 64,
            cell_id="d" * 64,
            source_uri="file:///fpt-2024.pdf",
            source_file="fpt-2024.pdf",
            source_locator="sha256:source:page:4:lines:10-20",
            source_sha256="a" * 64,
            page_start=4,
            page_end=4,
        )

    def test_fetch_returns_exact_value_and_cell_provenance(self):
        repository = LocalStructuredFinancialRepository(corpus_id="corpus-v1")

        payload = repository.fetch_facts("FPT", ["net_income_after_tax"], "2025-01-01")

        self.assertEqual(payload["missing_metrics"], [])
        self.assertEqual(payload["facts"][0]["value"], "1200000000.000000000000")
        self.assertEqual(payload["facts"][0]["document_version_id"], "sha256:version")
        self.assertEqual(payload["facts"][0]["cell_id"], "d" * 64)

    def test_stored_quarter_year_contradiction_is_not_available_or_returned(self):
        self.fact.column_label = "QUÝ I Năm 2024"
        self.fact.save(update_fields=["column_label"])
        repository = LocalStructuredFinancialRepository(corpus_id="corpus-v1")
        self.assertEqual(repository.fetch_facts("FPT", ["net_income_after_tax"], "2024-12-31")["facts"], [])
        self.assertFalse(repository.probe_coverage(Obligation(
            "profit", "structured_fact", ("FPT",), concept_id="net_income_after_tax", period="2024",
            query_text="Lợi nhuận sau thuế FPT năm 2024",
        )))

    def test_local_metric_identity_survives_execution_and_publication(self):
        from ai_chat.application.answer_validation import validate_answer_obligations
        from ai_chat.application.executor import DeterministicExecutor
        from ai_chat.application.request_normalization import normalize_obligations
        from ai_chat.domain.contracts import AuthorizationContext, TurnRequest
        from ai_chat.tests_planned_execution import plan
        repository = LocalStructuredFinancialRepository(corpus_id="corpus-v1")
        request = TurnRequest("Lợi nhuận sau thuế FPT năm 2024 theo BCTC hợp nhất là bao nhiêu?", "projection-contract", ticker="FPT")
        items = normalize_obligations(request, (Obligation("profit", "structured_fact", ("FPT",), concept_id="net_income_after_tax"),))
        answer = DeterministicExecutor(repository).execute(request, AuthorizationContext("public", "test", "internal"), execution_plan=plan(*items))
        answer = validate_answer_obligations(request, answer, obligations=items)
        self.assertEqual(answer.state, "full", answer)
        self.assertEqual(answer.claims[0]["value"], "1200000000")
        self.assertEqual(answer.evidence[0].metadata["metric"], "net_income_after_tax")
        self.assertIsNone(answer.evidence[0].metadata["field_code"])
        self.assertFalse(answer.claims[0]["period_fallback_applied"])
        self.assertTrue(repository.fetch_facts("FPT", ["net_income_after_tax"], "2025-01-01")["period_resolution"]["fallback_applied"])

    def test_conflicting_values_fail_closed(self):
        self.fact.pk = None
        self.fact.cell_id = "e" * 64
        self.fact.value = Decimal("1300000000")
        self.fact.save()
        repository = LocalStructuredFinancialRepository(corpus_id="corpus-v1")

        payload = repository.fetch_facts("FPT", ["net_income_after_tax"], "2025-01-01")

        self.assertEqual(payload["facts"], [])
        self.assertEqual(payload["missing_metrics"], ["net_income_after_tax"])

    def test_probe_requires_the_explicit_requested_period(self):
        repository = LocalStructuredFinancialRepository(corpus_id="corpus-v1")

        covered = repository.probe_coverage(Obligation(
            "structured-1",
            "structured_fact",
            ("FPT",),
            period="2025",
            query_text="Lợi nhuận sau thuế FPT năm 2025",
        ))

        self.assertFalse(covered)
