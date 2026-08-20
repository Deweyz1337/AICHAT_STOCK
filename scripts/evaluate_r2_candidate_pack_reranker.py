from __future__ import annotations

import argparse
import json
import threading
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[1]
import sys

sys.path.insert(0, str(ROOT / "backend"))
from ai_knowledge.application.evaluation import QueryEvaluation, summarize  # noqa: E402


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


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Evaluate BGE reranker on an isolated R2 candidate pack.")
    parser.add_argument("--candidate-pack", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--cache-dir", type=Path, required=True)
    parser.add_argument("--max-queries", type=int, default=None)
    parser.add_argument(
        "--query-ids-from-audit",
        type=Path,
        default=None,
        help="Restrict evaluation to query IDs in the rows array of a manual audit artifact.",
    )
    parser.add_argument("--max-rerank-k", type=int, default=None)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    pack = json.loads(args.candidate_pack.resolve().read_text(encoding="utf-8"))
    manifest = json.loads(args.manifest.resolve().read_text(encoding="utf-8"))
    if pack.get("schema") != "ai-knowledge-reranker-candidate-pack/v1":
        raise ValueError("Unsupported candidate pack schema")
    if not pack.get("simulation_only") or pack.get("acceptance_promoted"):
        raise ValueError("Reranker benchmark requires a non-promotable simulation pack")
    if pack["integrity"]["filter_leakage_count"]:
        raise ValueError("Candidate pack contains filter leakage")

    reranker_spec = manifest["reranker"]
    configurations = manifest["configurations"]
    max_rerank_k = max(int(config["rerank_k"]) for config in configurations)
    rows = pack["queries"]
    if args.query_ids_from_audit is not None:
        audit = json.loads(
            args.query_ids_from_audit.resolve().read_text(encoding="utf-8")
        )
        query_ids = {row["query_id"] for row in audit.get("rows", [])}
        if not query_ids:
            raise ValueError("Audit artifact does not contain query IDs")
        rows = [row for row in rows if row["query_id"] in query_ids]
        missing = query_ids - {row["query_id"] for row in rows}
        if missing:
            raise ValueError(f"Candidate pack is missing audited queries: {sorted(missing)}")
    if args.max_queries is not None:
        if args.max_queries < 1:
            raise ValueError("max-queries must be positive")
        rows = rows[: args.max_queries]
    if args.max_rerank_k is not None:
        if args.max_rerank_k < 1:
            raise ValueError("max-rerank-k must be positive")
        max_rerank_k = min(max_rerank_k, args.max_rerank_k)
        configurations = [
            config for config in configurations if int(config["rerank_k"]) <= max_rerank_k
        ]
    from transformers import AutoModelForSequenceClassification, AutoTokenizer
    import torch

    cache_dir = args.cache_dir.resolve()
    sampler = PeakMemorySampler()
    with sampler:
        started = time.perf_counter()
        tokenizer = AutoTokenizer.from_pretrained(
            reranker_spec["model_id"],
            revision=reranker_spec["revision"],
            cache_dir=str(cache_dir),
            trust_remote_code=reranker_spec["trust_remote_code"],
        )
        model = AutoModelForSequenceClassification.from_pretrained(
            reranker_spec["model_id"],
            revision=reranker_spec["revision"],
            cache_dir=str(cache_dir),
            trust_remote_code=reranker_spec["trust_remote_code"],
            torch_dtype=torch.float32,
        )
        model.eval()
        load_seconds = time.perf_counter() - started
        flat_pairs = [
            (row["retrieval_query"], candidate["passage"])
            for row in rows
            for candidate in row["candidates"][:max_rerank_k]
        ]
        scores = []
        started = time.perf_counter()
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
                logits = model(**encoded).logits.reshape(-1)
            scores.extend(float(value) for value in logits.cpu())
            completed = min(offset + len(batch), len(flat_pairs))
            if completed == len(flat_pairs) or completed % 20 == 0:
                elapsed = time.perf_counter() - started
                rate = completed / elapsed if elapsed else 0.0
                print(
                    json.dumps(
                        {
                            "progress_pairs": completed,
                            "pair_count": len(flat_pairs),
                            "pairs_per_second": round(rate, 3),
                        }
                    ),
                    flush=True,
                )
        rerank_seconds = time.perf_counter() - started

    score_cursor = 0
    scores_by_query = []
    for row in rows:
        count = min(len(row["candidates"]), max_rerank_k)
        scores_by_query.append(scores[score_cursor : score_cursor + count])
        score_cursor += count

    configurations_report = {}
    details = defaultdict(list)
    for config in configurations:
        name = config["name"]
        rerank_k = int(config["rerank_k"])
        evaluations = []
        for row, query_scores in zip(rows, scores_by_query, strict=True):
            bounded = min(rerank_k, len(row["candidates"]))
            head = list(range(bounded))
            if bounded:
                head.sort(key=lambda index: (-query_scores[index], row["candidates"][index]["chunk_id"]))
            ranking = head + list(range(bounded, len(row["candidates"])))
            relevance = tuple(
                int(row["candidates"][index]["relevant"])
                for index in ranking
            )
            evaluations.append(
                QueryEvaluation(
                    row["query_id"],
                    pack["split"],
                    row["query_type"],
                    len(row["relevant_pages"]),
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
                            "candidate_rank": index + 1,
                            "chunk_id": row["candidates"][index]["chunk_id"],
                            "reranker_score": query_scores[index] if index < bounded else None,
                            "relevant": bool(relevance[rank - 1]),
                        }
                        for rank, index in enumerate(ranking[:10], start=1)
                    ],
                }
            )
        configurations_report[name] = summarize(evaluations, cutoffs=(1, 3, 5, 10, 20, 30))

    report = {
        "schema": "ai-knowledge-reranker-candidate-pack-evaluation/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "simulation_only": True,
        "acceptance_promoted": False,
        "candidate_pack": str(args.candidate_pack.resolve()),
        "candidate_union": pack["candidate_union"],
        "passage_builder_version": pack["passage_builder_version"],
        "reranker": reranker_spec,
        "runtime": {
            "reranker_load_seconds": round(load_seconds, 3),
            "rerank_seconds": round(rerank_seconds, 3),
            "pair_count": len(flat_pairs),
            "pairs_per_second": round(len(flat_pairs) / rerank_seconds, 3) if rerank_seconds else None,
            "peak_rss_mb": round(sampler.peak / 1024 / 1024, 3),
        },
        "query_selection": {
            "query_count": len(rows),
            "audit_filter": (
                str(args.query_ids_from_audit.resolve())
                if args.query_ids_from_audit is not None
                else None
            ),
        },
        "configurations": configurations_report,
        "details": dict(details),
    }
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), "runtime": report["runtime"], "configurations": configurations_report}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
