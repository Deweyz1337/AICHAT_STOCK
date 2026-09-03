from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, transaction
from django.test import TestCase

from ai_knowledge.models import (
    AcceptanceStatus,
    GraphCompletenessStatus,
    GraphEntityType,
    GraphPredicate,
    GraphReviewStatus,
    GraphSourceGate,
    KnowledgeChunk,
    KnowledgeDocument,
    KnowledgeDocumentVersion,
    KnowledgeEntity,
    KnowledgeGraphSourceGateDecision,
    KnowledgeRelationCandidate,
    KnowledgeRelationSetCoverage,
    KnowledgeRelationSetReviewDecision,
)


class GraphDataGateWorkflowTests(TestCase):
    databases = {"default"}

    def setUp(self):
        self._temp_dir = TemporaryDirectory()
        self.addCleanup(self._temp_dir.cleanup)
        document = KnowledgeDocument.objects.create(
            tenant_key="public",
            corpus_id="gate-test-corpus",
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
            content="Hội đồng quản trị | Trương Gia Bình | Chủ tịch",
            content_sha256="5" * 64,
            searchable=True,
        )
        self.subject = KnowledgeEntity.objects.create(
            tenant_key="public",
            corpus_id="gate-test-corpus",
            entity_type=GraphEntityType.ISSUER,
            canonical_name="FPT",
            authority_kind="reviewed_registry",
            authority_ref="tax:0101248141",
            review_status=GraphReviewStatus.ACCEPTED,
            graph_eligible=True,
        )
        self.object = KnowledgeEntity.objects.create(
            tenant_key="public",
            corpus_id="gate-test-corpus",
            entity_type=GraphEntityType.PERSON,
            canonical_name="Trương Gia Bình",
            authority_kind="reviewed_identity",
            authority_ref="person:truong-gia-binh",
            review_status=GraphReviewStatus.ACCEPTED,
            graph_eligible=True,
        )
        self.candidate = KnowledgeRelationCandidate.objects.create(
            tenant_key="public",
            corpus_id="gate-test-corpus",
            subject=self.subject,
            predicate=GraphPredicate.HAS_BOARD_MEMBER,
            object=self.object,
            source_version=self.version,
            source_chunk=self.chunk,
            reporting_period_end=date(2025, 12, 31),
            extraction_method="test",
            extraction_version="test/v1",
            confidence=Decimal("0.9500"),
            review_status=GraphReviewStatus.ACCEPTED,
            graph_eligible=False,
            ineligibility_code="temporal_gate_pending",
        )
        self.coverage = KnowledgeRelationSetCoverage.objects.create(
            tenant_key="public",
            corpus_id="gate-test-corpus",
            subject=self.subject,
            predicate=GraphPredicate.HAS_BOARD_MEMBER,
            reporting_period_end=date(2025, 12, 31),
            extracted_cardinality=1,
            completeness_status=GraphCompletenessStatus.PARTIAL,
        )

    def _artifact(self, *, gate, target_id, reason, **extra):
        payload = {
            "schema": "ai-knowledge-graph-gate-review/v1",
            "gate": gate,
            "target_id": target_id,
            "decision": "accepted",
            "passed": True,
            "reviewer_id": "reviewer-1",
            "reason": reason,
            "evidence_artifacts": ["verified-source.pdf"],
            **extra,
        }
        path = Path(self._temp_dir.name) / f"{gate}.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def test_temporal_then_rights_reviews_make_candidate_eligible(self):
        call_command(
            "review_graph_source_gate",
            self.version.version_id,
            GraphSourceGate.TEMPORAL,
            GraphReviewStatus.ACCEPTED,
            reviewer="reviewer-1",
            reason_code="official_publication_date",
            reason="Verified official publication date",
            artifact=self._artifact(
                gate="temporal",
                target_id=self.version.version_id,
                reason="Verified official publication date",
                official_known_as_of="2026-03-31T08:00:00+07:00",
            ),
            stdout=StringIO(),
        )
        self.candidate.refresh_from_db()
        self.assertFalse(self.candidate.graph_eligible)
        self.assertEqual(self.candidate.ineligibility_code, "rights_gate_pending")

        call_command(
            "review_graph_source_gate",
            self.version.version_id,
            GraphSourceGate.RIGHTS,
            GraphReviewStatus.ACCEPTED,
            reviewer="reviewer-1",
            reason_code="rights_approved",
            reason="Approved for authenticated use",
            artifact=self._artifact(
                gate="rights",
                target_id=self.version.version_id,
                reason="Approved for authenticated use",
                access_policy_key="authenticated-financial-report",
            ),
            stdout=StringIO(),
        )
        self.candidate.refresh_from_db()
        self.assertTrue(self.candidate.graph_eligible)
        self.assertEqual(self.candidate.ineligibility_code, "")
        self.assertEqual(
            KnowledgeGraphSourceGateDecision.objects.filter(version=self.version).count(),
            2,
        )

    def test_temporal_acceptance_requires_official_timestamp(self):
        with self.assertRaisesMessage(CommandError, "official_known_as_of_required"):
            call_command(
                "review_graph_source_gate",
                self.version.version_id,
                GraphSourceGate.TEMPORAL,
                GraphReviewStatus.ACCEPTED,
                reviewer="reviewer-1",
                reason_code="official_publication_date",
                reason="Verified official publication date",
                artifact=self._artifact(
                    gate="temporal",
                    target_id=self.version.version_id,
                    reason="Verified official publication date",
                ),
                stdout=StringIO(),
            )
        self.assertFalse(KnowledgeGraphSourceGateDecision.objects.exists())

    def test_database_rejects_accepted_source_gate_without_required_context(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            KnowledgeGraphSourceGateDecision.objects.create(
                version=self.version,
                gate=GraphSourceGate.RIGHTS,
                decision=GraphReviewStatus.ACCEPTED,
                access_policy_key="rights-pending",
                reviewer_id="reviewer-1",
                reason_code="invalid",
                reason="Invalid test decision",
                artifact_path="invalid.json",
                artifact_sha256="a" * 64,
            )

    def test_database_rejects_accepted_completeness_without_expected_count(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            KnowledgeRelationSetReviewDecision.objects.create(
                coverage=self.coverage,
                decision=GraphReviewStatus.ACCEPTED,
                expected_cardinality=None,
                reviewer_id="reviewer-1",
                reason_code="invalid",
                reason="Invalid test decision",
                artifact_path="invalid.json",
                artifact_sha256="b" * 64,
            )

    def test_completeness_review_rejects_cardinality_mismatch(self):
        with self.assertRaisesMessage(CommandError, "cardinality_mismatch"):
            call_command(
                "review_graph_coverage",
                str(self.coverage.id),
                GraphReviewStatus.ACCEPTED,
                reviewer="reviewer-1",
                reason_code="roster_verified",
                reason="Verified complete roster",
                artifact=self._artifact(
                    gate="completeness",
                    target_id=str(self.coverage.id),
                    reason="Verified complete roster",
                    expected_cardinality=2,
                ),
                stdout=StringIO(),
            )
        self.coverage.refresh_from_db()
        self.assertEqual(self.coverage.completeness_status, GraphCompletenessStatus.PARTIAL)

    def test_completeness_review_is_append_only_and_marks_exact_set_complete(self):
        call_command(
            "review_graph_coverage",
            str(self.coverage.id),
            GraphReviewStatus.ACCEPTED,
            reviewer="reviewer-1",
            reason_code="roster_verified",
            reason="Verified complete roster",
            artifact=self._artifact(
                gate="completeness",
                target_id=str(self.coverage.id),
                reason="Verified complete roster",
                expected_cardinality=1,
            ),
            stdout=StringIO(),
        )
        self.coverage.refresh_from_db()
        self.assertEqual(self.coverage.completeness_status, GraphCompletenessStatus.COMPLETE)
        self.assertEqual(self.coverage.review_status, GraphReviewStatus.ACCEPTED)
        self.assertEqual(self.coverage.expected_cardinality, 1)
        self.assertEqual(
            KnowledgeRelationSetReviewDecision.objects.filter(coverage=self.coverage).count(),
            1,
        )
