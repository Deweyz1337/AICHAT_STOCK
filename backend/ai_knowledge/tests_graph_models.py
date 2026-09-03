from __future__ import annotations

import json
from datetime import date, datetime, timezone
from decimal import Decimal
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase

from ai_knowledge.models import (
    AcceptanceStatus,
    GraphCompletenessStatus,
    GraphEntityType,
    GraphPredicate,
    GraphReleaseStatus,
    GraphReviewStatus,
    GraphSourceGate,
    KnowledgeChunk,
    KnowledgeDocument,
    KnowledgeDocumentVersion,
    KnowledgeEntity,
    KnowledgeEntityReviewDecision,
    KnowledgeGraphRelease,
    KnowledgeGraphSourceGateDecision,
    KnowledgeRelationCandidate,
    KnowledgeRelationReviewDecision,
    KnowledgeRelationSetCoverage,
)


class GraphModelConstraintTests(TestCase):
    databases = {"default"}

    @classmethod
    def setUpTestData(cls):
        cls.document = KnowledgeDocument.objects.create(
            tenant_key="public",
            corpus_id="graph-test-corpus",
            ticker="FPT",
            period_end=date(2025, 12, 31),
            report_type="annual_audited_financial_statement",
            consolidated=True,
        )
        cls.version = KnowledgeDocumentVersion.objects.create(
            document=cls.document,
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
        cls.chunk = KnowledgeChunk.objects.create(
            chunk_id="4" * 64,
            version=cls.version,
            ordinal=0,
            content="source evidence",
            content_sha256="5" * 64,
            searchable=True,
        )
        cls.subject = KnowledgeEntity.objects.create(
            tenant_key="public",
            corpus_id="graph-test-corpus",
            entity_type=GraphEntityType.ISSUER,
            canonical_name="FPT",
            authority_kind="reviewed_registry",
            authority_ref="tax:0101248141",
            review_status=GraphReviewStatus.ACCEPTED,
            graph_eligible=True,
        )
        cls.object = KnowledgeEntity.objects.create(
            tenant_key="public",
            corpus_id="graph-test-corpus",
            entity_type=GraphEntityType.PERSON,
            canonical_name="Trương Gia Bình",
            authority_kind="reviewed_identity",
            authority_ref="person:test",
            review_status=GraphReviewStatus.ACCEPTED,
            graph_eligible=True,
        )

    def setUp(self):
        self._temp_dir = TemporaryDirectory()
        self.addCleanup(self._temp_dir.cleanup)

    def _artifact(self, *, gate, target_id, decision="accepted", reason, **extra):
        payload = {
            "schema": "ai-knowledge-graph-gate-review/v1",
            "gate": gate,
            "target_id": target_id,
            "decision": decision,
            "passed": decision == "accepted",
            "reviewer_id": "reviewer-1",
            "reason": reason,
            "evidence_artifacts": ["test-evidence.json"],
            **extra,
        }
        path = Path(self._temp_dir.name) / f"{gate}-{target_id}.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def test_unreviewed_entity_cannot_be_graph_eligible(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            KnowledgeEntity.objects.create(
                tenant_key="public",
                corpus_id="graph-test-corpus",
                entity_type=GraphEntityType.PERSON,
                canonical_name="Pending Person",
                authority_kind="derived",
                authority_ref="person:pending",
                review_status=GraphReviewStatus.PENDING,
                graph_eligible=True,
            )

    def test_unreviewed_candidate_cannot_be_graph_eligible(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            KnowledgeRelationCandidate.objects.create(
                tenant_key="public",
                corpus_id="graph-test-corpus",
                subject=self.subject,
                predicate=GraphPredicate.HAS_BOARD_MEMBER,
                object=self.object,
                source_version=self.version,
                source_chunk=self.chunk,
                reporting_period_end=date(2025, 12, 31),
                extraction_method="test",
                extraction_version="test/v1",
                confidence=Decimal("0.9000"),
                review_status=GraphReviewStatus.PENDING,
                graph_eligible=True,
                access_policy_key="approved-test",
            )

    def test_eligible_candidate_requires_known_as_of_and_approved_rights(self):
        for known_as_of, access_policy_key in (
            (None, "approved-test"),
            (datetime(2026, 3, 31, tzinfo=timezone.utc), "rights-pending"),
        ):
            with self.subTest(known_as_of=known_as_of, access_policy_key=access_policy_key):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    KnowledgeRelationCandidate.objects.create(
                        tenant_key="public",
                        corpus_id="graph-test-corpus",
                        subject=self.subject,
                        predicate=GraphPredicate.HAS_BOARD_MEMBER,
                        object=self.object,
                        source_version=self.version,
                        source_chunk=self.chunk,
                        reporting_period_end=date(2025, 12, 31),
                        known_as_of=known_as_of,
                        extraction_method="test",
                        extraction_version="test/v1",
                        confidence=Decimal("0.9000"),
                        review_status=GraphReviewStatus.ACCEPTED,
                        graph_eligible=True,
                        access_policy_key=access_policy_key,
                    )

    def test_complete_relation_set_requires_review(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            KnowledgeRelationSetCoverage.objects.create(
                tenant_key="public",
                corpus_id="graph-test-corpus",
                subject=self.subject,
                predicate=GraphPredicate.HAS_BOARD_MEMBER,
                reporting_period_end=date(2025, 12, 31),
                expected_cardinality=7,
                extracted_cardinality=7,
                completeness_status=GraphCompletenessStatus.COMPLETE,
                review_status=GraphReviewStatus.PENDING,
            )

    def test_complete_relation_set_requires_matching_expected_count(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            KnowledgeRelationSetCoverage.objects.create(
                tenant_key="public",
                corpus_id="graph-test-corpus",
                subject=self.subject,
                predicate=GraphPredicate.HAS_BOARD_MEMBER,
                reporting_period_end=date(2025, 12, 31),
                expected_cardinality=7,
                extracted_cardinality=6,
                completeness_status=GraphCompletenessStatus.COMPLETE,
                review_status=GraphReviewStatus.ACCEPTED,
            )

    def test_only_one_active_release_per_tenant_and_corpus(self):
        KnowledgeGraphRelease.objects.create(
            release_id="release-1",
            tenant_key="public",
            corpus_id="graph-test-corpus",
            schema_version="v1",
            extractor_version="v1",
            manifest_sha256="6" * 64,
            manifest={},
            status=GraphReleaseStatus.ACTIVE,
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            KnowledgeGraphRelease.objects.create(
                release_id="release-2",
                tenant_key="public",
                corpus_id="graph-test-corpus",
                schema_version="v1",
                extractor_version="v1",
                manifest_sha256="7" * 64,
                manifest={},
                status=GraphReleaseStatus.ACTIVE,
            )

    def test_entity_review_command_appends_identity_decision(self):
        pending = KnowledgeEntity.objects.create(
            tenant_key="public",
            corpus_id="graph-test-corpus",
            entity_type=GraphEntityType.PERSON,
            canonical_name="Pending Person",
            authority_kind="reviewed_identity",
            authority_ref="person:pending-review",
        )
        call_command(
            "review_graph_entity",
            str(pending.id),
            GraphReviewStatus.ACCEPTED,
            reviewer="reviewer-1",
            reason_code="verified_identity",
            reason="Verified identity",
            artifact=self._artifact(
                gate="identity",
                target_id=str(pending.id),
                reason="Verified identity",
            ),
            stdout=StringIO(),
        )
        pending.refresh_from_db()
        self.assertTrue(pending.graph_eligible)
        self.assertEqual(pending.review_status, GraphReviewStatus.ACCEPTED)
        self.assertEqual(KnowledgeEntityReviewDecision.objects.filter(entity=pending).count(), 1)

    def test_candidate_review_command_cannot_bypass_time_and_rights(self):
        candidate = KnowledgeRelationCandidate.objects.create(
            tenant_key="public",
            corpus_id="graph-test-corpus",
            subject=self.subject,
            predicate=GraphPredicate.HAS_BOARD_MEMBER,
            object=self.object,
            source_version=self.version,
            source_chunk=self.chunk,
            reporting_period_end=date(2025, 12, 31),
            extraction_method="test",
            extraction_version="test/v1",
            confidence=Decimal("0.9000"),
        )
        call_command(
            "review_graph_candidate",
            str(candidate.id),
            GraphReviewStatus.ACCEPTED,
            reviewer="reviewer-1",
            reason_code="relation_verified",
            reason="Verified relation",
            artifact=self._artifact(
                gate="relation",
                target_id=str(candidate.id),
                reason="Verified relation",
            ),
            stdout=StringIO(),
        )
        candidate.refresh_from_db()
        self.assertEqual(candidate.review_status, GraphReviewStatus.ACCEPTED)
        self.assertFalse(candidate.graph_eligible)
        self.assertEqual(candidate.ineligibility_code, "temporal_gate_pending")
        self.assertEqual(KnowledgeRelationReviewDecision.objects.filter(candidate=candidate).count(), 1)

    def test_candidate_review_command_enables_fully_eligible_candidate(self):
        KnowledgeGraphSourceGateDecision.objects.create(
            version=self.version,
            gate=GraphSourceGate.TEMPORAL,
            decision=GraphReviewStatus.ACCEPTED,
            official_known_as_of=datetime(2026, 3, 31, tzinfo=timezone.utc),
            reviewer_id="reviewer-1",
            reason_code="official_date",
            reason="Verified date",
            artifact_path="test-temporal.json",
            artifact_sha256="8" * 64,
        )
        KnowledgeGraphSourceGateDecision.objects.create(
            version=self.version,
            gate=GraphSourceGate.RIGHTS,
            decision=GraphReviewStatus.ACCEPTED,
            access_policy_key="approved-test",
            reviewer_id="reviewer-1",
            reason_code="approved_rights",
            reason="Verified rights",
            artifact_path="test-rights.json",
            artifact_sha256="9" * 64,
        )
        candidate = KnowledgeRelationCandidate.objects.create(
            tenant_key="public",
            corpus_id="graph-test-corpus",
            subject=self.subject,
            predicate=GraphPredicate.HAS_BOARD_MEMBER,
            object=self.object,
            source_version=self.version,
            source_chunk=self.chunk,
            reporting_period_end=date(2025, 12, 31),
            extraction_method="test",
            extraction_version="test/v1",
            confidence=Decimal("0.9000"),
        )
        call_command(
            "review_graph_candidate",
            str(candidate.id),
            GraphReviewStatus.ACCEPTED,
            reviewer="reviewer-1",
            reason_code="relation_verified",
            reason="Verified relation",
            artifact=self._artifact(
                gate="relation",
                target_id=str(candidate.id),
                reason="Verified relation",
            ),
            stdout=StringIO(),
        )
        candidate.refresh_from_db()
        self.assertTrue(candidate.graph_eligible)
        self.assertEqual(candidate.ineligibility_code, "")
