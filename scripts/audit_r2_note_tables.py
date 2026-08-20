from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.test_sqlite_settings")
import django  # noqa: E402

django.setup()

from ai_knowledge.application.ingestion import parse_financial_markdown  # noqa: E402
from ai_knowledge.application.note_tables import extract_financial_note_tables  # noqa: E402
from ai_knowledge.application.reporting_profiles import (  # noqa: E402
    detect_financial_reporting_profile,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit table-aware financial-note extraction.")
    parser.add_argument("--corpus-root", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    family_counts: Counter[str] = Counter()
    reporting_profile_counts: Counter[str] = Counter()
    unit_counts: Counter[str] = Counter()
    tables_per_document: list[int] = []
    small_table_count = 0
    multi_page_group_count = 0
    documents: list[dict] = []
    errors: list[dict] = []
    for source in sorted(args.corpus_root.glob("*.md")):
        try:
            parsed = parse_financial_markdown(source.read_bytes(), source.name)
            reporting_profile = detect_financial_reporting_profile(
                parsed.normalized_text,
                period_end=parsed.metadata["period_end"],
            )
            tables = extract_financial_note_tables(
                parsed.pages,
                document_version_id=f"audit:{source.name}",
                industry_profile=reporting_profile.industry_family,
            )
        except Exception as exc:
            errors.append({"source_file": source.name, "error": f"{type(exc).__name__}: {exc}"})
            continue
        counts = Counter(table.table_family for table in tables)
        family_counts.update(counts)
        reporting_profile_counts[reporting_profile.industry_family] += 1
        unit_counts.update(table.unit for table in tables if table.unit)
        tables_per_document.append(len(tables))
        small_table_count += sum(table.row_count <= 12 for table in tables)
        multi_page_group_count += sum(
            len({table.page_start for table in grouped}) > 1
            for group_key in {table.group_key for table in tables}
            for grouped in [[table for table in tables if table.group_key == group_key]]
        )
        documents.append(
            {
                "source_file": source.name,
                "ticker": parsed.metadata["ticker"],
                "table_count": len(tables),
                "family_counts": dict(sorted(counts.items())),
                "reporting_profile": reporting_profile.metadata(),
                "tables_without_note_number": sum(not table.note_number for table in tables),
                "tables_without_unit": sum(not table.unit for table in tables),
                "multi_table_pages": sum(
                    count > 1 for count in Counter(table.page_start for table in tables).values()
                ),
                "small_table_count": sum(table.row_count <= 12 for table in tables),
            }
        )

    payload = {
        "schema": "r2-note-table-audit/v1",
        "corpus_root": str(args.corpus_root.resolve()),
        "document_count": len(documents),
        "error_count": len(errors),
        "table_count": sum(tables_per_document),
        "small_table_count": small_table_count,
        "small_table_definition": "row_count <= 12, excluding the Markdown separator row",
        "multi_page_table_group_count": multi_page_group_count,
        "tables_per_document": {
            "minimum": min(tables_per_document, default=0),
            "maximum": max(tables_per_document, default=0),
            "average": (
                round(sum(tables_per_document) / len(tables_per_document), 3)
                if tables_per_document
                else 0
            ),
        },
        "family_counts": dict(sorted(family_counts.items())),
        "reporting_profile_counts": dict(sorted(reporting_profile_counts.items())),
        "top_units": unit_counts.most_common(30),
        "documents": documents,
        "errors": errors,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: payload[key] for key in ("document_count", "error_count", "table_count")}))


if __name__ == "__main__":
    main()
