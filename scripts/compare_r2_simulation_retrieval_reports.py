from __future__ import annotations

import argparse
import json
from pathlib import Path


METRICS = ("hit_rate@1", "hit_rate@5", "hit_rate@10", "mrr@10", "ndcg@10")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Compare FTS, dense and hybrid simulation-preview reports.")
    parser.add_argument("--fts", required=True, type=Path)
    parser.add_argument("--dense", required=True, type=Path)
    parser.add_argument("--hybrid", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args()


def load(path: Path) -> dict:
    return json.loads(path.resolve().read_text(encoding="utf-8"))


def main() -> int:
    args = parse_args()
    reports = {"fts": load(args.fts), "dense": load(args.dense), "hybrid": load(args.hybrid)}
    failures = []
    query_counts = {}
    metrics = {}
    for name, report in reports.items():
        overall = report["metrics"]["overall"]
        query_counts[name] = overall["query_count"]
        metrics[name] = {metric: overall[metric] for metric in METRICS}
        if report.get("integrity", {}).get("filter_leakage_count"):
            failures.append(f"filter_leakage:{name}")
    if len(set(query_counts.values())) != 1:
        failures.append("query_population_mismatch")
    lifts = {
        name: {metric: round(values[metric] - metrics["fts"][metric], 6) for metric in METRICS}
        for name, values in metrics.items()
        if name != "fts"
    }
    payload = {
        "schema": "ai-knowledge-simulation-retrieval-comparison/v1",
        "simulation_only": True,
        "acceptance_promoted": False,
        "eligible_for_model_selection": False,
        "query_counts": query_counts,
        "metrics": metrics,
        "absolute_lift_vs_fts": lifts,
        "failure_count": len(failures),
        "failures": failures,
    }
    args.output.resolve().parent.mkdir(parents=True, exist_ok=True)
    args.output.resolve().write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
