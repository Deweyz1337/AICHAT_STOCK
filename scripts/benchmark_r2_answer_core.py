from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
SCRIPTS_ROOT = REPO_ROOT / "scripts"
if str(SCRIPTS_ROOT) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.test_sqlite_settings")

import django  # noqa: E402

django.setup()

from ai_knowledge.application.answering import FinancialNoteAnswerComposerV1  # noqa: E402
from ai_knowledge.application.cell_selection import FinancialNoteCellSelectorV1  # noqa: E402
from ai_knowledge.application.note_query_planner import FinancialNoteQueryPlannerV1  # noqa: E402
from evaluate_r2_cell_evidence import _load_document  # noqa: E402


def _percentile(values: list[float], percentile: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    index = min(len(ordered) - 1, round((len(ordered) - 1) * percentile))
    return ordered[index]


def _rss_mb() -> float | None:
    try:
        import psutil

        return psutil.Process().memory_info().rss / 1024 / 1024
    except ImportError:
        return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--corpus-root", required=True, type=Path)
    parser.add_argument("--benchmark", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--repeats", type=int, default=25)
    args = parser.parse_args()

    benchmark = json.loads(args.benchmark.read_text(encoding="utf-8"))
    cases = [*benchmark["development"], *benchmark["negative"]]
    cache = {}
    for case in cases:
        scope = case["scope"]
        if scope["document_version_id"] not in cache:
            cache[scope["document_version_id"]] = _load_document(
                args.corpus_root,
                scope,
            )

    planner = FinancialNoteQueryPlannerV1()
    selector = FinancialNoteCellSelectorV1()
    composer = FinancialNoteAnswerComposerV1()

    def execute(case: dict) -> str:
        evidence = cache[case["scope"]["document_version_id"]]["evidence"]
        plan = planner.plan(case["query"])
        selection = selector.select(case["query"], plan, evidence)
        return composer.compose(case["query"], plan, selection).state

    for case in cases:
        execute(case)

    latencies_ms: list[float] = []
    state_counts: dict[str, int] = {}
    rss_before = _rss_mb()
    started = time.perf_counter()
    for _ in range(max(1, args.repeats)):
        for case in cases:
            request_started = time.perf_counter()
            state = execute(case)
            latencies_ms.append((time.perf_counter() - request_started) * 1000)
            state_counts[state] = state_counts.get(state, 0) + 1
    elapsed = time.perf_counter() - started
    rss_after = _rss_mb()
    total = len(latencies_ms)
    report = {
        "schema": "ai-knowledge-r2-answer-core-load/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "scope": (
            "in-process planner+cell-selector+deterministic-composer over "
            "preloaded evidence; excludes PostgreSQL/network/ASGI/proxy"
        ),
        "cases_per_repeat": len(cases),
        "repeats": max(1, args.repeats),
        "requests": total,
        "elapsed_seconds": elapsed,
        "throughput_requests_per_second": total / elapsed if elapsed else 0.0,
        "latency_ms": {
            "mean": statistics.fmean(latencies_ms) if latencies_ms else 0.0,
            "p50": _percentile(latencies_ms, 0.50),
            "p95": _percentile(latencies_ms, 0.95),
            "p99": _percentile(latencies_ms, 0.99),
            "max": max(latencies_ms, default=0.0),
        },
        "rss_mb": {
            "before": rss_before,
            "after": rss_after,
            "delta": (
                rss_after - rss_before
                if rss_before is not None and rss_after is not None
                else None
            ),
        },
        "state_counts": state_counts,
        "limitations": [
            "This is a deterministic core microbenchmark, not a production capacity claim.",
            "PostgreSQL FTS, connection pooling, authentication, SSE and concurrent ASGI load require staging measurement.",
            "No embedding or reranker model is loaded in the serving process.",
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
