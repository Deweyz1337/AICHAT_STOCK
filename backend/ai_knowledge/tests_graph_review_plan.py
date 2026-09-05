from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command
from django.test import TestCase

from ai_knowledge.models import (
    AcceptanceStatus,
    GraphCompletenessStatus,
    GraphEntityType,
    GraphPredicate,
    GraphReviewStatus,
    KnowledgeChunk,
    KnowledgeDocument,
    KnowledgeDocumentVersion,
    KnowledgeEntity,
    KnowledgeEntityReviewDecision,
    KnowledgeGraphSourceGateDecision,
    KnowledgeRelationCandidate,
    KnowledgeRelationReviewDecision,
    KnowledgeRelationSetCoverage,
    KnowledgeRelationSetReviewDecision,
)


class GraphReviewPlanCommandTests(TestCase):
    databases = {"default"}

    def setUp(self):
        self._temp_dir = TemporaryDirectory()
        self.addCleanup(self._temp_dir.cleanup)
        document = KnowledgeDocument.objects.create(
            tenant_key="public",
            corpus_id="review-plan-corpus",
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
            page_count=4,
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
            corpus_id="review-plan-corpus",
            entity_type=GraphEntityType.ISSUER,
            canonical_name="Công ty Cổ phần FPT",
            authority_kind="document_metadata_tax_code",
            authority_ref="tax_code:0101248141",
        )
        self.person = KnowledgeEntity.objects.create(
            tenant_key="public",
            corpus_id="review-plan-corpus",
            entity_type=GraphEntityType.PERSON,
            canonical_name="Ông Trương Gia Bình",
            authority_kind="derived_document_name",
            authority_ref="derived:person:truong-gia-binh",
        )
        self.candidate = KnowledgeRelationCandidate.objects.create(
            tenant_key="public",
            corpus_id="review-plan-corpus",
            subject=self.subject,
            predicate=GraphPredicate.HAS_BOARD_MEMBER,
            object=self.person,
            source_version=self.version,
            source_chunk=self.chunk,
            reporting_period_end=date(2025, 12, 31),
            attributes={"role": "Chủ tịch"},
            extraction_method="test",
            extraction_version="test/v1",
            confidence=Decimal("0.9500"),
        )
        self.coverage = KnowledgeRelationSetCoverage.objects.create(
            tenant_key="public",
            corpus_id="review-plan-corpus",
            subject=self.subject,
            predicate=GraphPredicate.HAS_BOARD_MEMBER,
            reporting_period_end=date(2025, 12, 31),
            extracted_cardinality=1,
            completeness_status=GraphCompletenessStatus.PARTIAL,
        )
        self.plan_path = Path(self._temp_dir.name) / "review-plan.json"
        self.artifact_dir = Path(self._temp_dir.name) / "artifacts"
        self.plan_path.write_text(
            json.dumps(
                {
                    "schema": "ai-knowledge-graph-review-plan/v1",
                    "plan_id": "review-plan-test-v1",
                    "tenant_key": "public",
                    "corpus_id": "review-plan-corpus",
                    "reviewer_id": "reviewer-test",
                    "identity_reason": "Verified document-scoped identity",
                    "rights_policy": "approved-test",
                    "rights_scope": "local-development-only",
                    "rights_reason": "Approved for local development only",
                    "sources": [
                        {
                            "version_id": self.version.version_id,
                            "official_url": "https://example.com/FPT.pdf",
                            "official_known_as_of": "2026-03-19T23:59:59+07:00",
                            "temporal_reason": "Verified official publication date",
                            "relation_sets": [
                                {
                                    "predicate": GraphPredicate.HAS_BOARD_MEMBER,
                                    "reporting_period_end": "2025-12-31",
                                    "chunk_id": self.chunk.chunk_id,
                                    "expected_cardinality": 1,
                                    "relation_reason": "Verified exact table row",
                                    "completeness_reason": "Verified closed table cardinality",
                                }
                            ],
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )

    def _command(self, *, apply=False):
        output = StringIO()
        options = {
            "plan": self.plan_path,
            "artifact_dir": self.artifact_dir,
            "stdout": output,
        }
        if apply:
            options["apply"] = True
        call_command("apply_graph_review_plan", **options)
        return json.loads(output.getvalue())

    def test_dry_run_materializes_exact_artifacts_without_database_changes(self):
        result = self._command()
        self.assertEqual(result["mode"], "dry-run")
        self.assertEqual(result["resolved"]["gate_decisions"], 6)
        self.assertEqual(len(list(self.artifact_dir.glob("*.json"))), 6)
        self.assertFalse(KnowledgeEntityReviewDecision.objects.exists())
        self.assertFalse(KnowledgeGraphSourceGateDecision.objects.exists())
        self.assertFalse(KnowledgeRelationReviewDecision.objects.exists())
        self.assertFalse(KnowledgeRelationSetReviewDecision.objects.exists())

    def test_apply_reviews_every_gate_and_is_idempotent_for_same_artifacts(self):
        first = self._command(apply=True)
        self.assertEqual(first["applied"], 6)
        self.assertEqual(first["skipped_existing"], 0)
        self.subject.refresh_from_db()
        self.person.refresh_from_db()
        self.candidate.refresh_from_db()
        self.coverage.refresh_from_db()
        self.assertEqual(self.subject.review_status, GraphReviewStatus.ACCEPTED)
        self.assertEqual(self.person.review_status, GraphReviewStatus.ACCEPTED)
        self.assertTrue(self.candidate.graph_eligible)
        self.assertEqual(self.candidate.ineligibility_code, "")
        self.assertEqual(self.coverage.completeness_status, GraphCompletenessStatus.COMPLETE)

        second = self._command(apply=True)
        self.assertEqual(second["applied"], 0)
        self.assertEqual(second["skipped_existing"], 6)
        self.assertEqual(KnowledgeEntityReviewDecision.objects.count(), 2)
        self.assertEqual(KnowledgeGraphSourceGateDecision.objects.count(), 2)
        self.assertEqual(KnowledgeRelationReviewDecision.objects.count(), 1)
        self.assertEqual(KnowledgeRelationSetReviewDecision.objects.count(), 1)
