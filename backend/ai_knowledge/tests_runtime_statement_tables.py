from __future__ import annotations

import hashlib
from datetime import date
from types import SimpleNamespace

from django.test import SimpleTestCase, TestCase

from ai_knowledge.application.ports import RetrievalFilter
from ai_knowledge.application.runtime_statement_tables import (
    parse_eligible_raw_statement_chunk,
)
from ai_knowledge.application.typed_tables import CellRole
from ai_knowledge.application.table_candidates import (
    _has_verified_runtime_annual_basis,
    _path_match_score,
)
from ai_knowledge.application.typed_query import QueryConstraint
from ai_knowledge.infrastructure.repository import DjangoKnowledgeSearchRepository
from ai_knowledge.models import (
    AcceptanceStatus,
    KnowledgeChunk,
    KnowledgeDocument,
    KnowledgeDocumentVersion,
)


def _statement_markdown(ticker: str, year: int, amount: str, *, unit: str = "Triệu VND") -> str:
    prior_year = year - 1
    return f"""<!-- page: 17; source: page_017.png -->

# CÔNG TY {ticker}
Mẫu số B 02 – DN/HN
## BÁO CÁO KẾT QUẢ HOẠT ĐỘNG KINH DOANH HỢP NHẤT

CHỈ TIÊU | Mã số | Thuyết minh | {year} {unit} | {prior_year} {unit}
--- | --- | --- | --- | ---
Doanh thu thuần | 10 | 27 | {amount} | 70.000
Lợi nhuận gộp | 20 | | 20.000 | 15.000
"""


def _chunk(
    ticker: str,
    year: int,
    amount: str,
    *,
    unit: str = "Triệu VND",
    section_type: str = "income_statement",
    metadata: dict | None = None,
    page_end: int = 17,
    document_year: int | None = None,
):
    content = _statement_markdown(ticker, year, amount, unit=unit)
    period_year = document_year or year
    document = SimpleNamespace(
        ticker=ticker,
        period_end=date(period_year, 12, 31),
        report_type="annual_audited_financial_statement",
        consolidated=True,
    )
    version = SimpleNamespace(
        version_id=f"public-pdf-sha256-{ticker}-{period_year}",
        source_sha256=hashlib.sha256(f"source:{ticker}:{period_year}".encode()).hexdigest(),
        document=document,
    )
    return SimpleNamespace(
        chunk_id=hashlib.sha256(f"{ticker}:{year}:{amount}".encode()).hexdigest(),
        section_type=section_type,
        searchable=True,
        content=content,
        content_sha256=hashlib.sha256(content.encode("utf-8")).hexdigest(),
        metadata=dict(metadata or {"page": 17}),
        page_start=17,
        page_end=page_end,
        version=version,
    )


def _basis_chunk(table_chunk, content: str, *, page: int = 3, version=None):
    return SimpleNamespace(
        chunk_id=hashlib.sha256(f"basis:{page}:{content}".encode()).hexdigest(),
        searchable=True,
        content=content,
        content_sha256=hashlib.sha256(content.encode("utf-8")).hexdigest(),
        page_start=page,
        page_end=page,
        version=version or table_chunk.version,
    )


