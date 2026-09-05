from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from io import StringIO
import json
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from jsonschema import Draft202012Validator, FormatChecker

from ai_knowledge.models import (
    AcceptanceStatus,
    GraphCompletenessStatus,
    GraphEntityType,
    GraphPredicate,
    GraphReleaseStatus,
    GraphReviewStatus,
    KnowledgeChunk,
    KnowledgeDocument,
    KnowledgeDocumentVersion,
    KnowledgeEntity,
    KnowledgeGraphRelease,
    KnowledgeRelation,
    KnowledgeRelationCandidate,
    KnowledgeRelationEvidence,
    KnowledgeRelationSetCoverage,
)


class GraphReleaseCommandTests(TestCase):
    databases = {"default"}

    def setUp(self):
        document = KnowledgeDocument.objects.create(
            tenant_key="public",
            corpus_id="release-test-corpus",
            ticker="FPT",
            period_end=date(2025, 12, 31),
            report_type="annual_audited_financial_statement",
            consolidated=True,
        )
        self.version = KnowledgeDocumentVersion.objects.create(
            document=document,
            version_id="sha256:" + "1" * 64,
            source_sha256="2" * 64,
            content_sha256="3" * 64,
            source_uri="urn:sha256:" + "2" * 64,
            source_file="FPT.pdf",
            source_metadata={},
            page_count=1,
            parser_version="test",
            normalizer_version="test",
            chunker_version="test",
            lifecycle="published",
            mechanical_acceptance=AcceptanceStatus.ACCEPTED,
            retrieval_acceptance=AcceptanceStatus.ACCEPTED,
            answer_acceptance=AcceptanceStatus.ACCEPTED,
            is_active=True,
        )
        self.chunk = KnowledgeChunk.objects.create(
            chunk_id="4" * 64,
            version=self.version,
            ordinal=0,
            page_start=4,
            page_end=4,
            content="Hội đồng quản trị | Ông Trương Gia Bình | Chủ tịch",
            content_sha256="5" * 64,
            searchable=True,
        )
        self.subject = KnowledgeEntity.objects.create(
            tenant_key="public",
            corpus_id="release-test-corpus",
            entity_type=GraphEntityType.ISSUER,
            canonical_name="Công ty Cổ phần FPT",
            authority_kind="reviewed_registry",
            authority_ref="tax:0101248141",
            review_status=GraphReviewStatus.ACCEPTED,
            graph_eligible=True,
            metadata={"ticker": "FPT"},
        )
        self.person = KnowledgeEntity.objects.create(
            tenant_key="public",
            corpus_id="release-test-corpus",
            entity_type=GraphEntityType.PERSON,
            canonical_name="Ông Trương Gia Bình",
            authority_kind="reviewed_identity",
            authority_ref="person:truong-gia-binh",
            review_status=GraphReviewStatus.ACCEPTED,
            graph_eligible=True,
        )
        self.candidate = KnowledgeRelationCandidate.objects.create(
            tenant_key="public",
            corpus_id="release-test-corpus",
            subject=self.subject,
            predicate=GraphPredicate.HAS_BOARD_MEMBER,
            object=self.person,
            source_version=self.version,
            source_chunk=self.chunk,
            reporting_period_end=date(2025, 12, 31),
            known_as_of=datetime(2026, 3, 19, tzinfo=timezone.utc),
            attributes={"role": "Chủ tịch"},
            extraction_method="test",
            extraction_version="test/v1",
            confidence=Decimal("0.9500"),
            review_status=GraphReviewStatus.ACCEPTED,
            graph_eligible=True,
            access_policy_key="approved-test",
        )
        self.coverage = KnowledgeRelationSetCoverage.objects.create(
            tenant_key="public",
            corpus_id="release-test-corpus",
            subject=self.subject,
            predicate=GraphPredicate.HAS_BOARD_MEMBER,
            reporting_period_end=date(2025, 12, 31),
            expected_cardinality=1,
            extracted_cardinality=1,
            completeness_status=GraphCompletenessStatus.COMPLETE,
            review_status=GraphReviewStatus.ACCEPTED,
        )

    def _command(self, *, activate=False):
        options = {
            "release_id": "r3-release-test-v1",
            "corpus_id": "release-test-corpus",
            "ticker": ["FPT"],
            "period": ["2025-12-31"],
            "stdout": StringIO(),
        }
        if activate:
            options["activate"] = True
        call_command("publish_graph_release", **options)
        return options["stdout"].getvalue()

    def test_dry_run_builds_manifest_without_writing_release(self):
        output = self._command()
        self.assertIn('"status": "staged"', output)
        self.assertIn(str(self.candidate.id), output)
        self.assertIn(str(self.coverage.id), output)
        self.assertFalse(KnowledgeGraphRelease.objects.exists())

        payload = json.loads(output)["manifest"]
        schema_path = (
            Path(__file__).resolve().parents[2]
            / "contracts"
            / "ai_knowledge"
            / "v1"
            / "graph_release_manifest.schema.json"
        )
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        Draft202012Validator(
            schema,
            format_checker=FormatChecker(),
        ).validate(payload)

    def test_activate_creates_atomic_evidence_bound_release(self):
        output = self._command(activate=True)
        release = KnowledgeGraphRelease.objects.get(release_id="r3-release-test-v1")
        self.assertEqual(release.status, GraphReleaseStatus.ACTIVE)
        self.assertEqual(release.relation_count, 1)
        self.assertEqual(release.evidence_count, 1)
        self.assertEqual(KnowledgeRelation.objects.filter(release=release).count(), 1)
        self.assertEqual(KnowledgeRelationEvidence.objects.filter(relation__release=release).count(), 1)
        self.assertIn('"activated": true', output)

    def test_incomplete_set_is_rejected(self):
        self.coverage.completeness_status = GraphCompletenessStatus.PARTIAL
        self.coverage.review_status = GraphReviewStatus.PENDING
        self.coverage.expected_cardinality = None
        self.coverage.save(
            update_fields=["completeness_status", "review_status", "expected_cardinality"]
        )
        with self.assertRaisesMessage(CommandError, "complete reviewed coverage is missing"):
            self._command(activate=True)
        self.assertFalse(KnowledgeGraphRelease.objects.exists())

    def test_existing_active_release_blocks_second_release(self):
        self._command(activate=True)
        with self.assertRaisesMessage(CommandError, "active graph release already exists"):
            call_command(
                "publish_graph_release",
                release_id="r3-release-test-v2",
                corpus_id="release-test-corpus",
                ticker=["FPT"],
                period=["2025-12-31"],
                activate=True,
                stdout=StringIO(),
            )
