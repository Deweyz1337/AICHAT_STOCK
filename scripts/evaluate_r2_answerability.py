from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from ai_knowledge.application.coverage import (  # noqa: E402
    CorpusCoveragePolicy,
    KnowledgeObligation,
    RetrievalRequest,
)


def parse_args():
    parser = argparse.ArgumentParser(description="Evaluate deterministic R2 corpus answerability policy.")
    parser.add_argument("--coverage", type=Path, required=True)
    parser.add_argument("--judgments", type=Path, required=True)
    parser.add_argument("--split", choices=("all", "development", "holdout"), default="all")
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def optional_date(value):
    return date.fromisoformat(value) if value else None


def to_request(payload: dict) -> RetrievalRequest:
    return RetrievalRequest(
        query=payload["query"],
        tenant_key=payload["tenant_key"],
        corpus_id=payload["corpus_id"],
        obligations=tuple(KnowledgeObligation(value) for value in payload["obligations"]),
        ticker=payload.get("ticker"),
        period_end=optional_date(payload.get("period_end")),
        report_type=payload.get("report_type"),
        consolidated=payload.get("consolidated"),
        locale=payload.get("locale", "vi"),
        known_as_of=optional_date(payload.get("known_as_of")),
    )


def summarize(rows: list[dict]) -> dict:
    total = len(rows)
    correct = sum(row["passed"] for row in rows)
    false_retrieval = sum(
        row["expected_status"] == "insufficient_evidence" and row["actual_status"] == "retrievable"
        for row in rows
    )
    false_denial = sum(
        row["expected_status"] == "retrievable" and row["actual_status"] == "insufficient_evidence"
        for row in rows
    )
    return {
        "query_count": total,
        "correct_count": correct,
        "accuracy": round(correct / total, 6) if total else 0.0,
        "false_retrieval_count": false_retrieval,
        "false_denial_count": false_denial,
        "hard_zero_passed": false_retrieval == 0,
    }


def main() -> int:
    args = parse_args()
    policy = CorpusCoveragePolicy.from_path(args.coverage)
    dataset = json.loads(args.judgments.resolve().read_text(encoding="utf-8"))
    if dataset.get("schema") != "ai-knowledge-answerability-judgments/v1":
        raise ValueError("Unsupported answerability judgment schema")
    selected = [
        row for row in dataset["judgments"] if args.split == "all" or row["split"] == args.split
    ]
    details = []
    reason_counts = Counter()
    for row in selected:
        decision = policy.decide(to_request(row["request"]))
        actual_reasons = [reason.value for reason in decision.reason_codes]
        expected = row["expected"]
        expected_reasons = expected["reason_codes"]
        resolved_period = (
            decision.retrieval_filter.period_end.isoformat()
            if decision.retrieval_filter and decision.retrieval_filter.period_end
            else None
        )
        passed = (
            decision.status.value == expected["status"]
            and actual_reasons == expected_reasons
            and resolved_period == expected.get("resolved_period_end")
        )
        reason_counts.update(actual_reasons)
        details.append(
            {
                "query_id": row["query_id"],
                "split": row["split"],
                "expected_status": expected["status"],
                "actual_status": decision.status.value,
                "expected_reason_codes": expected_reasons,
                "actual_reason_codes": actual_reasons,
                "resolved_period_end": resolved_period,
                "matched_version_ids": list(decision.matched_version_ids),
                "retrieval_permitted": decision.retrievable,
                "passed": passed,
            }
        )

    report = {
        "schema": "ai-knowledge-answerability-evaluation/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset_id": dataset["dataset_id"],
        "coverage_id": policy.coverage_id,
        "coverage_manifest_sha256": policy.manifest_sha256,
        "split": args.split,
        "metrics": summarize(details),
        "reason_counts": dict(sorted(reason_counts.items())),
        "results": details,
    }
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), "metrics": report["metrics"]}, ensure_ascii=False, indent=2))
    return 0 if report["metrics"]["accuracy"] == 1.0 and report["metrics"]["hard_zero_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