class RuntimeStatementTableParserTests(SimpleTestCase):
    def test_parses_explicit_statement_period_unit_and_exact_source_locator(self):
        table, = parse_eligible_raw_statement_chunk(_chunk("MSN", 2025, "81.621.329"))

        self.assertEqual(table.ticker, "MSN")
        self.assertEqual(table.table_family, "income_statement")
        self.assertEqual(table.unit, "Triệu VND")
        self.assertEqual(table.currency, "VND")
        self.assertIn(":page:17:lines:", table.source_locator)
        revenue_cells = [
            cell for cell in table.cells
            if cell.role == CellRole.DATA and cell.row_path == ("Doanh thu thuần",)
        ]
        self.assertEqual(
            [(cell.period, cell.raw_value, cell.unit) for cell in revenue_cells],
            [("2025-12-31", "81.621.329", "Triệu VND"), ("", "70.000", "Triệu VND")],
        )

    def test_same_generic_contract_supports_a_different_issuer(self):
        table, = parse_eligible_raw_statement_chunk(_chunk("FPT", 2025, "45.321"))

        self.assertEqual(table.ticker, "FPT")
        self.assertEqual(table.cells[0].period, "2025-12-31")

    def test_annual_basis_requires_hash_verified_same_version_year_ended_line(self):
        table_chunk = _chunk("MSN", 2025, "81.621.329")
        context = _basis_chunk(
            table_chunk,
            "## BÁO CÁO TÀI CHÍNH HỢP NHẤT\n"
            "## CHO NĂM KẾT THÚC NGÀY 31 THÁNG 12 NĂM 2025",
            page=3,
        )
        table, = parse_eligible_raw_statement_chunk(
            table_chunk,
            annual_basis_chunks=(context,),
        )
        evidence, = table.runtime_period_basis_evidence
        self.assertEqual(evidence["period"], "2025-12-31")
        self.assertEqual(evidence["page"], 3)
        self.assertEqual(evidence["line_start"], 2)
        self.assertEqual(
            evidence["excerpt"],
            "## CHO NĂM KẾT THÚC NGÀY 31 THÁNG 12 NĂM 2025",
        )
        data_cell = next(
            cell for cell in table.cells
            if cell.role == CellRole.DATA and cell.period == "2025-12-31"
        )
        self.assertTrue(_has_verified_runtime_annual_basis(table, data_cell))
        score, required, matched = _path_match_score(
            data_cell.column_path,
            (QueryConstraint("period_kind", "annual", required=True),),
            source_annual_basis=True,
        )
        self.assertGreater(score, 0)
        self.assertTrue(required)
        self.assertEqual(matched, ("period_kind",))

        bare_table, = parse_eligible_raw_statement_chunk(table_chunk)
        bare_cell = next(
            cell for cell in bare_table.cells
            if cell.role == CellRole.DATA and cell.period == "2025-12-31"
        )
        _, bare_required, _ = _path_match_score(
            bare_cell.column_path,
            (QueryConstraint("period_kind", "annual", required=True),),
            source_annual_basis=_has_verified_runtime_annual_basis(
                bare_table, bare_cell
            ),
        )
        self.assertFalse(bare_required)
        # Runtime proof must not become a reusable serialized table contract.
        serialized = table.as_dict()
        self.assertNotIn("runtime_period_basis_evidence", serialized)
        self.assertEqual(
            type(table).from_dict(serialized).runtime_period_basis_evidence,
            (),
        )

        wrong_year = _basis_chunk(
            table_chunk,
            "## CHO NĂM KẾT THÚC NGÀY 31 THÁNG 12 NĂM 2024",
        )
        wrong_version = _basis_chunk(
            table_chunk,
            "## CHO NĂM KẾT THÚC NGÀY 31 THÁNG 12 NĂM 2025",
            version=SimpleNamespace(
                version_id="different-version",
                source_sha256=table_chunk.version.source_sha256,
                document=table_chunk.version.document,
            ),
        )
        bad_hash = _basis_chunk(
            table_chunk,
            "## CHO NĂM KẾT THÚC NGÀY 31 THÁNG 12 NĂM 2025",
        )
        bad_hash.content_sha256 = "0" * 64
        for invalid_context in (wrong_year, wrong_version, bad_hash):
            invalid_table, = parse_eligible_raw_statement_chunk(
                table_chunk,
                annual_basis_chunks=(invalid_context,),
            )
            self.assertEqual(invalid_table.runtime_period_basis_evidence, ())

    def test_quarter_column_does_not_borrow_annual_context(self):
        quarter = _chunk("MSN", 2025, "81.621.329")
        quarter.content = quarter.content.replace(
            "2025 Triệu VND", "Quý 4 2025 Triệu VND"
        )
        quarter.content_sha256 = hashlib.sha256(
            quarter.content.encode("utf-8")
        ).hexdigest()
        context = _basis_chunk(
            quarter,
            "## CHO NĂM KẾT THÚC NGÀY 31 THÁNG 12 NĂM 2025",
        )
        tables = parse_eligible_raw_statement_chunk(
            quarter,
            annual_basis_chunks=(context,),
        )
        # Parsing can still expose the raw coordinate, but its quarter label
        # cannot be promoted to an annual period by document-level context.
        self.assertTrue(tables)
        from ai_knowledge.application.table_candidates import (
            _has_verified_runtime_annual_basis,
        )

        target = next(
            cell for cell in tables[0].cells
            if cell.role == CellRole.DATA and cell.period == "2025-12-31"
        )
        self.assertFalse(_has_verified_runtime_annual_basis(tables[0], target))
        _, required, _ = _path_match_score(
            target.column_path,
            (QueryConstraint("period_kind", "annual", required=True),),
            source_annual_basis=_has_verified_runtime_annual_basis(tables[0], target),
        )
        self.assertFalse(required)

    def test_roman_quarter_and_ytd_headers_do_not_match_annual(self):
        for label in ("Quý IV 2025", "Lũy kế 2025"):
            with self.subTest(label=label):
                table_chunk = _chunk("MSN", 2025, "81.621.329")
                table_chunk.content = table_chunk.content.replace(
                    "2025 Triệu VND", f"{label} Triệu VND"
                )
                table_chunk.content_sha256 = hashlib.sha256(
                    table_chunk.content.encode("utf-8")
                ).hexdigest()
                context = _basis_chunk(
                    table_chunk,
                    "## CHO NĂM KẾT THÚC NGÀY 31 THÁNG 12 NĂM 2025",
                )
                parsed = parse_eligible_raw_statement_chunk(
                    table_chunk,
                    annual_basis_chunks=(context,),
                )
                self.assertTrue(parsed)
                target = next(
                    cell for cell in parsed[0].cells
                    if cell.role == CellRole.DATA and cell.period == "2025-12-31"
                )
                self.assertFalse(
                    _has_verified_runtime_annual_basis(parsed[0], target)
                )

    def test_rejects_missing_unit_wrong_period_multpage_and_existing_contract(self):
        self.assertEqual(
            parse_eligible_raw_statement_chunk(
                _chunk("MSN", 2025, "81.621.329", unit="")
            ),
            (),
        )
        self.assertEqual(
            parse_eligible_raw_statement_chunk(
                _chunk("MSN", 2025, "81.621.329", document_year=2024)
            ),
            (),
        )
        self.assertEqual(
            parse_eligible_raw_statement_chunk(
                _chunk("MSN", 2025, "81.621.329", page_end=18)
            ),
            (),
        )
        self.assertEqual(
            parse_eligible_raw_statement_chunk(
                _chunk(
                    "MSN", 2025, "81.621.329",
                    metadata={"page": 17, "typed_table_contract_v2": {"searchable": False}},
                )
            ),
            (),
        )
        self.assertEqual(
            parse_eligible_raw_statement_chunk(
                _chunk(
                    "MSN", 2025, "81.621.329",
                    metadata={"page": 17, "table_contract": {"raw_markdown": ""}},
                )
            ),
            (),
        )
        mutated = _chunk("MSN", 2025, "81.621.329")
        mutated.content += "\nchanged"
        self.assertEqual(parse_eligible_raw_statement_chunk(mutated), ())


