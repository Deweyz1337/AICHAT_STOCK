from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path


SCHEMA = "ai-knowledge-simulation-preview-retrieval-evaluation/v1"


def load(path: Path) -> dict:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("schema") != SCHEMA:
        raise ValueError(f"Unsupported retrieval report schema: {path}")
    return payload


def metric(payload: dict, name: str) -> float:
    return float(payload["metrics"]["overall"][name])


def validate_metric_bounds(name: str, report: dict, failures: list[str]) -> None:
    groups = {"overall": report.get("metrics", {}).get("overall", {})}
    groups.update(report.get("metrics", {}).get("by_query_type", {}))
    for group_name, values in groups.items():
        for metric_name, value in values.items():
            if metric_name == "query_count":
                continue
            numeric = float(value)
            if numeric < 0.0 or numeric > 1.0:
                failures.append(
                    f"{name}:{group_name}:{metric_name}:outside_unit_interval"
                )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dense", type=Path, required=True)
    parser.add_argument("--hybrid", type=Path, required=True)
    parser.add_argument("--baseline-dense", type=Path, required=True)
    parser.add_argument("--baseline-hybrid", type=Path, required=True)
    parser.add_argument("--index-id", required=True)
    parser.add_argument("--expected-embeddings", type=int, default=48149)
    parser.add_argument("--allowed-regression", type=float, default=0.01)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    reports = {
        "dense": load(args.dense.resolve()),
        "hybrid": load(args.hybrid.resolve()),
        "baseline_dense": load(args.baseline_dense.resolve()),
        "baseline_hybrid": load(args.baseline_hybrid.resolve()),
    }
    failures: list[str] = []
    for name in ("dense", "hybrid"):
        report = reports[name]
        if report.get("mode") != name:
            failures.append(f"{name}:mode")
        if report.get("split") != "development":
            failures.append(f"{name}:split")
        if report.get("simulation_only") is not True:
            failures.append(f"{name}:simulation_only")
        if report.get("acceptance_promoted") is not False:
            failures.append(f"{name}:acceptance_promoted")
        if report.get("index", {}).get("index_id") != args.index_id:
            failures.append(f"{name}:index_id")
        if (
            report.get("index", {}).get("embedded_chunk_count")
            != args.expected_embeddings
        ):
            failures.append(f"{name}:embedding_count")
        if report.get("integrity", {}).get("filter_leakage_count") != 0:
            failures.append(f"{name}:filter_leakage")
        if report.get("metrics", {}).get("overall", {}).get("query_count") != 316:
            failures.append(f"{name}:query_count")
        validate_metric_bounds(name, report, failures)

    if reports["hybrid"].get("route_aware_aliases") is not True:
        failures.append("hybrid:route_aware_aliases")

    comparisons = {}
    for name in ("dense", "hybrid"):
        baseline = reports[f"baseline_{name}"]
        current = reports[name]
        for metric_name in ("recall@10", "mrr@10"):
            current_value = metric(current, metric_name)
            baseline_value = metric(baseline, metric_name)
            delta = current_value - baseline_value
            comparisons[f"{name}:{metric_name}"] = {
                "candidate": current_value,
                "baseline": baseline_value,
                "delta": delta,
            }
            if delta < -args.allowed_regression:
                failures.append(f"{name}:{metric_name}:regression")

    if metric(reports["hybrid"], "recall@10") < metric(
        reports["dense"], "recall@10"
    ):
        failures.append("hybrid:recall_below_dense")

    output = {
        "schema": "ai-knowledge-r2-candidate-retrieval-validation/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "pass" if not failures else "fail",
        "simulation_only": True,
        "promotion_eligible": False,
        "holdout_opened": False,
        "index_id": args.index_id,
        "summary": {
            "query_count": reports["hybrid"]["metrics"]["overall"]["query_count"],
            "failure_count": len(failures),
            "allowed_regression": args.allowed_regression,
        },
        "candidate_metrics": {
            "dense": reports["dense"]["metrics"]["overall"],
            "hybrid": reports["hybrid"]["metrics"]["overall"],
        },
        "comparisons": comparisons,
        "failures": failures,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(output, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(output, ensure_ascii=False))
    return 0 if not failures else 2


if __name__ == "__main__":
    raise SystemExit(main())
