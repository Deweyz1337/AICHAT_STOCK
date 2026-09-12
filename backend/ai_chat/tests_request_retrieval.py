"""Boundary tests for canonical requests; no provider or persistent corpus writes."""

from dataclasses import replace
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from ai_chat.domain.contracts import AnswerRequirements, AuthorizationContext, Obligation, RequiredFacet
from ai_chat.infrastructure.clawdata import ClawdataFinancialRepository
from ai_chat.infrastructure.knowledge import DjangoFinancialNoteKnowledgeRepositoryV2
from ai_chat.infrastructure.local_structured import LocalStructuredFinancialRepository
from ai_chat.models import LocalStructuredFinancialFact
from ai_knowledge.application.canonical_table_parser import CanonicalFinancialTableParserV2
from ai_knowledge.application.note_tables import FinancialNoteTable
from ai_knowledge.application.ports import RetrievalFilter
from ai_knowledge.application.query_planner_v2 import FinancialQueryPlannerV2
from ai_knowledge.application.source_temporal import official_publication_date, publication_within_cutoff
from ai_knowledge.application.typed_query import FinancialOperation, QueryPlanningContext
from ai_knowledge.infrastructure.repository import DjangoKnowledgeSearchRepository, source_versions_within_cutoff


def _table(*, consolidated=True, ticker="DGW", version="source-before", year=2025):
    source = FinancialNoteTable(
        table_id=f"{ticker}-{version}", group_key="income", page_start=10, page_end=10,
        table_ordinal_on_page=1, note_number="", note_title="", table_title="Kết quả kinh doanh",
        table_family="income_statement", industry_profile="enterprise", unit="VND", unit_source="table",
        column_labels=(), row_labels=(), source_line_start=1, source_line_end=7, row_count=0, column_count=0,
        raw_markdown=(
            f"| Chỉ tiêu | Năm {year} |\n| --- | ---: |\n"
            "| Doanh thu bán hàng và cung cấp dịch vụ | 1000 |\n"
            "| Các khoản giảm trừ doanh thu | 100 |\n"
            "| Doanh thu thuần | 900 |\n"
            "| Trả trước HP PPS Singapore | 999999 |\n"
        ),
    )
    return CanonicalFinancialTableParserV2().parse(
        source, document_version_id=version, ticker=ticker,
        report_period=f"{year}-12-31", report_type="annual_audited_financial_statement",
        consolidated=consolidated,
    )


class _Tables:
    def __init__(self, tables, publications=None):
        self.tables = tables
        self.publications = publications or {}
        self.filters = []

    def iter_typed_tables(self, filters, *, limit=10, table_families=(), table_title_terms=()):
        self.filters.append(filters)
        return tuple(table for table in self.tables if (
            (not filters.ticker or table.ticker == filters.ticker)
            and (filters.consolidated is None or table.consolidated == filters.consolidated)
            and (not filters.period_end or table.report_period == filters.period_end.isoformat())
            and (not filters.period_end_from or date.fromisoformat(table.report_period) >= filters.period_end_from)
            and (not table_families or table.table_family in table_families)
            and (not filters.knowledge_as_of or publication_within_cutoff(
                {"official_published_at": self.publications.get(table.document_version_id)}, filters.knowledge_as_of))
        ))[:limit]

    def source_publications(self, filters, version_ids):
        return {key: value for key, value in self.publications.items() if key in version_ids}


