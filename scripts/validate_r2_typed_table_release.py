#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from ai_knowledge.application.release_validation import (  # noqa: E402
    validate_typed_table_release,
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate an isolated typed-table R2 release bundle."
    )
    parser.add_argument("--release-dir", type=Path, required=True)
    parser.add_argument(
        "--output",
        type=Path,
        help="Optional path for the validation JSON report.",
    )
    args = parser.parse_args()
    result = validate_typed_table_release(args.release_dir)
    payload = result.as_dict()
    rendered = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, "utf-8")
    print(rendered, end="")
    return 0 if result.valid else 2


if __name__ == "__main__":
    raise SystemExit(main())
