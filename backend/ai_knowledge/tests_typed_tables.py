from __future__ import annotations

import json
import tempfile
from dataclasses import replace
from datetime import date
from pathlib import Path

from django.test import SimpleTestCase, TestCase
from jsonschema import validate

from ai_knowledge.application.canonical_table_parser import (
    CanonicalFinancialTableParserV2,
    infer_position,
)
from ai_knowledge.application.ingestion import (
    PAGE_TABLE_CHUNKER_VERSION,
    MarkdownIngestionService,
    build_chunks,
    parse_financial_markdown,
)
from ai_knowledge.application.note_tables import FinancialNoteTable
from ai_knowledge.application.ports import RetrievalFilter
from ai_knowledge.application.typed_tables import (
    AxisKind,
    AxisMember,
    AxisRole,
    CellRole,
    TypedFinancialCell,
    TypedFinancialTable,
    TypedValueStatus,
)
from ai_knowledge.infrastructure.filesystem import LocalFileSourceReader
from ai_knowledge.infrastructure.repository import DjangoKnowledgeSearchRepository
from ai_knowledge.management.commands.ingest_knowledge_corpus import (
    Command as IngestKnowledgeCorpusCommand,
)
from ai_knowledge.models import AcceptanceStatus, KnowledgeDocumentVersion


class TypedFinancialTableContractTests(SimpleTestCase):
    def test_serializes_hierarchical_cell_without_losing_scale_or_path(self):
        table = self._table()

        payload = table.as_dict()

        self.assertEqual(
            payload["cells"][0]["column_path"],
            ["Nguyên giá", "Số cuối kỳ"],
        )
        self.assertEqual(payload["cells"][0]["scaled_value"], "1234000000")
        self.assertTrue(payload["searchable"])
        schema_path = (
            Path(__file__).resolve().parents[2]
            / "contracts"
            / "ai_knowledge"
            / "v2"
            / "typed_financial_table.schema.json"
        )
        validate(instance=payload, schema=json.loads(schema_path.read_text("utf-8")))

    def test_rejects_searchable_table_with_validation_issues(self):
        values = self._table().__dict__ | {
            "validation_issues": ("unresolved_unit:cell-1",),
        }

        with self.assertRaisesMessage(
            ValueError,
            "searchable tables cannot contain validation issues",
        ):
            TypedFinancialTable(**values)

    @staticmethod
    def _table() -> TypedFinancialTable:
        return TypedFinancialTable(
            schema_version="typed-financial-table/v2",
            parser_version="canonical-financial-table-parser/v2",
            table_id="table-1",
            document_version_id="doc-1",
            source_locator="ACB.md:100-110",
            ticker="ACB",
            report_period="2026-03-31",
            report_type="quarterly_financial_statement",
            consolidated=True,
            note_number="12",
            note_title="Tài sản cố định hữu hình",
            table_title="Tình hình tăng giảm tài sản cố định hữu hình",
            table_family="fixed_assets",
            industry_profile="bank",
            currency="VND",
            unit="Triệu VND",
            unit_source="table",
            header_depth=2,
            row_axis=(
                AxisMember(
                    "r1",
                    AxisKind.ROW,
                    AxisRole.DIMENSION,
                    ("Máy móc và thiết bị",),
                    "Máy móc và thiết bị",
                    1.0,
                ),
            ),
            column_axis=(
                AxisMember(
                    "c1",
                    AxisKind.COLUMN,
                    AxisRole.MEASURE,
                    ("Nguyên giá", "Số cuối kỳ"),
                    "Số cuối kỳ",
                    1.0,
                ),
            ),
            cells=(
                TypedFinancialCell(
                    cell_id="cell-1",
                    row_index=2,
                    column_index=1,
                    row_path=("Máy móc và thiết bị",),
                    column_path=("Nguyên giá", "Số cuối kỳ"),
                    role=CellRole.DATA,
                    raw_value="1.234",
                    normalized_value="1234",
                    scaled_value="1234000000",
                    status=TypedValueStatus.NUMERIC,
                    measure="cost",
                    period="2026-03-31",
                    position="closing",
                    unit="Triệu VND",
                    currency="VND",
                    source_line=108,
                    confidence=1.0,
                ),
            ),
            validation_issues=(),
            searchable=True,
        )


