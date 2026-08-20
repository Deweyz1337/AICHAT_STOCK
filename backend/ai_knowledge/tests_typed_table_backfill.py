import json
import tempfile
from datetime import date
from pathlib import Path

from django.core.management import call_command
from django.test import TestCase

from ai_knowledge.models import (
    AcceptanceStatus,
    KnowledgeChunk,
    KnowledgeDocument,
    KnowledgeDocumentVersion,
)


class TypedTableBackfillTests(TestCase):
    def test_backfill_infers_vnd_from_document_evidence(self):
        chunk = self._chunk()
        metadata = dict(chunk.metadata)
        contract = dict(metadata["table_contract"])
        contract["unit"] = ""
        contract["unit_source"] = "unknown"
        metadata["table_contract"] = contract
        chunk.metadata = metadata
        chunk.save(update_fields=["metadata"])
        KnowledgeChunk.objects.create(
            chunk_id="p" * 64,
            version=chunk.version,
            ordinal=0,
            page_start=1,
            page_end=1,
            section_path="Statement of financial position",
            section_type="balance_sheet",
            content=(
                "| Item | CLOSING BALANCE VND | OPENING BALANCE VND |\n"
                "|---|---:|---:|\n"
            ),
            content_sha256="e" * 64,
            metadata={},
        )

        call_command(
            "materialize_typed_tables_v2",
            tenant_key="public",
            corpus_id="typed-backfill-test",
        )

        chunk.refresh_from_db()
        typed = chunk.metadata["typed_table_contract_v2"]
        self.assertTrue(typed["searchable"])
        self.assertEqual(typed["unit"], "VND")
        self.assertEqual(typed["unit_source"], "document")

    def test_backfill_preserves_content_and_materializes_v2_metadata(self):
        chunk = self._chunk()
        original_content_hash = chunk.content_sha256

        call_command(
            "materialize_typed_tables_v2",
            tenant_key="public",
            corpus_id="typed-backfill-test",
        )

        chunk.refresh_from_db()
        contract = chunk.metadata["typed_table_contract_v2"]
        self.assertEqual(contract["schema_version"], "typed-financial-table/v2")
        self.assertEqual(
            contract["parser_version"],
            "canonical-financial-table-parser/v2",
        )
        self.assertEqual(chunk.content_sha256, original_content_hash)
        self.assertEqual(chunk.content, "unchanged retrieval content")

    def test_dry_run_exports_contract_but_does_not_mutate_database(self):
        chunk = self._chunk()
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "typed_tables.jsonl"

            call_command(
                "materialize_typed_tables_v2",
                tenant_key="public",
                corpus_id="typed-backfill-test",
                dry_run=True,
                export_jsonl=str(output),
            )

            chunk.refresh_from_db()
            self.assertNotIn("typed_table_contract_v2", chunk.metadata)
            rows = [
                json.loads(line)
                for line in output.read_text("utf-8").splitlines()
            ]
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["ticker"], "ANV")

    def test_invalid_grid_is_materialized_as_unresolved_not_failed(self):
        chunk = self._chunk()
        metadata = dict(chunk.metadata)
        contract = dict(metadata["table_contract"])
        contract["raw_markdown"] = "| malformed | table |\n| no separator | 1 |"
        metadata["table_contract"] = contract
        chunk.metadata = metadata
        chunk.save(update_fields=["metadata"])

        call_command(
            "materialize_typed_tables_v2",
            tenant_key="public",
            corpus_id="typed-backfill-test",
        )

        chunk.refresh_from_db()
        typed = chunk.metadata["typed_table_contract_v2"]
        self.assertFalse(typed["searchable"])
        self.assertTrue(
            typed["validation_issues"][0].startswith(
                "unresolved_structure:"
            )
        )

    def _chunk(self) -> KnowledgeChunk:
        document = KnowledgeDocument.objects.create(
            tenant_key="public",
            corpus_id="typed-backfill-test",
            ticker="ANV",
            period_end=date(2026, 3, 31),
            report_type="quarterly_financial_statement",
            consolidated=True,
        )
        version = KnowledgeDocumentVersion.objects.create(
            document=document,
            version_id="sha256:" + "a" * 64,
            source_sha256="a" * 64,
            content_sha256="b" * 64,
            source_uri="D:/audited/ANV.md",
            source_file="ANV.md",
            page_count=10,
            parser_version="financial-markdown/v1",
            normalizer_version="financial-markdown-normalizer/v1",
            chunker_version="financial-markdown-page-aware/v1",
            lifecycle=KnowledgeDocumentVersion.Lifecycle.STAGED,
            mechanical_acceptance=AcceptanceStatus.ACCEPTED,
            retrieval_acceptance=AcceptanceStatus.ACCEPTED,
            answer_acceptance=AcceptanceStatus.PENDING,
        )
        raw = (
            "| Chỉ tiêu | Giá trị còn lại | Giá trị còn lại |\n"
            "|  | Số đầu kỳ | Số cuối kỳ |\n"
            "|---|---:|---:|\n"
            "| Phương tiện vận tải | 3.000 | 3.200 |\n"
        )
        return KnowledgeChunk.objects.create(
            chunk_id="c" * 64,
            version=version,
            ordinal=1,
            page_start=10,
            page_end=10,
            section_path="Tài sản cố định",
            section_type="financial_note_table",
            content="unchanged retrieval content",
            content_sha256="d" * 64,
            metadata={
                "table_contract": {
                    "table_id": "anv-fixed-assets",
                    "table_group_key": "anv-fixed-assets-group",
                    "page_start": 10,
                    "page_end": 10,
                    "note_number": "12",
                    "note_title": "Tài sản cố định hữu hình",
                    "table_title": "Biến động tài sản cố định",
                    "table_family": "fixed_assets",
                    "reporting_profile": {
                        "industry_family": "enterprise"
                    },
                    "unit": "Triệu VND",
                    "unit_source": "table",
                    "column_labels": [],
                    "row_labels": [],
                    "source_line_start": 100,
                    "source_line_end": 104,
                    "row_count": 1,
                    "column_count": 3,
                    "raw_markdown": raw,
                }
            },
        )
