from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from jsonschema import Draft202012Validator, FormatChecker
from ai_knowledge.application.graph_staging import authority_ref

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
            source_metadata={
                "company_name": "Công ty Cổ phần FPT",
                "tax_code": "0101248141",
            },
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
            authority_kind="document_metadata_tax_code",
            authority_ref="tax_code:0101248141",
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

    def test_all_eligible_builds_one_corpus_release_without_ticker_arguments(self):
        output = StringIO()
        call_command(
            "publish_graph_release",
            release_id="r3-corpus-release-test-v1",
            corpus_id="release-test-corpus",
            all_eligible=True,
            stdout=output,
        )

        payload = json.loads(output.getvalue())["manifest"]
        self.assertEqual(payload["selection"]["tickers"], ["FPT"])
        self.assertEqual(payload["evaluation"]["requested_tickers"], ["FPT"])

    def test_manifest_reports_requested_tickers_that_have_no_eligible_relations(self):
        manifest = {
            "schema": "ai-knowledge-graph-pilot/v1",
            "pilot_id": "release-selection-test",
            "corpus_id": "release-test-corpus",
            "companies": [
                {"ticker": "FPT", "diversification_bucket": "technology"},
                {"ticker": "ACB", "diversification_bucket": "banking"},
            ],
        }
        with TemporaryDirectory() as directory:
            path = Path(directory) / "selection.json"
            path.write_text(json.dumps(manifest), encoding="utf-8")
            output = StringIO()
            call_command(
                "publish_graph_release",
                release_id="r3-manifest-release-test-v1",
                corpus_id="release-test-corpus",
                manifest=path,
                stdout=output,
            )

        payload = json.loads(output.getvalue())["manifest"]
        self.assertEqual(payload["selection"]["tickers"], ["FPT"])
        self.assertEqual(payload["evaluation"]["requested_tickers"], ["ACB", "FPT"])
        self.assertEqual(
            payload["evaluation"]["excluded_tickers_without_eligible_relations"],
            ["ACB"],
        )

    def test_replace_active_is_atomic_from_the_runtime_pointer_perspective(self):
        self._command(activate=True)
        output = StringIO()
        call_command(
            "publish_graph_release",
            release_id="r3-release-test-v2",
            corpus_id="release-test-corpus",
            all_eligible=True,
            activate=True,
            replace_active=True,
            stdout=output,
        )

        old = KnowledgeGraphRelease.objects.get(release_id="r3-release-test-v1")
        new = KnowledgeGraphRelease.objects.get(release_id="r3-release-test-v2")
        self.assertEqual(old.status, GraphReleaseStatus.RETIRED)
        self.assertEqual(new.status, GraphReleaseStatus.ACTIVE)
        self.assertEqual(
            KnowledgeGraphRelease.objects.filter(status=GraphReleaseStatus.ACTIVE).count(),
            1,
        )
        self.assertIn('"activated": true', output.getvalue())

    def test_replace_active_requires_activation(self):
        with self.assertRaisesMessage(CommandError, "--replace-active requires --activate"):
            call_command(
                "publish_graph_release",
                release_id="r3-release-test-v2",
                corpus_id="release-test-corpus",
                all_eligible=True,
                replace_active=True,
                stdout=StringIO(),
            )

    def test_restaging_preserves_reviewed_complete_coverage(self):
        self.person.authority_kind = "derived_document_name"
        self.person.authority_ref = authority_ref("person", self.person.canonical_name)
        self.person.save(update_fields=["authority_kind", "authority_ref"])
        call_command(
            "stage_graph_candidates",
            corpus_id="release-test-corpus",
            ticker="FPT",
            persist=True,
            stdout=StringIO(),
        )

        self.coverage.refresh_from_db()
        self.assertEqual(self.coverage.review_status, GraphReviewStatus.ACCEPTED)
        self.assertEqual(self.coverage.completeness_status, GraphCompletenessStatus.COMPLETE)
        self.assertEqual(self.coverage.expected_cardinality, 1)
        self.assertEqual(KnowledgeRelationCandidate.objects.count(), 1)
        self.assertEqual(KnowledgeRelationCandidate.objects.get().object_id, self.person.id)

    def test_restaging_rejects_same_count_different_identity_and_rolls_back(self):
        self.chunk.content = "Hội đồng quản trị | Ông Bùi Quang Ngọc | Chủ tịch"
        self.chunk.save(update_fields=["content"])
        entity_count = KnowledgeEntity.objects.count()
        with self.assertRaisesMessage(CommandError, "identity membership"):
            call_command(
                "stage_graph_candidates", corpus_id="release-test-corpus",
                ticker="FPT", persist=True, stdout=StringIO(),
            )
        self.assertEqual(KnowledgeEntity.objects.count(), entity_count)
        self.assertEqual(KnowledgeRelationCandidate.objects.count(), 1)
        self.coverage.refresh_from_db()
        self.assertEqual(self.coverage.review_status, GraphReviewStatus.ACCEPTED)
        self.assertEqual(self.coverage.expected_cardinality, 1)

    def test_restaging_does_not_equate_same_name_with_reviewed_identity(self):
        with self.assertRaisesMessage(CommandError, "identity membership"):
            call_command(
                "stage_graph_candidates", corpus_id="release-test-corpus",
                ticker="FPT", persist=True, stdout=StringIO(),
            )
        self.assertEqual(KnowledgeRelationCandidate.objects.count(), 1)

    def test_restaging_fails_when_reviewed_membership_is_missing(self):
        self.candidate.graph_eligible = False
        self.candidate.review_status = GraphReviewStatus.PENDING
        self.candidate.save(update_fields=["graph_eligible", "review_status"])
        with self.assertRaisesMessage(CommandError, "identity membership"):
            call_command(
                "stage_graph_candidates", corpus_id="release-test-corpus",
                ticker="FPT", persist=True, stdout=StringIO(),
            )

    def test_restaging_fails_closed_when_reviewed_cardinality_drifts(self):
        self.chunk.content = """
Hội đồng quản trị | Ông Trương Gia Bình | Chủ tịch
| Ông Bùi Quang Ngọc | Thành viên HĐQT
"""
        self.chunk.save(update_fields=["content"])

        with self.assertRaisesMessage(CommandError, "reviewed coverage drift detected"):
            call_command(
                "stage_graph_candidates",
                corpus_id="release-test-corpus",
                ticker="FPT",
                persist=True,
                stdout=StringIO(),
            )
        self.coverage.refresh_from_db()
        self.assertEqual(self.coverage.review_status, GraphReviewStatus.ACCEPTED)
        self.assertEqual(self.coverage.expected_cardinality, 1)