class RuntimeStatementTableRepositoryTests(TestCase):
    def _create_chunk(
        self,
        ticker: str,
        period: date,
        content: str,
        *,
        tenant: str = "public",
        corpus: str = "runtime-statement-test",
        metadata: dict | None = None,
        answer_acceptance: str = AcceptanceStatus.ACCEPTED,
        chunk_id: str | None = None,
    ):
        document = KnowledgeDocument.objects.using("default").create(
            tenant_key=tenant,
            corpus_id=corpus,
            ticker=ticker,
            period_end=period,
            report_type="annual_audited_financial_statement",
            consolidated=True,
        )
        version_id = f"public-pdf-sha256-{ticker}-{period.year}-" + str(document.pk)[:8]
        version = KnowledgeDocumentVersion.objects.using("default").create(
            document=document,
            version_id=version_id,
            source_sha256=hashlib.sha256(version_id.encode()).hexdigest(),
            content_sha256=hashlib.sha256(content.encode("utf-8")).hexdigest(),
            source_uri=f"https://example.invalid/{version_id}.pdf",
            source_file=f"{ticker}_{period.year}.pdf",
            source_metadata={"official_published_at": f"{period.year}-03-31T00:00:00Z"},
            page_count=1,
            parser_version="test-parser",
            normalizer_version="test-normalizer",
            chunker_version="test-chunker",
            lifecycle=KnowledgeDocumentVersion.Lifecycle.PUBLISHED,
            mechanical_acceptance=AcceptanceStatus.ACCEPTED,
            retrieval_acceptance=AcceptanceStatus.ACCEPTED,
            answer_acceptance=answer_acceptance,
            is_active=True,
        )
        return KnowledgeChunk.objects.using("default").create(
            chunk_id=chunk_id or hashlib.sha256(f"{version_id}:17".encode()).hexdigest(),
            version=version,
            ordinal=0,
            page_start=17,
            page_end=17,
            section_path="Income statement",
            section_type="income_statement",
            language="vi",
            content=content,
            content_sha256=hashlib.sha256(content.encode("utf-8")).hexdigest(),
            metadata=metadata or {"page": 17},
            searchable=True,
        )

    def test_feature_is_default_off_and_enabled_path_uses_eligibility_gates(self):
        content = _statement_markdown("MSN", 2025, "81.621.329")
        self._create_chunk("MSN", date(2025, 12, 31), content)
        self._create_chunk(
            "MSN", date(2025, 12, 31), content,
            tenant="private-tenant",
            chunk_id=hashlib.sha256(b"private-msn").hexdigest(),
        )
        filters = RetrievalFilter(
            tenant_key="public",
            corpus_id="runtime-statement-test",
            ticker="MSN",
            period_end=date(2025, 12, 31),
            answer_eligible_only=True,
            section_types=("income_statement",),
        )
        self.assertFalse(
            DjangoKnowledgeSearchRepository(database_alias="default")
            .allow_runtime_raw_statement_tables
        )
        self.assertEqual(
            DjangoKnowledgeSearchRepository(database_alias="default").iter_typed_tables(
                filters,
                table_families=("income_statement",),
            ),
            (),
        )
        tables = DjangoKnowledgeSearchRepository(
            database_alias="default",
            allow_runtime_raw_statement_tables=True,
        ).iter_typed_tables(filters, table_families=("income_statement",))
        self.assertEqual(len(tables), 1)
        self.assertEqual(tables[0].ticker, "MSN")

        filters_after_cutoff = RetrievalFilter(
            **{
                **filters.__dict__,
                "knowledge_as_of": date(2025, 2, 1),
            }
        )
        self.assertEqual(
            DjangoKnowledgeSearchRepository(
                database_alias="default",
                allow_runtime_raw_statement_tables=True,
            ).iter_typed_tables(
                filters_after_cutoff,
                table_families=("income_statement",),
            ),
            (),
        )

    def test_same_version_front_matter_context_is_attached_to_ephemeral_table(self):
        content = _statement_markdown("MSN", 2025, "81.621.329")
        statement = self._create_chunk("MSN", date(2025, 12, 31), content)
        context_content = (
            "## BÁO CÁO TÀI CHÍNH HỢP NHẤT\n"
            "## CHO NĂM KẾT THÚC NGÀY 31 THÁNG 12 NĂM 2025"
        )
        KnowledgeChunk.objects.using("default").create(
            chunk_id=hashlib.sha256(b"annual-context-msn-2025").hexdigest(),
            version=statement.version,
            ordinal=1,
            page_start=3,
            page_end=3,
            section_path="Cover",
            section_type="document_page",
            language="vi",
            content=context_content,
            content_sha256=hashlib.sha256(
                context_content.encode("utf-8")
            ).hexdigest(),
            metadata={"page": 3},
            searchable=True,
        )
        filters = RetrievalFilter(
            tenant_key="public",
            corpus_id="runtime-statement-test",
            ticker="MSN",
            period_end=date(2025, 12, 31),
            answer_eligible_only=True,
            section_types=("income_statement",),
        )
        tables = DjangoKnowledgeSearchRepository(
            database_alias="default",
            allow_runtime_raw_statement_tables=True,
        ).iter_typed_tables(filters, table_families=("income_statement",))
        self.assertEqual(len(tables), 1)
        evidence, = tables[0].runtime_period_basis_evidence
        self.assertEqual(evidence["document_version_id"], statement.version.version_id)
        self.assertEqual(evidence["source_sha256"], statement.version.source_sha256)
        self.assertEqual(evidence["page"], 3)

    def test_unparseable_latest_source_does_not_fall_back_to_older_typed_table(self):
        old_content = _statement_markdown("MSN", 2024, "70.000")
        old_chunk = self._create_chunk(
            "MSN",
            date(2024, 12, 31),
            old_content,
            metadata={"page": 17},
        )
        old_table, = parse_eligible_raw_statement_chunk(old_chunk)
        old_chunk.metadata = {
            "page": 17,
            "typed_table_contract_v2": old_table.as_dict(),
        }
        old_chunk.save(update_fields=("metadata",))
        latest_content = _statement_markdown("MSN", 2025, "81.621.329", unit="")
        self._create_chunk("MSN", date(2025, 12, 31), latest_content)
        filters = RetrievalFilter(
            tenant_key="public",
            corpus_id="runtime-statement-test",
            ticker="MSN",
            latest_period_only=True,
            answer_eligible_only=True,
            section_types=("income_statement",),
        )

        tables = DjangoKnowledgeSearchRepository(
            database_alias="default",
            allow_runtime_raw_statement_tables=True,
        ).iter_typed_tables(filters, table_families=("income_statement",))

        self.assertEqual(tables, ())

    def test_rejected_or_inactive_source_stays_ineligible(self):
        content = _statement_markdown("MSN", 2025, "81.621.329")
        chunk = self._create_chunk("MSN", date(2025, 12, 31), content)
        filters = RetrievalFilter(
            tenant_key="public",
            corpus_id="runtime-statement-test",
            ticker="MSN",
            period_end=date(2025, 12, 31),
            answer_eligible_only=True,
            section_types=("income_statement",),
        )
        repository = DjangoKnowledgeSearchRepository(
            database_alias="default",
            allow_runtime_raw_statement_tables=True,
        )
        self.assertEqual(
            len(repository.iter_typed_tables(filters, table_families=("income_statement",))),
            1,
        )
        KnowledgeDocumentVersion.objects.using("default").filter(
            pk=chunk.version_id,
        ).update(retrieval_acceptance=AcceptanceStatus.REJECTED)
        self.assertEqual(
            repository.iter_typed_tables(filters, table_families=("income_statement",)),
            (),
        )
        KnowledgeDocumentVersion.objects.using("default").filter(
            pk=chunk.version_id,
        ).update(
            retrieval_acceptance=AcceptanceStatus.ACCEPTED,
            lifecycle=KnowledgeDocumentVersion.Lifecycle.STAGED,
            is_active=False,
        )
        self.assertEqual(
            repository.iter_typed_tables(filters, table_families=("income_statement",)),
            (),
        )
