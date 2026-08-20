from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings_knowledge_local")

import django  # noqa: E402

django.setup()

from django.conf import settings  # noqa: E402
from django.db import connection  # noqa: E402
from django.db.models import Count, F  # noqa: E402

from ai_knowledge.models import (  # noqa: E402
    KnowledgeChunk,
    KnowledgeChunkEmbedding,
    KnowledgeDocumentVersion,
    KnowledgeEmbeddingIndex,
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--corpus-id", required=True)
    parser.add_argument("--index-id", required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--require-ready", action="store_true")
    args = parser.parse_args()

    external = json.loads(args.manifest.read_text(encoding="utf-8"))
    versions = KnowledgeDocumentVersion.objects.filter(
        document__tenant_key="public",
        document__corpus_id=args.corpus_id,
        lifecycle=KnowledgeDocumentVersion.Lifecycle.STAGED,
    )
    chunks = KnowledgeChunk.objects.filter(
        version__document__tenant_key="public",
        version__document__corpus_id=args.corpus_id,
        version__lifecycle=KnowledgeDocumentVersion.Lifecycle.STAGED,
    )
    try:
        index = KnowledgeEmbeddingIndex.objects.get(index_id=args.index_id)
    except KnowledgeEmbeddingIndex.DoesNotExist:
        index = None

    failures: list[str] = []
    version_count = versions.count()
    chunk_count = chunks.count()
    embedding_count = (
        KnowledgeChunkEmbedding.objects.filter(index=index).count() if index else 0
    )
    invalid_content_hash_count = (
        KnowledgeChunkEmbedding.objects.filter(index=index)
        .exclude(content_sha256=F("chunk__content_sha256"))
        .count()
        if index
        else 0
    )
    invalid_chunk_content_hash_count = sum(
        hashlib.sha256(content.encode("utf-8")).hexdigest() != stored_hash
        for content, stored_hash in chunks.values_list(
            "content", "content_sha256"
        ).iterator(chunk_size=512)
    )
    foreign_corpus_embedding_count = (
        KnowledgeChunkEmbedding.objects.filter(index=index)
        .exclude(
            chunk__version__document__tenant_key="public",
            chunk__version__document__corpus_id=args.corpus_id,
        )
        .count()
        if index
        else 0
    )
    invalid_vector_dimension_count = 0
    if index:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT COUNT(*)
                FROM ai_knowledge_chunk_embeddings
                WHERE index_id = %s
                  AND vector_dims(embedding) <> %s
                """,
                [index.id, index.dimension],
            )
            invalid_vector_dimension_count = int(cursor.fetchone()[0])
    duplicate_chunk_count = (
        KnowledgeChunkEmbedding.objects.filter(index=index)
        .values("chunk_id")
        .annotate(rows=Count("id"))
        .filter(rows__gt=1)
        .count()
        if index
        else 0
    )
    if version_count != 293:
        failures.append(f"version_count:{version_count}")
    if versions.exclude(mechanical_acceptance="accepted").exists():
        failures.append("mechanical_acceptance")
    if versions.exclude(retrieval_acceptance="pending").exists():
        failures.append("retrieval_acceptance_was_promoted")
    if versions.exclude(answer_acceptance="pending").exists():
        failures.append("answer_acceptance_was_promoted")
    if versions.filter(is_active=True).exists():
        failures.append("active_version")
    if chunks.filter(searchable=True).exists():
        failures.append("searchable_chunk")
    if index is None:
        failures.append("index_missing")
    else:
        model = external["models"]["bge_m3"]
        if index.model_id != model["model_id"]:
            failures.append("model_id")
        if index.model_revision != model["revision"]:
            failures.append("model_revision")
        if index.dimension != model["expected_dimension"]:
            failures.append("dimension")
        if index.distance_metric != "cosine":
            failures.append("distance_metric")
        if index.expected_chunk_count != chunk_count:
            failures.append("expected_chunk_count")
        if index.embedded_chunk_count != embedding_count:
            failures.append("embedded_chunk_count")
        if index.manifest.get("preprocessing") != external["common"]:
            failures.append("preprocessing")
        if index.manifest.get("source_mode") != "staged":
            failures.append("source_mode")
        if not index.manifest.get("offline_candidate_only"):
            failures.append("offline_candidate_only")
    if invalid_content_hash_count:
        failures.append("invalid_content_hash")
    if invalid_chunk_content_hash_count:
        failures.append("invalid_chunk_content_hash")
    if foreign_corpus_embedding_count:
        failures.append("foreign_corpus_embedding")
    if invalid_vector_dimension_count:
        failures.append("invalid_vector_dimension")
    if duplicate_chunk_count:
        failures.append("duplicate_chunk_embedding")

    ready = bool(
        index
        and index.status == KnowledgeEmbeddingIndex.Status.STAGED
        and embedding_count == chunk_count
        and not failures
    )
    reused_embedding_count = (
        int(index.build_metrics.get("reused_embeddings", 0)) if index else 0
    )
    encoded_embedding_count = (
        int(
            index.build_metrics.get(
                "encoded_embeddings",
                max(0, embedding_count - reused_embedding_count),
            )
        )
        if index
        else 0
    )
    report = {
        "schema": "ai-knowledge-r2-embedding-release-candidate-validation/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "database": settings.DATABASES["default"]["NAME"],
        "corpus_id": args.corpus_id,
        "index_id": args.index_id,
        "status": "ready" if ready else "building_or_blocked",
        "promotion_eligible": False,
        "summary": {
            "document_version_count": version_count,
            "chunk_count": chunk_count,
            "page_chunk_count": chunks.exclude(
                section_type="financial_note_table"
            ).count(),
            "table_chunk_count": chunks.filter(
                section_type="financial_note_table"
            ).count(),
            "index_status": index.status if index else None,
            "expected_chunk_count": index.expected_chunk_count if index else 0,
            "embedded_chunk_count": index.embedded_chunk_count if index else 0,
            "actual_embedding_count": embedding_count,
            "reused_embedding_count": reused_embedding_count,
            "encoded_embedding_count": encoded_embedding_count,
            "invalid_content_hash_count": invalid_content_hash_count,
            "invalid_chunk_content_hash_count": invalid_chunk_content_hash_count,
            "foreign_corpus_embedding_count": foreign_corpus_embedding_count,
            "invalid_vector_dimension_count": invalid_vector_dimension_count,
            "duplicate_chunk_count": duplicate_chunk_count,
            "failure_count": len(failures),
        },
        "failures": failures,
        "gates": {
            "lifecycle_or_acceptance_promoted": False,
            "chat_enabled": False,
            "holdout_opened": False,
            "deployment_executed": False,
        },
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False))
    if args.require_ready and not ready:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
