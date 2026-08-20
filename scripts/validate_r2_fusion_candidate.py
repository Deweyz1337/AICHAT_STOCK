from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate frozen R2 fusion candidate artifacts.")
    parser.add_argument("--candidate", type=Path, required=True)
    return parser.parse_args()


def digest(path: Path) -> str:
    return hashlib.sha256(path.resolve().read_bytes()).hexdigest()


def resolve(value: str) -> Path:
    return (ROOT / value).resolve()


def main() -> int:
    args = parse_args()
    candidate = json.loads(args.candidate.resolve().read_text(encoding="utf-8"))
    failures: list[str] = []
    retrieval = candidate["retrieval"]
    selection = candidate["selection_evidence"]
    holdout = candidate["holdout_v2"]
    pre_open = candidate["status"] == "frozen_pending_holdout_v2"
    post_pass = candidate["status"] == "holdout_v2_passed_pending_r2_5"

    checks = {
        "candidate_lifecycle_valid": pre_open or post_pass,
        "implementation_hash": digest(ROOT / "backend/ai_knowledge/application/hybrid.py")
        == retrieval["implementation_sha256"],
        "dataset_hash": digest(ROOT / "contracts/ai_knowledge/v1/vn100_retrieval_judgments.v1.json")
        == selection["dataset_sha256"],
        "selection_report_hash": digest(resolve(selection["report"])) == selection["report_sha256"],
        "reproduction_report_hash": digest(resolve(selection["reproduction_report"]))
        == selection["reproduction_report_sha256"],
        "holdout_reservation_hash": digest(
            ROOT / "contracts/ai_knowledge/v1/vn100_retrieval_holdout_v2_reservation.v1.json"
        ) == holdout["reservation_sha256"],
        "holdout_judgments_hash": digest(
            ROOT / "contracts/ai_knowledge/v1/vn100_retrieval_holdout_v2_judgments.v1.json"
        ) == holdout["judgments_sha256"],
        "holdout_source_registry_hash": digest(resolve(holdout["source_fixture_registry"]))
        == holdout["source_fixture_registry_sha256"],
        "development_did_not_load_holdout": selection["holdout_v2_loaded"] is False,
        "holdout_substitution_did_not_retune": holdout["source_substitution_after_freeze"]["candidate_retuned"] is False
        and holdout["source_substitution_after_freeze"]["holdout_results_viewed"] is False,
        "serving_disabled": candidate["publication"]["active"] is False
        and candidate["publication"]["chat_serving_enabled"] is False
        and candidate["publication"]["promotion_allowed"] is False,
    }

    first = json.loads(resolve(selection["report"]).read_text(encoding="utf-8"))
    second = json.loads(resolve(selection["reproduction_report"]).read_text(encoding="utf-8"))
    checks["candidate_payloads_reproduced"] = first["candidates"] == second["candidates"]
    checks["selected_bonus_matches"] = (
        first["selected"]["lexical_agreement_bonus"]
        == second["selected"]["lexical_agreement_bonus"]
        == retrieval["lexical_agreement_bonus"]
    )
    if pre_open:
        checks["holdout_state_valid"] = (
            holdout["status"] == "sealed_not_consumed" and holdout["result"] is None
        )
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
        checks["holdout_result_hash"] = (
            result_path.is_file() and digest(result_path) == result_contract.get("sha256")
        )
        checks["opened_candidate_hash"] = (
            result.get("candidate_sha256") == result_contract.get("opened_candidate_sha256")
        )
    for name, passed in checks.items():
        if not passed:
            failures.append(name)
    print(json.dumps({
        "candidate_id": candidate["candidate_id"],
        "checks": checks,
        "failure_count": len(failures),
        "failures": failures,
    }, ensure_ascii=False, indent=2))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