class CanonicalRetrievalBoundaryTests(SimpleTestCase):
    auth = AuthorizationContext("tenant-a", "user:1")

    def obligation(self, **kwargs):
        return Obligation("r2", "document_fact", ("DGW",), query_text="Doanh thu thuần DGW năm 2025", requirements=AnswerRequirements(
            metric_keys=("net_revenue",), requested_period=date(2025, 12, 31), **kwargs,
        ))

    def test_canonical_entity_period_scope_override_conflicting_raw_question(self):
        repository = _Tables(())
        adapter = DjangoFinancialNoteKnowledgeRepositoryV2(repository)
        obligation = self.obligation(requested_scope="separate")
        plan, filters = adapter._canonical_plan_and_filter(
            "Doanh thu thuần III quý 1/2026 hợp nhất", "III", self.auth, obligation,
        )
        self.assertEqual(plan.ticker, "DGW")
        self.assertEqual(plan.periods, ("2025-12-31",))
        self.assertFalse(plan.consolidated)
        self.assertEqual(filters.ticker, "DGW")
        self.assertEqual(filters.period_end_from, date(2025, 12, 31))
        self.assertFalse(filters.consolidated)

    def test_three_metrics_and_facets_publish_only_their_three_source_cells(self):
        repository = _Tables((_table(),))
        adapter = DjangoFinancialNoteKnowledgeRepositoryV2(repository)
        obligation = self.obligation(operation="multi_lookup", facets=(
            RequiredFacet("gross_revenue", ("Doanh thu bán hàng và cung cấp dịch vụ",), "VND"),
            RequiredFacet("revenue_deductions", ("Các khoản giảm trừ doanh thu",), "VND"),
        ))
        text = "Trong BCTC, doanh thu bán hàng, giảm trừ và doanh thu thuần của DGW năm 2025 là bao nhiêu?"
        plan, _ = adapter._canonical_plan_and_filter(text, "DGW", self.auth, obligation)
        self.assertEqual({item.operand_id for item in plan.operands}, {"net_revenue", "gross_revenue", "revenue_deductions"})
        self.assertEqual(plan.operation, FinancialOperation.MULTI_TABLE_COMPOSITION)
        self.assertEqual(plan.explicit_table_title_terms, ())
        answer = adapter.answer(text, ticker="DGW", auth=self.auth, obligation=obligation)
        self.assertEqual(answer.state, "full", answer)
        self.assertEqual(len(answer.claims), 3)
        self.assertEqual({claim["value"] for claim in answer.claims}, {"1000", "100", "900"})
        self.assertNotIn("999999", str(answer.claims))
        self.assertEqual(len(answer.evidence), 3)

    def test_scope_probe_and_answer_share_constraints_and_reject_wrong_scope(self):
        repository = _Tables((_table(ticker="REE"),))
        adapter = DjangoFinancialNoteKnowledgeRepositoryV2(repository)
        obligation = replace(self.obligation(requested_scope="separate"), entities=("REE",))
        self.assertFalse(adapter.probe_coverage(obligation, tenant_key="tenant-a"))
        answer = adapter.answer(obligation.query_text, ticker="REE", auth=self.auth, obligation=obligation)
        self.assertEqual(answer.state, "insufficient")
        self.assertEqual(repository.filters[0], repository.filters[1])
        self.assertFalse(repository.filters[0].consolidated)

    def test_primary_statement_section_is_admitted_with_same_probe_and_answer_scope(self):
        class StatementTables(_Tables):
            def iter_typed_tables(self, filters, **kwargs):
                if filters.section_types and "income_statement" not in filters.section_types:
                    self.filters.append(filters)
                    return ()
                return super().iter_typed_tables(filters, **kwargs)

        repository = StatementTables((_table(),))
        adapter = DjangoFinancialNoteKnowledgeRepositoryV2(repository)
        obligation = self.obligation(requested_scope="consolidated")
        self.assertTrue(adapter.probe_coverage(obligation, tenant_key="tenant-a"))
        answer = adapter.answer(obligation.query_text, ticker="DGW", auth=self.auth, obligation=obligation)
        self.assertEqual(answer.state, "full", answer)
        self.assertEqual(repository.filters[0], repository.filters[1])
        self.assertEqual(repository.filters[0].tenant_key, "tenant-a")
        self.assertTrue(repository.filters[0].answer_eligible_only)
        self.assertEqual(answer.claims[0]["value"], "900")
        separate = replace(obligation, requirements=replace(obligation.requirements, requested_scope="separate"))
        self.assertFalse(adapter.probe_coverage(separate, tenant_key="tenant-a"))
        self.assertEqual(adapter.answer(separate.query_text, ticker="DGW", auth=self.auth, obligation=separate).claims, ())

    def test_cutoff_admits_before_source_and_propagates_official_date_to_receipts(self):
        repository = _Tables((_table(), _table(version="source-after")), {
            "source-before": "2026-03-01", "source-after": "2026-04-01",
        })
        adapter = DjangoFinancialNoteKnowledgeRepositoryV2(repository)
        obligation = self.obligation(knowledge_as_of="2026-03-31")
        answer = adapter.answer(obligation.query_text, ticker="DGW", auth=self.auth, obligation=obligation)
        self.assertEqual(answer.state, "full", answer)
        self.assertTrue(answer.evidence)
        for receipt in answer.evidence:
            self.assertEqual(receipt.metadata["document_version_id"], "source-before")
            self.assertEqual(receipt.metadata["official_published_at"], "2026-03-01")

    def test_cutoff_cannot_use_missing_or_later_publication_metadata(self):
        for published in (None, "2026-04-01"):
            with self.subTest(published=published):
                repository = _Tables((_table(),), {"source-before": published})
                adapter = DjangoFinancialNoteKnowledgeRepositoryV2(repository)
                obligation = self.obligation(knowledge_as_of="2026-03-31")
                answer = adapter.answer(obligation.query_text, ticker="DGW", auth=self.auth, obligation=obligation)
                self.assertEqual(answer.claims, ())
                self.assertEqual(answer.state, "insufficient")

    def test_two_comparison_periods_remain_two_distinct_operands(self):
        adapter = DjangoFinancialNoteKnowledgeRepositoryV2(_Tables(()))
        obligation = self.obligation(operation="period_comparison", requested_periods=(date(2024, 12, 31), date(2025, 12, 31)))
        plan, _ = adapter._canonical_plan_and_filter("so sánh", "DGW", self.auth, obligation)
        self.assertEqual([operand.periods for operand in plan.operands], [("2024-12-31",), ("2025-12-31",)])

    def test_probe_does_not_call_wrong_cell_period_exact_coverage(self):
        table = _table()
        table = replace(table, cells=tuple(replace(cell, period="2024-12-31") for cell in table.cells))
        adapter = DjangoFinancialNoteKnowledgeRepositoryV2(_Tables((table,)))
        self.assertFalse(adapter.probe_coverage(self.obligation(), tenant_key="tenant-a"))

    def test_quarter_requirement_rejects_same_end_date_ytd_column(self):
        table = _table()
        period = date(2025, 9, 30)
        obligation = replace(self.obligation(period_kind="quarter"), requirements=AnswerRequirements(
            metric_keys=("net_revenue",), requested_period=period, period_kind="quarter",
        ))
        for column, expected in (("Lũy kế 9 tháng năm 2025", "insufficient"), ("Quý III năm 2025", "full")):
            with self.subTest(column=column):
                variant = replace(table, report_period=period.isoformat(), cells=tuple(
                    replace(cell, period=period.isoformat(), column_path=(column,)) for cell in table.cells
                ))
                adapter = DjangoFinancialNoteKnowledgeRepositoryV2(_Tables((variant,)))
                answer = adapter.answer("Doanh thu thuần DGW quý III", ticker="DGW", auth=self.auth, obligation=obligation)
                self.assertEqual(answer.state, expected, answer)
                if expected == "full":
                    self.assertEqual({receipt.metadata.get("period_kind") for receipt in answer.evidence}, {"quarter"})

    def test_r2_numeric_operations_return_source_operands_without_calculating_twice(self):
        for operation in ("difference", "percentage_change", "ratio"):
            with self.subTest(operation=operation):
                repository = _Tables((_table(year=2024, version="year-2024"), _table(year=2025, version="year-2025")))
                adapter = DjangoFinancialNoteKnowledgeRepositoryV2(repository)
                obligation = self.obligation(operation=operation, requested_periods=(date(2024, 12, 31), date(2025, 12, 31)))
                answer = adapter.answer("Doanh thu thuần DGW năm 2024 và năm 2025", ticker="DGW", auth=self.auth, obligation=obligation)
                self.assertEqual(answer.state, "full", answer)
                self.assertEqual(len(answer.claims), 2)
                self.assertEqual({claim["period"] for claim in answer.claims}, {"2024-12-31", "2025-12-31"})
                self.assertTrue(all(claim["claim_type"] == "observed" for claim in answer.claims))
                self.assertTrue(all(claim["value"] == "900" for claim in answer.claims))

    def test_unsupported_operation_does_not_become_a_lookup(self):
        adapter = DjangoFinancialNoteKnowledgeRepositoryV2(_Tables((_table(),)))
        obligation = self.obligation(operation="ranking")
        answer = adapter.answer(obligation.query_text, ticker="DGW", auth=self.auth, obligation=obligation)
        self.assertEqual(answer.degradation, "canonical_operation_unsupported")
        self.assertEqual(answer.claims, ())

    def test_real_note_anchor_is_preserved(self):
        plan = FinancialQueryPlannerV2().plan("Trong 5. PHẢI THU VỀ CHO VAY NGẮN HẠN của HHV, giá trị cuối năm 2025?", QueryPlanningContext(ticker="HHV"))
        self.assertTrue(plan.explicit_table_title_terms)


