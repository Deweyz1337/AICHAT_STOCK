from __future__ import annotations

import json
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from datetime import date

from django.db import transaction
from django.test import TestCase as DjangoTestCase

from ai_knowledge.application.company_scope_reconciliation import (
    CompanyScopeExecutionError,
    PROPOSAL_SCHEMA,
    REVIEWER_ID,
    _candidate_row_snapshot,
    _projection,
    _source_chunks,
    apply_all,
    load_proposal,
    validate_all,
)
from ai_knowledge.application.graph_staging import authority_ref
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
    KnowledgeRelationCandidate,
    KnowledgeRelationSetCoverage,
)


class CompanyScopeReconciliationCommandTests(TestCase):
    def test_proposal_loader_requires_exact_safe_membership_proof(self):
        payload = {
            "schema": PROPOSAL_SCHEMA,
            "apply_performed": False,
            "database": {"host": "127.0.0.1", "port": "15434", "name": "tradingweb_knowledge_r2_evaluation_1103_20260829"},
            "reviewer_id": "codex-local-company-scope-reconciliation-luna-high",
            "plans": [{"ticker": "VFG", "membership_audit": {"remaining_matches_projected_source": False}, "safe_to_apply_by_operator": False}],
        }
        with TemporaryDirectory() as directory:
            path = Path(directory) / "proposal.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaises(CompanyScopeExecutionError):
                load_proposal(path)

    def test_command_is_atomic_locked_pending_only_and_never_shared_plan_applier(self):
        command_path = Path(__file__).resolve().parent / "management" / "commands" / "apply_r3_company_scope_reconciliation.py"
        command_text = command_path.read_text(encoding="utf-8")
        app_text = (Path(__file__).resolve().parent / "application" / "company_scope_reconciliation.py").read_text(encoding="utf-8")
        self.assertIn("with transaction.atomic(using=alias)", command_text)
        self.assertIn("validate_all(payload, alias, lock=True)", command_text)
        self.assertIn("select_for_update()", app_text)
        self.assertIn("GraphReviewStatus.REJECTED", app_text)
        self.assertNotIn("GraphReviewStatus.ACCEPTED", app_text.split("def _apply_group", 1)[1])
        self.assertNotIn("apply_graph_review_plan", command_text + app_text)
        self.assertIn('"auto_approvals": 0', app_text)


