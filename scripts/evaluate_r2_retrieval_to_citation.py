from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings_knowledge_local")

import django  # noqa: E402

django.setup()

from ai_knowledge.application.citations import ExactExtractClaimVerifier  # noqa: E402
from ai_knowledge.application.hybrid import fuse_vector_primary_candidates  # noqa: E402
from ai_knowledge.application.ports import RetrievalFilter  # noqa: E402
from ai_knowledge.infrastructure.repository import (  # noqa: E402
    DjangoKnowledgeSearchRepository,
    DjangoKnowledgeVectorSearchRepository,
)
from ai_knowledge.models import KnowledgeChunk, KnowledgeEmbeddingIndex  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Evaluate frozen retrieval through exact citation verification.")
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--embedding-manifest", type=Path, required=True)
    parser.add_argument("--judgments", type=Path, required=True)
    parser.add_argument("--cache-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    index = max(0, min(len(ordered) - 1, int((len(ordered) - 1) * fraction + 0.5)))
    return ordered[index]


def main() -> int:
    args = parse_args()
    candidate = json.loads(args.candidate.resolve().read_text(encoding="utf-8"))
    if candidate["status"] != "holdout_v2_passed_pending_r2_5":
        raise ValueError("Retrieval candidate has not passed its frozen holdout gate")
    judgment_bytes = args.judgments.resolve().read_bytes()
    dataset_sha256 = hashlib.sha256(judgment_bytes).hexdigest()
    dataset = json.loads(judgment_bytes.decode("utf-8"))
    if dataset["split"] != "development" or dataset["corpus_id"] != candidate["corpus_id"]:
        raise ValueError("Retrieval-to-citation evaluation is locked to the development corpus")
    bakeoff = json.loads(args.embedding_manifest.resolve().read_text(encoding="utf-8"))
    model_spec = bakeoff["models"]["bge_m3"]
    common = bakeoff["common"]
    index_spec = candidate["embedding_index"]
    index = KnowledgeEmbeddingIndex.objects.get(
        index_id=index_spec["index_id"],
        tenant_key=dataset["tenant_key"],
        corpus_id=dataset["corpus_id"],
        status=KnowledgeEmbeddingIndex.Status.STAGED,
    )
    if (
        index.manifest_sha256 != index_spec["manifest_sha256"]
        or index.model_id != index_spec["model_id"]
        or index.model_revision != index_spec["model_revision"]
        or index.dimension != index_spec["dimension"]
    ):
        raise RuntimeError("Development index differs from the frozen candidate")

    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(
        model_spec["model_id"], revision=model_spec["revision"], trust_remote_code=False,
        cache_folder=str(args.cache_dir.resolve()), device=common["device"],
    )
    model.max_seq_length = common["max_sequence_length"]
    encode_started = time.perf_counter()
    vectors = model.encode(
        [common["query_prefix"] + case["query"] for case in dataset["cases"]],
        batch_size=max(1, model_spec["batch_size"] * 2), convert_to_numpy=True,
        normalize_embeddings=True, show_progress_bar=False,
    )
    encode_seconds = time.perf_counter() - encode_started
    lexical_repository = DjangoKnowledgeSearchRepository()
    vector_repository = DjangoKnowledgeVectorSearchRepository()
    verifier = ExactExtractClaimVerifier()
    retrieval_config = candidate["retrieval"]

    expected_support_count = retrieved_support_count = 0
    predicted_citation_count = correct_citation_count = 0
    status_correct = false_verified = fabricated_quote_count = scope_violation_count = 0
    latencies = []
    details = []
    for case, vector in zip(dataset["cases"], vectors, strict=True):
        started = time.perf_counter()
        seed = KnowledgeChunk.objects.select_related("version__document").get(
            chunk_id=case["candidate_chunk_ids"][0]
        )
        document = seed.version.document
        filters = RetrievalFilter(
            dataset["tenant_key"], dataset["corpus_id"], ticker=case["ticker"],
            period_end=document.period_end, report_type=document.report_type,
            consolidated=document.consolidated,
        )
        lexical = lexical_repository.search_text(
            case["query"], filters, limit=retrieval_config["channel_limit"]
        )
        dense = vector_repository.search_vector(
            vector.tolist(), filters, index_id=index.index_id, limit=retrieval_config["channel_limit"]
        )
        fused = fuse_vector_primary_candidates(
            lexical, dense,
            lexical_agreement_bonus=retrieval_config["lexical_agreement_bonus"],
            channel_limit=retrieval_config["channel_limit"],
            limit=retrieval_config["result_limit"],
        )
        chunks = tuple(row.chunk for row in fused)
        expected_ids = set(case["expected_supporting_chunk_ids"])
        retrieved_ids = {chunk.chunk_id for chunk in chunks}
        expected_support_count += len(expected_ids)
        retrieved_support_count += len(expected_ids & retrieved_ids)
        scope_violation_count += sum(
            chunk.ticker != case["ticker"]
            or chunk.period_end != document.period_end.isoformat()
            or chunk.document_version_id != seed.version.version_id
            for chunk in chunks
        )
        verification = verifier.verify(
            claim_id=case["case_id"], claim_text=case["claim_text"], candidates=chunks
        )
        predicted_ids = set(verification.supporting_chunk_ids)
        predicted_citation_count += len(predicted_ids)
        correct_citation_count += len(predicted_ids & expected_ids)
        status_correct += int(verification.status.value == case["expected_status"])
        false_verified += int(case["expected_status"] != "verified" and verification.status.value == "verified")
        chunk_map = {chunk.chunk_id: chunk for chunk in chunks}
        for citation in verification.citations:
            chunk = chunk_map[citation.chunk_id]
            fabricated_quote_count += int(
                chunk.content[citation.character_start:citation.character_end] != citation.quote
                or citation.quote != case["claim_text"]
            )
        elapsed_ms = (time.perf_counter() - started) * 1000
        latencies.append(elapsed_ms)
        details.append({
            "case_id": case["case_id"],
            "expected_status": case["expected_status"],
            "actual_status": verification.status.value,
            "support_retrieved": expected_ids <= retrieved_ids,
            "supporting_chunk_ids": sorted(predicted_ids),
            "candidate_count": len(chunks),
            "elapsed_ms": round(elapsed_ms, 3),
        })

    case_count = len(details)
    citation_precision = correct_citation_count / predicted_citation_count if predicted_citation_count else 1.0
    citation_completeness = correct_citation_count / expected_support_count if expected_support_count else 1.0
    retrieval_support_recall = retrieved_support_count / expected_support_count if expected_support_count else 1.0
    metrics = {
        "case_count": case_count,
        "status_accuracy": round(status_correct / case_count, 6),
        "retrieval_support_recall": round(retrieval_support_recall, 6),
        "citation_precision": round(citation_precision, 6),
        "citation_completeness": round(citation_completeness, 6),
        "false_verified_count": false_verified,
        "fabricated_quote_count": fabricated_quote_count,
        "scope_violation_count": scope_violation_count,
        "query_encode_seconds": round(encode_seconds, 3),
        "pipeline_latency_ms_p50": round(percentile(latencies, 0.50), 3),
        "pipeline_latency_ms_p95": round(percentile(latencies, 0.95), 3),
    }
    gate_checks = {
        "status_accuracy": metrics["status_accuracy"] == 1.0,
        "retrieval_support_recall": metrics["retrieval_support_recall"] == 1.0,
        "citation_precision": metrics["citation_precision"] == 1.0,
        "citation_completeness": metrics["citation_completeness"] == 1.0,
        "false_verified_hard_zero": false_verified == 0,
        "fabricated_quote_hard_zero": fabricated_quote_count == 0,
        "scope_violation_hard_zero": scope_violation_count == 0,
    }
    report = {
        "schema": "ai-knowledge-retrieval-to-citation-evaluation/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset_id": dataset["dataset_id"],
        "dataset_sha256": dataset_sha256,
        "candidate_id": candidate["candidate_id"],
        "index_id": index.index_id,
        "verifier_id": verifier.verifier_id,
        "llm_executed": False,
        "metrics": metrics,
        "gate_checks": gate_checks,
        "gate_passed": all(gate_checks.values()),
        "cases": details,
    }
    args.output.resolve().parent.mkdir(parents=True, exist_ok=True)
    args.output.resolve().write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"gate_passed": report["gate_passed"], "metrics": metrics}, ensure_ascii=False, indent=2))
    return 0 if report["gate_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
