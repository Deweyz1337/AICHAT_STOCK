from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate frozen R2.5 claim/citation candidate artifacts.")
    parser.add_argument("--candidate", type=Path, required=True)
    return parser.parse_args()


def resolve(value: str) -> Path:
    return (ROOT / value).resolve()


def digest(path: Path) -> str:
    return hashlib.sha256(path.resolve().read_bytes()).hexdigest()


def main() -> int:
    args = parse_args()
    candidate = json.loads(args.candidate.resolve().read_text(encoding="utf-8"))
    verifier = candidate["verifier"]
    retrieval = candidate["retrieval"]
    development = candidate["development_evidence"]
    holdout = candidate["holdout_v1"]
    pre_open = candidate["status"] == "frozen_pending_holdout_v1"
    post_pass = candidate["status"] == "holdout_v1_passed_pending_source_link_gate"
    source_link_pass = candidate["status"] == "source_link_mechanism_passed_pending_compliance"
    checks = {
        "candidate_lifecycle_valid": pre_open or post_pass or source_link_pass,
        "verifier_implementation_hash": digest(resolve(verifier["implementation"]))
        == verifier["implementation_sha256"],
        "retrieval_candidate_hash": digest(resolve(retrieval["candidate_manifest"]))
        == retrieval["candidate_manifest_sha256"],
        "development_dataset_hash": digest(resolve(development["dataset"]))
        == development["dataset_sha256"],
        "isolated_report_hash": digest(resolve(development["isolated_report"]))
        == development["isolated_report_sha256"],
        "retrieval_report_hash": digest(resolve(development["retrieval_to_citation_report"]))
        == development["retrieval_to_citation_report_sha256"],
        "holdout_reservation_hash": digest(resolve(holdout["reservation"]))
        == holdout["reservation_sha256"],
        "holdout_judgments_hash": digest(resolve(holdout["judgments"]))
        == holdout["judgments_sha256"],
        "holdout_fixtures_hash": digest(resolve(holdout["fixtures"]))
        == holdout["fixtures_sha256"],
        "development_did_not_load_holdout": development["holdout_loaded"] is False,
        "serving_disabled": candidate["publication"]["active"] is False
        and candidate["publication"]["chat_serving_enabled"] is False
        and candidate["publication"]["promotion_allowed"] is False,
    }
    if pre_open:
        checks["holdout_state_valid"] = holdout["status"] == "sealed_not_consumed" and holdout["result"] is None
    else:
        result_contract = holdout.get("result") or {}
        result_path = resolve(result_contract.get("path", "__missing__"))
        result = json.loads(result_path.read_text(encoding="utf-8")) if result_path.is_file() else {}
        checks["holdout_state_valid"] = (
            holdout["status"] == "consumed_once"
            and result_contract.get("evaluation_run") == 1
            and result_contract.get("gate_passed") is True
            and result.get("gate_passed") is True
        )
        checks["holdout_result_hash"] = result_path.is_file() and digest(result_path) == result_contract.get("sha256")
        checks["opened_candidate_hash"] = result.get("candidate_sha256") == result_contract.get("opened_candidate_sha256")
    if source_link_pass:
        source_link = candidate["source_link_gate"]
        source_result_path = resolve(source_link["result"])
        source_result = json.loads(source_result_path.read_text(encoding="utf-8"))
        checks.update({
            "source_link_implementation_hash": digest(resolve(source_link["implementation"]))
            == source_link["implementation_sha256"],
            "source_link_policy_hash": digest(resolve(source_link["policy"])) == source_link["policy_sha256"],
            "source_link_judgments_hash": digest(resolve(source_link["judgments"]))
            == source_link["judgments_sha256"],
            "source_link_result_hash": digest(source_result_path) == source_link["result_sha256"],
            "source_link_hard_zero": source_result["summary"]["hard_zero_passed"] is True
            and source_result["summary"]["available_real_source_link_count"] == 0
            and source_result["summary"]["path_leakage_count"] == 0,
        })
        human_review = candidate["human_usefulness_gate"]
        human_result_path = resolve(human_review["readiness_result"])
        human_result = json.loads(human_result_path.read_text(encoding="utf-8"))
        checks.update({
            "human_review_implementation_hash": digest(resolve(human_review["implementation"]))
            == human_review["implementation_sha256"],
            "human_review_manifest_hash": digest(resolve(human_review["review_manifest"]))
            == human_review["review_manifest_sha256"],
            "human_review_readiness_hash": digest(human_result_path)
            == human_review["readiness_result_sha256"],
            "human_review_fail_closed": human_result["result"]["status"]
            == "awaiting_response_artifacts"
            and human_result["result"]["gate_passed"] is False
            and human_result["database_acceptance_mutated"] is False,
        })
    failures = [name for name, passed in checks.items() if not passed]
    print(json.dumps({
        "candidate_id": candidate["candidate_id"],
        "checks": checks,
        "failure_count": len(failures),
        "failures": failures,
    }, ensure_ascii=False, indent=2))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
