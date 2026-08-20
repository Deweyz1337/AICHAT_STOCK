#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--suite-id", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run_dir = args.run_dir.resolve()
    names = (
        "raw_report.json",
        "raw_report.md",
        "sealed_run_manifest.json",
    )
    artifacts = []
    for name in names:
        path = run_dir / name
        if not path.is_file():
            raise ValueError(f"missing sealed artifact: {path}")
        artifacts.append(
            {
                "path": name,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
        )
    payload = {
        "schema": f"r2-{args.suite_id}-raw-artifact-checksums/v1",
        "artifacts": artifacts,
        "sealed_run_replayed": False,
        "deployment_executed": False,
        "production_database_modified": False,
    }
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        "utf-8",
    )
    print(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
