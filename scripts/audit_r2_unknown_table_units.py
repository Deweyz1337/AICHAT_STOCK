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

from ai_knowledge.application.ingestion import parse_financial_markdown  # noqa: E402
from ai_knowledge.application.note_tables import extract_financial_note_tables  # noqa: E402
from ai_knowledge.application.reporting_profiles import (  # noqa: E402
    detect_financial_reporting_profile,
)


DECLARATION_RE = re.compile(
    r"(?i)(?:đơn\s+vị(?:\s+tính)?|đvt|currency|unit)\s*[:：]\s*([^\n|]+)"
)
UNIT_TOKEN_RE = re.compile(
    r"(?i)(?:triệu|nghìn|tỷ)\s*(?:đồng|vnd)|\b(?:vnd|usd|eur|shares?)\b|"
    r"cổ\s+phiếu|phần\s+trăm|%"
)


def _classification(
    *,
    preceding_context: str,
    page_text: str,
    raw_markdown: str,
) -> tuple[str, list[str]]:
    near = [match.group(0).strip() for match in DECLARATION_RE.finditer(preceding_context)]
    if near:
        return "extractor_missed_near_declaration", near
    page_declarations = [match.group(0).strip() for match in DECLARATION_RE.finditer(page_text)]
    if page_declarations:
        return "page_has_declaration_requires_scope_review", page_declarations
    cell_units = list(dict.fromkeys(match.group(0) for match in UNIT_TOKEN_RE.finditer(raw_markdown)))
    if cell_units:
        return "table_cell_has_unit_requires_semantic_review", cell_units
    return "source_context_has_no_detected_unit", []


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--corpus-root", required=True, type=Path)
    parser.add_argument("--benchmark", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    benchmark = json.loads(args.benchmark.read_text(encoding="utf-8"))
    unknown_cases = [
        case
        for case in benchmark["development"]
        if case["expected"]["unit_source"] == "unknown"
    ]
    by_version: dict[str, list[dict]] = {}
    for case in unknown_cases:
        by_version.setdefault(case["expected"]["document_version_id"], []).append(case)

    rows = []
    for panel_entry in benchmark["panel"]:
        version_id = panel_entry["document_version_id"]
        if version_id not in by_version:
            continue
        source = args.corpus_root / panel_entry["filename"]
        raw = source.read_bytes()
        actual_version_id = f"sha256:{hashlib.sha256(raw).hexdigest()}"
        if actual_version_id != version_id:
            raise SystemExit(f"source hash changed: {source}")
        parsed = parse_financial_markdown(raw, source.name)
        profile = detect_financial_reporting_profile(
            parsed.body,
            period_end=parsed.metadata["period_end"],
        )
        tables = {
            table.table_id: table
            for table in extract_financial_note_tables(
                parsed.pages,
                document_version_id=version_id,
                industry_profile=profile.industry_family,
            )
        }
        pages = dict(parsed.pages)
        for case in by_version[version_id]:
            expected = case["expected"]
            table = tables[expected["table_id"]]
            page_text = pages[table.page_start]
            lines = page_text.splitlines()
            context_start = max(0, table.source_line_start - 26)
            preceding = "\n".join(lines[context_start : table.source_line_start - 1])
            context_end = min(len(lines), table.source_line_end + 12)
            context = "\n".join(lines[context_start:context_end])
            classification, evidence = _classification(
                preceding_context=preceding,
                page_text=page_text,
                raw_markdown=table.raw_markdown,
            )
            rows.append(
                {
                    "query_id": case["query_id"],
                    "query": case["query"],
                    "filename": panel_entry["filename"],
                    "document_version_id": version_id,
                    "ticker": panel_entry["ticker"],
                    "period_end": panel_entry["period_end"],
                    "table_id": table.table_id,
                    "page": table.page_start,
                    "source_line_start": table.source_line_start,
                    "source_line_end": table.source_line_end,
                    "note_number": table.note_number,
                    "note_title": table.note_title,
                    "table_title": table.table_title,
                    "row_label": expected["row_label"],
                    "raw_markdown": table.raw_markdown,
                    "source_context": context,
                    "automated_classification": classification,
                    "detected_evidence": evidence,
                    "review": {
                        "decision": None,
                        "resolved_unit": "",
                        "unit_source": "",
                        "reviewer": None,
                        "notes": "",
                    },
                }
            )
    counts = Counter(row["automated_classification"] for row in rows)
    payload = {
        "schema": "ai-knowledge-unknown-table-unit-audit/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "ai_preflight_requires_source_review",
        "promotion_eligible": False,
        "case_count": len(rows),
        "classification_counts": dict(counts),
        "cases": rows,
    }
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"case_count": len(rows), "counts": dict(counts)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
