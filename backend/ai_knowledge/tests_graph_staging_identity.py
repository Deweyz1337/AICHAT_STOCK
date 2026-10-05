from __future__ import annotations

import hashlib
import json
from datetime import date
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase

from ai_knowledge.application.graph_staging import (
    authority_ref,
    fold_text,
    source_occurrence_authority_ref,
)
from ai_knowledge.models import (
    AcceptanceStatus,
    GraphEntityType,
    GraphReviewStatus,
    KnowledgeChunk,
    KnowledgeDocument,
    KnowledgeDocumentVersion,
    KnowledgeEntity,
    KnowledgeEntityMention,
    KnowledgeRelationCandidate,
    KnowledgeRelationSetCoverage,
)


class SourceOccurrenceIdentityTests(SimpleTestCase):
    def test_occurrence_identity_is_stable_but_scoped_to_version_chunk_and_row(self):
        common = {
            "entity_type": "person",
            "canonical_name": "Nguyễn Văn An",
            "source_version_id": "version-2026",
            "source_chunk_id": "chunk-7",
            "raw_line": "| 1 | Nguyễn Văn An | Chủ tịch HĐQT |",
        }
        reference = source_occurrence_authority_ref(**common)
        self.assertEqual(reference, source_occurrence_authority_ref(**common))
        self.assertEqual(
            reference,
            source_occurrence_authority_ref(
                **{**common, "raw_line": "| 1 | Nguyễn Văn An | Chủ tịch HĐQT |"}
            ),
        )
        self.assertNotEqual(
            reference,
            source_occurrence_authority_ref(**{**common, "source_version_id": "version-2025"}),
        )
        self.assertNotEqual(
            reference,
            source_occurrence_authority_ref(**{**common, "source_chunk_id": "chunk-8"}),
        )
        self.assertNotEqual(
            reference,
            source_occurrence_authority_ref(
                **{**common, "raw_line": "| 2 | Nguyễn Văn An | Thành viên HĐQT |"}
            ),
        )

    def test_legacy_authority_ref_contract_is_unchanged(self):
        expected_digest = hashlib.sha256(fold_text("Nguyễn Văn An").encode("utf-8")).hexdigest()
        self.assertEqual(
            authority_ref("person", "Nguyễn Văn An"),
            f"derived:person:{expected_digest}",
        )


