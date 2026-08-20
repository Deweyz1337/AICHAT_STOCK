#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from ai_knowledge.application.release_reporting import (  # noqa: E402
    build_release_acceptance_artifacts,
)


def _write_json(path: Path, payload: dict) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        "utf-8",
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Finalize a local R2 typed-table release after acceptance."
    )
    parser.add_argument("--release-dir", type=Path, required=True)
    parser.add_argument("--e2e-report", type=Path, required=True)
    parser.add_argument("--tests-run", type=int, required=True)
    args = parser.parse_args()

    release_dir = args.release_dir.resolve()
    e2e_path = args.e2e_report.resolve()
    e2e_payload = json.loads(e2e_path.read_text("utf-8-sig"))
    artifacts = build_release_acceptance_artifacts(
        e2e_payload,
        test_summary={
            "status": "passed",
            "tests_run": args.tests_run,
            "suite": "ai_chat ai_knowledge",
            "settings": "config.test_sqlite_settings",
        },
    )

    raw_e2e_path = release_dir / "e2e_source_report.json"
    raw_e2e_path.write_bytes(e2e_path.read_bytes())
    source_hash = hashlib.sha256(raw_e2e_path.read_bytes()).hexdigest()
    artifacts["e2e_report"]["source_report"] = {
        "path": raw_e2e_path.name,
        "sha256": source_hash,
    }
    _write_json(
        release_dir / "benchmark_report.json",
        artifacts["benchmark_report"],
    )
    _write_json(release_dir / "e2e_report.json", artifacts["e2e_report"])
    _write_json(
        release_dir / "human_review.json",
        artifacts["human_review"],
    )
    with (release_dir / "accepted_claims.jsonl").open(
        "w",
        encoding="utf-8",
        newline="\n",
    ) as handle:
        for claim in artifacts["accepted_claims"]:
            handle.write(json.dumps(claim, ensure_ascii=False) + "\n")

    manifest_path = release_dir / "release_manifest.json"
    manifest = json.loads(manifest_path.read_text("utf-8-sig"))
    manifest["human_review"] = "human_review.json"
    manifest["e2e_source_report"] = raw_e2e_path.name
    manifest["deployment_executed"] = False
    manifest["production_database_modified"] = False
    _write_json(manifest_path, manifest)

    print(
        json.dumps(
            {
                "status": "passed",
                "tests_run": args.tests_run,
                "e2e_total": e2e_payload["summary"]["total"],
                "accepted_claim_count": len(artifacts["accepted_claims"]),
                "release_dir": str(release_dir),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