class CompanyScopeReconciliationSQLiteIntegrationTests(DjangoTestCase):
    """Exercise the real ORM apply/replay path on the test SQLite database."""

    databases = {"default"}

    def setUp(self):
        self.temp_dir = TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.corpus_id = "company-scope-reconciliation-sqlite"
        self.document = KnowledgeDocument.objects.create(
            tenant_key="public",
            corpus_id=self.corpus_id,
            ticker="HID",
            period_end=date(2025, 3, 31),
            report_type="annual",
            consolidated=True,
        )
        self.version = KnowledgeDocumentVersion.objects.create(
            document=self.document,
            version_id="sha256:" + "1" * 64,
            source_sha256="2" * 64,
            content_sha256="3" * 64,
            source_uri="urn:sha256:" + "2" * 64,
            source_file="HID-2025.pdf",
            source_metadata={"company_name": "Công ty HID", "tax_code": "0100000000"},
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
        content = """## CÔNG TY CỔ PHẦN VÀ CÔNG TY CON
Thông tin về công ty con:
| Tên công ty con | Tỷ lệ |
|---|---|
| Công ty Con A | 60% |
Thông tin về công ty liên kết:
| Tên công ty liên kết | Tỷ lệ |
|---|---|
| Công ty Liên Kết B | 20% |
Thông tin về các chi nhánh:
| 1 | Chi nhánh Công ty X | Hà Nội |
"""
        self.chunk = KnowledgeChunk.objects.create(
            chunk_id="a" * 64,
            version=self.version,
            ordinal=0,
            page_start=1,
            page_end=1,
            content=content,
            content_sha256=hashlib.sha256(content.encode("utf-8")).hexdigest(),
            searchable=True,
        )
        self.subject = KnowledgeEntity.objects.create(
            tenant_key="public",
            corpus_id=self.corpus_id,
            entity_type=GraphEntityType.ISSUER,
            canonical_name="Công ty HID",
            authority_kind="document_metadata_tax_code",
            authority_ref="tax_code:0100000000",
        )
        self.true_candidate = self._candidate("Công ty Con A", "| Công ty Con A | 60% |")
        self.wrong_candidate = self._candidate("Chi nhánh Công ty X", "| 1 | Chi nhánh Công ty X | Hà Nội |")
        self.associate_entity = KnowledgeEntity.objects.create(
            tenant_key="public", corpus_id=self.corpus_id,
            entity_type=GraphEntityType.ORGANIZATION,
            canonical_name="Công ty Liên Kết B",
            authority_kind="derived_document_name",
            authority_ref=authority_ref("organization", "Công ty Liên Kết B"),
            review_status=GraphReviewStatus.ACCEPTED,
        )
        self.associate_candidate = KnowledgeRelationCandidate.objects.create(
            tenant_key="public", corpus_id=self.corpus_id, subject=self.subject,
            predicate=GraphPredicate.HAS_ASSOCIATE, object=self.associate_entity,
            source_version=self.version, source_chunk=self.chunk,
            reporting_period_end=self.document.period_end,
            attributes={"raw_line": "| Công ty Liên Kết B | 20% |"},
            extraction_method="test", extraction_version="test/v1", confidence="0.9500",
            graph_eligible=False, review_status=GraphReviewStatus.ACCEPTED,
        )
        self.associate_coverage = KnowledgeRelationSetCoverage.objects.create(
            tenant_key="public", corpus_id=self.corpus_id, subject=self.subject,
            predicate=GraphPredicate.HAS_ASSOCIATE, reporting_period_end=self.document.period_end,
            expected_cardinality=1, extracted_cardinality=1,
            completeness_status=GraphCompletenessStatus.COMPLETE,
            review_status=GraphReviewStatus.ACCEPTED,
            evidence=[{"candidate_id": str(self.associate_candidate.id), "chunk_id": self.chunk.chunk_id}],
        )
        self.subsidiary_coverage = KnowledgeRelationSetCoverage.objects.create(
            tenant_key="public", corpus_id=self.corpus_id, subject=self.subject,
            predicate=GraphPredicate.HAS_SUBSIDIARY, reporting_period_end=self.document.period_end,
            expected_cardinality=None, extracted_cardinality=2,
            completeness_status=GraphCompletenessStatus.PARTIAL,
            review_status=GraphReviewStatus.PENDING,
        )

    def _candidate(self, name, raw_line):
        entity = KnowledgeEntity.objects.create(
            tenant_key="public", corpus_id=self.corpus_id,
            entity_type=GraphEntityType.ORGANIZATION,
            canonical_name=name,
            authority_kind="derived_document_name",
            authority_ref=authority_ref("organization", name),
        )
        return KnowledgeRelationCandidate.objects.create(
            tenant_key="public", corpus_id=self.corpus_id, subject=self.subject,
            predicate=GraphPredicate.HAS_SUBSIDIARY, object=entity,
            source_version=self.version, source_chunk=self.chunk,
            reporting_period_end=self.document.period_end,
            attributes={"raw_line": raw_line}, extraction_method="test",
            extraction_version="test/v1", confidence="0.9500",
            graph_eligible=False, review_status=GraphReviewStatus.PENDING,
        )

    def _artifact(self, name, gate, target_id, reason):
        root = Path(self.temp_dir.name)
        evidence = root / f"{name}.evidence"
        evidence.write_text("fixture evidence", encoding="utf-8")
        path = root / f"{name}.json"
        path.write_text(json.dumps({
            "schema": "ai-knowledge-graph-gate-review/v1",
            "gate": gate,
            "target_id": str(target_id),
            "decision": "rejected",
            "passed": False,
            "reviewer_id": REVIEWER_ID,
            "reason": reason,
            "evidence_artifacts": [str(evidence)],
        }), encoding="utf-8")
        return path

    def _payload(self):
        source_chunks = _source_chunks(self.version, "default")
        projection = _projection(self.version, source_chunks)
        candidate_action = {
            "candidate_id": str(self.wrong_candidate.id),
            "reason_code": "company_scope_mismatch",
            "reason": "fixture branch row is not a subsidiary",
        }
        candidate_action["artifact"] = str(self._artifact(
            "candidate", "relation", self.wrong_candidate.id, candidate_action["reason"],
        ))
        coverage_action = {
            "coverage_id": str(self.subsidiary_coverage.id),
            "reason_code": "company_scope_membership_drift",
            "reason": "fixture coverage count includes a branch row",
        }
        coverage_action["artifact"] = str(self._artifact(
            "coverage", "completeness", self.subsidiary_coverage.id, coverage_action["reason"],
        ))
        wrong_id = str(self.wrong_candidate.id)
        snapshots = [_candidate_row_snapshot(candidate) for candidate in (self.true_candidate, self.wrong_candidate)]
        source_projection = {
            predicate: {"count": len(rows), "rows": rows}
            for predicate, rows in projection.items()
        }
        return {
            "schema": PROPOSAL_SCHEMA,
            "apply_performed": False,
            "database": {"host": "127.0.0.1", "port": "15434", "name": "tradingweb_knowledge_r2_evaluation_1103_20260829"},
            "reviewer_id": REVIEWER_ID,
            "corpus_id": self.corpus_id,
            "plans": [{
                "ticker": "HID", "version_id": self.version.version_id,
                "period_end": self.document.period_end.isoformat(),
                "current_coverage": {
                    "coverage_id": str(self.subsidiary_coverage.id),
                    "predicate": "HAS_SUBSIDIARY", "extracted_cardinality": 2,
                    "expected_cardinality": None, "completeness_status": "partial", "review_status": "pending",
                },
                "source_projection": source_projection,
                "candidate_scope_rows": snapshots,
                "audited_exclusions": [{
                    "candidate_id": wrong_id, "source_scope": "branch", "excluded_predicate": "HAS_SUBSIDIARY",
                }],
                "membership_audit": {"remaining_matches_projected_source": True},
                "safe_to_apply_by_operator": True,
                "actions": {
                    "candidate_rejections": [candidate_action],
                    "coverage_reject_before_restage": coverage_action,
                },
            }],
        }

    def test_real_sqlite_apply_then_replay_is_noop_and_preserves_accepted_associate(self):
        payload = self._payload()
        with transaction.atomic(using="default"):
            groups = validate_all(payload, "default", lock=True)
            first = apply_all(payload, groups, "default", reviewer_id=REVIEWER_ID)
        self.assertEqual(first["candidate_rejection_count"], 1)
        self.assertEqual(first["restaged_group_count"], 1)
        self.assertTrue(first["db_write_performed"])
        self.assertEqual(KnowledgeRelationCandidate.objects.get(pk=self.wrong_candidate.id).review_status, GraphReviewStatus.REJECTED)
        self.assertEqual(KnowledgeRelationSetCoverage.objects.get(pk=self.subsidiary_coverage.id).extracted_cardinality, 1)
        associate_after_first = KnowledgeRelationCandidate.objects.get(pk=self.associate_candidate.id)
        associate_coverage_after_first = KnowledgeRelationSetCoverage.objects.get(pk=self.associate_coverage.id)
        self.assertEqual(associate_after_first.review_status, GraphReviewStatus.ACCEPTED)
        self.assertEqual(associate_coverage_after_first.review_status, GraphReviewStatus.ACCEPTED)
        self.assertEqual(associate_coverage_after_first.evidence, self.associate_coverage.evidence)

        replay_groups = validate_all(payload, "default", lock=True)
        self.assertTrue(replay_groups[0]["already_reconciled"])
        with transaction.atomic(using="default"):
            replay = apply_all(payload, replay_groups, "default", reviewer_id=REVIEWER_ID)
        self.assertEqual(replay["execution_status"], "no_op")
        self.assertFalse(replay["db_write_performed"])
        self.assertEqual(replay["candidate_rejection_count"], 0)
        self.assertEqual(replay["restaged_group_count"], 0)
        self.assertEqual(KnowledgeRelationCandidate.objects.filter(pk=self.associate_candidate.id).count(), 1)
        self.assertEqual(KnowledgeRelationSetCoverage.objects.get(pk=self.associate_coverage.id).review_status, GraphReviewStatus.ACCEPTED)
