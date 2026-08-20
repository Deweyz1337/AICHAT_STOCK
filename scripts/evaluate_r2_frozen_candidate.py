from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings_knowledge_local")

import django  # noqa: E402

django.setup()

from ai_knowledge.application.evaluation import QueryEvaluation, summarize, summarize_groups  # noqa: E402
from ai_knowledge.application.hybrid import fuse_vector_primary_candidates  # noqa: E402
from ai_knowledge.application.ports import RetrievalFilter  # noqa: E402
from ai_knowledge.infrastructure.repository import (  # noqa: E402
    DjangoKnowledgeSearchRepository,
    DjangoKnowledgeVectorSearchRepository,
)
from ai_knowledge.models import KnowledgeEmbeddingIndex  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Open one sealed holdout for one frozen R2 candidate.")
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--embedding-manifest", type=Path, required=True)
    parser.add_argument("--judgments", type=Path, required=True)
    parser.add_argument("--index-id", required=True)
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
    if args.output.exists():
        raise ValueError("Holdout output already exists; a second opening is forbidden")
    candidate_bytes = args.candidate.resolve().read_bytes()
    candidate_sha256 = hashlib.sha256(candidate_bytes).hexdigest()
    candidate = json.loads(candidate_bytes.decode("utf-8"))
    holdout = candidate["holdout_v2"]
    if candidate["status"] != "frozen_pending_holdout_v2" or holdout["status"] != "sealed_not_consumed":
        raise ValueError("Candidate/holdout is not in the sealed pre-open state")
    judgments_bytes = args.judgments.resolve().read_bytes()
    judgments_sha256 = hashlib.sha256(judgments_bytes).hexdigest()
    if judgments_sha256 != holdout["judgments_sha256"]:
        raise ValueError("Judgment artifact hash differs from the frozen candidate")
    judgments = json.loads(judgments_bytes.decode("utf-8"))
    if judgments["status"] != "sealed_not_consumed" or judgments["reservation_id"] != holdout["reservation_id"]:
        raise ValueError("Judgment seal mismatch")
    bakeoff = json.loads(args.embedding_manifest.resolve().read_text(encoding="utf-8"))
    model_spec = bakeoff["models"]["bge_m3"]
    common = bakeoff["common"]
    index = KnowledgeEmbeddingIndex.objects.get(
        index_id=args.index_id,
        tenant_key=judgments["tenant_key"],
        corpus_id=judgments["corpus_id"],
        status=KnowledgeEmbeddingIndex.Status.STAGED,
        embedded_chunk_count=222,
    )
    if (
        index.model_id != candidate["embedding_index"]["model_id"]
        or index.model_revision != candidate["embedding_index"]["model_revision"]
        or index.dimension != candidate["embedding_index"]["dimension"]
    ):
        raise RuntimeError("Holdout index model contract differs from frozen candidate")

    from sentence_transformers import SentenceTransformer

    rows = judgments["judgments"]
    model = SentenceTransformer(
        model_spec["model_id"], revision=model_spec["revision"], trust_remote_code=False,
        cache_folder=str(args.cache_dir.resolve()), device=common["device"],
    )
    model.max_seq_length = common["max_sequence_length"]
    encoded_at = time.perf_counter()
    vectors = model.encode(
        [common["query_prefix"] + row["query"] for row in rows],
        batch_size=max(1, model_spec["batch_size"] * 2), convert_to_numpy=True,
        normalize_embeddings=True, show_progress_bar=False,
    )
    query_encode_seconds = time.perf_counter() - encoded_at
    lexical_repository = DjangoKnowledgeSearchRepository()
    vector_repository = DjangoKnowledgeVectorSearchRepository()
    config = candidate["retrieval"]
    evaluations = {"candidate": [], "vector_only": []}
    details = []
    query_retrieval_ms = []
    scope_violation_count = 0
    retrieval_at = time.perf_counter()
    for row, vector in zip(rows, vectors, strict=True):
        row_started_at = time.perf_counter()
        document = judgments["documents"][row["ticker"]]
        filters = RetrievalFilter(
            judgments["tenant_key"], judgments["corpus_id"], ticker=row["ticker"],
            period_end=date.fromisoformat(document["period_end"]), report_type=document["report_type"],
            consolidated=document["consolidated"],
        )
        lexical = lexical_repository.search_text(row["query"], filters, limit=config["channel_limit"])
        dense = vector_repository.search_vector(
            vector.tolist(), filters, index_id=index.index_id, limit=config["channel_limit"]
        )
        fused_sets = {
            "candidate": fuse_vector_primary_candidates(
                lexical, dense, lexical_agreement_bonus=config["lexical_agreement_bonus"],
                limit=config["result_limit"], channel_limit=config["channel_limit"],
            ),
            "vector_only": fuse_vector_primary_candidates(
                lexical, dense, lexical_agreement_bonus=0.0,
                limit=config["result_limit"], channel_limit=config["channel_limit"],
            ),
        }
        expected_version = document["version_id"]
        for items in fused_sets.values():
            scope_violation_count += sum(
                item.chunk.document_version_id != expected_version
                or item.chunk.ticker != row["ticker"]
                or item.chunk.period_end != document["period_end"]
                for item in items
            )
        relevant_pages = set(row["relevant_pages"])
        row_detail = {"query_id": row["query_id"], "ticker": row["ticker"], "ranks": {}}
        for key, items in fused_sets.items():
            relevance = tuple(int(item.chunk.page_start in relevant_pages) for item in items)
            evaluations[key].append(
                QueryEvaluation(row["query_id"], "holdout_v2", row["query_type"], len(relevant_pages), relevance)
            )
            row_detail["ranks"][key] = next(
                (rank for rank, value in enumerate(relevance, start=1) if value), None
            )
        row_latency_ms = (time.perf_counter() - row_started_at) * 1000
        query_retrieval_ms.append(row_latency_ms)
        row_detail["retrieval_ms"] = round(row_latency_ms, 3)
        details.append(row_detail)
    retrieval_seconds = time.perf_counter() - retrieval_at
    cutoffs = (1, 3, 5, 10, 20, 30)
    candidate_metrics = summarize(evaluations["candidate"], cutoffs=cutoffs)
    vector_metrics = summarize(evaluations["vector_only"], cutoffs=cutoffs)
    deltas = {
        "mrr_at_10": round(candidate_metrics["mrr@10"] - vector_metrics["mrr@10"], 6),
        "ndcg_at_10": round(candidate_metrics["ndcg@10"] - vector_metrics["ndcg@10"], 6),
    }
    gate = holdout["acceptance_gate"]
    gate_checks = {
        "scope_hard_zero": scope_violation_count == gate["scope_violation_count"],
        "hit_rate_at_10": candidate_metrics["hit_rate@10"] >= gate["minimum_hit_rate_at_10"],
        "recall_at_30": candidate_metrics["recall@30"] >= gate["minimum_recall_at_30"],
        "mrr_non_regression": deltas["mrr_at_10"] >= gate["minimum_mrr_delta_vs_vector_only"],
        "ndcg_non_regression": deltas["ndcg_at_10"] >= gate["minimum_ndcg_delta_vs_vector_only"],
        "runtime_errors": gate["runtime_error_count"] == 0,
    }
    report = {
        "schema": "ai-knowledge-frozen-candidate-holdout-evaluation/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "candidate_id": candidate["candidate_id"],
        "candidate_sha256": candidate_sha256,
        "reservation_id": holdout["reservation_id"],
        "judgments_sha256": judgments_sha256,
        "index_id": index.index_id,
        "index_manifest_sha256": index.manifest_sha256,
        "evaluation_run": 1,
        "configuration": {
            "fusion": config["fusion"],
            "lexical_agreement_bonus": config["lexical_agreement_bonus"],
            "channel_limit": config["channel_limit"],
            "result_limit": config["result_limit"],
        },
        "query_encode_seconds": round(query_encode_seconds, 3),
        "retrieval_seconds": round(retrieval_seconds, 3),
        "retrieval_latency_ms": {
            "p50": round(percentile(query_retrieval_ms, 0.50), 3),
            "p95": round(percentile(query_retrieval_ms, 0.95), 3),
            "maximum": round(max(query_retrieval_ms, default=0.0), 3),
        },
        "scope_violation_count": scope_violation_count,
        "candidate_metrics": candidate_metrics,
        "vector_only_metrics": vector_metrics,
        "deltas_vs_vector_only": deltas,
        "by_query_type": summarize_groups(evaluations["candidate"], cutoffs=cutoffs),
        "gate_checks": gate_checks,
        "gate_passed": all(gate_checks.values()),
        "queries": details,
    }
    args.output.resolve().parent.mkdir(parents=True, exist_ok=True)
    args.output.resolve().write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "candidate_id": report["candidate_id"], "gate_passed": report["gate_passed"],
        "candidate_metrics": candidate_metrics, "vector_only_metrics": vector_metrics,
        "deltas_vs_vector_only": deltas, "gate_checks": gate_checks,
    }, ensure_ascii=False, indent=2))
    return 0 if report["gate_passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
