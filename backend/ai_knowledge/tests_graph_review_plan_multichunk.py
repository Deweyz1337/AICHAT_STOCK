from __future__ import annotations

import json
import os
import sys
import unittest
from decimal import Decimal
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from datetime import date

import django
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from jsonschema import Draft202012Validator, FormatChecker


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.test_sqlite_settings")
django.setup()

from ai_knowledge.management.commands.apply_graph_review_plan import (  # noqa: E402
    validate_multichunk_candidate_completeness,
    validate_relation_set_chunks,
)
from ai_knowledge.models import (  # noqa: E402
    AcceptanceStatus,
    GraphCompletenessStatus,
    GraphEntityType,
    GraphPredicate,
    KnowledgeChunk,
    KnowledgeDocument,
    KnowledgeDocumentVersion,
    KnowledgeEntity,
    KnowledgeRelationCandidate,
    KnowledgeRelationSetCoverage,
)


SCHEMA = json.loads(
    (
        Path(__file__).resolve().parents[2]
        / "contracts"
        / "ai_knowledge"
        / "v1"
        / "graph_review_plan.schema.json"
    ).read_text(encoding="utf-8")
)


def relation_set(**overrides):
    value = {
        "predicate": "HAS_BOARD_MEMBER",
        "reporting_period_end": "2025-12-31",
        "chunk_id": "a" * 64,
        "expected_cardinality": 1,
        "relation_reason": "Exact source row",
        "completeness_reason": "Exact closed roster",
    }
    value.update(overrides)
    return value


def full_plan(relation_sets):
    return {
        "schema": "ai-knowledge-graph-review-plan/v1",
        "plan_id": "test",
        "tenant_key": "public",
        "corpus_id": "corpus",
        "reviewer_id": "reviewer",
        "identity_reason": "identity",
        "rights_policy": "approved-test",
        "rights_scope": "local",
        "rights_reason": "rights",
        "sources": [{
            "version_id": "sha256:" + "1" * 64,
            "official_url": "https://example.test/source",
            "official_known_as_of": "2026-09-09T00:00:00+07:00",
            "temporal_reason": "date",
            "relation_sets": relation_sets,
        }],
    }


class MultiChunkReviewPlanContractTests(unittest.TestCase):
    def assert_schema_invalid(self, relation_sets):
        errors = list(Draft202012Validator(SCHEMA, format_checker=FormatChecker()).iter_errors(full_plan(relation_sets)))
        self.assertTrue(errors)
        self.assertTrue(any("relation_sets" in list(error.path) for error in errors if error.path))

    def test_old_singular_relation_set_remains_valid(self):
        errors = list(Draft202012Validator(SCHEMA, format_checker=FormatChecker()).iter_errors(full_plan([relation_set()])))
        self.assertEqual(errors, [])

    def test_plural_relation_set_is_valid_and_both_fields_are_rejected(self):
        plural = relation_set(chunk_id=None, chunk_ids=["a" * 64, "b" * 64])
        plural.pop("chunk_id")
        errors = list(Draft202012Validator(SCHEMA, format_checker=FormatChecker()).iter_errors(full_plan([plural])))
        self.assertEqual(errors, [])
        self.assert_schema_invalid([{**relation_set(), "chunk_ids": ["b" * 64]}])
        self.assert_schema_invalid([{**relation_set(), "chunk_id": None, "chunk_ids": []}])
        duplicate = relation_set(chunk_id=None, chunk_ids=["a" * 64, "a" * 64])
        duplicate.pop("chunk_id")
        self.assert_schema_invalid([duplicate])

    def test_missing_or_mixed_version_chunk_is_rejected_before_candidate_filter(self):
        relation = {"chunk_ids": ["a" * 64, "b" * 64]}
        chunks = [SimpleNamespace(chunk_id="a" * 64, version_id="version-a")]
        with self.assertRaisesRegex(CommandError, "nonexistent"):
            validate_relation_set_chunks(relation, chunks, version_id="version-a")
        chunks.append(SimpleNamespace(chunk_id="b" * 64, version_id="version-b"))
        with self.assertRaisesRegex(CommandError, "another version"):
            validate_relation_set_chunks(relation, chunks, version_id="version-a")

    def test_duplicate_chunk_ids_are_rejected_even_without_schema_validation(self):
        with self.assertRaisesRegex(CommandError, "unique"):
            validate_relation_set_chunks(
                {"chunk_ids": ["a" * 64, "a" * 64]},
                [SimpleNamespace(chunk_id="a" * 64, version_id="version-a")],
                version_id="version-a",
            )

    def test_plural_mode_rejects_unselected_same_period_candidate(self):
        selected = [SimpleNamespace(id="selected", source_chunk_id="a" * 64)]
        all_candidates = selected + [SimpleNamespace(id="omitted", source_chunk_id="z" * 64)]
        with self.assertRaisesRegex(CommandError, "omits candidate"):
            validate_multichunk_candidate_completeness(
                selected,
                all_candidates,
                selected_chunk_ids=["a" * 64, "b" * 64],
                expected_cardinality=1,
            )

    def test_closure_only_selected_chunk_can_be_evidence(self):
        selected = [SimpleNamespace(id="selected", source_chunk_id="a" * 64)]
        validate_multichunk_candidate_completeness(
            selected,
            selected,
            selected_chunk_ids=["a" * 64, "b" * 64],
            expected_cardinality=1,
        )