class _Values(list):
    def distinct(self):
        return _Values(dict.fromkeys(self))


class _Rows(list):
    def using(self, _alias):
        return self

    def select_related(self, *_fields):
        return self

    def filter(self, **conditions):
        def matches(row):
            for key, expected in conditions.items():
                parts = key.split("__")
                op = parts.pop() if parts[-1] in {"in", "lte", "gte", "has_key"} else "eq"
                value = row
                for field in parts:
                    value = value.get(field) if isinstance(value, dict) else getattr(value, field)
                if not {"eq": lambda: value == expected, "in": lambda: value in expected,
                        "lte": lambda: value <= expected, "gte": lambda: value >= expected,
                        "has_key": lambda: expected in value}[op]():
                    return False
            return True
        return _Rows(row for row in self if matches(row))

    def values_list(self, *keys, flat=False):
        return _Values(getattr(row, keys[0]) if flat else tuple(getattr(row, key) for key in keys) for row in self)

    def order_by(self, *_keys):
        return self


class SourceConstraintAdapterTests(SimpleTestCase):
    def test_primary_statement_section_is_shared_by_probe_and_answer_without_relaxing_scope(self):
        def chunk(table):
            return SimpleNamespace(
                chunk_id=table.table_id, ordinal=1, section_type="income_statement", searchable=True,
                metadata={"typed_table_contract_v2": table.as_dict()},
                version=SimpleNamespace(
                    version_id=table.document_version_id, is_active=True, lifecycle="published",
                    mechanical_acceptance="accepted", retrieval_acceptance="accepted", answer_acceptance="accepted",
                    document=SimpleNamespace(
                        tenant_key="tenant-a", corpus_id="corpus", ticker=table.ticker,
                        period_end=date.fromisoformat(table.report_period), consolidated=table.consolidated,
                    ),
                ),
            )

        accepted = _table(version="accepted-statement")
        wrong_scope = _table(consolidated=False, version="wrong-scope")
        wrong_entity = _table(ticker="FPT", version="wrong-entity")
        wrong_period = _table(year=2024, version="wrong-period")
        obligation = Obligation(
            "statement", "document_fact", ("DGW",), query_text="Doanh thu thuần DGW năm 2025 hợp nhất",
            requirements=AnswerRequirements(metric_keys=("net_revenue",), requested_period=date(2025, 12, 31),
                                            requested_scope="consolidated", period_kind="annual"),
        )
        auth = AuthorizationContext("tenant-a", "user:1")
        for tables, covered in (((accepted, wrong_scope, wrong_entity, wrong_period), True),
                                ((wrong_scope, wrong_entity, wrong_period), False)):
            with self.subTest(covered=covered):
                repository = DjangoKnowledgeSearchRepository(database_alias="default")
                adapter = DjangoFinancialNoteKnowledgeRepositoryV2(repository, corpus_id="corpus")
                with patch("ai_knowledge.infrastructure.repository.KnowledgeChunk.objects",
                           _Rows(chunk(table) for table in tables)), patch.object(
                    repository, "iter_typed_tables", wraps=repository.iter_typed_tables,
                ) as retrieve:
                    self.assertEqual(adapter.probe_coverage(obligation, tenant_key="tenant-a"), covered)
                    answer = adapter.answer(obligation.query_text, ticker="DGW", auth=auth, obligation=obligation)
                filters = [call.args[0] for call in retrieve.call_args_list]
                self.assertEqual(filters[0], filters[1])
                self.assertIn("income_statement", filters[0].section_types)
                self.assertTrue(filters[0].answer_eligible_only)
                self.assertTrue(filters[0].consolidated)
                if covered:
                    self.assertEqual(answer.state, "full", answer)
                    self.assertEqual([claim["value"] for claim in answer.claims], ["900"])
                    self.assertEqual({claim["period"] for claim in answer.claims}, {"2025-12-31"})
                    self.assertEqual({receipt.metadata["document_version_id"] for receipt in answer.evidence},
                                     {"accepted-statement"})
                else:
                    self.assertEqual(answer.state, "insufficient")
                    self.assertEqual(answer.claims, ())

    def test_shared_r2_queryset_applies_cutoff_to_actual_chunk_query(self):
        document = SimpleNamespace(tenant_key="tenant-a", corpus_id="corpus", ticker="DGW", consolidated=False)
        chunks = _Rows(SimpleNamespace(
            searchable=True, version=SimpleNamespace(
                version_id=key, document=document, is_active=True, lifecycle="published",
                mechanical_acceptance="accepted", retrieval_acceptance="accepted", answer_acceptance="accepted",
            ),
        ) for key in ("before", "after"))
        filters = RetrievalFilter("tenant-a", "corpus", ticker="DGW", consolidated=False, answer_eligible_only=True, knowledge_as_of=date(2026, 3, 31))
        with patch("ai_knowledge.infrastructure.repository.KnowledgeChunk.objects", chunks), patch(
            "ai_knowledge.infrastructure.repository.source_versions_within_cutoff", return_value={"before": "2026-03-01"},
        ):
            eligible = DjangoKnowledgeSearchRepository._eligible_queryset(filters, database_alias="default")
        self.assertEqual([chunk.version.version_id for chunk in eligible], ["before"])

    def test_source_version_filter_uses_official_day_and_tenant_not_ingest_timestamp(self):
        def version(key, metadata, tenant="tenant-a"):
            return SimpleNamespace(
                version_id=key, source_metadata=metadata, is_active=True, lifecycle="published",
                mechanical_acceptance="accepted", retrieval_acceptance="accepted", answer_acceptance="accepted",
                document=SimpleNamespace(tenant_key=tenant, corpus_id="corpus", ticker="DGW"),
                published_at="2025-01-01", created_at="2025-01-01",
            )
        versions = _Rows((
            version("before", {"official_published_at": "2026-03-01"}),
            version("after", {"official_published_at": "2026-04-01"}),
            version("unknown", {"published_at": "2025-01-01"}),
            version("malformed", {"official_published_at": "bad"}),
            version("foreign", {"official_published_at": "2026-03-01"}, "tenant-b"),
        ))
        with patch("ai_knowledge.infrastructure.repository.KnowledgeDocumentVersion.objects", versions):
            result = source_versions_within_cutoff(tenant_key="tenant-a", corpus_id="corpus", ticker="DGW", cutoff=date(2026, 3, 31))
        self.assertEqual(result, {"before": "2026-03-01"})
        self.assertIsNone(official_publication_date({"official_published_at": "2026-03-01T10:00:00"}))

    def test_local_r1_applies_scope_and_cutoff_before_selecting_value(self):
        def fact(version, value, consolidated):
            return LocalStructuredFinancialFact(
                ticker="DGW", metric_key="net_revenue", period_end=date(2025, 12, 31),
                document_period_end=date(2025, 12, 31), value=Decimal(value), consolidated=consolidated,
                report_type="annual_audited_financial_statement", table_family="income_statement",
                document_version_id=version, confidence=1, chunk_id=version, cell_id=version,
            )
        rows = _Rows((fact("separate-before", "90", False), fact("consolidated-before", "900", True), fact("separate-after", "999", False)))
        repository = LocalStructuredFinancialRepository(tenant_key="tenant-a", corpus_id="corpus")
        with patch.object(repository, "_base", return_value=rows), patch(
            "ai_chat.infrastructure.local_structured.source_versions_within_cutoff", return_value={"separate-before": "2026-03-01", "consolidated-before": "2026-03-01"},
        ) as source_dates:
            result = repository.fetch_facts("DGW", ["net_revenue"], "2025-12-31", scope="separate", knowledge_as_of="2026-03-31")
        self.assertEqual([fact["value"] for fact in result["facts"]], ["90"])
        self.assertEqual(result["facts"][0]["official_published_at"], "2026-03-01")
        self.assertEqual(source_dates.call_args.kwargs["cutoff"], date(2026, 3, 31))

    def test_clawdata_does_not_ignore_unsupported_source_constraints(self):
        with patch("ai_chat.infrastructure.clawdata.fetch_financial_facts") as fetch:
            result = ClawdataFinancialRepository().fetch_facts("DGW", ["net_revenue"], "2025-12-31", knowledge_as_of="2026-03-31")
        fetch.assert_not_called()
        self.assertEqual(result["error"], "source_constraints_unsupported")
        self.assertEqual(result["facts"], [])

    def test_r1_duration_basis_comes_from_source_column_not_just_end_date(self):
        rows = _Rows(LocalStructuredFinancialFact(
            ticker="DGW", metric_key="net_revenue", period_end=date(2025, 9, 30),
            document_period_end=date(2025, 9, 30), value=Decimal(value), consolidated=True,
            report_type="quarterly_financial_statement", table_family="income_statement",
            document_version_id="source", confidence=1, chunk_id=column, cell_id=column,
            column_label=column,
        ) for column, value in (("Lũy kế 9 tháng năm 2025", "900"), ("Quý III năm 2025", "300"), ("30/09/2025", "999")))
        repository = LocalStructuredFinancialRepository(corpus_id="corpus")
        with patch.object(repository, "_base", return_value=rows):
            quarter = repository.fetch_facts("DGW", ["net_revenue"], "2025-09-30", period_kind="quarter")
            ytd = repository.fetch_facts("DGW", ["net_revenue"], "2025-09-30", period_kind="year_to_date")
        self.assertEqual([fact["value"] for fact in quarter["facts"]], ["300"])
        self.assertEqual([fact["value"] for fact in ytd["facts"]], ["900"])
