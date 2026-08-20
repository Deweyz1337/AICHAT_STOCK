from __future__ import annotations

import argparse
import gc
import json
import os
import sys
import threading
import time
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

import psutil


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings_knowledge_local")

import django  # noqa: E402

django.setup()

from ai_knowledge.application.evaluation import QueryEvaluation, summarize  # noqa: E402
from ai_knowledge.application.ports import RetrievalFilter  # noqa: E402
from ai_knowledge.infrastructure.repository import DjangoKnowledgeVectorSearchRepository  # noqa: E402
from ai_knowledge.models import KnowledgeEmbeddingIndex  # noqa: E402


class PeakMemorySampler:
    def __init__(self):
        self.process = psutil.Process()
        self.peak = self.process.memory_info().rss
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._sample, daemon=True)

    def _sample(self):
        while not self.stop.wait(0.1):
            self.peak = max(self.peak, self.process.memory_info().rss)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.stop.set()
        self.thread.join()
        self.peak = max(self.peak, self.process.memory_info().rss)


def parse_args():
    parser = argparse.ArgumentParser(description="Evaluate a pinned multilingual reranker over BGE pgvector candidates.")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--split", choices=("development",), default="development")
    parser.add_argument("--cache-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def filters_for(judgments: dict, row: dict) -> RetrievalFilter:
    document = judgments["documents"][row["ticker"]]
    return RetrievalFilter(
        tenant_key=judgments["tenant_key"],
        corpus_id=judgments["corpus_id"],
        ticker=row["ticker"],
        period_end=date.fromisoformat(document["period_end"]),
        report_type=document["report_type"],
        consolidated=document["consolidated"],
    )


def main() -> int:
    args = parse_args()
    manifest = json.loads(args.manifest.resolve().read_text(encoding="utf-8"))
    if manifest.get("schema") != "ai-knowledge-reranker-bakeoff/v1":
        raise ValueError("Unsupported reranker manifest schema")
    judgments = json.loads((ROOT / manifest["judgments"]).read_text(encoding="utf-8"))
    rows = [
        row
        for row in judgments["judgments"]
        if judgments["documents"][row["ticker"]]["split"] == args.split
    ]
    embedding_spec = manifest["embedding_index"]
    index = KnowledgeEmbeddingIndex.objects.get(
        index_id=embedding_spec["index_id"],
        manifest_sha256=embedding_spec["manifest_sha256"],
        status__in=[KnowledgeEmbeddingIndex.Status.STAGED, KnowledgeEmbeddingIndex.Status.ACTIVE],
    )
    candidate_limit = int(manifest["candidate_generation"]["candidate_limit"])
    reranker_spec = manifest["reranker"]
    max_rerank_k = max(int(config["rerank_k"]) for config in manifest["configurations"])
    if max_rerank_k > candidate_limit:
        raise ValueError("rerank_k cannot exceed candidate_limit")

    from sentence_transformers import SentenceTransformer
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    cache_dir = args.cache_dir.resolve()
    sampler = PeakMemorySampler()
    with sampler:
        embedding_load_started = time.perf_counter()
        embedding_model = SentenceTransformer(
            embedding_spec["model_id"],
            revision=embedding_spec["model_revision"],
            trust_remote_code=False,
            cache_folder=str(cache_dir),
            device="cpu",
        )
        embedding_model.max_seq_length = 2048
        embedding_load_seconds = time.perf_counter() - embedding_load_started
        query_started = time.perf_counter()
        query_vectors = embedding_model.encode(
            [row["query"] for row in rows],
            batch_size=2,
            convert_to_numpy=True,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        query_encode_seconds = time.perf_counter() - query_started
        del embedding_model
        gc.collect()

        repository = DjangoKnowledgeVectorSearchRepository()
        candidates = [
            repository.search_vector(
                vector.tolist(),
                filters_for(judgments, row),
                index_id=index.index_id,
                limit=candidate_limit,
            )
            for row, vector in zip(rows, query_vectors, strict=True)
        ]
        del query_vectors
        gc.collect()

        reranker_load_started = time.perf_counter()
        tokenizer = AutoTokenizer.from_pretrained(
            reranker_spec["model_id"],
            revision=reranker_spec["revision"],
            cache_dir=str(cache_dir),
            trust_remote_code=reranker_spec["trust_remote_code"],
        )
        model_options = {
            "revision": reranker_spec["revision"],
            "cache_dir": str(cache_dir),
            "trust_remote_code": reranker_spec["trust_remote_code"],
            "torch_dtype": torch.float32,
        }
        if reranker_spec.get("code_dependency"):
            model_options["code_revision"] = reranker_spec["code_dependency"]["revision"]
        reranker = AutoModelForSequenceClassification.from_pretrained(
            reranker_spec["model_id"],
            **model_options,
        )
        reranker.eval()
        reranker_load_seconds = time.perf_counter() - reranker_load_started

        flat_pairs = [
            (row["query"], candidate.content)
            for row, query_candidates in zip(rows, candidates, strict=True)
            for candidate in query_candidates[:max_rerank_k]
        ]
        scores = []
        rerank_started = time.perf_counter()
        batch_size = int(reranker_spec["batch_size"])
        for offset in range(0, len(flat_pairs), batch_size):
            batch = flat_pairs[offset : offset + batch_size]
            encoded = tokenizer(
                [pair[0] for pair in batch],
                [pair[1] for pair in batch],
                padding=True,
                truncation=True,
                max_length=int(reranker_spec["max_pair_tokens"]),
                return_tensors="pt",
            )
            with torch.no_grad():
                logits = reranker(**encoded).logits.reshape(-1)
            scores.extend(float(value) for value in logits.cpu())
        rerank_seconds = time.perf_counter() - rerank_started

    score_cursor = 0
    scores_by_query = []
    for query_candidates in candidates:
        count = min(len(query_candidates), max_rerank_k)
        scores_by_query.append(scores[score_cursor : score_cursor + count])
        score_cursor += count

    configurations = {}
    details = defaultdict(list)
    cutoffs = (1, 3, 5, 10, 20, 30)
    for config in manifest["configurations"]:
        name = config["name"]
        rerank_k = int(config["rerank_k"])
        evaluations = []
        for row, query_candidates, query_scores in zip(rows, candidates, scores_by_query, strict=True):
            bounded_k = min(rerank_k, len(query_candidates))
            head = list(range(bounded_k))
            if bounded_k:
                head.sort(key=lambda item: (-query_scores[item], query_candidates[item].chunk_id))
            ranking = head + list(range(bounded_k, len(query_candidates)))
            relevant_pages = set(row["relevant_pages"])
            relevance = tuple(
                int(query_candidates[item].page_start in relevant_pages) for item in ranking
            )
            evaluations.append(
                QueryEvaluation(
                    row["query_id"],
                    args.split,
                    row["query_type"],
                    len(relevant_pages),
                    relevance,
                )
            )
            details[name].append(
                {
                    "query_id": row["query_id"],
                    "first_relevant_rank": next(
                        (rank for rank, grade in enumerate(relevance, start=1) if grade), None
                    ),
                    "results": [
                        {
                            "rank": rank,
                            "candidate_rank": item + 1,
                            "page": query_candidates[item].page_start,
                            "chunk_id": query_candidates[item].chunk_id,
                            "vector_similarity": query_candidates[item].rank,
                            "reranker_score": query_scores[item] if item < bounded_k else None,
                            "relevant": bool(relevance[rank - 1]),
                        }
                        for rank, item in enumerate(ranking[:10], start=1)
                    ],
                }
            )
        configurations[name] = summarize(evaluations, cutoffs=cutoffs)

    report = {
        "schema": "ai-knowledge-reranker-evaluation/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "bakeoff_id": manifest["bakeoff_id"],
        "split": args.split,
        "query_count": len(rows),
        "candidate_limit": candidate_limit,
        "reranker": reranker_spec,
        "runtime": {
            "embedding_load_seconds": round(embedding_load_seconds, 3),
            "query_encode_seconds": round(query_encode_seconds, 3),
            "reranker_load_seconds": round(reranker_load_seconds, 3),
            "rerank_seconds": round(rerank_seconds, 3),
            "pair_count": len(flat_pairs),
            "pairs_per_second": round(len(flat_pairs) / rerank_seconds, 3),
            "peak_rss_mb": round(sampler.peak / 1024 / 1024, 3),
        },
        "configurations": configurations,
        "details": dict(details),
    }
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), "runtime": report["runtime"], "configurations": configurations}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
