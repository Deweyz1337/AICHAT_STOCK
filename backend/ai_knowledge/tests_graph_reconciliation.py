from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

from django.test import TestCase

from ai_knowledge.application.graph_reconciliation import reconcile_graph_source_version
from ai_knowledge.infrastructure.graph_repository import ActiveGraphRepository
from ai_knowledge.models import (
    AcceptanceStatus,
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
    KnowledgeRelationCorrection,
    KnowledgeRelationEvidence,
)


class GraphSourceReconciliationTests(TestCase):
    databases = {"default"}

    def setUp(self):
        document = KnowledgeDocument.objects.create(
            tenant_key="public",
            corpus_id="graph-reconcile",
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
        subject = KnowledgeEntity.objects.create(
            tenant_key="public",
            corpus_id="graph-reconcile",
            entity_type=GraphEntityType.ISSUER,
            canonical_name="FPT",
            authority_kind="reviewed_registry",
            authority_ref="tax:0101248141",
            review_status=GraphReviewStatus.ACCEPTED,
            graph_eligible=True,
        )
        object_entity = KnowledgeEntity.objects.create(
            tenant_key="public",
            corpus_id="graph-reconcile",
            entity_type=GraphEntityType.PERSON,
            canonical_name="Trương Gia Bình",
            authority_kind="reviewed_identity",
            authority_ref="person:truong-gia-binh",
            review_status=GraphReviewStatus.ACCEPTED,
            graph_eligible=True,
        )
        self.candidate = KnowledgeRelationCandidate.objects.create(
            tenant_key="public",
            corpus_id="graph-reconcile",
            subject=subject,
            predicate=GraphPredicate.HAS_BOARD_MEMBER,
            object=object_entity,
            source_version=self.version,
            source_chunk=self.chunk,
            reporting_period_end=date(2025, 12, 31),
            known_as_of=datetime(2026, 3, 31, tzinfo=timezone.utc),
            extraction_method="test",
            extraction_version="test/v1",
            confidence=Decimal("0.9500"),
            review_status=GraphReviewStatus.ACCEPTED,
            graph_eligible=True,
            access_policy_key="approved-test",
        )
        release = KnowledgeGraphRelease.objects.create(
            release_id="graph-reconcile-release",
            tenant_key="public",
            corpus_id="graph-reconcile",
            schema_version="v1",
            extractor_version="v1",
            manifest_sha256="6" * 64,
            manifest={},
            status=GraphReleaseStatus.ACTIVE,
        )
        self.relation = KnowledgeRelation.objects.create(
            release=release,
            source_candidate=self.candidate,
            subject=subject,
            predicate=GraphPredicate.HAS_BOARD_MEMBER,
            object=object_entity,
            reporting_period_end=date(2025, 12, 31),
            known_as_of=self.candidate.known_as_of,
            access_policy_key="approved-test",
        )
        self.evidence = KnowledgeRelationEvidence.objects.create(
            relation=self.relation,
            document_version=self.version,
            chunk=self.chunk,
            page_start=4,
            page_end=4,
            evidence_sha256="7" * 64,
            access_policy_snapshot={"status": "approved"},
        )

    def test_active_repository_rejects_rights_pending_relation(self):
        self.relation.access_policy_key = "rights-pending"
        self.relation.save(update_fields=["access_policy_key"])
        repository = ActiveGraphRepository(database_alias="default", access_allowed=lambda _: True)
        edges = repository.find_one_hop(
            tenant_key="public",
            corpus_id="graph-reconcile",
            subject_id=str(self.candidate.subject_id),
            predicate=GraphPredicate.HAS_BOARD_MEMBER,
            as_of=date(2025, 12, 31),
        )
        self.assertEqual(edges, ())

    def test_active_repository_requires_current_source_and_reconciliation_is_append_only(self):
        repository = ActiveGraphRepository(database_alias="default", access_allowed=lambda _: True)
        before = repository.find_one_hop(
            tenant_key="public",
            corpus_id="graph-reconcile",
            subject_id=str(self.candidate.subject_id),
            predicate=GraphPredicate.HAS_BOARD_MEMBER,
            as_of=date(2025, 12, 31),
        )
        self.assertEqual(len(before), 1)

        self.version.is_active = False
        self.version.lifecycle = "superseded"
        self.version.save(update_fields=["is_active", "lifecycle"])
        self.chunk.searchable = False
        self.chunk.save(update_fields=["searchable"])

        dry_run = reconcile_graph_source_version(
            version_id=self.version.version_id,
            actor_id="test",
            reason="source_superseded",
            apply=False,
            database_alias="default",
        )
        self.assertTrue(dry_run.dry_run)
        self.assertEqual(dry_run.candidates_ineligible, 1)
        self.candidate.refresh_from_db()
        self.assertTrue(self.candidate.graph_eligible)

        applied = reconcile_graph_source_version(
            version_id=self.version.version_id,
            actor_id="test",
            reason="source_superseded",
            apply=True,
            database_alias="default",
        )
        self.assertFalse(applied.dry_run)
        self.assertEqual(applied.corrections_appended, 1)
        self.candidate.refresh_from_db()
        self.relation.refresh_from_db()
        self.evidence.refresh_from_db()
        self.assertFalse(self.candidate.graph_eligible)
        self.assertEqual(self.candidate.ineligibility_code, "source_revoked_or_superseded")
        self.assertIsNotNone(self.relation.tombstoned_at)
        self.assertTrue(self.evidence.revocation_ref.startswith("source-version:"))
        self.assertEqual(KnowledgeRelationCorrection.objects.filter(candidate=self.candidate).count(), 1)
        after = repository.find_one_hop(
            tenant_key="public",
            corpus_id="graph-reconcile",
            subject_id=str(self.candidate.subject_id),
            predicate=GraphPredicate.HAS_BOARD_MEMBER,
            as_of=date(2025, 12, 31),
        )
        self.assertEqual(after, ())
