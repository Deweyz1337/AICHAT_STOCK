from pathlib import Path

from django.test import SimpleTestCase, override_settings

from ai_chat.domain.contracts import AuthorizationContext
from ai_chat.infrastructure.knowledge import (
    DjangoFinancialNoteKnowledgeRepositoryV2,
    _requested_consolidation,
    _typed_claims_match_guarded_metrics,
)
from ai_knowledge.application.canonical_table_parser import (
    CanonicalFinancialTableParserV2,
)
from ai_knowledge.application.coordinate_resolver import (
    FinancialCoordinateResolver,
)
from ai_knowledge.application.grounded_generation import GroundedAnswerRenderer
from ai_knowledge.application.note_tables import FinancialNoteTable


class DocumentKnowledgeAdapterV2Tests(SimpleTestCase):
    fixtures = (
        Path(__file__).resolve().parents[1]
        / "ai_knowledge"
        / "test_fixtures"
        / "typed_tables"
    )

    def test_r2_metric_guard_rejects_verified_but_semantically_wrong_row(self):
        query = "lợi nhuận sau thuế của FPT theo BCTC quý gần nhất"
        self.assertFalse(
            _typed_claims_match_guarded_metrics(
                query,
                ({"subject": "Sau năm năm", "value": "348958540"},),
            )
        )
        self.assertTrue(
            _typed_claims_match_guarded_metrics(
                query,
                ({"subject": "Lợi nhuận trong năm", "value": "348958540"},),
            )
        )

    def test_value_label_rieng_le_does_not_force_separate_statements(self):
        self.assertIsNone(
            _requested_consolidation(
                "cột Bị giảm giá trị riêng lẻ (*) của BVH"
            )
        )
        self.assertFalse(
            _requested_consolidation(
                "theo báo cáo tài chính riêng lẻ của BVH"
            )
        )

    def test_full_matrix_answer_is_evidence_bound_and_tenant_isolated(self):
        repository = _TypedTableRepository(
            (
                self._table(
                    "fixed_assets_matrix.md",
                    ticker="ANV",
                    family="fixed_assets",
                ),
            )
        )

        answer = DjangoFinancialNoteKnowledgeRepositoryV2(
            repository,
            corpus_id="vn100-r2",
        ).answer(
            (
                "Giá trị còn lại cuối kỳ của phương tiện vận tải, "
                "truyền dẫn ANV quý 1/2026 là bao nhiêu?"
            ),
            ticker="ANV",
            auth=AuthorizationContext("tenant-a", "user:1"),
        )

        self.assertEqual(answer.state, "full")
        self.assertIn("3.200.000.000 VND", answer.text)
        self.assertTrue(answer.claims)
        self.assertTrue(answer.evidence)
        self.assertEqual(repository.filters[0].tenant_key, "tenant-a")
        self.assertEqual(repository.filters[0].corpus_id, "vn100-r2")
        self.assertEqual(repository.filters[0].ticker, "ANV")
        self.assertEqual(
            repository.filters[0].period_end.isoformat(),
            "2026-03-31",
        )

    def test_missing_measure_returns_clarification_without_repository_call(self):
        repository = _TypedTableRepository(())

        answer = DjangoFinancialNoteKnowledgeRepositoryV2(
            repository,
        ).answer(
            "Tài sản cố định của ANV quý 1/2026 là bao nhiêu?",
            ticker="ANV",
            auth=AuthorizationContext("public", "guest:1"),
        )

        self.assertEqual(answer.state, "clarify")
        self.assertEqual(repository.calls, 0)

    def test_dash_ambiguous_remains_review_required(self):
        repository = _TypedTableRepository(
            (
                self._table(
                    "inventory_dash.md",
                    ticker="PNJ",
                    family="inventory",
                ),
            )
        )

        answer = DjangoFinancialNoteKnowledgeRepositoryV2(
            repository,
        ).answer(
            "Công cụ dụng cụ cuối kỳ của PNJ quý 1/2026 là bao nhiêu?",
            ticker="PNJ",
            auth=AuthorizationContext("public", "guest:1"),
        )

        self.assertEqual(answer.state, "review_required")

    def test_no_typed_table_fails_closed_without_v1_fallback(self):
        answer = DjangoFinancialNoteKnowledgeRepositoryV2(
            _TypedTableRepository(())
        ).answer(
            "Thuyết minh hàng tồn kho PNJ quý 1/2026",
            ticker="PNJ",
            auth=AuthorizationContext("public", "guest:1"),
        )

        self.assertEqual(answer.state, "insufficient")
        self.assertEqual(answer.degradation, "no_eligible_cells")

    def test_exact_cell_date_searches_later_documents_without_false_report_lock(self):
        repository = _TypedTableRepository(())

        DjangoFinancialNoteKnowledgeRepositoryV2(repository).answer(
            "Cho vay khác của CTG tại ngày 31/12/2025 là bao nhiêu?",
            ticker="CTG",
            auth=AuthorizationContext("public", "guest:1"),
        )

        self.assertEqual(repository.calls, 1)
        self.assertIsNone(repository.filters[0].period_end)
        self.assertEqual(
            repository.filters[0].period_end_from.isoformat(),
            "2025-12-31",
        )

    def test_written_cell_date_does_not_become_an_annual_report_filter(self):
        repository = _TypedTableRepository(())

        DjangoFinancialNoteKnowledgeRepositoryV2(repository).answer(
            (
                "Tiền gửi có kỳ hạn của SHB tại ngày 31 tháng 03 "
                "năm 2026 là bao nhiêu?"
            ),
            ticker="SHB",
            auth=AuthorizationContext("public", "guest:1"),
        )

        self.assertIsNone(repository.filters[0].period_end)
        self.assertIsNone(repository.filters[0].report_type)
        self.assertEqual(
            repository.filters[0].period_end_from.isoformat(),
            "2026-03-31",
        )

    def test_explicit_opening_date_searches_later_report_documents(self):
        repository = _TypedTableRepository(())

        DjangoFinancialNoteKnowledgeRepositoryV2(repository).answer(
            "Hàng hóa tồn kho của GAS tại ngày 01/01/2026 là bao nhiêu?",
            ticker="GAS",
            auth=AuthorizationContext("public", "guest:1"),
        )

        self.assertEqual(repository.calls, 1)
        self.assertIsNone(repository.filters[0].period_end)
        self.assertEqual(
            repository.filters[0].period_end_from.isoformat(),
            "2026-01-01",
        )

    def test_query_without_period_is_scoped_to_latest_report(self):
        repository = _TypedTableRepository(())

        DjangoFinancialNoteKnowledgeRepositoryV2(repository).answer(
            "Nguyên giá tài sản cố định hữu hình mua trong kỳ của HCM "
            "ở cột tổng cộng là bao nhiêu?",
            ticker="HCM",
            auth=AuthorizationContext("public", "guest:1"),
        )

        self.assertTrue(repository.filters[0].latest_period_only)
        self.assertIn(
            "tai san co dinh",
            repository.table_title_terms[0],
        )

    def test_lookup_comparison_and_aggregation_never_call_generator(self):
        generator = _RecordingGenerator()
        repository = _TypedTableRepository(
            (
                self._table(
                    "fixed_assets_matrix.md",
                    ticker="ANV",
                    family="fixed_assets",
                ),
            )
        )
        adapter = DjangoFinancialNoteKnowledgeRepositoryV2(
            repository,
            renderer=GroundedAnswerRenderer(generator=generator),
        )

        adapter.answer(
            (
                "So sánh giá trị còn lại đầu kỳ và cuối kỳ của phương tiện "
                "vận tải, truyền dẫn ANV quý 1/2026"
            ),
            ticker="ANV",
            auth=AuthorizationContext("public", "guest:1"),
        )

        self.assertEqual(generator.calls, 0)

    def test_adapter_resolves_coordinates_before_execution(self):
        resolver = _RecordingResolver()
        repository = _TypedTableRepository(
            (
                self._table(
                    "fixed_assets_matrix.md",
                    ticker="ANV",
                    family="fixed_assets",
                ),
            )
        )
        adapter = DjangoFinancialNoteKnowledgeRepositoryV2(
            repository,
            resolver=resolver,
        )

        answer = adapter.answer(
            (
                "Giá trị còn lại cuối kỳ của phương tiện vận tải, "
                "truyền dẫn ANV quý 1/2026 là bao nhiêu?"
            ),
            ticker="ANV",
            auth=AuthorizationContext("public", "guest:1"),
        )

        self.assertEqual(resolver.calls, 1)
        self.assertEqual(answer.state, "full")

    def test_explicit_table_anchor_searches_eligible_prior_documents(self):
        repository = _TypedTableRepository(())
        adapter = DjangoFinancialNoteKnowledgeRepositoryV2(repository)

        adapter.answer(
            (
                "Trong 13. TĂNG, GIẢM TÀI SẢN CỐ ĐỊNH HỮU HÌNH "
                "của DCM, NGUYÊN GIÁ > Thanh lý tại Máy móc và "
                "thiết bị > VND là bao nhiêu?"
            ),
            ticker="DCM",
            auth=AuthorizationContext("public", "guest:1"),
        )

        self.assertFalse(repository.filters[0].latest_period_only)

    def _table(self, fixture: str, *, ticker: str, family: str):
        raw = (self.fixtures / fixture).read_text("utf-8")
        source = FinancialNoteTable(
            table_id=f"{ticker.casefold()}-{family}",
            group_key=f"{ticker.casefold()}-{family}-group",
            page_start=10,
            page_end=10,
            table_ordinal_on_page=1,
            note_number="12",
            note_title="Thuyết minh",
            table_title=fixture.removesuffix(".md"),
            table_family=family,
            industry_profile="enterprise",
            unit="Triệu VND",
            unit_source="table",
            column_labels=(),
            row_labels=(),
            source_line_start=100,
            source_line_end=110,
            row_count=0,
            column_count=0,
            raw_markdown=raw,
        )
        return CanonicalFinancialTableParserV2().parse(
            source,
            document_version_id=f"{ticker.casefold()}-q1-2026",
            ticker=ticker,
            report_period="2026-03-31",
            report_type="quarterly_financial_statement",
            consolidated=True,
        )


class _TypedTableRepository:
    def __init__(self, tables):
        self.tables = tuple(tables)
        self.filters = []
        self.table_title_terms = []
        self.calls = 0

    def iter_typed_tables(
        self,
        filters,
        *,
        limit=10,
        table_families=(),
        table_title_terms=(),
    ):
        self.calls += 1
        self.filters.append(filters)
        self.table_title_terms.append(table_title_terms)
        return self.tables[:limit]


class _RecordingGenerator:
    def __init__(self):
        self.calls = 0

    def generate(self, *, query, claims, locale):
        self.calls += 1
        return ""


class _RecordingResolver(FinancialCoordinateResolver):
    def __init__(self):
        super().__init__()
        self.calls = 0

    def resolve(self, plan, tables):
        self.calls += 1
        return super().resolve(plan, tables)
