from __future__ import annotations

import argparse
import json
import os
import platform
import sys
import threading
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import psutil


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings_knowledge_local")

import django  # noqa: E402

django.setup()

from ai_knowledge.application.evaluation import QueryEvaluation, summarize, summarize_groups  # noqa: E402
from ai_knowledge.models import (  # noqa: E402
    AcceptanceStatus,
    KnowledgeChunk,
    KnowledgeDocumentVersion,
)


class PeakMemorySampler:
    def __init__(self, interval_seconds: float = 0.1):
        self.process = psutil.Process()
        self.interval_seconds = interval_seconds
        self.peak = self.process.memory_info().rss
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._sample, daemon=True)

    def _sample(self) -> None:
        while not self._stop.wait(self.interval_seconds):
            self.peak = max(self.peak, self.process.memory_info().rss)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, exc_type, exc, traceback):
        self._stop.set()
        self._thread.join()
        self.peak = max(self.peak, self.process.memory_info().rss)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="R2 dense embedding bake-off over version-pinned judgments.")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--split", choices=("development", "holdout", "all"), default="development")
    parser.add_argument("--cache-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def validate_corpus(judgments: dict) -> None:
    errors: list[str] = []
    for ticker, expected in judgments["documents"].items():
        try:
            version = KnowledgeDocumentVersion.objects.select_related("document").get(
                version_id=expected["version_id"],
                lifecycle=KnowledgeDocumentVersion.Lifecycle.PUBLISHED,
                mechanical_acceptance=AcceptanceStatus.ACCEPTED,
                retrieval_acceptance=AcceptanceStatus.ACCEPTED,
                is_active=True,
            )
        except KnowledgeDocumentVersion.DoesNotExist:
            errors.append(f"{ticker}: required published retrieval version is unavailable")
            continue
        document = version.document
        actual = (document.ticker, document.period_end.isoformat(), document.report_type, document.consolidated)
        wanted = (ticker, expected["period_end"], expected["report_type"], expected["consolidated"])
        if actual != wanted or version.source_file != expected["source_file"]:
            errors.append(f"{ticker}: version metadata/source provenance mismatch")
        page_set = set(version.chunks.filter(searchable=True).values_list("page_start", flat=True))
        judged_pages = {
            page
            for judgment in judgments["judgments"]
            if judgment["ticker"] == ticker
            for page in judgment["relevant_pages"]
        }
        missing = sorted(judged_pages - page_set)
        if missing:
            errors.append(f"{ticker}: judged pages absent from searchable chunks: {missing}")
    if errors:
        raise RuntimeError("Invalid evaluation corpus:\n- " + "\n- ".join(errors))


def main() -> int:
    args = parse_args()
    manifest_path = args.manifest.resolve()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("schema") != "ai-knowledge-embedding-bakeoff/v1":
        raise RuntimeError("Unsupported embedding manifest schema")
    if args.model not in manifest["models"]:
        raise RuntimeError(f"Unknown model key: {args.model}")
    model_spec = manifest["models"][args.model]
    common = manifest["common"]
    judgments_path = (ROOT / manifest["judgments"]).resolve()
    judgments = json.loads(judgments_path.read_text(encoding="utf-8"))
    validate_corpus(judgments)

    selected = [
        judgment
        for judgment in judgments["judgments"]
        if args.split == "all" or judgments["documents"][judgment["ticker"]]["split"] == args.split
    ]
    if not selected:
        raise RuntimeError(f"No judgments selected for split={args.split}")

    from sentence_transformers import SentenceTransformer
    import sentence_transformers
    import torch
    import transformers

    args.cache_dir.mkdir(parents=True, exist_ok=True)
    output_path = args.output.resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    sampler = PeakMemorySampler()
    with sampler:
        load_started = time.perf_counter()
        model = SentenceTransformer(
            model_spec["model_id"],
            revision=model_spec["revision"],
            trust_remote_code=model_spec["trust_remote_code"],
            cache_folder=str(args.cache_dir.resolve()),
            device=common["device"],
        )
        model.max_seq_length = common["max_sequence_length"]
        load_seconds = time.perf_counter() - load_started
        dimension = model.get_sentence_embedding_dimension()
        if dimension != model_spec["expected_dimension"]:
            raise RuntimeError(f"Embedding dimension mismatch: expected {model_spec['expected_dimension']}, got {dimension}")

        chunks_by_ticker: dict[str, list] = {}
        all_chunks = []
        for ticker in sorted({row["ticker"] for row in selected}):
            document = judgments["documents"][ticker]
            chunks = list(
                KnowledgeChunk.objects.select_related("version__document")
                .filter(
                    version__version_id=document["version_id"],
                    version__is_active=True,
                    searchable=True,
                )
                .order_by("ordinal")
            )
            chunks_by_ticker[ticker] = chunks
            all_chunks.extend(chunks)

        document_texts = [common["document_prefix"] + chunk.content for chunk in all_chunks]
        document_started = time.perf_counter()
        document_vectors = model.encode(
            document_texts,
            batch_size=model_spec["batch_size"],
            convert_to_numpy=True,
            normalize_embeddings=common["normalize_embeddings"],
            show_progress_bar=True,
        )
        document_encode_seconds = time.perf_counter() - document_started
        vectors_by_ticker: dict[str, np.ndarray] = {}
        cursor = 0
        for ticker, chunks in chunks_by_ticker.items():
            vectors_by_ticker[ticker] = document_vectors[cursor : cursor + len(chunks)]
            cursor += len(chunks)

        query_texts = [common["query_prefix"] + row["query"] for row in selected]
        query_started = time.perf_counter()
        query_vectors = model.encode(
            query_texts,
            batch_size=max(1, model_spec["batch_size"] * 2),
            convert_to_numpy=True,
            normalize_embeddings=common["normalize_embeddings"],
            show_progress_bar=False,
        )
        query_encode_seconds = time.perf_counter() - query_started

        evaluations: list[QueryEvaluation] = []
        details: list[dict] = []
        for judgment, query_vector in zip(selected, query_vectors, strict=True):
            ticker = judgment["ticker"]
            chunks = chunks_by_ticker[ticker]
            scores = vectors_by_ticker[ticker] @ query_vector
            ranking = np.argsort(-scores)[: common["top_k"]]
            relevant_pages = set(judgment["relevant_pages"])
            relevance = tuple(int(chunks[index].page_start in relevant_pages) for index in ranking)
            evaluations.append(
                QueryEvaluation(
                    query_id=judgment["query_id"],
                    split=judgments["documents"][ticker]["split"],
                    query_type=judgment["query_type"],
                    relevant_count=len(relevant_pages),
                    relevance=relevance,
                )
            )
            details.append(
                {
                    "query_id": judgment["query_id"],
                    "ticker": ticker,
                    "query": judgment["query"],
                    "query_type": judgment["query_type"],
                    "relevant_pages": sorted(relevant_pages),
                    "first_relevant_rank": next((i + 1 for i, grade in enumerate(relevance) if grade), None),
                    "results": [
                        {
                            "rank": rank,
                            "page": chunks[index].page_start,
                            "chunk_id": chunks[index].chunk_id,
                            "score": round(float(scores[index]), 8),
                            "relevant": chunks[index].page_start in relevant_pages,
                        }
                        for rank, index in enumerate(ranking, start=1)
                    ],
                }
            )

    by_split = {
        split: summarize(row for row in evaluations if row.split == split)
        for split in ("development", "holdout")
        if any(row.split == split for row in evaluations)
    }
    report = {
        "schema": "ai-knowledge-dense-evaluation/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "bakeoff_id": manifest["bakeoff_id"],
        "manifest_path": str(manifest_path),
        "judgments_path": str(judgments_path),
        "model_key": args.model,
        "model": {**model_spec, **common, "actual_dimension": dimension},
        "runtime": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "sentence_transformers": sentence_transformers.__version__,
            "transformers": transformers.__version__,
            "torch": torch.__version__,
            "numpy": np.__version__,
            "cpu_threads": torch.get_num_threads(),
        },
        "performance": {
            "load_seconds": round(load_seconds, 3),
            "document_count": len(all_chunks),
            "document_encode_seconds": round(document_encode_seconds, 3),
            "documents_per_second": round(len(all_chunks) / document_encode_seconds, 3),
            "query_count": len(selected),
            "query_encode_seconds": round(query_encode_seconds, 3),
            "queries_per_second": round(len(selected) / query_encode_seconds, 3),
            "peak_rss_mb": round(sampler.peak / 1024 / 1024, 2),
            "embedding_bytes": int(document_vectors.nbytes),
        },
        "metrics": {
            "overall": summarize(evaluations),
            "by_split": by_split,
            "by_query_type": summarize_groups(evaluations),
        },
        "queries": details,
    }
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output_path), "performance": report["performance"], "metrics": report["metrics"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
