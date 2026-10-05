from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from decimal import Decimal
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase
from jsonschema import Draft202012Validator, ValidationError as JsonSchemaValidationError

from ai_knowledge.application.graph_gate_review import load_review_artifact
from ai_knowledge.application.graph_staging import (
    DETERMINISTIC_EXTRACTOR_VERSION,
    GraphIdentityResolutionError,
    extract_relation_rows,
    fold_text,
    resolve_reviewed_source_occurrence,
    source_occurrence_authority_ref,
)
from ai_knowledge.infrastructure.graph_repository import ActiveGraphRepository
from ai_knowledge.management.commands.stage_graph_candidates import Command as StageGraphCandidatesCommand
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
    KnowledgeEntityAlias,
    KnowledgeEntityMention,
    KnowledgeEntityReviewDecision,
    KnowledgeGraphRelease,
    KnowledgeRelation,
    KnowledgeRelationCandidate,
    KnowledgeRelationEvidence,
    KnowledgeRelationReviewDecision,
    KnowledgeRelationSetCoverage,
    KnowledgeRelationSetReviewDecision,
)
from ai_knowledge.application.graph_staging import ExtractedRelationRow


class GraphIdentityMappingArtifactTests(SimpleTestCase):
    def test_optional_canonical_entity_id_is_schema_valid_only_for_accepted_identity(self):
        schema_path = (
            Path(__file__).resolve().parents[2]
            / "contracts"
            / "ai_knowledge"
            / "v1"
            / "graph_gate_review.schema.json"
        )
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        base = {
            "schema": "ai-knowledge-graph-gate-review/v1",
            "gate": "identity",
            "target_id": "source-entity",
            "decision": "accepted",
            "passed": True,
            "reviewer_id": "reviewer-1",
            "reason": "same entity based on current evidence",
            "evidence_artifacts": ["source-Q2-row"],
        }
        Draft202012Validator(schema).validate({**base, "canonical_entity_id": "canonical-entity"})
        with self.assertRaises(JsonSchemaValidationError):
            Draft202012Validator(schema).validate(
                {
                    **base,
                    "gate": "rights",
                    "canonical_entity_id": "canonical-entity",
                }
            )

    def test_artifact_loader_requires_cli_target_to_match_artifact_target(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "mapping.json"
            payload = {
                "schema": "ai-knowledge-graph-gate-review/v1",
                "gate": "identity",
                "target_id": "source-entity",
                "canonical_entity_id": "canonical-entity",
                "decision": "accepted",
                "passed": True,
                "reviewer_id": "reviewer-1",
                "reason": "same entity based on current evidence",
                "evidence_artifacts": ["source-Q2-row"],
            }
            path.write_text(json.dumps(payload), encoding="utf-8")
            loaded = load_review_artifact(
                path,
                gate="identity",
                target_id="source-entity",
                canonical_entity_id="canonical-entity",
                decision="accepted",
                reviewer_id="reviewer-1",
                reason="same entity based on current evidence",
            )
            self.assertEqual(loaded.payload["canonical_entity_id"], "canonical-entity")
            with self.assertRaises(ValueError) as caught:
                load_review_artifact(
                    path,
                    gate="identity",
                    target_id="source-entity",
                    canonical_entity_id="another-entity",
                    decision="accepted",
                    reviewer_id="reviewer-1",
                    reason="same entity based on current evidence",
                )
            self.assertEqual(caught.exception.code, "artifact_canonical_target_mismatch")


class ReviewedEntityMappingTests(TestCase):
    databases = {"default"}

    corpus_id = "q2-entity-mapping-test"
    ticker = "FPT"
    tax_code = "0101248141"
    entity_name = "Công ty Liên kết Alpha"

    def setUp(self):
        self.tempdir = TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.artifact_dir = Path(self.tempdir.name)
        self.subject = KnowledgeEntity.objects.create(
            tenant_key="public",
            corpus_id=self.corpus_id,
            entity_type=GraphEntityType.ISSUER,
            canonical_name="Công ty Cổ phần FPT",
            authority_kind="document_metadata_tax_code",
            authority_ref=f"tax_code:{self.tax_code}",
            review_status=GraphReviewStatus.ACCEPTED,
            graph_eligible=True,
            metadata={"ticker": self.ticker},
        )
        self.canonical = KnowledgeEntity.objects.create(
            tenant_key="public",
            corpus_id=self.corpus_id,
            entity_type=GraphEntityType.ORGANIZATION,
            canonical_name=self.entity_name,
            authority_kind="reviewed_identity",
            authority_ref="identity:alpha:verified-register",
            review_status=GraphReviewStatus.PENDING,
            graph_eligible=False,
        )
        root_artifact = self._write_artifact(
            self.canonical.id,
            reviewer="canonical-reviewer",
            reason="verified current registration evidence",
        )
        call_command(
            "review_graph_entity",
            str(self.canonical.id),
            GraphReviewStatus.ACCEPTED,
            reviewer="canonical-reviewer",
            reason_code="identity_current_evidence",
            reason="verified current registration evidence",
            artifact=root_artifact,
            stdout=StringIO(),
        )

        self.q1_document, self.q1_version, self.q1_chunk = self._create_source(
            period_end=date(2026, 3, 31),
            official_published_at="2026-04-25T00:00:00+07:00",
            source_suffix="q1",
            chunk_content="Q1 source observation for the canonical subsidiary.",
        )
        self.q1_candidate = KnowledgeRelationCandidate.objects.create(
            tenant_key="public",
            corpus_id=self.corpus_id,
            subject=self.subject,
            predicate=GraphPredicate.HAS_SUBSIDIARY,
            object=self.canonical,
            source_version=self.q1_version,
            source_chunk=self.q1_chunk,
            reporting_period_end=date(2026, 3, 31),
            valid_from=date(2019, 1, 1),
            valid_to=None,
            known_as_of=datetime(2026, 4, 25, tzinfo=timezone.utc),
            attributes={"role": "Q1 subsidiary role", "raw_line": "Q1 raw row"},
            extraction_method="test",
            extraction_version="test/v1",
            confidence=Decimal("0.9500"),
            graph_eligible=True,
            ineligibility_code="",
            review_status=GraphReviewStatus.ACCEPTED,
            access_policy_key="public",
        )
        self.q1_coverage = KnowledgeRelationSetCoverage.objects.create(
            tenant_key="public",
            corpus_id=self.corpus_id,
            subject=self.subject,
            predicate=GraphPredicate.HAS_SUBSIDIARY,
            reporting_period_end=date(2026, 3, 31),
            expected_cardinality=1,
            extracted_cardinality=1,
            completeness_status=GraphCompletenessStatus.COMPLETE,
            review_status=GraphReviewStatus.ACCEPTED,
            evidence=[
                {
                    "candidate_id": str(self.q1_candidate.id),
                    "document_version_id": self.q1_version.version_id,
                    "chunk_id": self.q1_chunk.chunk_id,
                }
            ],
        )
        self.q1_release = KnowledgeGraphRelease.objects.create(
            release_id="q1-identity-mapping-active",
            tenant_key="public",
            corpus_id=self.corpus_id,
            schema_version="ai-knowledge-graph/v1",
            extractor_version="test/v1",
            manifest_sha256=hashlib.sha256(b"q1-release").hexdigest(),
            manifest={"schema": "test"},
            status=GraphReleaseStatus.ACTIVE,
            entity_count=2,
            relation_count=1,
            evidence_count=1,
        )
        self.q1_relation = KnowledgeRelation.objects.create(
            release=self.q1_release,
            source_candidate=self.q1_candidate,
            subject=self.subject,
            predicate=GraphPredicate.HAS_SUBSIDIARY,
            object=self.canonical,
            valid_from=self.q1_candidate.valid_from,
            valid_to=self.q1_candidate.valid_to,
            known_as_of=self.q1_candidate.known_as_of,
            reporting_period_end=date(2026, 3, 31),
            attributes=dict(self.q1_candidate.attributes),
            access_policy_key="public",
        )
        self.q1_evidence = KnowledgeRelationEvidence.objects.create(
            relation=self.q1_relation,
            document_version=self.q1_version,
            chunk=self.q1_chunk,
            page_start=2,
            page_end=2,
            source_locator="Q1/report/relations/row-1",
            evidence_sha256=hashlib.sha256(b"q1-evidence").hexdigest(),
            access_policy_snapshot={"policy": "public"},
        )

        self.q2_document, self.q2_version, self.q2_chunk = self._create_source(
            period_end=date(2026, 6, 30),
            official_published_at="2026-08-15T00:00:00+07:00",
            source_suffix="q2",
            chunk_content="Q2 source table used by the deterministic staging seam.",
        )
        self.rows = [
            (
                self.q2_document,
                self.q2_version,
                self.q2_chunk,
                self.q2_version.source_metadata,
                (),
                ExtractedRelationRow(
                    predicate=GraphPredicate.HAS_SUBSIDIARY,
                    object_type="organization",
                    object_name=self.entity_name,
                    attributes={"role": "Q2 subsidiary role", "valid_from": "2024-01-01"},
                    raw_line="| 1 | Công ty Liên kết Alpha | Công ty con | 51% |",
                    confidence=Decimal("0.7000"),
                ),
            ),
            (
                self.q2_document,
                self.q2_version,
                self.q2_chunk,
                self.q2_version.source_metadata,
                (),
                ExtractedRelationRow(
                    predicate=GraphPredicate.HAS_ASSOCIATE,
                    object_type="organization",
                    object_name=self.entity_name,
                    attributes={"role": "Q2 associate role", "valid_to": "2026-12-31"},
                    raw_line="| 2 | Công ty Liên kết Alpha | Công ty liên kết | 25% |",
                    confidence=Decimal("0.7000"),
                ),
            ),
        ]
        self.assertEqual(
            StageGraphCandidatesCommand._persist(
                "default",
                self.ticker,
                {self.tax_code},
                self.rows,
            ),
            2,
        )

    def _write_artifact(
        self,
        target_id,
        *,
        canonical_entity_id=None,
        decision=GraphReviewStatus.ACCEPTED,
        reviewer="reviewer-1",
        reason="same identity supported by reviewed source evidence",
    ) -> Path:
        payload = {
            "schema": "ai-knowledge-graph-gate-review/v1",
            "gate": "identity",
            "target_id": str(target_id),
            "decision": decision,
            "passed": decision == GraphReviewStatus.ACCEPTED,
            "reviewer_id": reviewer,
            "reason": reason,
            "evidence_artifacts": ["source-version-and-row-evidence"],
        }
        if canonical_entity_id is not None:
            payload["canonical_entity_id"] = str(canonical_entity_id)
        path = self.artifact_dir / f"{target_id}-{canonical_entity_id or decision}-{uuid4().hex}.json"
        path.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True), encoding="utf-8")
        return path

    def _create_source(
        self,
        *,
        period_end,
        official_published_at,
        source_suffix,
        chunk_content,
        document=None,
    ):
        if document is None:
            document = KnowledgeDocument.objects.create(
                tenant_key="public",
                corpus_id=self.corpus_id,
                ticker=self.ticker,
                period_end=period_end,
                report_type="quarterly_financial_statement",
                consolidated=True,
            )
        else:
            self.assertEqual(document.period_end, period_end)
        version = KnowledgeDocumentVersion.objects.create(
            document=document,
            version_id=f"version-{source_suffix}",
            source_sha256=hashlib.sha256(f"source-{source_suffix}".encode()).hexdigest(),
            content_sha256=hashlib.sha256(f"content-{source_suffix}".encode()).hexdigest(),
            source_uri=f"urn:test:{source_suffix}",
            source_file=f"FPT_{source_suffix}.md",
            source_metadata={
                "company_name": "Công ty Cổ phần FPT",
                "tax_code": self.tax_code,
                "official_published_at": official_published_at,
            },
            page_count=4,
            parser_version="test",
            normalizer_version="test",
            chunker_version="test",
            lifecycle=KnowledgeDocumentVersion.Lifecycle.PUBLISHED,
            mechanical_acceptance=AcceptanceStatus.ACCEPTED,
            retrieval_acceptance=AcceptanceStatus.ACCEPTED,
            answer_acceptance=AcceptanceStatus.ACCEPTED,
            is_active=document.versions.count() == 0,
        )
        chunk = KnowledgeChunk.objects.create(
            chunk_id=f"chunk-{source_suffix}",
            version=version,
            ordinal=0,
            page_start=1,
            page_end=1,
            section_path="Công ty con và công ty liên kết",
            section_type="relation_table",
            language="vi",
            content=chunk_content,
            content_sha256=hashlib.sha256(chunk_content.encode()).hexdigest(),
            searchable=True,
        )
        return document, version, chunk

    def _source_for(self, predicate):
        candidate = KnowledgeRelationCandidate.objects.get(
            source_version=self.q2_version,
            predicate=predicate,
        )
        return candidate.object

    def _map(self, source, *, artifact=None, canonical=None):
        reason = "same identity supported by reviewed source evidence"
        artifact = artifact or self._write_artifact(
            source.id,
            canonical_entity_id=(canonical or self.canonical).id,
            reviewer="mapping-reviewer",
            reason=reason,
        )
        output = StringIO()
        call_command(
            "review_graph_entity",
            str(source.id),
            GraphReviewStatus.ACCEPTED,
            reviewer="mapping-reviewer",
            reason_code="identity_same_entity",
            reason=reason,
            artifact=artifact,
            canonical_entity_id=str((canonical or self.canonical).id),
            stdout=output,
        )
        return json.loads(output.getvalue()), artifact

    def _write_gate_artifact(
        self,
        *,
        gate,
        target_id,
        decision=GraphReviewStatus.ACCEPTED,
        reviewer="graph-gate-reviewer",
        reason="synthetic source evidence reviewed for regression",
        **extra,
    ):
        payload = {
            "schema": "ai-knowledge-graph-gate-review/v1",
            "gate": gate,
            "target_id": str(target_id),
            "decision": decision,
            "passed": decision == GraphReviewStatus.ACCEPTED,
            "reviewer_id": reviewer,
            "reason": reason,
            "evidence_artifacts": ["synthetic-source-version-and-row"],
            **extra,
        }
        path = self.artifact_dir / f"{gate}-{target_id}-{decision}-{uuid4().hex}.json"
        path.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True), encoding="utf-8")
        return path

    def _review_source_gates(self, version=None):
        version = version or self.q2_version
        temporal_reason = "synthetic official publication timestamp checked"
        temporal_artifact = self._write_gate_artifact(
            gate=GraphSourceGate.TEMPORAL,
            target_id=version.version_id,
            reviewer="temporal-reviewer",
            reason=temporal_reason,
            official_known_as_of="2026-08-15T00:00:00+07:00",
        )
        call_command(
            "review_graph_source_gate",
            version.version_id,
            GraphSourceGate.TEMPORAL,
            GraphReviewStatus.ACCEPTED,
            reviewer="temporal-reviewer",
            reason_code="official_publication_date",
            reason=temporal_reason,
            artifact=temporal_artifact,
            stdout=StringIO(),
        )
        rights_reason = "synthetic source rights approved for regression"
        rights_artifact = self._write_gate_artifact(
            gate=GraphSourceGate.RIGHTS,
            target_id=version.version_id,
            reviewer="rights-reviewer",
            reason=rights_reason,
            access_policy_key="public",
        )
        call_command(
            "review_graph_source_gate",
            version.version_id,
            GraphSourceGate.RIGHTS,
            GraphReviewStatus.ACCEPTED,
            reviewer="rights-reviewer",
            reason_code="rights_approved",
            reason=rights_reason,
            artifact=rights_artifact,
            stdout=StringIO(),
        )

    def _accept_relation_candidate(self, candidate):
        reason = "synthetic relation row reviewed independently from identity"
        artifact = self._write_gate_artifact(
            gate="relation",
            target_id=candidate.id,
            reviewer="relation-reviewer",
            reason=reason,
        )
        output = StringIO()
        call_command(
            "review_graph_candidate",
            str(candidate.id),
            GraphReviewStatus.ACCEPTED,
            reviewer="relation-reviewer",
            reason_code="relation_source_checked",
            reason=reason,
            artifact=artifact,
            stdout=output,
        )
        return json.loads(output.getvalue())

    def _accept_coverage(self, coverage):
        reason = "synthetic closed relation set reviewed"
        artifact = self._write_gate_artifact(
            gate="completeness",
            target_id=coverage.id,
            reviewer="coverage-reviewer",
            reason=reason,
            expected_cardinality=coverage.extracted_cardinality,
        )
        call_command(
            "review_graph_coverage",
            str(coverage.id),
            GraphReviewStatus.ACCEPTED,
            reviewer="coverage-reviewer",
            reason_code="closed_set_verified",
            reason=reason,
            artifact=artifact,
            stdout=StringIO(),
        )

    def _create_legacy_q1_assertion(self, *, object_entity=None):
        chunk_content = """
## Công ty liên kết
| Tên công ty | Tỷ lệ sở hữu |
| --- | --- |
| Công ty Liên kết Alpha | 25% |
"""
        document, version, chunk = self._create_source(
            period_end=date(2026, 3, 31),
            official_published_at="2026-04-25T00:00:00+07:00",
            source_suffix="q1-legacy-associate",
            chunk_content=chunk_content,
            document=self.q1_document,
        )
        extracted = next(
            row
            for row in extract_relation_rows(f"## {chunk.section_path}\n{chunk.content}")
            if row.predicate == GraphPredicate.HAS_ASSOCIATE
        )
        candidate = KnowledgeRelationCandidate.objects.create(
            tenant_key="public",
            corpus_id=self.corpus_id,
            subject=self.subject,
            predicate=extracted.predicate,
            object=object_entity or self.canonical,
            source_version=version,
            source_chunk=chunk,
            reporting_period_end=document.period_end,
            valid_from=(
                date.fromisoformat(extracted.attributes["valid_from"])
                if extracted.attributes.get("valid_from")
                else None
            ),
            valid_to=(
                date.fromisoformat(extracted.attributes["valid_to"])
                if extracted.attributes.get("valid_to")
                else None
            ),
            known_as_of=version.source_metadata["official_published_at"],
            attributes={**extracted.attributes, "raw_line": extracted.raw_line},
            extraction_method="deterministic_table",
            extraction_version=DETERMINISTIC_EXTRACTOR_VERSION,
            confidence=extracted.confidence,
            graph_eligible=False,
            ineligibility_code="review_required",
            review_status=GraphReviewStatus.PENDING,
            access_policy_key="rights-pending",
        )
        return document, version, chunk, extracted, candidate

    def _create_q1_source_occurrence_target(self):
        document, version, chunk = self._create_source(
            period_end=date(2026, 3, 31),
            official_published_at="2026-04-25T00:00:00+07:00",
            source_suffix="q1-identity-target",
            chunk_content="| 1 | Công ty Liên kết Alpha | Công ty con | 51% |",
            document=self.q1_document,
        )
        raw_line = "| 1 | Công ty Liên kết Alpha | Công ty con | 51% |"
        source_ref = source_occurrence_authority_ref(
            "organization",
            self.entity_name,
            source_version_id=version.version_id,
            source_chunk_id=chunk.chunk_id,
            raw_line=raw_line,
        )
        source = KnowledgeEntity.objects.create(
            tenant_key="public",
            corpus_id=self.corpus_id,
            entity_type=GraphEntityType.ORGANIZATION,
            canonical_name=self.entity_name,
            authority_kind="source_occurrence",
            authority_ref=source_ref,
            graph_eligible=False,
            review_status=GraphReviewStatus.PENDING,
            metadata={"requires_identity_review": True},
        )
        KnowledgeEntityMention.objects.create(
            entity=source,
            chunk=chunk,
            raw_text=self.entity_name,
            normalized_text=fold_text(self.entity_name),
            extraction_method="deterministic_table",
            extraction_version=DETERMINISTIC_EXTRACTOR_VERSION,
            source_locator="Q1/company-subsidiaries/row-1",
            confidence=Decimal("0.8500"),
            review_status=GraphReviewStatus.PENDING,
        )
        reason = "Q1 source-occurrence identity reviewed for exact replay regression"
        artifact = self._write_artifact(
            source.id,
            reviewer="q1-identity-reviewer",
            reason=reason,
        )
        call_command(
            "review_graph_entity",
            str(source.id),
            GraphReviewStatus.ACCEPTED,
            reviewer="q1-identity-reviewer",
            reason_code="identity_q1_source_occurrence_accepted",
            reason=reason,
            artifact=artifact,
            stdout=StringIO(),
        )
        return document, version, chunk, source

    @staticmethod
    def _relation_snapshot(relation):
        return (
            str(relation.id),
            str(relation.release_id),
            str(relation.source_candidate_id),
            str(relation.subject_id),
            relation.predicate,
            str(relation.object_id),
            relation.valid_from,
            relation.valid_to,
            relation.known_as_of,
            relation.reporting_period_end,
            relation.attributes,
            relation.access_policy_key,
            relation.tombstoned_at,
        )

    @staticmethod
    def _evidence_snapshot(evidence):
        return (
            str(evidence.id),
            str(evidence.relation_id),
            evidence.document_version_id,
            evidence.chunk_id,
            evidence.page_start,
            evidence.page_end,
            evidence.source_locator,
            evidence.evidence_sha256,
            evidence.access_policy_snapshot,
            evidence.revocation_ref,
        )

    def test_mapping_preserves_rows_q1_release_and_restage_is_idempotent(self):
        self.assertEqual(self.q1_release.status, GraphReleaseStatus.ACTIVE)
        q1_relation_before = self._relation_snapshot(self.q1_relation)
        q1_evidence_before = self._evidence_snapshot(self.q1_evidence)
        q1_coverage_before = (
            self.q1_coverage.review_status,
            self.q1_coverage.completeness_status,
            self.q1_coverage.expected_cardinality,
            self.q1_coverage.extracted_cardinality,
            self.q1_coverage.evidence,
        )
        q2_candidates = list(
            KnowledgeRelationCandidate.objects.filter(source_version=self.q2_version).order_by("predicate")
        )
        source_by_predicate = {candidate.predicate: candidate.object for candidate in q2_candidates}
        source_ids = {str(source.id) for source in source_by_predicate.values()}
        q2_before = {
            candidate.predicate: (
                candidate.object_id,
                candidate.reporting_period_end,
                candidate.valid_from,
                candidate.valid_to,
                candidate.known_as_of,
                candidate.attributes,
                candidate.source_chunk_id,
                candidate.review_status,
                candidate.graph_eligible,
            )
            for candidate in q2_candidates
        }
        source_mentions_before = {
            str(mention.id): (str(mention.entity_id), mention.raw_text, mention.normalized_text, mention.source_locator)
            for mention in KnowledgeEntityMention.objects.filter(entity_id__in=source_ids)
        }
        source_aliases_before = {
            (str(alias.entity_id), alias.alias, alias.alias_normalized, alias.source)
            for alias in KnowledgeEntityAlias.objects.filter(entity_id__in=source_ids)
        }

        artifact_by_source = {}
        for source in source_by_predicate.values():
            result, artifact = self._map(source)
            artifact_by_source[str(source.id)] = artifact
            self.assertEqual(result["decision"], GraphReviewStatus.ACCEPTED)
            self.assertFalse(result["graph_eligible"])
            self.assertEqual(result["canonical_entity_id"], str(self.canonical.id))

        mapped_candidates = list(
            KnowledgeRelationCandidate.objects.filter(source_version=self.q2_version).order_by("predicate")
        )
        self.assertEqual({str(candidate.object_id) for candidate in mapped_candidates}, {str(self.canonical.id)})
        self.assertEqual(
            {
                candidate.predicate: (
                    candidate.reporting_period_end,
                    candidate.valid_from,
                    candidate.valid_to,
                    candidate.known_as_of,
                    candidate.attributes,
                    candidate.source_chunk_id,
                    candidate.review_status,
                    candidate.graph_eligible,
                )
                for candidate in mapped_candidates
            },
            {
                predicate: (period, start, end, known, attrs, chunk, status, eligible)
                for predicate, (
                    _object_id,
                    period,
                    start,
                    end,
                    known,
                    attrs,
                    chunk,
                    status,
                    eligible,
                ) in q2_before.items()
            },
        )
        self.canonical.refresh_from_db()
        self.assertEqual(self.canonical.review_status, GraphReviewStatus.ACCEPTED)
        self.assertTrue(self.canonical.graph_eligible)
        for source in source_by_predicate.values():
            source.refresh_from_db()
            self.assertEqual(source.review_status, GraphReviewStatus.PENDING)
            self.assertFalse(source.graph_eligible)
            self.assertEqual(
                resolve_reviewed_source_occurrence(source, database_alias="default").id,
                self.canonical.id,
            )
            mapping_decision = KnowledgeEntityReviewDecision.objects.get(
                entity=source,
                metadata__canonical_entity_id=str(self.canonical.id),
            )
            self.assertEqual(mapping_decision.artifact_sha256, hashlib.sha256(artifact_by_source[str(source.id)].read_bytes()).hexdigest())
            self.assertEqual(mapping_decision.metadata["source_occurrence_id"], str(source.id))
            self.assertEqual(mapping_decision.metadata["entity_graph_eligible_after_decision"], False)
            self.assertEqual(
                set(mapping_decision.metadata["source_mention_ids"]),
                {
                    str(mention_id)
                    for mention_id in KnowledgeEntityMention.objects.filter(entity=source).values_list("id", flat=True)
                },
            )
            for mention in KnowledgeEntityMention.objects.filter(entity=source):
                self.assertEqual(
                    resolve_reviewed_source_occurrence(mention.entity, database_alias="default").id,
                    self.canonical.id,
                )

        self.assertEqual(
            {
                str(mention.id): (str(mention.entity_id), mention.raw_text, mention.normalized_text, mention.source_locator)
                for mention in KnowledgeEntityMention.objects.filter(entity_id__in=source_ids)
            },
            source_mentions_before,
        )
        self.assertEqual(
            {
                (str(alias.entity_id), alias.alias, alias.alias_normalized, alias.source)
                for alias in KnowledgeEntityAlias.objects.filter(entity_id__in=source_ids)
            },
            source_aliases_before,
        )

        review_count_before_replay = KnowledgeEntityReviewDecision.objects.count()
        for source in source_by_predicate.values():
            output = StringIO()
            call_command(
                "review_graph_entity",
                str(source.id),
                GraphReviewStatus.ACCEPTED,
                reviewer="mapping-reviewer",
                reason_code="identity_same_entity",
                reason="same identity supported by reviewed source evidence",
                artifact=artifact_by_source[str(source.id)],
                canonical_entity_id=str(self.canonical.id),
                stdout=output,
            )
            self.assertTrue(json.loads(output.getvalue())["idempotent_replay"])
        self.assertEqual(KnowledgeEntityReviewDecision.objects.count(), review_count_before_replay)

        self.assertEqual(
            StageGraphCandidatesCommand._persist("default", self.ticker, {self.tax_code}, self.rows),
            0,
        )
        self.assertEqual(
            KnowledgeRelationCandidate.objects.filter(source_version=self.q2_version).count(),
            2,
        )
        self.assertEqual(
            KnowledgeEntity.objects.filter(
                corpus_id=self.corpus_id,
                authority_kind="source_occurrence",
            ).count(),
            2,
        )
        self.assertEqual(
            {
                str(mention.id): (str(mention.entity_id), mention.raw_text, mention.normalized_text, mention.source_locator)
                for mention in KnowledgeEntityMention.objects.filter(entity_id__in=source_ids)
            },
            source_mentions_before,
        )
        for source in source_by_predicate.values():
            self.assertEqual(
                KnowledgeEntityMention.objects.filter(entity=source, chunk=self.q2_chunk).count(),
                1,
            )
        for coverage in KnowledgeRelationSetCoverage.objects.filter(
            subject=self.subject,
            reporting_period_end=date(2026, 6, 30),
        ):
            self.assertEqual(coverage.review_status, GraphReviewStatus.PENDING)
            self.assertEqual(coverage.extracted_cardinality, 1)
            self.assertEqual(len(coverage.evidence), 1)

        self.q1_relation.refresh_from_db()
        self.q1_evidence.refresh_from_db()
        self.q1_coverage.refresh_from_db()
        self.assertEqual(self._relation_snapshot(self.q1_relation), q1_relation_before)
        self.assertEqual(self._evidence_snapshot(self.q1_evidence), q1_evidence_before)
        self.assertEqual(
            (
                self.q1_coverage.review_status,
                self.q1_coverage.completeness_status,
                self.q1_coverage.expected_cardinality,
                self.q1_coverage.extracted_cardinality,
                self.q1_coverage.evidence,
            ),
            q1_coverage_before,
        )

    def test_mapping_target_requires_reviewed_same_scope_and_type(self):
        source = self._source_for(GraphPredicate.HAS_SUBSIDIARY)
        cases = (
            {
                "label": "pending_target",
                "tenant_key": "public",
                "corpus_id": self.corpus_id,
                "entity_type": GraphEntityType.ORGANIZATION,
                "accepted": False,
                "with_review": False,
                "expected_code": "canonical_target_not_accepted",
            },
            {
                "label": "accepted_flags_without_review",
                "tenant_key": "public",
                "corpus_id": self.corpus_id,
                "entity_type": GraphEntityType.ORGANIZATION,
                "accepted": True,
                "with_review": False,
                "expected_code": "canonical_target_review_missing",
            },
            {
                "label": "cross_tenant",
                "tenant_key": "another-tenant",
                "corpus_id": self.corpus_id,
                "entity_type": GraphEntityType.ORGANIZATION,
                "accepted": True,
                "with_review": True,
                "expected_code": "identity_mapping_scope_mismatch",
            },
            {
                "label": "cross_corpus",
                "tenant_key": "public",
                "corpus_id": "another-corpus",
                "entity_type": GraphEntityType.ORGANIZATION,
                "accepted": True,
                "with_review": True,
                "expected_code": "identity_mapping_scope_mismatch",
            },
            {
                "label": "wrong_entity_type",
                "tenant_key": "public",
                "corpus_id": self.corpus_id,
                "entity_type": GraphEntityType.PERSON,
                "accepted": True,
                "with_review": True,
                "expected_code": "identity_mapping_scope_mismatch",
            },
        )
        for case in cases:
            with self.subTest(case=case["label"]):
                target = KnowledgeEntity.objects.create(
                    tenant_key=case["tenant_key"],
                    corpus_id=case["corpus_id"],
                    entity_type=case["entity_type"],
                    canonical_name=self.entity_name,
                    authority_kind="reviewed_identity",
                    authority_ref=f"identity:{case['label']}",
                    review_status=(GraphReviewStatus.ACCEPTED if case["accepted"] else GraphReviewStatus.PENDING),
                    graph_eligible=case["accepted"],
                )
                if case["with_review"]:
                    path = self._write_artifact(
                        target.id,
                        reviewer="canonical-reviewer",
                        reason="verified context-specific identity evidence",
                    )
                    call_command(
                        "review_graph_entity",
                        str(target.id),
                        GraphReviewStatus.ACCEPTED,
                        reviewer="canonical-reviewer",
                        reason_code="identity_current_evidence",
                        reason="verified context-specific identity evidence",
                        artifact=path,
                        stdout=StringIO(),
                    )
                with self.assertRaises(CommandError) as caught:
                    self._map(source, canonical=target)
                self.assertIn(case["expected_code"], str(caught.exception))
                self.assertEqual(
                    KnowledgeRelationCandidate.objects.get(
                        source_version=self.q2_version,
                        predicate=GraphPredicate.HAS_SUBSIDIARY,
                    ).object_id,
                    source.id,
                )
                self.assertFalse(KnowledgeEntityReviewDecision.objects.filter(entity=source).exists())

    def test_candidate_collision_fails_atomically_and_preserves_both_occurrences(self):
        source_candidate = KnowledgeRelationCandidate.objects.get(
            source_version=self.q2_version,
            predicate=GraphPredicate.HAS_SUBSIDIARY,
        )
        collision = KnowledgeRelationCandidate.objects.create(
            tenant_key=source_candidate.tenant_key,
            corpus_id=source_candidate.corpus_id,
            subject=source_candidate.subject,
            predicate=source_candidate.predicate,
            object=self.canonical,
            source_version=source_candidate.source_version,
            source_chunk=source_candidate.source_chunk,
            reporting_period_end=source_candidate.reporting_period_end,
            attributes={"role": "conflicting same-version row", "raw_line": "different row"},
            extraction_method="test",
            extraction_version="test/v1",
            confidence=Decimal("0.7000"),
            graph_eligible=False,
            ineligibility_code="review_required",
            review_status=GraphReviewStatus.PENDING,
            access_policy_key="rights-pending",
        )
        source_id = source_candidate.object_id
        source_mention_ids = set(
            KnowledgeEntityMention.objects.filter(entity_id=source_id).values_list("id", flat=True)
        )
        with self.assertRaisesMessage(CommandError, "identity_mapping_candidate_key_collision"):
            self._map(source_candidate.object)
        source_candidate.refresh_from_db()
        collision.refresh_from_db()
        self.assertEqual(source_candidate.object_id, source_id)
        self.assertEqual(collision.object_id, self.canonical.id)
        self.assertEqual(set(KnowledgeEntityMention.objects.filter(entity_id=source_id).values_list("id", flat=True)), source_mention_ids)
        self.assertFalse(KnowledgeEntityReviewDecision.objects.filter(entity_id=source_id).exists())

    def test_null_period_release_key_collision_is_refused(self):
        candidate = KnowledgeRelationCandidate.objects.get(
            source_version=self.q2_version,
            predicate=GraphPredicate.HAS_SUBSIDIARY,
        )
        candidate.reporting_period_end = None
        candidate.save(update_fields=["reporting_period_end"])
        other_version = KnowledgeDocumentVersion.objects.create(
            document=self.q2_document,
            version_id="version-q2-other-observation",
            source_sha256=hashlib.sha256(b"other-source").hexdigest(),
            content_sha256=hashlib.sha256(b"other-content").hexdigest(),
            source_uri="urn:test:q2-other-observation",
            source_file="FPT_Q2_other.md",
            source_metadata=self.q2_version.source_metadata,
            page_count=1,
            parser_version="test",
            normalizer_version="test",
            chunker_version="test",
            lifecycle=KnowledgeDocumentVersion.Lifecycle.PUBLISHED,
            mechanical_acceptance=AcceptanceStatus.ACCEPTED,
            retrieval_acceptance=AcceptanceStatus.ACCEPTED,
            answer_acceptance=AcceptanceStatus.ACCEPTED,
            is_active=False,
        )
        other_chunk = KnowledgeChunk.objects.create(
            chunk_id="chunk-q2-other-observation",
            version=other_version,
            ordinal=0,
            content="Independent same-period assertion.",
            content_sha256=hashlib.sha256(b"other-chunk").hexdigest(),
            searchable=True,
        )
        KnowledgeRelationCandidate.objects.create(
            tenant_key="public",
            corpus_id=self.corpus_id,
            subject=self.subject,
            predicate=GraphPredicate.HAS_SUBSIDIARY,
            object=self.canonical,
            source_version=other_version,
            source_chunk=other_chunk,
            reporting_period_end=None,
            attributes={"role": "different assertion", "raw_line": "different source row"},
            extraction_method="test",
            extraction_version="test/v1",
            confidence=Decimal("0.7000"),
            graph_eligible=False,
            ineligibility_code="review_required",
            review_status=GraphReviewStatus.PENDING,
            access_policy_key="rights-pending",
        )
        source_id = candidate.object_id
        with self.assertRaisesMessage(CommandError, "identity_mapping_same_period_collision"):
            self._map(candidate.object)
        candidate.refresh_from_db()
        self.assertEqual(candidate.object_id, source_id)
        self.assertFalse(KnowledgeEntityReviewDecision.objects.filter(entity_id=source_id).exists())

    def test_terminal_source_coverage_and_published_source_candidate_are_refused(self):
        candidate = KnowledgeRelationCandidate.objects.get(
            source_version=self.q2_version,
            predicate=GraphPredicate.HAS_SUBSIDIARY,
        )
        coverage = KnowledgeRelationSetCoverage.objects.get(
            subject=self.subject,
            predicate=candidate.predicate,
            reporting_period_end=candidate.reporting_period_end,
        )
        coverage.review_status = GraphReviewStatus.ACCEPTED
        coverage.completeness_status = GraphCompletenessStatus.COMPLETE
        coverage.expected_cardinality = coverage.extracted_cardinality
        coverage.save(update_fields=["review_status", "completeness_status", "expected_cardinality"])
        source_id = candidate.object_id
        with self.assertRaisesMessage(CommandError, "identity_mapping_terminal_coverage"):
            self._map(candidate.object)
        candidate.refresh_from_db()
        self.assertEqual(candidate.object_id, source_id)

        coverage.review_status = GraphReviewStatus.PENDING
        coverage.completeness_status = GraphCompletenessStatus.PARTIAL
        coverage.expected_cardinality = None
        coverage.save(update_fields=["review_status", "completeness_status", "expected_cardinality"])
        staged_release = KnowledgeGraphRelease.objects.create(
            release_id="q2-source-proxy-staged",
            tenant_key="public",
            corpus_id=self.corpus_id,
            schema_version="ai-knowledge-graph/v1",
            extractor_version="test/v1",
            manifest_sha256=hashlib.sha256(b"staged-proxy-release").hexdigest(),
            manifest={"schema": "test"},
            status=GraphReleaseStatus.STAGED,
        )
        published_proxy_relation = KnowledgeRelation.objects.create(
            release=staged_release,
            source_candidate=candidate,
            subject=self.subject,
            predicate=candidate.predicate,
            object=candidate.object,
            reporting_period_end=candidate.reporting_period_end,
            attributes=dict(candidate.attributes),
            known_as_of=candidate.known_as_of,
            access_policy_key="public",
        )
        with self.assertRaisesMessage(CommandError, "identity_mapping_candidate_published"):
            self._map(candidate.object)
        published_proxy_relation.refresh_from_db()
        candidate.refresh_from_db()
        self.assertEqual(published_proxy_relation.object_id, source_id)
        self.assertEqual(candidate.object_id, source_id)
        self.assertFalse(KnowledgeEntityReviewDecision.objects.filter(entity_id=source_id).exists())

    def test_mapped_proxy_cannot_be_plainly_accepted_and_stale_review_replay_is_rejected(self):
        source = self._source_for(GraphPredicate.HAS_SUBSIDIARY)
        _result, _mapping_artifact = self._map(source)
        for decision in (GraphReviewStatus.ACCEPTED, GraphReviewStatus.REJECTED):
            plain_artifact = self._write_artifact(
                source.id,
                decision=decision,
                reviewer="mapping-reviewer",
                reason="same identity supported by reviewed source evidence",
            )
            with self.subTest(plain_decision=decision):
                with self.assertRaisesMessage(CommandError, "entity_already_mapped"):
                    call_command(
                        "review_graph_entity",
                        str(source.id),
                        decision,
                        reviewer="mapping-reviewer",
                        reason_code="identity_same_entity",
                        reason="same identity supported by reviewed source evidence",
                        artifact=plain_artifact,
                        stdout=StringIO(),
                    )
        source.refresh_from_db()
        self.assertEqual(source.review_status, GraphReviewStatus.PENDING)
        self.assertFalse(source.graph_eligible)

        ordinary = KnowledgeEntity.objects.create(
            tenant_key="public",
            corpus_id=self.corpus_id,
            entity_type=GraphEntityType.PERSON,
            canonical_name="Reviewer Replay Person",
            authority_kind="reviewed_identity",
            authority_ref="identity:review-replay-person",
        )
        accepted_artifact = self._write_artifact(
            ordinary.id,
            reviewer="reviewer-a",
            reason="accepted on current evidence",
        )
        call_command(
            "review_graph_entity",
            str(ordinary.id),
            GraphReviewStatus.ACCEPTED,
            reviewer="reviewer-a",
            reason_code="identity_accepted",
            reason="accepted on current evidence",
            artifact=accepted_artifact,
            stdout=StringIO(),
        )
        rejected_artifact = self._write_artifact(
            ordinary.id,
            decision=GraphReviewStatus.REJECTED,
            reviewer="reviewer-b",
            reason="later review rejected the identity",
        )
        call_command(
            "review_graph_entity",
            str(ordinary.id),
            GraphReviewStatus.REJECTED,
            reviewer="reviewer-b",
            reason_code="identity_rejected",
            reason="later review rejected the identity",
            artifact=rejected_artifact,
            stdout=StringIO(),
        )
        with self.assertRaisesMessage(CommandError, "entity_review_replay_stale"):
            call_command(
                "review_graph_entity",
                str(ordinary.id),
                GraphReviewStatus.ACCEPTED,
                reviewer="reviewer-a",
                reason_code="identity_accepted",
                reason="accepted on current evidence",
                artifact=accepted_artifact,
                stdout=StringIO(),
            )
        ordinary.refresh_from_db()
        self.assertEqual(ordinary.review_status, GraphReviewStatus.REJECTED)
        self.assertFalse(ordinary.graph_eligible)

    def test_mapped_source_occurrence_cannot_be_a_redirect_target(self):
        first_source = self._source_for(GraphPredicate.HAS_SUBSIDIARY)
        self._map(first_source)
        second_source = self._source_for(GraphPredicate.HAS_ASSOCIATE)
        # Simulate corrupt/directly-edited entity flags; the reviewed mapping audit
        # must still prevent a proxy from becoming another canonical target.
        first_source.review_status = GraphReviewStatus.ACCEPTED
        first_source.graph_eligible = True
        first_source.save(update_fields=["review_status", "graph_eligible"])
        with self.assertRaisesMessage(CommandError, "canonical_target_is_redirect"):
            self._map(second_source, canonical=first_source)
        second_candidate = KnowledgeRelationCandidate.objects.get(
            source_version=self.q2_version,
            predicate=GraphPredicate.HAS_ASSOCIATE,
        )
        self.assertEqual(second_candidate.object_id, second_source.id)
        self.assertFalse(KnowledgeEntityReviewDecision.objects.filter(entity=second_source).exists())

    def test_resolver_does_not_trust_metadata_without_matching_artifact(self):
        source = self._source_for(GraphPredicate.HAS_SUBSIDIARY)
        KnowledgeEntityReviewDecision.objects.create(
            entity=source,
            decision=GraphReviewStatus.ACCEPTED,
            reviewer_id="forged-reviewer",
            authority_kind_snapshot=source.authority_kind,
            authority_ref_snapshot=source.authority_ref,
            reason_code="forged_mapping",
            reason="metadata is not authority",
            artifact_path="",
            artifact_sha256="",
            metadata={
                "canonical_entity_id": str(self.canonical.id),
                "source_occurrence_id": str(source.id),
                "entity_graph_eligible_after_decision": False,
            },
        )
        with self.assertRaises(GraphIdentityResolutionError) as caught:
            resolve_reviewed_source_occurrence(source, database_alias="default")
        self.assertEqual(caught.exception.code, "source_mapping_review_invalid")

    def test_mapping_cannot_be_retargeted_and_changed_artifact_blocks_restage(self):
        source = self._source_for(GraphPredicate.HAS_SUBSIDIARY)
        result, mapping_artifact = self._map(source)
        original_decision_id = result["review_id"]
        original_candidate = KnowledgeRelationCandidate.objects.get(
            source_version=self.q2_version,
            predicate=GraphPredicate.HAS_SUBSIDIARY,
        )

        other_canonical = KnowledgeEntity.objects.create(
            tenant_key="public",
            corpus_id=self.corpus_id,
            entity_type=GraphEntityType.ORGANIZATION,
            canonical_name="Công ty Liên kết Alpha alternate candidate",
            authority_kind="reviewed_identity",
            authority_ref="identity:alternate-canonical",
        )
        other_artifact = self._write_artifact(
            other_canonical.id,
            reviewer="canonical-reviewer",
            reason="verified alternate canonical evidence",
        )
        call_command(
            "review_graph_entity",
            str(other_canonical.id),
            GraphReviewStatus.ACCEPTED,
            reviewer="canonical-reviewer",
            reason_code="identity_current_evidence",
            reason="verified alternate canonical evidence",
            artifact=other_artifact,
            stdout=StringIO(),
        )
        retarget_artifact = self._write_artifact(
            source.id,
            canonical_entity_id=other_canonical.id,
            reviewer="mapping-reviewer",
            reason="same identity supported by reviewed source evidence",
        )
        with self.assertRaisesMessage(CommandError, "identity_mapping_already_reviewed"):
            self._map(source, artifact=retarget_artifact, canonical=other_canonical)
        original_candidate.refresh_from_db()
        self.assertEqual(original_candidate.object_id, self.canonical.id)
        self.assertEqual(
            KnowledgeEntityReviewDecision.objects.filter(
                entity=source,
                metadata__has_key="canonical_entity_id",
            ).count(),
            1,
        )

        mapping_artifact.write_bytes(mapping_artifact.read_bytes() + b" ")
        with self.assertRaisesMessage(CommandError, "source_mapping_review_invalid"):
            StageGraphCandidatesCommand._persist("default", self.ticker, {self.tax_code}, self.rows)
        original_candidate.refresh_from_db()
        self.assertEqual(original_candidate.object_id, self.canonical.id)
        self.assertEqual(
            str(
                KnowledgeEntityReviewDecision.objects.get(
                    pk=original_decision_id,
                ).entity_id
            ),
            str(source.id),
        )

    def test_unmapped_pending_source_occurrence_restage_is_exactly_idempotent(self):
        candidate_snapshot = {
            str(candidate.id): (
                str(candidate.object_id),
                candidate.source_version_id,
                candidate.source_chunk_id,
                candidate.attributes,
                candidate.review_status,
                candidate.graph_eligible,
            )
            for candidate in KnowledgeRelationCandidate.objects.filter(source_version=self.q2_version)
        }
        source_ids = list(
            KnowledgeEntity.objects.filter(
                corpus_id=self.corpus_id,
                authority_kind="source_occurrence",
            ).values_list("id", flat=True)
        )
        entity_count_before = KnowledgeEntity.objects.filter(corpus_id=self.corpus_id).count()
        mention_snapshot = list(
            KnowledgeEntityMention.objects.filter(entity_id__in=source_ids)
            .order_by("id")
            .values_list("id", "entity_id", "chunk_id", "raw_text", "normalized_text", "source_locator")
        )
        coverage_snapshot = {
            str(coverage.id): (
                coverage.review_status,
                coverage.completeness_status,
                coverage.expected_cardinality,
                coverage.extracted_cardinality,
                coverage.evidence,
            )
            for coverage in KnowledgeRelationSetCoverage.objects.filter(
                subject=self.subject,
                reporting_period_end=date(2026, 6, 30),
            )
        }

        self.assertEqual(
            StageGraphCandidatesCommand._persist("default", self.ticker, {self.tax_code}, self.rows),
            0,
        )

        self.assertEqual(
            {
                str(candidate.id): (
                    str(candidate.object_id),
                    candidate.source_version_id,
                    candidate.source_chunk_id,
                    candidate.attributes,
                    candidate.review_status,
                    candidate.graph_eligible,
                )
                for candidate in KnowledgeRelationCandidate.objects.filter(source_version=self.q2_version)
            },
            candidate_snapshot,
        )
        self.assertEqual(KnowledgeEntity.objects.filter(corpus_id=self.corpus_id).count(), entity_count_before)
        self.assertEqual(
            list(
                KnowledgeEntityMention.objects.filter(entity_id__in=source_ids)
                .order_by("id")
                .values_list("id", "entity_id", "chunk_id", "raw_text", "normalized_text", "source_locator")
            ),
            mention_snapshot,
        )
        self.assertEqual(
            {
                str(coverage.id): (
                    coverage.review_status,
                    coverage.completeness_status,
                    coverage.expected_cardinality,
                    coverage.extracted_cardinality,
                    coverage.evidence,
                )
                for coverage in KnowledgeRelationSetCoverage.objects.filter(
                    subject=self.subject,
                    reporting_period_end=date(2026, 6, 30),
                )
            },
            coverage_snapshot,
        )

    def test_rejected_coverage_exact_replay_preserves_evidence_and_review_history(self):
        coverage = KnowledgeRelationSetCoverage.objects.get(
            subject=self.subject,
            predicate=GraphPredicate.HAS_SUBSIDIARY,
            reporting_period_end=date(2026, 6, 30),
        )
        reason = "synthetic source row set is intentionally rejected for replay regression"
        artifact = self._write_gate_artifact(
            gate="completeness",
            target_id=coverage.id,
            decision=GraphReviewStatus.REJECTED,
            reviewer="coverage-reviewer",
            reason=reason,
            expected_cardinality=1,
        )
        call_command(
            "review_graph_coverage",
            str(coverage.id),
            GraphReviewStatus.REJECTED,
            reviewer="coverage-reviewer",
            reason_code="coverage_source_rows_rejected",
            reason=reason,
            artifact=artifact,
            stdout=StringIO(),
        )
        coverage.refresh_from_db()
        before = (
            coverage.review_status,
            coverage.completeness_status,
            coverage.expected_cardinality,
            coverage.extracted_cardinality,
            coverage.evidence,
        )
        history_count = KnowledgeRelationSetReviewDecision.objects.filter(coverage=coverage).count()

        self.assertEqual(
            StageGraphCandidatesCommand._persist("default", self.ticker, {self.tax_code}, self.rows),
            0,
        )

        coverage.refresh_from_db()
        self.assertEqual(
            (
                coverage.review_status,
                coverage.completeness_status,
                coverage.expected_cardinality,
                coverage.extracted_cardinality,
                coverage.evidence,
            ),
            before,
        )
        self.assertEqual(KnowledgeRelationSetReviewDecision.objects.filter(coverage=coverage).count(), history_count)

    def test_accepted_coverage_rejects_same_count_version_and_chunk_drift_atomically(self):
        coverage = KnowledgeRelationSetCoverage.objects.get(
            subject=self.subject,
            predicate=GraphPredicate.HAS_SUBSIDIARY,
            reporting_period_end=date(2026, 6, 30),
        )
        self._accept_coverage(coverage)
        coverage.refresh_from_db()
        stored = (
            coverage.review_status,
            coverage.completeness_status,
            coverage.expected_cardinality,
            coverage.extracted_cardinality,
            coverage.evidence,
        )
        candidate_ids = set(
            KnowledgeRelationCandidate.objects.filter(corpus_id=self.corpus_id).values_list("id", flat=True)
        )
        occurrence_ids = set(
            KnowledgeEntity.objects.filter(
                corpus_id=self.corpus_id,
                authority_kind="source_occurrence",
            ).values_list("id", flat=True)
        )
        mention_ids = set(KnowledgeEntityMention.objects.values_list("id", flat=True))
        source = self._create_source(
            period_end=date(2026, 6, 30),
            official_published_at="2026-08-15T00:00:00+07:00",
            source_suffix="q2-coverage-drift",
            chunk_content="Changed source version and chunk for same-count coverage drift.",
            document=self.q2_document,
        )
        drifted_row = next(row for row in self.rows if row[5].predicate == GraphPredicate.HAS_SUBSIDIARY)
        drifted_rows = [(source[0], source[1], source[2], source[1].source_metadata, (), drifted_row[5])]

        with self.assertRaisesMessage(CommandError, "terminal coverage evidence drift detected"):
            StageGraphCandidatesCommand._persist(
                "default",
                self.ticker,
                {self.tax_code},
                drifted_rows,
            )

        coverage.refresh_from_db()
        self.assertEqual(
            (
                coverage.review_status,
                coverage.completeness_status,
                coverage.expected_cardinality,
                coverage.extracted_cardinality,
                coverage.evidence,
            ),
            stored,
        )
        self.assertEqual(
            set(KnowledgeRelationCandidate.objects.filter(corpus_id=self.corpus_id).values_list("id", flat=True)),
            candidate_ids,
        )
        self.assertEqual(
            set(
                KnowledgeEntity.objects.filter(
                    corpus_id=self.corpus_id,
                    authority_kind="source_occurrence",
                ).values_list("id", flat=True)
            ),
            occurrence_ids,
        )
        self.assertEqual(set(KnowledgeEntityMention.objects.values_list("id", flat=True)), mention_ids)

    def test_legacy_canonical_q1_exact_source_row_replay_reuses_candidate_and_coverage(self):
        document, version, chunk, extracted, candidate = self._create_legacy_q1_assertion()
        self.assertEqual(candidate.object_id, self.canonical.id)
        self.assertEqual(candidate.source_version_id, version.id)
        self.assertEqual(candidate.source_chunk_id, chunk.pk)
        self.assertEqual(candidate.attributes["raw_line"], extracted.raw_line)
        self.assertEqual(candidate.extraction_method, "deterministic_table")
        self.assertEqual(candidate.extraction_version, DETERMINISTIC_EXTRACTOR_VERSION)
        coverage = KnowledgeRelationSetCoverage.objects.create(
            tenant_key="public",
            corpus_id=self.corpus_id,
            subject=self.subject,
            predicate=GraphPredicate.HAS_ASSOCIATE,
            reporting_period_end=document.period_end,
            expected_cardinality=None,
            extracted_cardinality=1,
            completeness_status=GraphCompletenessStatus.PARTIAL,
            review_status=GraphReviewStatus.PENDING,
            evidence=[
                {
                    "candidate_id": str(candidate.id),
                    "document_version_id": version.version_id,
                    "chunk_id": chunk.chunk_id,
                }
            ],
        )
        self._accept_coverage(coverage)
        candidate_before = (
            str(candidate.id),
            candidate.object_id,
            candidate.source_version_id,
            candidate.source_chunk_id,
            candidate.attributes,
            candidate.review_status,
        )
        coverage.refresh_from_db()
        coverage_before = (
            coverage.review_status,
            coverage.completeness_status,
            coverage.expected_cardinality,
            coverage.extracted_cardinality,
            coverage.evidence,
        )
        history_count = KnowledgeRelationSetReviewDecision.objects.filter(coverage=coverage).count()
        candidate_count = KnowledgeRelationCandidate.objects.count()
        occurrence_count = KnowledgeEntity.objects.filter(
            corpus_id=self.corpus_id,
            authority_kind="source_occurrence",
        ).count()
        mention_ids = set(KnowledgeEntityMention.objects.values_list("id", flat=True))
        row = (document, version, chunk, version.source_metadata, (), extracted)

        self.assertEqual(
            StageGraphCandidatesCommand._persist("default", self.ticker, {self.tax_code}, [row]),
            0,
        )

        candidate.refresh_from_db()
        coverage.refresh_from_db()
        self.assertEqual(
            (
                str(candidate.id),
                candidate.object_id,
                candidate.source_version_id,
                candidate.source_chunk_id,
                candidate.attributes,
                candidate.review_status,
            ),
            candidate_before,
        )
        self.assertEqual(KnowledgeRelationCandidate.objects.count(), candidate_count)
        self.assertEqual(
            KnowledgeEntity.objects.filter(
                corpus_id=self.corpus_id,
                authority_kind="source_occurrence",
            ).count(),
            occurrence_count,
        )
        self.assertEqual(set(KnowledgeEntityMention.objects.values_list("id", flat=True)), mention_ids)
        self.assertEqual(
            (
                coverage.review_status,
                coverage.completeness_status,
                coverage.expected_cardinality,
                coverage.extracted_cardinality,
                coverage.evidence,
            ),
            coverage_before,
        )
        self.assertEqual(KnowledgeRelationSetReviewDecision.objects.filter(coverage=coverage).count(), history_count)

    def test_ambiguous_legacy_q1_exact_source_rows_fail_closed(self):
        _document, version, chunk, extracted, first = self._create_legacy_q1_assertion()
        alternate = KnowledgeEntity.objects.create(
            tenant_key="public",
            corpus_id=self.corpus_id,
            entity_type=GraphEntityType.ORGANIZATION,
            canonical_name="Công ty Liên kết Alpha alternate",
            authority_kind="reviewed_identity",
            authority_ref="identity:legacy-q1-alternate",
        )
        second = KnowledgeRelationCandidate.objects.create(
            tenant_key="public",
            corpus_id=self.corpus_id,
            subject=self.subject,
            predicate=first.predicate,
            object=alternate,
            source_version=version,
            source_chunk=chunk,
            reporting_period_end=version.document.period_end,
            valid_from=first.valid_from,
            valid_to=first.valid_to,
            known_as_of=first.known_as_of,
            attributes=dict(first.attributes),
            extraction_method=first.extraction_method,
            extraction_version=first.extraction_version,
            confidence=first.confidence,
            graph_eligible=False,
            ineligibility_code="review_required",
            review_status=GraphReviewStatus.PENDING,
            access_policy_key="rights-pending",
        )
        self.assertEqual(first.source_version_id, second.source_version_id)
        self.assertEqual(first.source_chunk_id, second.source_chunk_id)
        self.assertEqual(first.attributes["raw_line"], second.attributes["raw_line"])

        with self.assertRaisesMessage(CommandError, "exact_source_observation_ambiguous"):
            StageGraphCandidatesCommand._persist(
                "default",
                self.ticker,
                {self.tax_code},
                [(version.document, version, chunk, version.source_metadata, (), extracted)],
            )

        self.assertEqual(
            set(
                KnowledgeRelationCandidate.objects.filter(
                    source_version=version,
                    source_chunk=chunk,
                ).values_list("id", flat=True)
            ),
            {first.id, second.id},
        )
        self.assertFalse(
            KnowledgeRelationSetCoverage.objects.filter(
                subject=self.subject,
                predicate=GraphPredicate.HAS_ASSOCIATE,
                reporting_period_end=version.document.period_end,
            ).exists()
        )

    def test_conflicting_legacy_q1_assertion_fails_closed(self):
        _document, version, chunk, extracted, candidate = self._create_legacy_q1_assertion()
        candidate.attributes = {**candidate.attributes, "role": "different legacy interpretation"}
        candidate.save(update_fields=["attributes"])
        candidate_count = KnowledgeRelationCandidate.objects.count()

        with self.assertRaisesMessage(CommandError, "exact_source_observation_conflict"):
            StageGraphCandidatesCommand._persist(
                "default",
                self.ticker,
                {self.tax_code},
                [(version.document, version, chunk, version.source_metadata, (), extracted)],
            )

        candidate.refresh_from_db()
        self.assertEqual(candidate.attributes["role"], "different legacy interpretation")
        self.assertEqual(KnowledgeRelationCandidate.objects.count(), candidate_count)
        self.assertFalse(
            KnowledgeRelationSetCoverage.objects.filter(
                subject=self.subject,
                predicate=GraphPredicate.HAS_ASSOCIATE,
                reporting_period_end=version.document.period_end,
            ).exists()
        )

    def test_unverified_legacy_exact_q1_endpoint_fails_closed(self):
        unverified = KnowledgeEntity.objects.create(
            tenant_key="public",
            corpus_id=self.corpus_id,
            entity_type=GraphEntityType.ORGANIZATION,
            canonical_name=self.entity_name,
            authority_kind="derived_document_name",
            authority_ref="derived:q1:alpha",
            review_status=GraphReviewStatus.PENDING,
            graph_eligible=False,
        )
        _document, version, chunk, extracted, candidate = self._create_legacy_q1_assertion(
            object_entity=unverified,
        )
        candidate_count = KnowledgeRelationCandidate.objects.count()

        with self.assertRaisesMessage(CommandError, "exact_source_observation_endpoint_unverified"):
            StageGraphCandidatesCommand._persist(
                "default",
                self.ticker,
                {self.tax_code},
                [(version.document, version, chunk, version.source_metadata, (), extracted)],
            )

        self.assertEqual(KnowledgeRelationCandidate.objects.count(), candidate_count)
        self.assertEqual(candidate.object_id, unverified.id)
        self.assertFalse(
            KnowledgeRelationSetCoverage.objects.filter(
                subject=self.subject,
                predicate=GraphPredicate.HAS_ASSOCIATE,
                reporting_period_end=version.document.period_end,
            ).exists()
        )

    def test_q2_exact_restage_after_mapping_to_accepted_q1_occurrence_reuses_rows(self):
        _q1_document, q1_version, q1_chunk, q1_source = self._create_q1_source_occurrence_target()
        q2_source = self._source_for(GraphPredicate.HAS_SUBSIDIARY)
        q2_candidate = KnowledgeRelationCandidate.objects.get(
            source_version=self.q2_version,
            predicate=GraphPredicate.HAS_SUBSIDIARY,
        )
        mapping_result, _artifact = self._map(q2_source, canonical=q1_source)
        self.assertEqual(mapping_result["canonical_entity_id"], str(q1_source.id))
        self.assertEqual(q1_source.authority_kind, "source_occurrence")
        self.assertEqual(q1_source.authority_ref, source_occurrence_authority_ref(
            "organization",
            self.entity_name,
            source_version_id=q1_version.version_id,
            source_chunk_id=q1_chunk.chunk_id,
            raw_line="| 1 | Công ty Liên kết Alpha | Công ty con | 51% |",
        ))
        q2_candidate.refresh_from_db()
        self.assertEqual(q2_candidate.object_id, q1_source.id)
        candidate_ids = set(
            KnowledgeRelationCandidate.objects.filter(source_version=self.q2_version).values_list("id", flat=True)
        )
        source_entity_ids = set(
            KnowledgeEntity.objects.filter(
                corpus_id=self.corpus_id,
                authority_kind="source_occurrence",
            ).values_list("id", flat=True)
        )
        mention_ids = set(KnowledgeEntityMention.objects.values_list("id", flat=True))
        decision_ids = set(KnowledgeEntityReviewDecision.objects.values_list("id", flat=True))
        coverage_evidence = {
            str(coverage.id): coverage.evidence
            for coverage in KnowledgeRelationSetCoverage.objects.filter(
                subject=self.subject,
                reporting_period_end=date(2026, 6, 30),
            )
        }

        self.assertEqual(
            StageGraphCandidatesCommand._persist("default", self.ticker, {self.tax_code}, self.rows),
            0,
        )

        q2_candidate.refresh_from_db()
        self.assertEqual(q2_candidate.object_id, q1_source.id)
        self.assertEqual(
            set(KnowledgeRelationCandidate.objects.filter(source_version=self.q2_version).values_list("id", flat=True)),
            candidate_ids,
        )
        self.assertEqual(
            set(
                KnowledgeEntity.objects.filter(
                    corpus_id=self.corpus_id,
                    authority_kind="source_occurrence",
                ).values_list("id", flat=True)
            ),
            source_entity_ids,
        )
        self.assertEqual(set(KnowledgeEntityMention.objects.values_list("id", flat=True)), mention_ids)
        self.assertEqual(set(KnowledgeEntityReviewDecision.objects.values_list("id", flat=True)), decision_ids)
        self.assertEqual(
            {
                str(coverage.id): coverage.evidence
                for coverage in KnowledgeRelationSetCoverage.objects.filter(
                    subject=self.subject,
                    reporting_period_end=date(2026, 6, 30),
                )
            },
            coverage_evidence,
        )

    def test_tampered_mapping_blocks_relation_acceptance_but_rejection_still_works(self):
        source = self._source_for(GraphPredicate.HAS_SUBSIDIARY)
        _result, mapping_artifact = self._map(source)
        candidate = KnowledgeRelationCandidate.objects.get(
            source_version=self.q2_version,
            predicate=GraphPredicate.HAS_SUBSIDIARY,
        )
        candidate_state = (candidate.object_id, candidate.review_status, candidate.graph_eligible, candidate.ineligibility_code)
        mapping_artifact.write_bytes(mapping_artifact.read_bytes() + b" ")

        accept_reason = "attempt relation acceptance with tampered identity receipt"
        accept_artifact = self._write_gate_artifact(
            gate="relation",
            target_id=candidate.id,
            reviewer="relation-reviewer",
            reason=accept_reason,
        )
        with self.assertRaisesMessage(CommandError, "source_mapping_review_invalid"):
            call_command(
                "review_graph_candidate",
                str(candidate.id),
                GraphReviewStatus.ACCEPTED,
                reviewer="relation-reviewer",
                reason_code="relation_source_checked",
                reason=accept_reason,
                artifact=accept_artifact,
                stdout=StringIO(),
            )

        candidate.refresh_from_db()
        self.assertEqual(
            (candidate.object_id, candidate.review_status, candidate.graph_eligible, candidate.ineligibility_code),
            candidate_state,
        )
        self.assertFalse(KnowledgeRelationReviewDecision.objects.filter(candidate=candidate).exists())

        reject_reason = "relation row rejected despite unavailable identity proof"
        reject_artifact = self._write_gate_artifact(
            gate="relation",
            target_id=candidate.id,
            decision=GraphReviewStatus.REJECTED,
            reviewer="relation-reviewer",
            reason=reject_reason,
        )
        call_command(
            "review_graph_candidate",
            str(candidate.id),
            GraphReviewStatus.REJECTED,
            reviewer="relation-reviewer",
            reason_code="relation_source_rejected",
            reason=reject_reason,
            artifact=reject_artifact,
            stdout=StringIO(),
        )
        candidate.refresh_from_db()
        self.assertEqual(candidate.review_status, GraphReviewStatus.REJECTED)
        self.assertFalse(candidate.graph_eligible)
        self.assertEqual(candidate.ineligibility_code, "relation_rejected")
        self.assertEqual(
            KnowledgeRelationReviewDecision.objects.filter(candidate=candidate).values_list("decision", flat=True).get(),
            GraphReviewStatus.REJECTED,
        )

    def test_tampered_mapping_after_relation_acceptance_blocks_release_atomically(self):
        source = self._source_for(GraphPredicate.HAS_SUBSIDIARY)
        _result, mapping_artifact = self._map(source)
        candidate = KnowledgeRelationCandidate.objects.get(
            source_version=self.q2_version,
            predicate=GraphPredicate.HAS_SUBSIDIARY,
        )
        self._review_source_gates(self.q2_version)
        self._accept_relation_candidate(candidate)
        coverage = KnowledgeRelationSetCoverage.objects.get(
            subject=self.subject,
            predicate=GraphPredicate.HAS_SUBSIDIARY,
            reporting_period_end=date(2026, 6, 30),
        )
        self._accept_coverage(coverage)
        self.q1_release.refresh_from_db()
        mapping_artifact.write_bytes(mapping_artifact.read_bytes() + b" ")

        with self.assertRaisesMessage(CommandError, "source_mapping_review_invalid"):
            call_command(
                "publish_graph_release",
                release_id="tampered-q2-identity-release",
                corpus_id=self.corpus_id,
                ticker=[self.ticker],
                period=["2026-06-30"],
                activate=True,
                replace_active=True,
                stdout=StringIO(),
            )

        self.q1_release.refresh_from_db()
        self.assertEqual(self.q1_release.status, GraphReleaseStatus.ACTIVE)
        self.assertFalse(
            KnowledgeGraphRelease.objects.filter(release_id="tampered-q2-identity-release").exists()
        )
        candidate.refresh_from_db()
        self.assertTrue(candidate.graph_eligible)
        self.assertEqual(candidate.review_status, GraphReviewStatus.ACCEPTED)

    def _make_combined_release_for_query(self):
        """Activate an isolated combined release after an independent relation review fixture."""

        q2_candidate = KnowledgeRelationCandidate.objects.get(
            source_version=self.q2_version,
            predicate=GraphPredicate.HAS_SUBSIDIARY,
        )
        self._review_source_gates(self.q2_version)
        self._accept_relation_candidate(q2_candidate)
        coverage = KnowledgeRelationSetCoverage.objects.get(
            subject=self.subject,
            predicate=GraphPredicate.HAS_SUBSIDIARY,
            reporting_period_end=date(2026, 6, 30),
        )
        self._accept_coverage(coverage)
        output = StringIO()
        call_command(
            "publish_graph_release",
            release_id="q1-q2-identity-combined",
            corpus_id=self.corpus_id,
            ticker=[self.ticker],
            period=["2026-03-31", "2026-06-30"],
            activate=True,
            replace_active=True,
            stdout=output,
        )
        self.assertTrue(json.loads(output.getvalue())["activated"])

    def test_exact_period_repository_queries_keep_same_canonical_id_and_distinct_evidence(self):
        source = self._source_for(GraphPredicate.HAS_SUBSIDIARY)
        self._map(source)
        q1_before = self._relation_snapshot(self.q1_relation)
        q1_evidence_before = self._evidence_snapshot(self.q1_evidence)
        self._make_combined_release_for_query()
        repository = ActiveGraphRepository(database_alias="default", access_allowed=lambda key: key == "public")
        q1 = repository.find_one_hop(
            tenant_key="public",
            corpus_id=self.corpus_id,
            subject_id=str(self.subject.id),
            predicate=GraphPredicate.HAS_SUBSIDIARY,
            as_of=date(2026, 3, 31),
            reporting_period_end=date(2026, 3, 31),
        )
        q2 = repository.find_one_hop(
            tenant_key="public",
            corpus_id=self.corpus_id,
            subject_id=str(self.subject.id),
            predicate=GraphPredicate.HAS_SUBSIDIARY,
            as_of=date(2026, 6, 30),
            reporting_period_end=date(2026, 6, 30),
        )
        self.assertEqual(len(q1), 1)
        self.assertEqual(len(q2), 1)
        self.assertEqual(q1[0].object_id, str(self.canonical.id))
        self.assertEqual(q2[0].object_id, str(self.canonical.id))
        self.assertEqual(q1[0].attributes["role"], "Q1 subsidiary role")
        self.assertEqual(q2[0].attributes["role"], "Q2 subsidiary role")
        self.assertEqual(q1[0].reporting_period_end, date(2026, 3, 31))
        self.assertEqual(q2[0].reporting_period_end, date(2026, 6, 30))
        self.assertEqual(q1[0].evidence[0]["document_version_id"], self.q1_version.version_id)
        self.assertEqual(q2[0].evidence[0]["document_version_id"], self.q2_version.version_id)
        default_query = repository.find_one_hop(
            tenant_key="public",
            corpus_id=self.corpus_id,
            subject_id=str(self.subject.id),
            predicate=GraphPredicate.HAS_SUBSIDIARY,
            as_of=date(2026, 6, 30),
        )
        self.assertEqual(len(default_query), 1)
        self.assertEqual(default_query[0].object_id, str(self.canonical.id))
        self.q1_relation.refresh_from_db()
        self.q1_evidence.refresh_from_db()
        self.assertEqual(self._relation_snapshot(self.q1_relation), q1_before)
        self.assertEqual(self._evidence_snapshot(self.q1_evidence), q1_evidence_before)
