from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

from django.test import TestCase

from ai_knowledge.infrastructure.graph_repository import ActiveGraphRepository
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


class GraphRepositoryCompletenessTests(TestCase):
    databases = {"default"}

    def setUp(self):
        self.period = date(2025, 12, 31)
        self.as_of = self.period
        document = KnowledgeDocument.objects.create(
            tenant_key="public",
            corpus_id="graph-completeness",
            ticker="ACC",
            period_end=self.period,
            report_type="annual_audited_financial_statement",
            consolidated=True,
        )
        version = KnowledgeDocumentVersion.objects.create(
            document=document,
            version_id="sha256:" + "1" * 64,
            source_sha256="2" * 64,
            content_sha256="3" * 64,
            source_uri="urn:sha256:" + "2" * 64,
            source_file="ACC_BCTC_HN_2025_KT.pdf",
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
        chunk = KnowledgeChunk.objects.create(
            chunk_id="4" * 64,
            version=version,
            ordinal=0,
            page_start=4,
            page_end=4,
            content="### Ban Tổng giám đốc\nACC annual executive roster",
            content_sha256="5" * 64,
            searchable=True,
        )
        self.subject = KnowledgeEntity.objects.create(
            tenant_key="public",
            corpus_id="graph-completeness",
            entity_type=GraphEntityType.ISSUER,
            canonical_name="ACC",
            authority_kind="reviewed_registry",
            authority_ref="ticker:ACC",
            review_status=GraphReviewStatus.ACCEPTED,
            graph_eligible=True,
            metadata={"ticker": "ACC"},
        )
        release = KnowledgeGraphRelease.objects.create(
            release_id="graph-completeness-active",
            tenant_key="public",
            corpus_id="graph-completeness",
            schema_version="v1",
            extractor_version="test/v1",
            manifest_sha256="6" * 64,
            manifest={},
            status=GraphReleaseStatus.ACTIVE,
        )
        self.evidence = []
        for index in range(5):
            person = KnowledgeEntity.objects.create(
                tenant_key="public",
                corpus_id="graph-completeness",
                entity_type=GraphEntityType.PERSON,
                canonical_name=f"Người điều hành ACC {index + 1}",
                authority_kind="reviewed_identity",
                authority_ref=f"person:acc-{index + 1}",
                review_status=GraphReviewStatus.ACCEPTED,
                graph_eligible=True,
            )
            candidate = KnowledgeRelationCandidate.objects.create(
                tenant_key="public",
                corpus_id="graph-completeness",
                subject=self.subject,
                predicate=GraphPredicate.HAS_EXECUTIVE,
                object=person,
                source_version=version,
                source_chunk=chunk,
                reporting_period_end=self.period,
                valid_to=date(2025, 12, 11) if index == 0 else None,
                known_as_of=datetime(2026, 3, 31, tzinfo=timezone.utc),
                attributes={"role": "Tổng Giám đốc"},
                extraction_method="test",
                extraction_version="test/v1",
                confidence=Decimal("0.9500"),
                review_status=GraphReviewStatus.ACCEPTED,
                graph_eligible=True,
                access_policy_key="approved-test",
            )
            relation = KnowledgeRelation.objects.create(
                release=release,
                source_candidate=candidate,
                subject=self.subject,
                predicate=GraphPredicate.HAS_EXECUTIVE,
                object=person,
                valid_to=candidate.valid_to,
                known_as_of=candidate.known_as_of,
                reporting_period_end=self.period,
                attributes=candidate.attributes,
                access_policy_key="approved-test",
            )
            self.evidence.append(
                KnowledgeRelationEvidence.objects.create(
                    relation=relation,
                    document_version=version,
                    chunk=chunk,
                    page_start=4,
                    page_end=4,
                    evidence_sha256=f"{7 + index:x}" * 64,
                    access_policy_snapshot={"status": "approved"},
                )
            )
        KnowledgeRelationSetCoverage.objects.create(
            tenant_key="public",
            corpus_id="graph-completeness",
            subject=self.subject,
            predicate=GraphPredicate.HAS_EXECUTIVE,
            reporting_period_end=self.period,
            expected_cardinality=5,
            extracted_cardinality=5,
            completeness_status=GraphCompletenessStatus.COMPLETE,
            review_status=GraphReviewStatus.ACCEPTED,
            evidence=[],
        )
        self.repository = ActiveGraphRepository(
            database_alias="default",
            access_allowed=lambda _policy: True,
        )

    def _complete(self) -> bool:
        return self.repository.complete_relation_set(
            tenant_key="public",
            corpus_id="graph-completeness",
            subject_id=str(self.subject.id),
            predicate=GraphPredicate.HAS_EXECUTIVE,
            as_of=self.as_of,
        )

    def test_source_roster_is_complete_before_snapshot_validity_filter(self):
        source_edges = self.repository.find_one_hop(
            tenant_key="public",
            corpus_id="graph-completeness",
            subject_id=str(self.subject.id),
            predicate=GraphPredicate.HAS_EXECUTIVE,
            as_of=None,
            reporting_period_end=self.period,
        )
        snapshot_edges = self.repository.find_one_hop(
            tenant_key="public",
            corpus_id="graph-completeness",
            subject_id=str(self.subject.id),
            predicate=GraphPredicate.HAS_EXECUTIVE,
            as_of=self.as_of,
            reporting_period_end=self.period,
        )

        self.assertEqual(len(source_edges), 5)
        self.assertEqual(len(snapshot_edges), 4)
        self.assertTrue(self._complete())

    def test_revoked_source_edge_makes_roster_incomplete(self):
        self.evidence[0].revocation_ref = "review:revoked-edge"
        self.evidence[0].save(update_fields=["revocation_ref"])

        source_edges = self.repository.find_one_hop(
            tenant_key="public",
            corpus_id="graph-completeness",
            subject_id=str(self.subject.id),
            predicate=GraphPredicate.HAS_EXECUTIVE,
            as_of=None,
            reporting_period_end=self.period,
        )

        self.assertEqual(len(source_edges), 4)
        self.assertFalse(self._complete())

    def test_future_coverage_is_excluded_by_requested_as_of(self):
        future_period = date(2026, 12, 31)
        KnowledgeRelationSetCoverage.objects.create(
            tenant_key="public",
            corpus_id="graph-completeness",
            subject=self.subject,
            predicate=GraphPredicate.HAS_EXECUTIVE,
            reporting_period_end=future_period,
            expected_cardinality=5,
            extracted_cardinality=5,
            completeness_status=GraphCompletenessStatus.COMPLETE,
            review_status=GraphReviewStatus.ACCEPTED,
            evidence=[],
        )

        self.assertTrue(self._complete())
        self.assertEqual(
            self.repository.latest_complete_period(
                tenant_key="public",
                corpus_id="graph-completeness",
                subject_id=str(self.subject.id),
                predicate=GraphPredicate.HAS_EXECUTIVE,
                as_of=self.as_of,
            ),
            self.period,
        )
