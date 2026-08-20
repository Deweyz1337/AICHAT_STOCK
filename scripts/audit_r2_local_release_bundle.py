from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    bundle = args.bundle.resolve()
    failures: list[str] = []
    required = {
        "knowledge_r2_candidate_20260724.dump",
        "embedding_validation.json",
        "retrieval_validation.json",
        "investor_note_retrieval_validation.json",
        "restore_rehearsal_validation.json",
        "corpus_freeze_manifest.json",
        "embedding_manifest.json",
        "release_manifest.json",
        "SHA256SUMS",
    }
    for name in sorted(required):
        if not (bundle / name).is_file():
            failures.append(f"missing:{name}")

    checksum_results: list[dict[str, object]] = []
    checksums_path = bundle / "SHA256SUMS"
    if checksums_path.is_file():
        for line_number, raw in enumerate(
            checksums_path.read_text(encoding="ascii").splitlines(), 1
        ):
            if not raw.strip():
                continue
            try:
                expected, name = raw.split("  ", 1)
            except ValueError:
                failures.append(f"checksum_format:{line_number}")
                continue
            target = bundle / name
            actual = file_sha256(target) if target.is_file() else None
            valid = actual == expected
            checksum_results.append(
                {
                    "name": name,
                    "expected_sha256": expected,
                    "actual_sha256": actual,
                    "valid": valid,
                }
            )
            if not valid:
                failures.append(f"checksum:{name}")

    release = {}
    release_path = bundle / "release_manifest.json"
    if release_path.is_file():
        release = json.loads(release_path.read_text(encoding="utf-8-sig"))
        if release.get("status") != "offline_preproduction_candidate":
            failures.append("release_status")
        if release.get("promotion_eligible") is not False:
            failures.append("promotion_eligible")
        if release.get("deployment_authorized") is not False:
            failures.append("deployment_authorized")
        restore = release.get("restore_rehearsal", {})
        if restore.get("status") != "ready":
            failures.append("restore_rehearsal_status")
        if restore.get("validation_failure_count") != 0:
            failures.append("restore_rehearsal_failures")
        contract = release.get("restore_contract", {})
        if contract.get("restore_over_existing_database") is not False:
            failures.append("restore_over_existing_database")
        if contract.get("activate_after_restore") is not False:
            failures.append("activate_after_restore")

    for name in ("embedding_validation.json", "restore_rehearsal_validation.json"):
        path = bundle / name
        if not path.is_file():
            continue
        validation = json.loads(path.read_text(encoding="utf-8-sig"))
        if validation.get("status") != "ready":
            failures.append(f"{name}:status")
        if validation.get("summary", {}).get("failure_count") != 0:
            failures.append(f"{name}:failures")
        if validation.get("summary", {}).get("actual_embedding_count") != 48149:
            failures.append(f"{name}:embedding_count")
        gates = validation.get("gates", {})
        if any(gates.values()):
            failures.append(f"{name}:unsafe_gate")

    for name in (
        "retrieval_validation.json",
        "investor_note_retrieval_validation.json",
    ):
        path = bundle / name
        if not path.is_file():
            continue
        validation = json.loads(path.read_text(encoding="utf-8-sig"))
        if validation.get("status") != "pass":
            failures.append(f"{name}:status")
        if validation.get("failures"):
            failures.append(f"{name}:failures")
        if validation.get("filter_leakage_count", 0) != 0:
            failures.append(f"{name}:filter_leakage")

    report = {
        "schema": "ai-knowledge-r2-local-release-bundle-audit/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "bundle": str(bundle),
        "status": "pass" if not failures else "fail",
        "deployment_executed": False,
        "summary": {
            "required_artifact_count": len(required),
            "checksum_count": len(checksum_results),
            "failure_count": len(failures),
        },
        "checksum_results": checksum_results,
        "failures": failures,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False))
    return 0 if not failures else 2


if __name__ == "__main__":
    raise SystemExit(main())