class CanonicalFinancialTableParserTests(SimpleTestCase):
    def test_preserves_mixed_amount_and_percent_header_coordinates(self):
        source = FinancialNoteTable(
            table_id="vpb-loans-by-industry",
            group_key="vpb-loans-by-industry-group",
            page_start=82,
            page_end=82,
            table_ordinal_on_page=1,
            note_number="10.4",
            note_title="Phân tích dư nợ cho vay theo ngành",
            table_title="10.4 Phân tích dư nợ cho vay theo ngành",
            table_family="loans_and_credit_quality",
            industry_profile="bank",
            unit="Triệu đồng",
            unit_source="explicit_near_table",
            column_labels=(
                "Ngày 31 tháng 3 năm 2026",
                "Triệu đồng",
                "%",
                "Ngày 31 tháng 12 năm 2025",
            ),
            row_labels=("Xây dựng",),
            source_line_start=100,
            source_line_end=106,
            row_count=1,
            column_count=5,
            raw_markdown=(
                "| | Ngày 31 tháng 3 năm 2026 | | "
                "Ngày 31 tháng 12 năm 2025 | |\n"
                "|---|---|---|---|---|\n"
                "| | Triệu đồng | % | Triệu đồng | % |\n"
                "| Xây dựng | 60.019.424 | 5,77 | 53.916.675 | 5,71 |\n"
            ),
        )

        result = CanonicalFinancialTableParserV2().parse(
            source,
            document_version_id="vpb-q1-2026",
            ticker="VPB",
            report_period="2026-03-31",
            report_type="quarterly_financial_statement",
            consolidated=True,
        )
        closing_amount = next(
            cell
            for cell in result.cells
            if cell.row_path == ("Xây dựng",)
            and cell.position == "closing"
            and cell.unit == "Triệu VND"
        )
        closing_percent = next(
            cell
            for cell in result.cells
            if cell.row_path == ("Xây dựng",)
            and cell.position == "closing"
            and cell.unit == "%"
        )

        self.assertEqual(closing_amount.raw_value, "60.019.424")
        self.assertEqual(closing_amount.scaled_value, "60019424000000")
        self.assertEqual(closing_percent.raw_value, "5,77")
        self.assertEqual(closing_percent.normalized_value, "5.77")

    def test_explicit_column_unit_overrides_inherited_page_unit(self):
        source = FinancialNoteTable(
            table_id="fpt-inventory",
            group_key="fpt-inventory-group",
            page_start=26,
            page_end=26,
            table_ordinal_on_page=1,
            note_number="10",
            note_title="Hàng tồn kho",
            table_title="Hàng tồn kho",
            table_family="inventory",
            industry_profile="enterprise",
            unit="triệu đồng",
            unit_source="explicit_context",
            column_labels=("31/03/2026", "Giá gốc", "VND"),
            row_labels=(),
            source_line_start=1077,
            source_line_end=1087,
            row_count=0,
            column_count=0,
            raw_markdown=(
                "| | 31/03/2026 |\n"
                "|---|---:|\n"
                "| | Giá gốc |\n"
                "| | VND |\n"
                "| Tổng | 1.163.844.658.543 |\n"
            ),
        )

        table = CanonicalFinancialTableParserV2().parse(
            source,
            document_version_id="fpt-q1-2026",
            ticker="FPT",
            report_period="2026-03-31",
            report_type="quarterly_financial_statement",
            consolidated=True,
        )
        total = next(cell for cell in table.cells if cell.row_path == ("Tổng",))

        self.assertEqual(total.unit, "VND")
        self.assertEqual(total.scaled_value, "1163844658543")

    fixtures = Path(__file__).resolve().parent / "test_fixtures" / "typed_tables"

    def setUp(self):
        self.parser = CanonicalFinancialTableParserV2()

    def test_preserves_fixed_asset_row_and_column_hierarchy(self):
        result = self.parser.parse(
            self._source_table(
                "fixed_assets_matrix.md",
                table_family="fixed_assets",
                unit="Triệu VND",
            ),
            document_version_id="anv-q1-2026",
            ticker="ANV",
            report_period="2026-03-31",
            report_type="quarterly_financial_statement",
            consolidated=True,
        )

        cell = next(
            cell
            for cell in result.cells
            if cell.row_path[-1] == "Phương tiện vận tải, truyền dẫn"
            and cell.measure == "carrying_amount"
            and cell.position == "closing"
        )

        self.assertEqual(cell.status, TypedValueStatus.NUMERIC)
        self.assertEqual(
            cell.column_path,
            ("Giá trị còn lại", "Số cuối kỳ"),
        )
        self.assertGreater(cell.source_line, 0)
        self.assertTrue(result.searchable)

    def test_preserves_bank_credit_quality_as_hierarchical_row_path(self):
        result = self.parser.parse(
            self._source_table(
                "bank_credit_quality.md",
                table_family="loans_and_credit_quality",
                unit="Triệu VND",
            ),
            document_version_id="ssb-q1-2026",
            ticker="SSB",
            report_period="2026-03-31",
            report_type="quarterly_financial_statement",
            consolidated=True,
        )

        cell = next(
            cell
            for cell in result.cells
            if cell.row_path == ("Nhóm 1", "Nợ đủ tiêu chuẩn")
            and cell.measure == "provision"
        )

        self.assertEqual(cell.scaled_value, "125000000")

    def test_distinguishes_ambiguous_dash_from_explicit_zero(self):
        result = self.parser.parse(
            self._source_table(
                "inventory_dash.md",
                table_family="inventory",
                unit="Triệu VND",
            ),
            document_version_id="pnj-q1-2026",
            ticker="PNJ",
            report_period="2026-03-31",
            report_type="quarterly_financial_statement",
            consolidated=True,
        )

        values = {
            cell.raw_value: cell.status
            for cell in result.cells
            if cell.row_path == ("Công cụ dụng cụ",)
        }

        self.assertEqual(values["-"], TypedValueStatus.DASH_AMBIGUOUS)
        self.assertEqual(values["0"], TypedValueStatus.ZERO_EXPLICIT)

    def test_inherits_document_unit_when_table_has_no_local_unit(self):
        result = self.parser.parse(
            self._source_table(
                "inventory_dash.md",
                table_family="inventory",
                unit="",
            ),
            document_version_id="pnj-q1-2026",
            ticker="PNJ",
            report_period="2026-03-31",
            report_type="quarterly_financial_statement",
            consolidated=True,
            document_unit="VND",
        )

        numeric = next(
            cell
            for cell in result.cells
            if cell.status
            in {
                TypedValueStatus.NUMERIC,
                TypedValueStatus.ZERO_EXPLICIT,
            }
        )
        self.assertTrue(result.searchable)
        self.assertEqual(result.unit, "VND")
        self.assertEqual(result.unit_source, "document")
        self.assertEqual(numeric.unit, "VND")
        self.assertEqual(numeric.currency, "VND")

    def test_cell_percent_sign_overrides_missing_document_unit(self):
        source = self._source_table(
            "inventory_dash.md",
            table_family="receivables",
            unit="",
        )
        source = FinancialNoteTable(
            **{
                **source.__dict__,
                "raw_markdown": (
                    "| Aging | Provision rate |\n"
                    "|---|---:|\n"
                    "| Six months to under one year | 30% |\n"
                ),
            }
        )

        result = self.parser.parse(
            source,
            document_version_id="tcb-q1-2026",
            ticker="TCB",
            report_period="2026-03-31",
            report_type="quarterly_financial_statement",
            consolidated=True,
        )

        self.assertTrue(result.searchable)
        self.assertEqual(result.cells[0].unit, "%")
        self.assertEqual(result.cells[0].normalized_value, "30")

    def test_inherits_non_numeric_section_row_into_numeric_row_path(self):
        source = self._source_table(
            "fixed_assets_matrix.md",
            table_family="fixed_assets",
            unit="Triệu VND",
        )
        source = FinancialNoteTable(
            **{
                **source.__dict__,
                "raw_markdown": (
                    "| Chỉ tiêu | Máy móc và thiết bị |\n"
                    "|---|---:|\n"
                    "| Nguyên giá | |\n"
                    "| Số dư đầu kỳ | 1.200 |\n"
                    "| Tăng trong kỳ | 300 |\n"
                    "| Khấu hao lũy kế | |\n"
                    "| Số dư đầu kỳ | (400) |\n"
                ),
            }
        )

        result = self.parser.parse(
            source,
            document_version_id="baf-q1-2026",
            ticker="BAF",
            report_period="2026-03-31",
            report_type="quarterly_financial_statement",
            consolidated=True,
        )

        cost_opening = next(
            cell for cell in result.cells if cell.raw_value == "1.200"
        )
        depreciation_opening = next(
            cell for cell in result.cells if cell.raw_value == "(400)"
        )
        self.assertEqual(
            cost_opening.row_path,
            ("Nguyên giá", "Số dư đầu kỳ"),
        )
        self.assertEqual(
            depreciation_opening.row_path,
            ("Khấu hao lũy kế", "Số dư đầu kỳ"),
        )

        self.assertEqual(cost_opening.position, "opening")
        self.assertEqual(depreciation_opening.position, "opening")

    def test_opening_year_on_row_axis_gets_first_day_period(self):
        source = self._source_table(
            "fixed_assets_matrix.md",
            table_family="fixed_assets",
            unit="VND",
        )
        source = FinancialNoteTable(
            **{
                **source.__dict__,
                "raw_markdown": (
                    "| Chi tieu | Phan mem may tinh |\n"
                    "|---|---:|\n"
                    "| Nguyen gia | |\n"
                    "| So dau nam | 839.103 |\n"
                ),
            }
        )

        result = self.parser.parse(
            source,
            document_version_id="lpb-q1-2026",
            ticker="LPB",
            report_period="2026-03-31",
            report_type="quarterly_financial_statement",
            consolidated=True,
        )

        opening = next(
            cell for cell in result.cells if cell.raw_value == "839.103"
        )
        self.assertEqual(opening.position, "opening")
        self.assertEqual(opening.period, "2026-01-01")

    def test_vietnamese_calendar_date_maps_to_report_position(self):
        self.assertEqual(
            infer_position(
                ("Ngày 31 tháng 03 năm 2026",),
                "2026-03-31",
            ),
            "closing",
        )
        self.assertEqual(
            infer_position(
                ("Ngày 31 tháng 12 năm 2025",),
                "2026-03-31",
            ),
            "opening",
        )

    def _source_table(
        self,
        fixture_name: str,
        *,
        table_family: str,
        unit: str,
    ) -> FinancialNoteTable:
        raw = (self.fixtures / fixture_name).read_text("utf-8")
        return FinancialNoteTable(
            table_id=f"table:{fixture_name}",
            group_key=f"group:{fixture_name}",
            page_start=10,
            page_end=10,
            table_ordinal_on_page=1,
            note_number="12",
            note_title="Thuyết minh",
            table_title=fixture_name.removesuffix(".md").replace("_", " "),
            table_family=table_family,
            industry_profile="unknown",
            unit=unit,
            unit_source="table",
            column_labels=(),
            row_labels=(),
            source_line_start=100,
            source_line_end=110,
            row_count=0,
            column_count=0,
            raw_markdown=raw,
        )


