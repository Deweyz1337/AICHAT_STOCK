from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings_knowledge_local")

import django  # noqa: E402

django.setup()

from django.db import models  # noqa: E402
from ai_knowledge.models import (  # noqa: E402
    KnowledgeChunkEmbedding,
    KnowledgeDocumentVersion,
    KnowledgeEmbeddingIndex,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate a simulation BGE index before preview evaluation.")
    parser.add_argument("--dataset", required=True, type=Path)
    parser.add_argument("--index-id", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--require-ready", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    dataset = json.loads(args.dataset.resolve().read_text(encoding="utf-8"))
    failures = []
    if dataset.get("schema") != "ai-knowledge-retrieval-benchmark-preview/v1":
        failures.append("unsupported_dataset_schema")
    if dataset.get("acceptance_eligible") is not False or dataset.get("acceptance_promoted") is not False:
        failures.append("simulation_dataset_not_fail_closed")

    expected_versions = {row["relevant_document_version_id"] for row in dataset.get("judgments", [])}
    try:
        index = KnowledgeEmbeddingIndex.objects.get(index_id=args.index_id)
    except KnowledgeEmbeddingIndex.DoesNotExist:
        index = None
        failures.append("index_not_found")

    summary = {
        "expected_version_count": len(expected_versions),
        "expected_chunk_count": 0,
        "index_expected_chunk_count": 0,
        "index_embedded_chunk_count": 0,
        "actual_embedding_count": 0,
        "invalid_content_hash_count": 0,
        "missing_manifest_version_count": 0,
        "index_status": "missing",
    }
    ready = False
    if index is not None:
        expected_chunks = sum(
            version.chunks.filter(searchable=True).count()
            for version in KnowledgeDocumentVersion.objects.filter(version_id__in=expected_versions)
        )
        actual_embeddings = KnowledgeChunkEmbedding.objects.filter(index=index).count()
        invalid_hashes = KnowledgeChunkEmbedding.objects.filter(index=index).exclude(
            content_sha256=models.F("chunk__content_sha256")
        ).count()
        manifest_versions = {row["version_id"] for row in index.manifest.get("source_versions", [])}
        missing_manifest = expected_versions - manifest_versions
        summary.update(
            expected_chunk_count=expected_chunks,
            index_expected_chunk_count=index.expected_chunk_count,
            index_embedded_chunk_count=index.embedded_chunk_count,
            actual_embedding_count=actual_embeddings,
            invalid_content_hash_count=invalid_hashes,
            missing_manifest_version_count=len(missing_manifest),
            index_status=index.status,
        )
        ready = (
            index.status == KnowledgeEmbeddingIndex.Status.STAGED
            and index.expected_chunk_count == expected_chunks
            and index.embedded_chunk_count == expected_chunks
            and actual_embeddings == expected_chunks
            and invalid_hashes == 0
            and not missing_manifest
        )
        if index.expected_chunk_count != expected_chunks:
            failures.append("index_expected_chunk_count_mismatch")
        if missing_manifest:
            failures.append("dataset_versions_missing_from_index_manifest")
        if invalid_hashes:
            failures.append("embedding_content_hash_mismatch")
        if index.status not in {KnowledgeEmbeddingIndex.Status.BUILDING, KnowledgeEmbeddingIndex.Status.STAGED}:
            failures.append(f"invalid_index_status:{index.status}")

    payload = {
        "schema": "ai-knowledge-simulation-embedding-index-validation/v1",
        "status": "ready" if ready else "building_or_not_ready",
        "simulation_only": True,
        "acceptance_promoted": False,
        "ready_for_development_evaluation": ready,
        "summary": {**summary, "failure_count": len(failures)},
        "failures": failures,
    }
    args.output.resolve().parent.mkdir(parents=True, exist_ok=True)
    args.output.resolve().write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": payload["status"], **payload["summary"]}, ensure_ascii=False))
    return 1 if args.require_ready and not ready else 0


if __name__ == "__main__":
    raise SystemExit(main())
