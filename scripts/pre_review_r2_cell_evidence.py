from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.test_sqlite_settings")
import django  # noqa: E402

django.setup()

from ai_knowledge.application.cell_evidence import (  # noqa: E402
    parse_financial_cell_value,
)


HIGH_RISK_UNIT_SOURCES = {
    "header_inferred",
    "header_semantic",
}
GENERIC_LABELS = {
    "tổng",
    "tổng cộng",
    "cộng",
    "total",
    "grand total",
}


def _risk_flags(case: dict, evidence: dict, citation_count: int) -> list[str]:
    flags = []
    row_label = str((evidence.get("row_path") or [""])[-1]).strip().casefold()
    if evidence.get("unit_source") in HIGH_RISK_UNIT_SOURCES:
        flags.append(f"unit_source:{evidence['unit_source']}")
    if row_label in GENERIC_LABELS:
        flags.append("generic_row_label")
    if citation_count > 1:
        flags.append("citation_repeated_in_document")
    if "<br>" in str(evidence.get("period_label") or "").casefold():
        flags.append("html_in_period_header")
    if len(str(evidence.get("row_path") or "")) > 180:
        flags.append("long_or_hierarchical_row")
    if evidence.get("sign") in {-1, 0}:
        flags.append("negative_or_zero_value")
    if evidence.get("unit", "").casefold().startswith(("triệu", "nghìn", "tỷ")):
        flags.append("scaled_monetary_unit")
    if case.get("intent") == "comparison":
        flags.append("multi_period_comparison")
    return flags


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--corpus-root", required=True, type=Path)
    parser.add_argument("--benchmark", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    benchmark = json.loads(args.benchmark.read_text(encoding="utf-8"))
    cases = benchmark.get("development", [])
    source_cache: dict[str, tuple[bytes, str]] = {}
    reviewed = []
    risk_counter: Counter[str] = Counter()
    status_counter: Counter[str] = Counter()
    for case in cases:
        scope = case["scope"]
        filename = scope["filename"]
        if filename not in source_cache:
            raw = (args.corpus_root / filename).read_bytes()
            source_cache[filename] = (raw, raw.decode("utf-8"))
        raw, source = source_cache[filename]
        failures = []
        expected_hash = scope["document_version_id"].removeprefix("sha256:")
        if hashlib.sha256(raw).hexdigest() != expected_hash:
            failures.append("source_hash_mismatch")
        evidence_reviews = []
        case_flags = []
        for evidence in case.get("expected_evidence", []):
            citation = evidence.get("citation_text", "")
            citation_count = source.count(citation) if citation else 0
            if citation_count == 0:
                failures.append(f"citation_not_found:{evidence['evidence_id']}")
            parsed = parse_financial_cell_value(
                evidence.get("value_raw", ""),
                unit=evidence.get("unit", ""),
            )
            for field, actual in (
                ("value_normalized", parsed.normalized),
                ("value_scaled", parsed.scaled_value),
                ("sign", parsed.sign),
            ):
                if evidence.get(field) != actual:
                    failures.append(
                        f"{field}_mismatch:{evidence['evidence_id']}"
                    )
            period_end = str(evidence.get("period_end") or "")
            period_label = str(evidence.get("period_label") or "")
            if period_end and period_end[:4] not in period_label:
                failures.append(
                    f"period_year_not_in_label:{evidence['evidence_id']}"
                )
            flags = _risk_flags(case, evidence, citation_count)
            case_flags.extend(flags)
            evidence_reviews.append(
                {
                    "evidence_id": evidence["evidence_id"],
                    "citation_occurrences": citation_count,
                    "risk_flags": flags,
                }
            )
        unique_flags = sorted(set(case_flags))
        risk_counter.update(unique_flags)
        if failures:
            status = "confirmed_automated_failure"
        elif unique_flags:
            status = "requires_human_confirmation"
        else:
            status = "automated_clear"
        status_counter[status] += 1
        reviewed.append(
            {
                "query_id": case["query_id"],
                "query": case["query"],
                "scope": scope,
                "status": status,
                "failures": sorted(set(failures)),
                "risk_flags": unique_flags,
                "evidence_review": evidence_reviews,
            }
        )
    reviewed.sort(
        key=lambda row: (
            row["status"] != "confirmed_automated_failure",
            row["status"] != "requires_human_confirmation",
            -len(row["risk_flags"]),
            row["query_id"],
        )
    )
    report = {
        "schema": "ai-knowledge-financial-cell-ai-prereview/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": (
            "automated_failures_found"
            if status_counter["confirmed_automated_failure"]
            else "requires_independent_human_review"
        ),
        "promotion_eligible": False,
        "limitations": [
            "This is deterministic/AI-assisted pre-review, not independent human approval.",
            "Source-derived labels can share parser assumptions with the candidate.",
        ],
        "summary": {
            "case_count": len(reviewed),
            "status_counts": dict(status_counter),
            "risk_flag_counts": dict(risk_counter.most_common()),
        },
        "cases": reviewed,
    }
    args.output.resolve().parent.mkdir(parents=True, exist_ok=True)
    args.output.resolve().write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report["summary"], ensure_ascii=False))
    return 1 if status_counter["confirmed_automated_failure"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
