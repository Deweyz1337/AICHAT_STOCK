from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from ai_knowledge.application.batch_ingestion import prepare_corpus_batch
from ai_knowledge.models import (
    KnowledgeChunk,
    KnowledgeChunkEmbedding,
    KnowledgeDocumentVersion,
    KnowledgeIngestionJob,
)


class Command(BaseCommand):
    help = "Validate that a full Markdown corpus is mechanically staged and remains non-serving."

    def add_arguments(self, parser):
        parser.add_argument("--corpus-root", required=True, type=Path)
        parser.add_argument("--corpus-id", required=True)
        parser.add_argument("--tenant-key", default="public")
        parser.add_argument("--output", required=True, type=Path)

    def handle(self, *args, **options):
        try:
            plan = prepare_corpus_batch(options["corpus_root"], allow_review_required=True)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            raise CommandError(str(exc)) from exc

        expected = {entry.document_version_id: entry for entry in plan.entries}
        declared_superseded = {
            entry.supersedes_document_version_id
            for entry in plan.entries
            if entry.supersedes_document_version_id
        }
        versions = {
            version.version_id: version
            for version in KnowledgeDocumentVersion.objects.filter(
                document__tenant_key=options["tenant_key"],
                document__corpus_id=options["corpus_id"],
            ).select_related("document")
        }
        failures = []
        missing = sorted(set(expected) - set(versions))
        unexpected = sorted(set(versions) - set(expected) - declared_superseded)
        if missing:
            failures.append({"code": "missing_versions", "count": len(missing), "version_ids": missing})
        if unexpected:
            failures.append({"code": "unexpected_versions", "count": len(unexpected), "version_ids": unexpected})

        historical_failures = []
        for version_id in sorted(declared_superseded & set(versions)):
            version = versions[version_id]
            checks = {
                "lifecycle_superseded": version.lifecycle == "superseded",
                "inactive": version.is_active is False,
                "chunks_not_searchable": not version.chunks.filter(searchable=True).exists(),
            }
            if not all(checks.values()):
                historical_failures.append(
                    {"document_version_id": version_id, "failed_checks": [key for key, value in checks.items() if not value]}
                )
        if historical_failures:
            failures.append(
                {"code": "superseded_version_invariant_failure", "count": len(historical_failures), "details": historical_failures}
            )

        per_version_failures = []
        for version_id in sorted(set(expected) & set(versions)):
            entry = expected[version_id]
            version = versions[version_id]
            actual_chunks = version.chunks.count()
            checks = {
                "source_hash": version.source_sha256 == version_id.removeprefix("sha256:"),
                "page_count": version.page_count == entry.page_count,
                "chunk_count": actual_chunks == entry.page_count,
                "lifecycle_staged": version.lifecycle == "staged",
                "inactive": version.is_active is False,
                "mechanical_accepted": version.mechanical_acceptance == "accepted",
                "retrieval_state": version.retrieval_acceptance
                == ("accepted" if entry.retrieval_accepted else "pending"),
                "answer_pending": version.answer_acceptance == "pending",
                "chunks_not_searchable": not version.chunks.filter(searchable=True).exists(),
            }
            if not all(checks.values()):
                per_version_failures.append(
                    {
                        "output_file": entry.output_file,
                        "document_version_id": version_id,
                        "failed_checks": [name for name, passed in checks.items() if not passed],
                    }
                )
        if per_version_failures:
            failures.append(
                {"code": "version_invariant_failure", "count": len(per_version_failures), "details": per_version_failures}
            )

        current_versions = [versions[version_id] for version_id in expected if version_id in versions]
        corpus_versions = KnowledgeDocumentVersion.objects.filter(pk__in=[row.pk for row in current_versions])
        chunks = KnowledgeChunk.objects.filter(version__in=corpus_versions)
        embeddings = KnowledgeChunkEmbedding.objects.filter(chunk__version__in=corpus_versions)
        jobs = KnowledgeIngestionJob.objects.filter(
            tenant_key=options["tenant_key"], corpus_id=options["corpus_id"]
        )
        job_failures = jobs.filter(status__in=["failed", "running"]).count()
        if job_failures:
            failures.append({"code": "unfinished_or_failed_jobs", "count": job_failures})

        report = {
            "schema": "ai-knowledge-corpus-staging-validation/v1",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "corpus_id": options["corpus_id"],
            "tenant_key": options["tenant_key"],
            "corpus_fingerprint": plan.corpus_fingerprint,
            "validation_report_sha256": plan.validation_report_sha256,
            "summary": {
                "expected_version_count": len(expected),
                "actual_version_count": len(versions),
                "current_version_count": len(current_versions),
                "historical_superseded_version_count": len(declared_superseded & set(versions)),
                "expected_page_count": sum(entry.page_count for entry in plan.entries),
                "actual_chunk_count": chunks.count(),
                "staged_version_count": corpus_versions.filter(lifecycle="staged").count(),
                "active_version_count": corpus_versions.filter(is_active=True).count(),
                "searchable_chunk_count": chunks.filter(searchable=True).count(),
                "embedding_count": embeddings.count(),
                "retrieval_pending_count": corpus_versions.filter(retrieval_acceptance="pending").count(),
                "answer_pending_count": corpus_versions.filter(answer_acceptance="pending").count(),
                "job_count": jobs.count(),
                "unfinished_or_failed_job_count": job_failures,
                "failure_count": len(failures),
                "gate_passed": not failures,
            },
            "safety": {
                "serving_enabled": False,
                "publication_performed": False,
                "embedding_performed": embeddings.exists(),
                "database_acceptance_promoted": corpus_versions.exclude(answer_acceptance="pending").exists(),
            },
            "failures": failures,
        }
        output = options["output"].resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        self.stdout.write(json.dumps(report["summary"], ensure_ascii=False))
        if failures:
            raise CommandError(f"staging validation failed with {len(failures)} failure groups")
