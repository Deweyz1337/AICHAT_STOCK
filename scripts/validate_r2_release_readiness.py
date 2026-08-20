from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--manifest",
        type=Path,
        default=REPO_ROOT
        / "contracts"
        / "ai_knowledge"
        / "v1"
        / "r2_release_candidate.v1.json",
    )
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--allow-blocked",
        action="store_true",
        help="Return success when the manifest is valid but release gates are blocked.",
    )
    args = parser.parse_args()

    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    artifact_results = []
    for artifact in manifest["artifacts"]:
        path = REPO_ROOT / artifact["path"]
        exists = path.is_file()
        actual = hashlib.sha256(path.read_bytes()).hexdigest() if exists else None
        artifact_results.append(
            {
                "path": artifact["path"],
                "exists": exists,
                "expected_sha256": artifact["sha256"],
                "actual_sha256": actual,
                "valid": exists and actual == artifact["sha256"],
            }
        )
    required_gates = [gate for gate in manifest["gates"] if gate["required"]]
    blockers = [gate["gate_id"] for gate in required_gates if not gate["passed"]]
    artifacts_valid = all(row["valid"] for row in artifact_results)
    release_ready = (
        artifacts_valid
        and not blockers
        and manifest["frozen"]
        and manifest["production_deploy_authorized"]
    )
    report = {
        "schema": "ai-knowledge-r2-release-readiness-validation/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "candidate_id": manifest["candidate_id"],
        "manifest_status": manifest["status"],
        "artifacts_valid": artifacts_valid,
        "artifact_results": artifact_results,
        "required_gate_count": len(required_gates),
        "required_gate_passed": len(required_gates) - len(blockers),
        "blockers": blockers,
        "release_ready": release_ready,
        "deployment_executed": manifest["rollback"]["deployment_executed"],
    }
    rendered = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    if release_ready:
        return 0
    return 0 if args.allow_blocked and artifacts_valid else 2


if __name__ == "__main__":
    raise SystemExit(main())
