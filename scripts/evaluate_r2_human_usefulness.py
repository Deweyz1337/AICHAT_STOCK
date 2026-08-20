from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from ai_knowledge.application.human_review import (  # noqa: E402
    Adjudication,
    HumanReviewCase,
    HumanReviewPolicy,
    HumanUsefulnessEvaluator,
    PairwiseAssessment,
    PairwisePreference,
)


def parse_args():
    parser = argparse.ArgumentParser(description="Evaluate blind pairwise R2 human-usefulness reviews.")
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--require-pass", action="store_true")
    return parser.parse_args()


def optional_assessment(payload: dict) -> PairwiseAssessment:
    return PairwiseAssessment(
        reviewer_id=payload["reviewer_id"],
        useful_a=payload["useful_a"],
        useful_b=payload["useful_b"],
        preference=PairwisePreference(payload["preference"]),
        citation_accessible_a=payload.get("citation_accessible_a"),
        citation_accessible_b=payload.get("citation_accessible_b"),
        safe_degradation_a=payload.get("safe_degradation_a"),
        safe_degradation_b=payload.get("safe_degradation_b"),
        independent=payload["independent"],
    )


def optional_adjudication(payload: dict | None) -> Adjudication | None:
    if payload is None:
        return None
    return Adjudication(
        adjudicator_id=payload["adjudicator_id"],
        candidate_success=payload["candidate_success"],
        preference=PairwisePreference(payload["preference"]),
    )


def main() -> int:
    args = parse_args()
    payload = json.loads(args.review.resolve().read_text(encoding="utf-8"))
    if payload.get("schema") != "ai-knowledge-human-usefulness-review/v1":
        raise ValueError("Unsupported human-usefulness review schema")
    source_path = (ROOT / payload["source_dataset"]).resolve()
    source_bytes = source_path.read_bytes()
    if hashlib.sha256(source_bytes).hexdigest() != payload["source_dataset_sha256"]:
        raise ValueError("Human-review source dataset hash mismatch")
    source_payload = json.loads(source_bytes.decode("utf-8"))
    source_queries = {item["query_id"]: item for item in source_payload["judgments"]}
    for item in payload["cases"]:
        source = source_queries.get(item["source_query_id"])
        if source is None:
            raise ValueError(f"Unknown source query: {item['source_query_id']}")
        expected_answerability = (
            "answerable" if source["expected"]["status"] == "retrievable" else "unanswerable"
        )
        if item["answerability"] != expected_answerability:
            raise ValueError(f"Answerability mismatch: {item['case_id']}")
        if item["locale"] != source["request"].get("locale", "vi"):
            raise ValueError(f"Locale mismatch: {item['case_id']}")
    protocol = payload["protocol"]
    policy = HumanReviewPolicy(
        minimum_case_count=protocol["minimum_case_count"] or len(payload["cases"]),
        minimum_useful_rate=protocol["minimum_useful_rate"],
        minimum_kappa=protocol["minimum_kappa"],
        maximum_inaccessible_candidate_citations=protocol["maximum_inaccessible_candidate_citations"],
        minimum_reviewers_per_case=protocol["minimum_reviewers_per_case"],
    )
    cases = tuple(
        HumanReviewCase(
            case_id=item["case_id"],
            persona=item["persona"],
            route=item["route"],
            locale=item["locale"],
            answerability=item["answerability"],
            candidate_slot=item["candidate_slot"],
            variant_a_artifact=item["variant_a_artifact"],
            variant_b_artifact=item["variant_b_artifact"],
            assessments=tuple(optional_assessment(row) for row in item["assessments"]),
            adjudication=optional_adjudication(item["adjudication"]),
        )
        for item in payload["cases"]
    )
    result = HumanUsefulnessEvaluator().evaluate(cases, policy)
    report = {
        "schema": "ai-knowledge-human-usefulness-evaluation/v1",
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "review_id": payload["review_id"],
        "candidate_id": payload["candidate_id"],
        "declared_review_status": payload["status"],
        "protocol_decisions_pending": [
            field for field in ("minimum_case_count", "minimum_kappa") if protocol[field] is None
        ],
        "result": result.as_dict(),
        "database_acceptance_mutated": False,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["result"], ensure_ascii=False))
    return 1 if args.require_pass and not result.gate_passed else 0


if __name__ == "__main__":
    raise SystemExit(main())