class MultiChunkReviewPlanCommandTests(TestCase):
    databases = {"default"}

    def setUp(self):
        self.temp_dir = TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        document = KnowledgeDocument.objects.create(
            tenant_key="public", corpus_id="multichunk-plan-corpus", ticker="FPT",
            period_end=date(2025, 12, 31), report_type="annual", consolidated=True,
        )
        self.version = KnowledgeDocumentVersion.objects.create(
            document=document, version_id="sha256:" + "1" * 64,
            source_sha256="2" * 64, content_sha256="3" * 64,
            source_uri="urn:sha256:" + "2" * 64, source_file="FPT.pdf",
            source_metadata={}, page_count=2, parser_version="test",
            normalizer_version="test", chunker_version="test", lifecycle="published",
            mechanical_acceptance=AcceptanceStatus.ACCEPTED,
            retrieval_acceptance=AcceptanceStatus.ACCEPTED,
            answer_acceptance=AcceptanceStatus.ACCEPTED, is_active=True,
        )
        self.chunk_a = self._chunk("a" * 64, 0, 1)
        self.chunk_b = self._chunk("b" * 64, 1, 2)
        self.chunk_c = self._chunk("c" * 64, 2, 3)
        self.subject = KnowledgeEntity.objects.create(
            tenant_key="public", corpus_id="multichunk-plan-corpus",
            entity_type=GraphEntityType.ISSUER, canonical_name="Công ty Cổ phần FPT",
            authority_kind="document_metadata_tax_code", authority_ref="tax_code:0101248141",
        )
        self.candidate_a = self._candidate(self._person("A"), self.chunk_a)
        self.candidate_b = self._candidate(self._person("B"), self.chunk_b)
        KnowledgeRelationSetCoverage.objects.create(
            tenant_key="public", corpus_id="multichunk-plan-corpus", subject=self.subject,
            predicate=GraphPredicate.HAS_BOARD_MEMBER, reporting_period_end=date(2025, 12, 31),
            expected_cardinality=2, extracted_cardinality=2,
            completeness_status=GraphCompletenessStatus.PARTIAL,
        )

    def _chunk(self, chunk_id, ordinal, page):
        return KnowledgeChunk.objects.create(
            chunk_id=chunk_id, version=self.version, ordinal=ordinal,
            page_start=page, page_end=page, content=f"Hội đồng quản trị | row {ordinal}",
            content_sha256="0" * 64, searchable=True,
        )

    def _person(self, suffix):
        return KnowledgeEntity.objects.create(
            tenant_key="public", corpus_id="multichunk-plan-corpus", entity_type=GraphEntityType.PERSON,
            canonical_name=f"Ông Person {suffix}", authority_kind="derived_document_name",
            authority_ref=f"derived:person:{suffix}",
        )

    def _candidate(self, person, source_chunk):
        return KnowledgeRelationCandidate.objects.create(
            tenant_key="public", corpus_id="multichunk-plan-corpus", subject=self.subject,
            predicate=GraphPredicate.HAS_BOARD_MEMBER, object=person,
            source_version=self.version, source_chunk=source_chunk,
            reporting_period_end=date(2025, 12, 31), attributes={"role": "Thành viên"},
            extraction_method="test", extraction_version="test/v1", confidence=Decimal("0.9500"),
        )

    def _plan(self, chunk_ids, expected=2):
        return {
            "schema": "ai-knowledge-graph-review-plan/v1", "plan_id": "multichunk-test",
            "tenant_key": "public", "corpus_id": "multichunk-plan-corpus", "reviewer_id": "reviewer",
            "identity_reason": "identity", "rights_policy": "approved-test", "rights_scope": "local",
            "rights_reason": "rights", "sources": [{
                "version_id": self.version.version_id, "official_url": "https://example.test/FPT.pdf",
                "official_known_as_of": "2026-09-09T00:00:00+07:00", "temporal_reason": "DRAFT test date",
                "relation_sets": [{
                    "predicate": "HAS_BOARD_MEMBER", "reporting_period_end": "2025-12-31",
                    "chunk_ids": chunk_ids, "expected_cardinality": expected,
                    "relation_reason": "DRAFT exact rows across selected chunks",
                    "completeness_reason": "DRAFT exact total and coverage cardinality",
                }],
            }],
        }

    def _run(self, plan, name):
        plan_path = Path(self.temp_dir.name) / f"{name}.json"
        artifact_dir = Path(self.temp_dir.name) / f"{name}-artifacts"
        plan_path.write_text(json.dumps(plan), encoding="utf-8")
        output = StringIO()
        call_command("apply_graph_review_plan", plan=plan_path, artifact_dir=artifact_dir, stdout=output)
        return json.loads(output.getvalue()), artifact_dir

    def test_dry_run_resolves_all_candidates_and_binds_all_selected_chunk_evidence(self):
        result, artifact_dir = self._run(
            self._plan([self.chunk_a.chunk_id, self.chunk_b.chunk_id, self.chunk_c.chunk_id]),
            "good",
        )
        self.assertEqual(result["mode"], "dry-run")
        self.assertEqual(result["resolved"]["relation_candidates"], 2)
        self.assertEqual(result["resolved"]["complete_relation_sets"], 1)
        relation_artifacts = []
        for path in artifact_dir.glob("*.json"):
            value = json.loads(path.read_text(encoding="utf-8"))
            if value.get("gate") == "relation":
                relation_artifacts.append(value)
        self.assertEqual(len(relation_artifacts), 2)
        for artifact in relation_artifacts:
            self.assertIn(f"chunk:{self.chunk_a.chunk_id}", artifact["evidence_artifacts"])
            self.assertIn(f"chunk:{self.chunk_b.chunk_id}", artifact["evidence_artifacts"])
            self.assertIn(f"chunk:{self.chunk_c.chunk_id}", artifact["evidence_artifacts"])

    def test_dry_run_rejects_missing_mixed_and_omitted_candidates(self):
        with self.assertRaisesRegex(CommandError, "nonexistent"):
            self._run(self._plan([self.chunk_a.chunk_id, "e" * 64]), "missing")

        other_document = KnowledgeDocument.objects.create(
            tenant_key="public", corpus_id="multichunk-plan-corpus", ticker="FPT",
            period_end=date(2024, 12, 31), report_type="annual", consolidated=True,
        )
        other_version = KnowledgeDocumentVersion.objects.create(
            document=other_document, version_id="sha256:" + "4" * 64,
            source_sha256="5" * 64, content_sha256="6" * 64,
            source_uri="urn:sha256:" + "5" * 64, source_file="FPT-2024.pdf",
            source_metadata={}, page_count=1, parser_version="test", normalizer_version="test",
            chunker_version="test", lifecycle="published",
            mechanical_acceptance=AcceptanceStatus.ACCEPTED,
            retrieval_acceptance=AcceptanceStatus.ACCEPTED,
            answer_acceptance=AcceptanceStatus.ACCEPTED, is_active=True,
        )
        mixed = KnowledgeChunk.objects.create(
            chunk_id="d" * 64, version=other_version, ordinal=0, page_start=1, page_end=1,
            content="other", content_sha256="7" * 64, searchable=True,
        )
        with self.assertRaisesRegex(CommandError, "another version"):
            self._run(self._plan([self.chunk_a.chunk_id, mixed.chunk_id]), "mixed")

        self._candidate(self._person("C"), self.chunk_c)
        with self.assertRaisesRegex(CommandError, "omits candidate"):
            self._run(self._plan([self.chunk_a.chunk_id, self.chunk_b.chunk_id]), "omitted")


if __name__ == "__main__":
    unittest.main()
