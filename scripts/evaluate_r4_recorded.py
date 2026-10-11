"""Compare normalized, recorded R4 results with provenance-bearing gold JSON.

This command performs a deterministic structured comparison only.  It does not
load settings, a database, provider configuration, or any model adapter.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from ai_chat.application.research.evaluation import (  # noqa: E402
    EvaluationInputError,
    evaluate_recorded_set,
    load_json_strict,
    render_report,
)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold", required=True, type=Path,
                        help="UTF-8 r4-evaluation-gold-set/v1 JSON file")
    parser.add_argument("--recorded", required=True, type=Path,
                        help="UTF-8 r4-recorded-result-set/v1 JSON file")
    args = parser.parse_args(argv)
    try:
        report = evaluate_recorded_set(load_json_strict(args.gold),
                                       load_json_strict(args.recorded))
    except EvaluationInputError as exc:
        print(f"invalid evaluation input: {exc}", file=sys.stderr)
        return 3
    except Exception as exc:  # Keep unexpected input failures nonzero and quiet.
        print(f"evaluation failed: {type(exc).__name__}", file=sys.stderr)
        return 3
    sys.stdout.write(render_report(report))
    return 0 if report["comparison_status"] == "MATCH" else 2


if __name__ == "__main__":
    raise SystemExit(main())
