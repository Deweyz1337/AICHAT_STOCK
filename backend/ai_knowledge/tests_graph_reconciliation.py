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
        self.subject = KnowledgeEntity.objects.create(
            tenant_key="public",
            corpus_id="graph-reconcile",
            entity_type=GraphEntityType.ISSUER,
            canonical_name="FPT",
            authority_kind="reviewed_registry",
            authority_ref="tax:0101248141",
            review_status=GraphReviewStatus.ACCEPTED,
            graph_eligible=True,
        )
        self.person = KnowledgeEntity.objects.create(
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
            subject=self.subject,
            predicate=GraphPredicate.HAS_BOARD_MEMBER,
            object=self.person,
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
            subject=self.subject,
            predicate=GraphPredicate.HAS_BOARD_MEMBER,
            object=self.person,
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

    def test_reconcile_revokes_published_edges_for_already_ineligible_candidates_only(self):
        self.version.is_active = False
        self.version.lifecycle = "superseded"
        self.version.save(update_fields=["is_active", "lifecycle"])
        self.chunk.searchable = False
        self.chunk.save(update_fields=["searchable"])
        self.candidate.review_status = GraphReviewStatus.REJECTED
        self.candidate.graph_eligible = False
        self.candidate.ineligibility_code = "relation_rejected"
        self.candidate.save(
            update_fields=["review_status", "graph_eligible", "ineligibility_code"]
        )

        other_document = KnowledgeDocument.objects.create(
            tenant_key="public",
            corpus_id="graph-reconcile",
            ticker="VNM",
            period_end=date(2025, 12, 31),
            report_type="annual_audited_financial_statement",
            consolidated=True,
        )
        other_version = KnowledgeDocumentVersion.objects.create(
            document=other_document,
            version_id="sha256:" + "8" * 64,
            source_sha256="9" * 64,
            content_sha256="a" * 64,
            source_uri="urn:sha256:" + "9" * 64,
            source_file="VNM.pdf",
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
        other_chunk = KnowledgeChunk.objects.create(
            chunk_id="b" * 64,
            version=other_version,
            ordinal=0,
            page_start=1,
            page_end=1,
            content="Board member row",
            content_sha256="c" * 64,
            searchable=True,
        )
        other_subject = KnowledgeEntity.objects.create(
            tenant_key="public",
            corpus_id="graph-reconcile",
            entity_type=GraphEntityType.ISSUER,
            canonical_name="VNM",
            authority_kind="reviewed_registry",
            authority_ref="tax:0301469234",
            review_status=GraphReviewStatus.ACCEPTED,
            graph_eligible=True,
        )
        other_candidate = KnowledgeRelationCandidate.objects.create(
            tenant_key="public",
            corpus_id="graph-reconcile",
            subject=other_subject,
            predicate=GraphPredicate.HAS_BOARD_MEMBER,
            object=self.person,
            source_version=other_version,
            source_chunk=other_chunk,
            reporting_period_end=date(2025, 12, 31),
            known_as_of=datetime(2026, 3, 31, tzinfo=timezone.utc),
            extraction_method="test",
            extraction_version="test/v1",
            confidence=Decimal("0.9500"),
            review_status=GraphReviewStatus.ACCEPTED,
            graph_eligible=True,
            access_policy_key="approved-test",
        )
        other_relation = KnowledgeRelation.objects.create(
            release=self.relation.release,
            source_candidate=other_candidate,
            subject=other_subject,
            predicate=GraphPredicate.HAS_BOARD_MEMBER,
            object=self.person,
            reporting_period_end=date(2025, 12, 31),
            known_as_of=other_candidate.known_as_of,
            access_policy_key="approved-test",
        )
        other_evidence = KnowledgeRelationEvidence.objects.create(
            relation=other_relation,
            document_version=other_version,
            chunk=other_chunk,
            page_start=1,
            page_end=1,
            evidence_sha256="d" * 64,
            access_policy_snapshot={"status": "approved"},
        )

        applied = reconcile_graph_source_version(
            version_id=self.version.version_id,
            actor_id="test",
            reason="source_superseded",
            apply=True,
            database_alias="default",
        )

        self.assertEqual(applied.candidates_ineligible, 0)
        self.assertEqual(applied.corrections_appended, 0)
        self.assertEqual(applied.relations_tombstoned, 1)
        self.assertEqual(applied.evidence_revoked, 1)
        self.candidate.refresh_from_db()
        self.relation.refresh_from_db()
        self.evidence.refresh_from_db()
        other_candidate.refresh_from_db()
        other_relation.refresh_from_db()
        other_evidence.refresh_from_db()
        self.assertEqual(self.candidate.ineligibility_code, "relation_rejected")
        self.assertIsNotNone(self.relation.tombstoned_at)
        self.assertTrue(self.evidence.revocation_ref.startswith("source-version:"))
        self.assertTrue(other_candidate.graph_eligible)
        self.assertIsNone(other_relation.tombstoned_at)
        self.assertEqual(other_evidence.revocation_ref, "")
        self.assertEqual(KnowledgeRelationCorrection.objects.filter(candidate=self.candidate).count(), 0)

        replay = reconcile_graph_source_version(
            version_id=self.version.version_id,
            actor_id="test",
            reason="source_superseded",
            apply=True,
            database_alias="default",
        )
        self.assertEqual(replay.candidates_ineligible, 0)
        self.assertEqual(replay.corrections_appended, 0)
        self.assertEqual(replay.relations_tombstoned, 0)
        self.assertEqual(replay.evidence_revoked, 0)
        self.assertEqual(KnowledgeRelationCorrection.objects.filter(candidate=self.candidate).count(), 0)
        other_relation.refresh_from_db()
        other_evidence.refresh_from_db()
        self.assertIsNone(other_relation.tombstoned_at)
        self.assertEqual(other_evidence.revocation_ref, "")