class StageGraphSourceOccurrencePersistenceTests(TestCase):
    databases = {"default"}

    corpus_id = "source-occurrence-test"
    ticker = "FPT"
    person_name = "Nguyễn Văn An"

    def setUp(self):
        self._create_source(
            year=2025,
            person_rows=("| 1 | Nguyễn Văn An | Thành viên HĐQT |",),
            version_suffix="a",
        )
        self._create_source(
            year=2026,
            person_rows=(
                "| 1 | Nguyễn Văn An | Chủ tịch HĐQT |",
                "| 2 | Nguyễn Văn An | Thành viên HĐQT |",
            ),
            version_suffix="b",
        )
        legacy_ref = authority_ref("person", self.person_name)
        self.legacy_accepted_entity = KnowledgeEntity.objects.create(
            tenant_key="public",
            corpus_id=self.corpus_id,
            entity_type=GraphEntityType.PERSON,
            canonical_name=self.person_name,
            authority_kind="derived_document_name",
            authority_ref=legacy_ref,
            review_status=GraphReviewStatus.ACCEPTED,
            graph_eligible=True,
        )

    def _create_source(self, *, year: int, person_rows: tuple[str, ...], version_suffix: str):
        period_end = date(year, 12, 31)
        document = KnowledgeDocument.objects.create(
            tenant_key="public",
            corpus_id=self.corpus_id,
            ticker=self.ticker,
            period_end=period_end,
            report_type="annual_audited_financial_statement",
            consolidated=True,
        )
        version_token = f"{year}-{version_suffix}"
        version = KnowledgeDocumentVersion.objects.create(
            document=document,
            version_id=f"version-{version_token}",
            source_sha256=hashlib.sha256(f"source-{version_token}".encode()).hexdigest(),
            content_sha256=hashlib.sha256(f"content-{version_token}".encode()).hexdigest(),
            source_uri=f"urn:test:{version_token}",
            source_file=f"FPT_{year}.md",
            source_metadata={
                "company_name": "Công ty Cổ phần FPT",
                "tax_code": "0101248141",
                "official_published_at": f"{year + 1}-03-01T00:00:00+07:00",
            },
            page_count=1,
            parser_version="test",
            normalizer_version="test",
            chunker_version="test",
            lifecycle=KnowledgeDocumentVersion.Lifecycle.PUBLISHED,
            mechanical_acceptance=AcceptanceStatus.ACCEPTED,
            retrieval_acceptance=AcceptanceStatus.ACCEPTED,
            answer_acceptance=AcceptanceStatus.ACCEPTED,
            is_active=True,
        )
        content = "\n".join(
            (
                "| STT | Họ và tên | Chức vụ |",
                "|---|---|---|",
                *person_rows,
            )
        )
        KnowledgeChunk.objects.create(
            chunk_id=f"chunk-{version_token}",
            version=version,
            ordinal=0,
            section_path="Hội đồng quản trị",
            section_type="relation_table",
            language="vi",
            content=content,
            content_sha256=hashlib.sha256(content.encode("utf-8")).hexdigest(),
            searchable=True,
        )

    def _stage(self) -> dict:
        output = StringIO()
        call_command(
            "stage_graph_candidates",
            corpus_id=self.corpus_id,
            ticker=self.ticker,
            persist=True,
            stdout=output,
        )
        return json.loads(output.getvalue())

    def test_distinct_source_occurrences_stay_pending_and_exact_replay_is_idempotent(self):
        first = self._stage()
        self.assertEqual(first["raw_extracted_row_count"], 3)
        self.assertEqual(first["candidate_row_count"], 3)
        self.assertEqual(first["persisted_candidate_count"], 3)

        staged_objects = KnowledgeEntity.objects.filter(
            tenant_key="public",
            corpus_id=self.corpus_id,
            authority_kind="source_occurrence",
        )
        self.assertEqual(staged_objects.count(), 3)
        self.assertEqual(
            set(staged_objects.values_list("canonical_name", flat=True)),
            {self.person_name},
        )
        self.assertEqual(
            staged_objects.filter(
                review_status=GraphReviewStatus.PENDING,
                graph_eligible=False,
            ).count(),
            3,
        )
        self.assertTrue(
            KnowledgeEntity.objects.filter(pk=self.legacy_accepted_entity.pk)
            .filter(review_status=GraphReviewStatus.ACCEPTED, graph_eligible=True)
            .exists()
        )

        candidates = KnowledgeRelationCandidate.objects.filter(corpus_id=self.corpus_id)
        self.assertEqual(candidates.count(), 3)
        self.assertNotIn(
            self.legacy_accepted_entity.pk,
            candidates.values_list("object_id", flat=True),
        )
        self.assertEqual(
            candidates.filter(
                review_status=GraphReviewStatus.PENDING,
                graph_eligible=False,
                ineligibility_code="review_required",
            ).count(),
            3,
        )
        self.assertEqual(
            KnowledgeEntityMention.objects.filter(entity__in=staged_objects).count(),
            3,
        )
        current_coverage = KnowledgeRelationSetCoverage.objects.get(
            corpus_id=self.corpus_id,
            reporting_period_end=date(2026, 12, 31),
        )
        self.assertEqual(current_coverage.extracted_cardinality, 2)
        self.assertEqual(len(current_coverage.evidence), 2)

        second = self._stage()
        self.assertEqual(second["candidate_row_count"], 3)
        self.assertEqual(second["persisted_candidate_count"], 0)
        self.assertEqual(KnowledgeEntity.objects.filter(pk__in=staged_objects.values("pk")).count(), 3)
        self.assertEqual(KnowledgeRelationCandidate.objects.filter(corpus_id=self.corpus_id).count(), 3)
        self.assertEqual(
            len(
                KnowledgeRelationSetCoverage.objects.get(
                    pk=current_coverage.pk,
                ).evidence
            ),
            2,
        )

        with self.assertRaisesMessage(
            CommandError,
            "no eligible reviewed graph candidates match the release selection",
        ):
            call_command(
                "publish_graph_release",
                release_id="source-occurrence-pending-gate",
                corpus_id=self.corpus_id,
                ticker=[self.ticker],
                period=["2026-12-31"],
                activate=True,
                stdout=StringIO(),
            )

    def test_existing_pending_name_only_entity_is_not_reused(self):
        self.legacy_accepted_entity.review_status = GraphReviewStatus.PENDING
        self.legacy_accepted_entity.graph_eligible = False
        self.legacy_accepted_entity.save(update_fields=["review_status", "graph_eligible"])

        self._stage()

        candidates = KnowledgeRelationCandidate.objects.filter(corpus_id=self.corpus_id)
        self.assertEqual(candidates.count(), 3)
        self.assertNotIn(
            self.legacy_accepted_entity.pk,
            candidates.values_list("object_id", flat=True),
        )
        self.assertEqual(
            KnowledgeEntity.objects.filter(
                corpus_id=self.corpus_id,
                authority_kind="source_occurrence",
                review_status=GraphReviewStatus.PENDING,
                graph_eligible=False,
            ).count(),
            3,
        )