class TypedTableIngestionTests(SimpleTestCase):
    def test_build_chunks_keeps_v1_contract_and_adds_v2_contract(self):
        parsed = parse_financial_markdown(
            financial_note_markdown().encode("utf-8"),
            "ACB__2026-03-31__HN__QUARTERLY.md",
        )

        chunks = build_chunks(
            parsed,
            "sha256:typed-table-test",
            chunker_version=PAGE_TABLE_CHUNKER_VERSION,
            materialize_typed_tables_v2=True,
        )

        table_chunk = next(
            chunk for chunk in chunks
            if chunk.section_type == "financial_note_table"
        )
        self.assertIn("table_contract", table_chunk.metadata)
        contract = table_chunk.metadata["typed_table_contract_v2"]
        self.assertEqual(contract["schema_version"], "typed-financial-table/v2")
        self.assertEqual(
            contract["parser_version"],
            "canonical-financial-table-parser/v2",
        )
        self.assertTrue(contract["source_locator"])
        self.assertTrue(contract["cells"])

    def test_ingestion_command_exposes_versioned_v2_materialization_flags(self):
        parser = IngestKnowledgeCorpusCommand().create_parser(
            "manage.py",
            "ingest_knowledge_corpus",
        )

        options = vars(
            parser.parse_args(
                [
                    "--corpus-root",
                    "corpus",
                    "--corpus-id",
                    "typed-table-test",
                    "--report",
                    "report.json",
                    "--materialize-typed-tables-v2",
                    "--typed-table-parser-version",
                    "canonical-financial-table-parser/v2",
                ]
            )
        )

        self.assertTrue(options["materialize_typed_tables_v2"])
        self.assertEqual(
            options["typed_table_parser_version"],
            "canonical-financial-table-parser/v2",
        )


