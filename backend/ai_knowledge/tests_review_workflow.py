from __future__ import annotations

import hashlib
import json
import tempfile
from datetime import date
from io import StringIO
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from ai_knowledge.application.ingestion import IngestionError, MarkdownIngestionService
from ai_knowledge.application.review import KnowledgeReviewService, ReviewError
from ai_knowledge.infrastructure.filesystem import LocalFileSourceReader
from ai_knowledge.models import (
    AcceptanceStatus,
    KnowledgeChunk,
    KnowledgeDocument,
    KnowledgeDocumentVersion,
    KnowledgeReviewDecision,
)


class KnowledgeReviewWorkflowTests(TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.document = KnowledgeDocument.objects.create(
            tenant_key="public",
            corpus_id="review-test-corpus",
            ticker="FPT",
            period_end=date(2025, 12, 31),
            report_type="annual_audited_financial_statement",
            consolidated=True,
        )
        self.version = KnowledgeDocumentVersion.objects.create(
            document=self.document,
            version_id="sha256:" + "a" * 64,
            source_sha256="b" * 64,
            content_sha256="c" * 64,
            source_uri="file:///fpt.md",
            source_file="FPT__2025-12-31__HN__ANNUAL_AUDITED.md",
            page_count=1,
            parser_version="test",
            normalizer_version="test",
            chunker_version="page-section/v1",
            lifecycle=KnowledgeDocumentVersion.Lifecycle.STAGED,
            mechanical_acceptance=AcceptanceStatus.ACCEPTED,
        )
        KnowledgeChunk.objects.create(
            chunk_id="d" * 64,
            version=self.version,
            ordinal=0,
            page_start=1,
            page_end=1,
            content="Hội đồng quản trị FPT",
            content_sha256="e" * 64,
        )

    def artifact(
        self,
        *,
        gate: str,
        decision: str = "accepted",
        reviewer: str = "reviewer-1",
        reason: str = "verified against the source and evaluation report",
        version_id: str | None = None,
    ) -> Path:
        path = Path(self.temp_dir.name) / f"{gate}-{decision}.json"
        path.write_text(
            json.dumps(
                {
                    "schema": "ai-knowledge-review-decision/v1",
                    "version_id": version_id or self.version.version_id,
                    "gate": gate,
                    "decision": decision,
                    "passed": decision == "accepted",
                    "reviewer_id": reviewer,
                    "reason": reason,
                    "evidence_artifacts": ["retrieval-evaluation.json"],
                }
            ),
            encoding="utf-8",
        )
        return path

    def decide(self, gate: str, decision: str = "accepted"):
        reason = "verified against the source and evaluation report"
        return KnowledgeReviewService().decide(
            version_id=self.version.version_id,
            gate=gate,
            decision=decision,
            reviewer_id="reviewer-1",
            artifact_path=self.artifact(gate=gate, decision=decision),
            reason=reason,
        )

    def test_retrieval_decision_records_hashed_audit_and_updates_gate(self):
        artifact = self.artifact(gate="retrieval")
        result = KnowledgeReviewService().decide(
            version_id=self.version.version_id,
            gate="retrieval",
            decision="accepted",
            reviewer_id="reviewer-1",
            artifact_path=artifact,
            reason="verified against the source and evaluation report",
        )

        self.assertEqual(result.version.retrieval_acceptance, AcceptanceStatus.ACCEPTED)
        self.assertEqual(result.review.artifact_sha256, hashlib.sha256(artifact.read_bytes()).hexdigest())
        self.assertEqual(result.review.artifact_schema, "ai-knowledge-review-decision/v1")

    def test_answer_review_requires_accepted_retrieval(self):
        with self.assertRaisesMessage(ReviewError, "sha256:"):
            self.decide("answer")
        self.assertFalse(KnowledgeReviewDecision.objects.exists())

    def test_artifact_must_match_the_exact_decision(self):
        artifact = self.artifact(gate="retrieval", version_id="sha256:" + "f" * 64)
        with self.assertRaisesMessage(ReviewError, "artifact does not match"):
            KnowledgeReviewService().decide(
                version_id=self.version.version_id,
                gate="retrieval",
                decision="accepted",
                reviewer_id="reviewer-1",
                artifact_path=artifact,
                reason="verified against the source and evaluation report",
            )
        self.version.refresh_from_db()
        self.assertEqual(self.version.retrieval_acceptance, AcceptanceStatus.PENDING)

    def test_publish_is_fail_closed_until_answer_gate_is_accepted(self):
        self.decide("retrieval")
        with self.assertRaisesMessage(IngestionError, "sha256:") as raised:
            MarkdownIngestionService(LocalFileSourceReader()).publish(self.version.version_id)
        self.assertEqual(raised.exception.code, "answer_gate_closed")
        self.version.refresh_from_db()
        self.assertEqual(self.version.lifecycle, KnowledgeDocumentVersion.Lifecycle.STAGED)
        self.assertFalse(self.version.is_active)
        self.assertFalse(self.version.chunks.filter(searchable=True).exists())

    def test_commands_review_and_publish_full_workflow(self):
        reason = "verified against the source and evaluation report"
        for gate in ("retrieval", "answer"):
            output = StringIO()
            call_command(
                "review_knowledge_version",
                version_id=self.version.version_id,
                gate=gate,
                decision="accepted",
                artifact=self.artifact(gate=gate),
                reviewer="reviewer-1",
                reason=reason,
                stdout=output,
            )
            self.assertIn('"decision": "accepted"', output.getvalue())

        output = StringIO()
        call_command(
            "publish_knowledge_version",
            version_id=self.version.version_id,
            stdout=output,
        )
        self.version.refresh_from_db()
        self.assertEqual(self.version.lifecycle, KnowledgeDocumentVersion.Lifecycle.PUBLISHED)
        self.assertTrue(self.version.is_active)
        self.assertEqual(self.version.review_decisions.count(), 2)
        self.assertEqual(self.version.chunks.filter(searchable=True).count(), 1)
        self.assertIn('"searchable_chunk_count": 1', output.getvalue())

    def test_review_reject_keeps_version_unpublishable(self):
        self.decide("retrieval", decision="rejected")
        with self.assertRaises(CommandError):
            call_command("publish_knowledge_version", version_id=self.version.version_id)
        self.version.refresh_from_db()
        self.assertEqual(self.version.retrieval_acceptance, AcceptanceStatus.REJECTED)
        self.assertEqual(self.version.lifecycle, KnowledgeDocumentVersion.Lifecycle.STAGED)
