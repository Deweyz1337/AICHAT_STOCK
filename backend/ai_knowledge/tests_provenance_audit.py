from __future__ import annotations

import json
from datetime import date
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from ai_knowledge.models import KnowledgeChunk, KnowledgeDocument, KnowledgeDocumentVersion


class KnowledgeProvenanceAuditCommandTests(TestCase):
    def _version(self):
        document = KnowledgeDocument.objects.create(
            tenant_key="public",
            corpus_id="audit-corpus",
            ticker="FPT",
            period_end=date(2025, 12, 31),
            report_type="annual_report",
            consolidated=True,
        )
        return KnowledgeDocumentVersion.objects.create(
            document=document,
            version_id="sha256:" + "a" * 64,
            source_sha256="a" * 64,
            content_sha256="b" * 64,
            source_uri="file:///FPT_2025.pdf",
            source_file="FPT_2025.pdf",
            page_count=120,
            parser_version="parser/v1",
            normalizer_version="normalizer/v1",
            chunker_version="chunker/v1",
            lifecycle=KnowledgeDocumentVersion.Lifecycle.PUBLISHED,
            is_active=True,
        )

    def test_complete_published_provenance_passes(self):
        version = self._version()
        KnowledgeChunk.objects.create(
            chunk_id="c" * 64,
            version=version,
            ordinal=1,
            page_start=10,
            page_end=10,
            section_type="financial_note_table",
            content="table",
            content_sha256="d" * 64,
            metadata={"typed_table_contract_v2": {"source_locator": "sha256:a:page:10"}},
            searchable=True,
        )
        stdout = StringIO()
        call_command(
            "audit_knowledge_provenance",
            corpus="audit-corpus",
            fail_on_missing=True,
            stdout=stdout,
        )
        report = json.loads(stdout.getvalue())
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["failure_count"], 0)

    def test_missing_page_and_typed_contract_fail_closed(self):
        version = self._version()
        KnowledgeChunk.objects.create(
            chunk_id="e" * 64,
            version=version,
            ordinal=1,
            section_type="financial_note_table",
            content="table",
            content_sha256="f" * 64,
            metadata={},
            searchable=True,
        )
        with self.assertRaises(CommandError) as caught:
            call_command(
                "audit_knowledge_provenance",
                corpus="audit-corpus",
                fail_on_missing=True,
            )
        report = json.loads(str(caught.exception))
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["issue_counts"]["chunk_page_missing"], 1)
        self.assertEqual(report["issue_counts"]["typed_table_contract_missing"], 1)