class TypedTableRepositoryTests(TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.source = (
            Path(self.temporary_directory.name)
            / "ACB__2026-03-31__HN__QUARTERLY.md"
        )
        self.source.write_text(financial_note_markdown(), "utf-8")
        service = MarkdownIngestionService(LocalFileSourceReader())
        result = service.ingest(
            self.source,
            idempotency_key="typed-table-repository-test",
            corpus_id="typed-table-test",
            tenant_key="public",
            retrieval_accepted=True,
            chunker_version=PAGE_TABLE_CHUNKER_VERSION,
            materialize_typed_tables_v2=True,
        )
        KnowledgeDocumentVersion.objects.filter(pk=result.version.pk).update(
            lifecycle=KnowledgeDocumentVersion.Lifecycle.PUBLISHED,
            is_active=True,
            answer_acceptance=AcceptanceStatus.ACCEPTED,
        )
        result.version.chunks.update(searchable=True)
        self.repository = DjangoKnowledgeSearchRepository()
        self.filters = RetrievalFilter(
            tenant_key="public",
            corpus_id="typed-table-test",
            ticker="ACB",
            answer_eligible_only=True,
            section_types=("financial_note_table",),
        )

    def tearDown(self):
        self.temporary_directory.cleanup()

    def test_iter_typed_tables_returns_unique_searchable_v2_tables(self):
        tables = self.repository.iter_typed_tables(self.filters, limit=10)

        self.assertEqual(len(tables), 1)
        self.assertEqual(tables[0].ticker, "ACB")
        self.assertTrue(tables[0].searchable)

    def test_iter_typed_tables_enforces_acl_and_answer_gate(self):
        denied = RetrievalFilter(
            tenant_key="other",
            corpus_id="typed-table-test",
            ticker="ACB",
            answer_eligible_only=True,
            section_types=("financial_note_table",),
        )
        self.assertEqual(self.repository.iter_typed_tables(denied, limit=10), ())

        KnowledgeDocumentVersion.objects.filter(
            document__corpus_id="typed-table-test",
        ).update(answer_acceptance=AcceptanceStatus.PENDING)
        self.assertEqual(
            self.repository.iter_typed_tables(self.filters, limit=10),
            (),
        )

    def test_iter_typed_tables_can_bound_later_report_documents(self):
        eligible = replace(
            self.filters,
            period_end_from=date(2026, 1, 1),
        )
        too_late = replace(
            self.filters,
            period_end_from=date(2026, 4, 1),
        )

        self.assertEqual(len(self.repository.iter_typed_tables(eligible)), 1)
        self.assertEqual(self.repository.iter_typed_tables(too_late), ())


def financial_note_markdown() -> str:
    return '''---
schema: "bctc-full-md/v1"
source_file: "ACB_BCTC_HN_Q1_2026.pdf"
job_id: "typed-table-fixture"
page_count: 1
language: "vi"
transcription: "full"
company_name: "Ngân hàng TMCP Á Châu"
ticker: "ACB"
tax_code: "0301452948"
report_title: "Báo cáo tài chính hợp nhất quý 1/2026"
report_type: "quarterly_financial_statement"
consolidated: true
period_label: "Quý 1/2026"
period_end: "2026-03-31"
---
<!-- page: 1; source: page_001.png -->

# THUYẾT MINH BÁO CÁO TÀI CHÍNH

## 12. TÀI SẢN CỐ ĐỊNH HỮU HÌNH

Đơn vị: Triệu VND

| Chỉ tiêu | Giá trị còn lại | Giá trị còn lại |
|  | Số đầu kỳ | Số cuối kỳ |
|---|---:|---:|
| Máy móc và thiết bị | 1.000 | 1.200 |
'''
