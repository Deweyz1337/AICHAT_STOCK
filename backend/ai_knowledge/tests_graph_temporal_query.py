from datetime import date, datetime, timezone
import hashlib

from django.test import TestCase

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
    KnowledgeRelationEvidence,
)


class ActiveGraphRepositoryTemporalDateQueryTests(TestCase):
    databases = {"default"}

    corpus_id = "graph-temporal-date-query-test"
    q1_end = date(2026, 3, 31)
    q2_end = date(2026, 6, 30)
    business_date = q1_end

    def setUp(self):
        self.subject = KnowledgeEntity.objects.create(
            tenant_key="public",
            corpus_id=self.corpus_id,
            entity_type=GraphEntityType.ISSUER,
            canonical_name="Example Issuer",
            authority_kind="test",
            authority_ref="issuer:temporal-query",
            graph_eligible=True,
            review_status=GraphReviewStatus.ACCEPTED,
        )
        self.canonical_object = self._entity("canonical", "Canonical Subsidiary")
        self.retrospective_object = self._entity("retrospective", "Retrospective Subsidiary")
        self.unknown_object = self._entity("unknown", "Unknown Period Subsidiary")
        self.expired_object = self._entity("expired", "Expired Subsidiary")
        self.release = KnowledgeGraphRelease.objects.create(
            release_id="temporal-date-query-active",
            tenant_key="public",
            corpus_id=self.corpus_id,
            schema_version="test/v1",
            extractor_version="test/v1",
            manifest_sha256=hashlib.sha256(b"temporal-date-query-release").hexdigest(),
            manifest={"schema": "test"},
            status=GraphReleaseStatus.ACTIVE,
        )

        self.q1 = self._edge(
            "q1",
            self.canonical_object,
            reporting_period_end=self.q1_end,
        )
        self.q2 = self._edge(
            "q2",
            self.canonical_object,
            reporting_period_end=self.q2_end,
        )
        self.retrospective = self._edge(
            "retrospective",
            self.retrospective_object,
            reporting_period_end=self.q2_end,
            valid_from=date(2019, 1, 1),
        )
        self.unknown_period = self._edge(
            "unknown-period",
            self.unknown_object,
            reporting_period_end=None,
        )
        self.expired = self._edge(
            "expired",
            self.expired_object,
            reporting_period_end=self.q1_end,
            valid_to=date(2026, 3, 30),
        )
        self.repository = ActiveGraphRepository(
            database_alias="default",
            access_allowed=lambda policy_key: policy_key == "public",
        )

    def _entity(self, ref, name):
        return KnowledgeEntity.objects.create(
            tenant_key="public",
            corpus_id=self.corpus_id,
            entity_type=GraphEntityType.ORGANIZATION,
            canonical_name=name,
            authority_kind="test",
            authority_ref=f"organization:{ref}",
            graph_eligible=True,
            review_status=GraphReviewStatus.ACCEPTED,
        )

    def _edge(self, suffix, object_entity, *, reporting_period_end, valid_from=None, valid_to=None):
        digest = hashlib.sha256(suffix.encode("utf-8")).hexdigest()
        document_period = reporting_period_end or self.q2_end
        document = KnowledgeDocument.objects.create(
            tenant_key="public",
            corpus_id=self.corpus_id,
            ticker="FPT",
            period_end=document_period,
            report_type=f"temporal-test-{suffix}",
            consolidated=True,
        )
        version = KnowledgeDocumentVersion.objects.create(
            document=document,
            version_id=f"temporal-query-{suffix}",
            source_sha256=digest,
            content_sha256=digest,
            source_uri=f"test://temporal-query/{suffix}",
            source_file=f"{suffix}.md",
            page_count=1,
            parser_version="test/v1",
            normalizer_version="test/v1",
            chunker_version="test/v1",
            lifecycle=KnowledgeDocumentVersion.Lifecycle.PUBLISHED,
            answer_acceptance=AcceptanceStatus.ACCEPTED,
            is_active=True,
        )
        chunk = KnowledgeChunk.objects.create(
            chunk_id=f"temporal-query-{suffix}",
            version=version,
            ordinal=0,
            page_start=1,
            page_end=1,
            content=f"Reviewed temporal fixture {suffix}.",
            content_sha256=digest,
            searchable=True,
        )
        candidate = KnowledgeRelationCandidate.objects.create(
            tenant_key="public",
            corpus_id=self.corpus_id,
            subject=self.subject,
            predicate=GraphPredicate.HAS_SUBSIDIARY,
            object=object_entity,
            source_version=version,
            source_chunk=chunk,
            reporting_period_end=reporting_period_end,
            valid_from=valid_from,
            valid_to=valid_to,
            known_as_of=datetime(2026, 8, 1, tzinfo=timezone.utc),
            attributes={"fixture": suffix},
            extraction_method="test",
            extraction_version="test/v1",
            confidence="0.9500",
            graph_eligible=True,
            ineligibility_code="",
            review_status=GraphReviewStatus.ACCEPTED,
            access_policy_key="public",
        )
        relation = KnowledgeRelation.objects.create(
            release=self.release,
            source_candidate=candidate,
            subject=self.subject,
            predicate=GraphPredicate.HAS_SUBSIDIARY,
            object=object_entity,
            valid_from=valid_from,
            valid_to=valid_to,
            known_as_of=datetime(2026, 8, 1, tzinfo=timezone.utc),
            reporting_period_end=reporting_period_end,
            attributes={"fixture": suffix},
            access_policy_key="public",
        )
        KnowledgeRelationEvidence.objects.create(
            relation=relation,
            document_version=version,
            chunk=chunk,
            page_start=1,
            page_end=1,
            source_locator=f"test/{suffix}/row-1",
            evidence_sha256=digest,
            access_policy_snapshot={"policy": "public"},
        )
        return relation

    def _query(self, *, reporting_period_end=None):
        return self.repository.find_one_hop(
            tenant_key="public",
            corpus_id=self.corpus_id,
            subject_id=str(self.subject.id),
            predicate=GraphPredicate.HAS_SUBSIDIARY,
            as_of=self.business_date,
            reporting_period_end=reporting_period_end,
        )

    def test_date_only_query_uses_period_when_effective_start_is_unknown(self):
        edges = self._query()

        canonical_edges = [edge for edge in edges if edge.object_id == str(self.canonical_object.id)]
        self.assertEqual(len(canonical_edges), 1)
        self.assertEqual(canonical_edges[0].relation_id, str(self.q1.id))
        self.assertEqual(canonical_edges[0].reporting_period_end, self.q1_end)

    def test_explicit_retrospective_valid_from_is_allowed_despite_later_report_period(self):
        edges = self._query()

        self.assertIn(str(self.retrospective_object.id), {edge.object_id for edge in edges})

    def test_unknown_period_and_unknown_valid_from_are_excluded_from_historical_query(self):
        edges = self._query()

        self.assertNotIn(str(self.unknown_object.id), {edge.object_id for edge in edges})

    def test_exact_reporting_period_query_keeps_existing_period_selection(self):
        edges = self._query(reporting_period_end=self.q2_end)

        canonical_edges = [edge for edge in edges if edge.object_id == str(self.canonical_object.id)]
        self.assertEqual(len(canonical_edges), 1)
        self.assertEqual(canonical_edges[0].relation_id, str(self.q2.id))

    def test_valid_to_still_excludes_an_edge_expired_before_business_date(self):
        edges = self._query()

        self.assertNotIn(str(self.expired_object.id), {edge.object_id for edge in edges})
