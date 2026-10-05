from __future__ import annotations

import importlib
import json
import threading
import time
from datetime import date
from decimal import Decimal
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from django.core.management import call_command
from django.db import close_old_connections, connection, connections, transaction
from django.test import TransactionTestCase

from ai_knowledge.application.graph_staging import ExtractedRelationRow
from ai_knowledge.management.commands.stage_graph_candidates import Command as StageGraphCandidatesCommand
from ai_knowledge.models import (
    AcceptanceStatus,
    GraphEntityType,
    GraphPredicate,
    GraphReviewStatus,
    GraphSourceGate,
    KnowledgeChunk,
    KnowledgeDocument,
    KnowledgeDocumentVersion,
    KnowledgeEntity,
    KnowledgeEntityReviewDecision,
    KnowledgeGraphRelease,
    KnowledgeGraphSourceGateDecision,
    KnowledgeRelation,
    KnowledgeRelationCandidate,
    KnowledgeRelationReviewDecision,
)


class GraphIdentityPostgresConcurrencyTests(TransactionTestCase):
    """Exercise identity staging/review races with independent PostgreSQL sessions."""

    databases = {"default"}
    reset_sequences = True
    worker_timeout_seconds = 10

    def setUp(self):
        if connection.vendor != "postgresql":
            self.skipTest("graph identity concurrency regressions require PostgreSQL row locks")

        self.tempdir = TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.artifact_dir = Path(self.tempdir.name)
        self.corpus_id = f"q2-identity-concurrency-{uuid4().hex[:12]}"
        self.ticker = "FPT"
        self.tax_code = "0101248141"
        self.entity_name = "Công ty Liên kết Alpha"

        self.q1 = self._create_source(
            source_suffix="q1",
            period_end=date(2026, 3, 31),
            published_at="2026-04-25T00:00:00+07:00",
        )
        self.q2 = self._create_source(
            source_suffix="q2",
            period_end=date(2026, 6, 30),
            published_at="2026-08-15T00:00:00+07:00",
        )
        self._stage(self.q1, GraphPredicate.HAS_SUBSIDIARY)
        self._stage(self.q2, GraphPredicate.HAS_SUBSIDIARY)

        self.subject = KnowledgeEntity.objects.get(
            tenant_key="public",
            corpus_id=self.corpus_id,
            authority_kind="document_metadata_tax_code",
            authority_ref=f"tax_code:{self.tax_code}",
        )
        self._review_entity(self.subject, reviewer="issuer-reviewer")

        self.q1_candidate = KnowledgeRelationCandidate.objects.get(
            source_version=self.q1[1], predicate=GraphPredicate.HAS_SUBSIDIARY
        )
        self.q2_candidate = KnowledgeRelationCandidate.objects.get(
            source_version=self.q2[1], predicate=GraphPredicate.HAS_SUBSIDIARY
        )
        self.q1_source = self.q1_candidate.object
        self.q2_source = self.q2_candidate.object
        self._review_entity(self.q1_source, reviewer="q1-identity-reviewer")

    def _create_source(self, *, source_suffix: str, period_end: date, published_at: str):
        document = KnowledgeDocument.objects.create(
            tenant_key="public",
            corpus_id=self.corpus_id,
            ticker=self.ticker,
            period_end=period_end,
            report_type="quarterly_financial_statement",
            consolidated=True,
        )
        version = KnowledgeDocumentVersion.objects.create(
            document=document,
            version_id=f"q2-concurrency-{source_suffix}-{uuid4().hex[:8]}",
            source_sha256=uuid4().hex + uuid4().hex,
            content_sha256=uuid4().hex + uuid4().hex,
            source_uri=f"urn:q2-identity-concurrency:{source_suffix}:{uuid4().hex}",
            source_file=f"FPT_{source_suffix}.md",
            source_metadata={
                "company_name": "Công ty Cổ phần FPT",
                "tax_code": self.tax_code,
                "official_published_at": published_at,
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
        chunk = KnowledgeChunk.objects.create(
            chunk_id=f"q2-concurrency-{source_suffix}-{uuid4().hex[:8]}",
            version=version,
            ordinal=0,
            page_start=1,
            page_end=1,
            section_path="Công ty con và công ty liên kết",
            section_type="relation_table",
            language="vi",
            content=f"{source_suffix.upper()} source observation for identity concurrency.",
            content_sha256=uuid4().hex + uuid4().hex,
            searchable=True,
        )
        return document, version, chunk

    def _stage_row(self, source, predicate: str):
        document, version, chunk = source
        return (
            document,
            version,
            chunk,
            version.source_metadata,
            (),
            ExtractedRelationRow(
                predicate=predicate,
                object_type="organization",
                object_name=self.entity_name,
                attributes={"role": f"{document.period_end.isoformat()} subsidiary role"},
                raw_line="| 1 | Công ty Liên kết Alpha | Công ty con | 51% |",
                confidence=Decimal("0.8500"),
            ),
        )

    def _stage(self, source, predicate: str) -> int:
        return StageGraphCandidatesCommand._persist(
            "default", self.ticker, {self.tax_code}, [self._stage_row(source, predicate)]
        )

    def _artifact(
        self,
        *,
        gate: str,
        target_id,
        reviewer: str,
        reason: str,
        canonical_entity_id=None,
        decision: str = GraphReviewStatus.ACCEPTED,
        **extra,
    ) -> Path:
        payload = {
            "schema": "ai-knowledge-graph-gate-review/v1",
            "gate": gate,
            "target_id": str(target_id),
            "decision": decision,
            "passed": decision == GraphReviewStatus.ACCEPTED,
            "reviewer_id": reviewer,
            "reason": reason,
            "evidence_artifacts": ["synthetic-q2-concurrency-source-row"],
            **extra,
        }
        if canonical_entity_id is not None:
            payload["canonical_entity_id"] = str(canonical_entity_id)
        path = self.artifact_dir / f"{gate}-{target_id}-{uuid4().hex}.json"
        path.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True), encoding="utf-8")
        return path

    def _review_entity(self, entity, *, reviewer: str, canonical=None):
        reason = "synthetic identity evidence reviewed for concurrency regression"
        artifact = self._artifact(
            gate="identity",
            target_id=entity.id,
            reviewer=reviewer,
            reason=reason,
            canonical_entity_id=canonical.id if canonical is not None else None,
        )
        output = StringIO()
        kwargs = {
            "reviewer": reviewer,
            "reason_code": "identity_concurrency_fixture",
            "reason": reason,
            "artifact": artifact,
            "stdout": output,
        }
        if canonical is not None:
            kwargs["canonical_entity_id"] = str(canonical.id)
        call_command("review_graph_entity", str(entity.id), GraphReviewStatus.ACCEPTED, **kwargs)
        return json.loads(output.getvalue())

    def _map_q2_to_q1(self, *, artifact=None, reviewer="mapping-reviewer"):
        reason = "Q2 occurrence is the accepted Q1 source occurrence"
        artifact = artifact or self._artifact(
            gate="identity",
            target_id=self.q2_source.id,
            canonical_entity_id=self.q1_source.id,
            reviewer=reviewer,
            reason=reason,
        )
        output = StringIO()
        call_command(
            "review_graph_entity",
            str(self.q2_source.id),
            GraphReviewStatus.ACCEPTED,
            reviewer=reviewer,
            reason_code="identity_same_source_entity",
            reason=reason,
            artifact=artifact,
            canonical_entity_id=str(self.q1_source.id),
            stdout=output,
        )
        return json.loads(output.getvalue())

    def _start_worker(self, name: str, callback, *, workers, errors, results, backend_pids):
        def run():
            close_old_connections()
            db = connections["default"]
            try:
                with db.cursor() as cursor:
                    cursor.execute(
                        "SELECT pg_backend_pid(), "
                        "set_config('application_name', %s, false), "
                        "set_config('statement_timeout', %s, false), "
                        "set_config('lock_timeout', %s, false)",
                        [name, "20s", "18s"],
                    )
                    backend_pids[name] = cursor.fetchone()[0]
                results[name] = callback()
            except BaseException as exc:  # retain database errors for assertions in the test thread
                errors.append((name, exc))
            finally:
                db.close()

        worker = threading.Thread(target=run, name=name, daemon=True)
        workers.append(worker)
        worker.start()
        return worker

    def _wait_for_lock_wait(
        self,
        application_name: str,
        worker,
        *,
        timeout: float = 6.0,
        expected_wait_event: str | None = None,
    ):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if not worker.is_alive():
                self.fail(f"{application_name} finished before reaching the PostgreSQL lock barrier")
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_stat_clear_snapshot()")
                cursor.execute(
                    "SELECT state, wait_event_type, wait_event "
                    "FROM pg_stat_activity WHERE application_name = %s",
                    [application_name],
                )
                row = cursor.fetchone()
            if (
                row
                and row[0] == "active"
                and row[1] == "Lock"
                and (expected_wait_event is None or row[2] == expected_wait_event)
            ):
                return row
            time.sleep(0.02)
        self.fail(f"{application_name} did not reach a PostgreSQL lock wait within {timeout:.1f}s")

    def _finish_workers(self, workers, errors, backend_pids):
        for worker in workers:
            worker.join(timeout=self.worker_timeout_seconds)
        alive = [worker for worker in workers if worker.is_alive()]
        if alive:
            with connection.cursor() as cursor:
                for worker in alive:
                    backend_pid = backend_pids.get(worker.name)
                    if backend_pid is not None:
                        cursor.execute("SELECT pg_cancel_backend(%s)", [backend_pid])
            for worker in alive:
                worker.join(timeout=2)
        self.assertFalse(
            [worker.name for worker in workers if worker.is_alive()],
            "PostgreSQL concurrency worker exceeded its bounded timeout",
        )
        if errors:
            name, exc = errors[0]
            self.fail(f"PostgreSQL concurrency worker {name} failed: {type(exc).__name__}: {exc}")

    def _review_source_gates(self, version):
        temporal_reason = "synthetic official publication timestamp checked"
        temporal_artifact = self._artifact(
            gate="temporal",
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
        rights_artifact = self._artifact(
            gate="rights",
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

    def test_restage_and_q2_to_accepted_q1_mapping_do_not_deadlock(self):
        """Opposite stage/mapping lock orders must serialize without losing rows."""

        count_before = KnowledgeRelationCandidate.objects.filter(corpus_id=self.corpus_id).count()
        source_count_before = KnowledgeEntity.objects.filter(
            corpus_id=self.corpus_id, authority_kind="source_occurrence"
        ).count()
        candidate_table = connection.ops.quote_name(KnowledgeRelationCandidate._meta.db_table)
        workers, errors, results, backend_pids = [], [], {}, {}
        stage_name = f"q2-stage-{uuid4().hex[:8]}"
        mapping_name = f"q2-map-{uuid4().hex[:8]}"

        def restage_q1_then_q2():
            # The alternate predicate creates one new candidate for the existing Q1
            # occurrence, pausing after stage has locked Q1 and before it locks Q2.
            return StageGraphCandidatesCommand._persist(
                "default",
                self.ticker,
                {self.tax_code},
                [
                    self._stage_row(self.q1, GraphPredicate.HAS_ASSOCIATE),
                    self._stage_row(self.q2, GraphPredicate.HAS_SUBSIDIARY),
                ],
            )

        try:
            with transaction.atomic(using="default"):
                with connection.cursor() as cursor:
                    cursor.execute(f"LOCK TABLE {candidate_table} IN SHARE MODE")
                stage_worker = self._start_worker(
                    stage_name,
                    restage_q1_then_q2,
                    workers=workers,
                    errors=errors,
                    results=results,
                    backend_pids=backend_pids,
                )
                self._wait_for_lock_wait(stage_name, stage_worker, expected_wait_event="relation")
                mapping_worker = self._start_worker(
                    mapping_name,
                    self._map_q2_to_q1,
                    workers=workers,
                    errors=errors,
                    results=results,
                    backend_pids=backend_pids,
                )
                self._wait_for_lock_wait(mapping_name, mapping_worker)
        finally:
            # Releasing the table barrier lets stage finish its Q1 write before it
            # reaches Q2. A transaction-scoped scope lock lets mapping proceed next.
            self._finish_workers(workers, errors, backend_pids)

        self.assertEqual(results[stage_name], 1)
        self.assertEqual(results[mapping_name]["canonical_entity_id"], str(self.q1_source.id))
        self.q1_source.refresh_from_db()
        self.q2_source.refresh_from_db()
        self.q2_candidate.refresh_from_db()
        self.assertEqual(self.q1_source.review_status, GraphReviewStatus.ACCEPTED)
        self.assertTrue(self.q1_source.graph_eligible)
        self.assertEqual(self.q2_source.review_status, GraphReviewStatus.PENDING)
        self.assertFalse(self.q2_source.graph_eligible)
        self.assertEqual(self.q2_candidate.object_id, self.q1_source.id)
        self.assertEqual(
            KnowledgeEntity.objects.filter(
                corpus_id=self.corpus_id, authority_kind="source_occurrence"
            ).count(),
            source_count_before,
        )
        self.assertEqual(KnowledgeRelationCandidate.objects.filter(corpus_id=self.corpus_id).count(), count_before + 1)
        self.assertEqual(KnowledgeRelation.objects.filter(source_candidate__corpus_id=self.corpus_id).count(), 0)
        self.assertEqual(KnowledgeGraphRelease.objects.filter(corpus_id=self.corpus_id).count(), 0)

    def test_relation_review_refreshes_endpoints_after_concurrent_identity_mapping(self):
        """Review must reload the candidate after mapping changes its object FK."""

        self._review_source_gates(self.q2[1])
        review_reason = "Q2 relation observation reviewed independently of identity"
        review_artifact = self._artifact(
            gate="relation",
            target_id=self.q2_candidate.id,
            reviewer="relation-reviewer",
            reason=review_reason,
        )

        command_module = importlib.import_module("ai_knowledge.management.commands.review_graph_candidate")
        real_atomic = command_module.transaction.atomic
        reached_atomic = threading.Event()
        resume_review = threading.Event()
        workers, errors, results, backend_pids = [], [], {}, {}
        review_name = f"q2-review-{uuid4().hex[:8]}"

        def pause_at_atomic_entry(*args, **kwargs):
            reached_atomic.set()
            if not resume_review.wait(self.worker_timeout_seconds):
                raise TimeoutError("review did not receive the concurrency release signal")
            return real_atomic(*args, **kwargs)

        def review_candidate():
            output = StringIO()
            call_command(
                "review_graph_candidate",
                str(self.q2_candidate.id),
                GraphReviewStatus.ACCEPTED,
                reviewer="relation-reviewer",
                reason_code="relation_source_checked",
                reason=review_reason,
                artifact=review_artifact,
                stdout=output,
            )
            return json.loads(output.getvalue())

        with patch.object(command_module, "transaction", SimpleNamespace(atomic=pause_at_atomic_entry)):
            review_worker = self._start_worker(
                review_name,
                review_candidate,
                workers=workers,
                errors=errors,
                results=results,
                backend_pids=backend_pids,
            )
            try:
                self.assertTrue(
                    reached_atomic.wait(self.worker_timeout_seconds),
                    "relation review did not reach the transaction boundary",
                )
                self._map_q2_to_q1()
            finally:
                resume_review.set()
                self._finish_workers(workers, errors, backend_pids)

        self.assertEqual(results[review_name]["decision"], GraphReviewStatus.ACCEPTED)
        self.q2_candidate.refresh_from_db()
        self.assertEqual(self.q2_candidate.object_id, self.q1_source.id)
        self.assertEqual(
            self.q2_candidate.ineligibility_code,
            "",
            msg=f"review gate refresh used a stale object endpoint: {self.q2_candidate.ineligibility_code}",
        )
        self.assertTrue(self.q2_candidate.graph_eligible)
        self.q2_source.refresh_from_db()
        self.assertEqual(self.q2_source.review_status, GraphReviewStatus.PENDING)
        self.assertFalse(self.q2_source.graph_eligible)
        self.assertEqual(KnowledgeRelationCandidate.objects.filter(corpus_id=self.corpus_id).count(), 2)
        self.assertEqual(KnowledgeEntityReviewDecision.objects.filter(entity=self.q2_source).count(), 1)
        self.assertEqual(KnowledgeRelationReviewDecision.objects.filter(candidate=self.q2_candidate).count(), 1)
        self.assertEqual(KnowledgeGraphSourceGateDecision.objects.filter(version=self.q2[1]).count(), 2)
        self.assertEqual(KnowledgeRelation.objects.filter(source_candidate__corpus_id=self.corpus_id).count(), 0)
        self.assertEqual(KnowledgeGraphRelease.objects.filter(corpus_id=self.corpus_id).count(), 0)

    def test_competing_same_target_mappings_are_idempotent(self):
        artifact = self._artifact(
            gate="identity",
            target_id=self.q2_source.id,
            canonical_entity_id=self.q1_source.id,
            reviewer="mapping-reviewer",
            reason="Q2 occurrence is the accepted Q1 source occurrence",
        )
        start = threading.Barrier(3)
        workers, errors, results, backend_pids = [], [], {}, {}

        def compete(name):
            def map_after_barrier():
                start.wait(timeout=self.worker_timeout_seconds)
                return self._map_q2_to_q1(artifact=artifact)

            self._start_worker(
                name,
                map_after_barrier,
                workers=workers,
                errors=errors,
                results=results,
                backend_pids=backend_pids,
            )

        try:
            compete(f"q2-map-a-{uuid4().hex[:6]}")
            compete(f"q2-map-b-{uuid4().hex[:6]}")
            start.wait(timeout=self.worker_timeout_seconds)
        finally:
            self._finish_workers(workers, errors, backend_pids)

        replay_flags = sorted(result["idempotent_replay"] for result in results.values())
        self.assertEqual(replay_flags, [False, True])
        self.q2_candidate.refresh_from_db()
        self.assertEqual(self.q2_candidate.object_id, self.q1_source.id)
        self.assertEqual(
            KnowledgeEntityReviewDecision.objects.filter(
                entity=self.q2_source,
                metadata__has_key="canonical_entity_id",
            ).count(),
            1,
        )
        self.assertEqual(KnowledgeRelationCandidate.objects.filter(corpus_id=self.corpus_id).count(), 2)
        self.assertEqual(KnowledgeRelation.objects.filter(source_candidate__corpus_id=self.corpus_id).count(), 0)
        self.assertEqual(KnowledgeGraphRelease.objects.filter(corpus_id=self.corpus_id).count(), 0)
