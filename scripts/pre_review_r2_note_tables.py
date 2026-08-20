from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import unicodedata
from collections import Counter, defaultdict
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


def _fold(value: str) -> str:
    translated = value.translate({0x0110: "D", 0x0111: "d"})
    normalized = "".join(
        character
        for character in unicodedata.normalize("NFD", translated).casefold()
        if unicodedata.category(character) != "Mn"
    )
    return re.sub(r"\s+", " ", normalized).strip()


def _load_document(path: Path) -> dict:
    raw = path.read_bytes()
    parsed = parse_financial_markdown(raw, path.name)
    version_id = f"sha256:{hashlib.sha256(raw).hexdigest()}"
    profile = detect_financial_reporting_profile(
        parsed.body,
        period_end=parsed.metadata["period_end"],
    )
    tables = extract_financial_note_tables(
        parsed.pages,
        document_version_id=version_id,
        industry_profile=profile.industry_family,
    )
    return {
        "parsed": parsed,
        "version_id": version_id,
        "tables": {table.table_id: table for table in tables},
        "group_counts": Counter(table.group_key for table in tables),
        "page_table_counts": Counter(table.page_start for table in tables),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--corpus-root", required=True, type=Path)
    parser.add_argument("--review-packet", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    packet = json.loads(args.review_packet.read_text(encoding="utf-8"))
    if packet.get("schema") != "ai-knowledge-note-table-human-review/v1":
        raise SystemExit("unsupported review packet")

    cache: dict[str, dict] = {}
    results = []
    now = datetime.now(timezone.utc).isoformat()
    for case in packet["cases"]:
        filename = case["document"]["filename"]
        if filename not in cache:
            cache[filename] = _load_document(args.corpus_root / filename)
        document = cache[filename]
        if document["version_id"] != case["document"]["document_version_id"]:
            raise SystemExit(f"source version changed: {filename}")
        expected = case["table"]
        table = document["tables"].get(expected["table_id"])
        if table is None:
            results.append(
                {
                    "case_id": case["case_id"],
                    "classification": "error",
                    "reasons": ["table_id_not_reproduced"],
                }
            )
            continue
        page_lines = dict(document["parsed"].pages)[table.page_start].splitlines()
        exact_source = "\n".join(
            page_lines[table.source_line_start - 1 : table.source_line_end]
        )
        boundary_correct = exact_source == table.raw_markdown
        preceding_line = (
            page_lines[table.source_line_start - 2].lstrip()
            if table.source_line_start >= 2
            else ""
        )
        following_line = (
            page_lines[table.source_line_end].lstrip()
            if table.source_line_end < len(page_lines)
            else ""
        )
        boundary_correct = (
            boundary_correct
            and not preceding_line.startswith("|")
            and not following_line.startswith("|")
        )
        row_labels_correct = all(
            _fold(label) in _fold(table.raw_markdown) for label in table.row_labels
        )
        document_before = []
        for page, content in document["parsed"].pages:
            if page < table.page_start:
                document_before.append(content)
            elif page == table.page_start:
                document_before.append(
                    "\n".join(page_lines[: table.source_line_start - 1])
                )
                break
        prior_text = _fold("\n".join(document_before))
        context_targets = [
            value
            for value in (table.note_title, table.table_title)
            if value and len(_fold(value)) >= 4
        ]
        note_context_correct = bool(context_targets) and any(
            _fold(value) in prior_text for value in context_targets
        )
        if not context_targets:
            note_context_correct = False

        if table.unit_source in {"explicit_near_table", "explicit_context"}:
            unit_correct = bool(table.unit and _fold(table.unit) in prior_text)
        elif table.unit_source == "header_inferred":
            unit_parts = [
                _fold(part) for part in table.unit.split(";") if _fold(part)
            ]
            folded_table = _fold(table.raw_markdown)
            unit_correct = bool(
                unit_parts and all(part in folded_table for part in unit_parts)
            )
        else:
            unit_correct = not table.unit

        group_count = document["group_counts"][table.group_key]
        group_members = [
            candidate
            for candidate in document["tables"].values()
            if candidate.group_key == table.group_key
        ]
        grouping_correct = (
            group_count == 1
            or (
                len({candidate.page_start for candidate in group_members}) == group_count
                and len({candidate.column_labels for candidate in group_members}) == 1
            )
        )
        checks = {
            "boundary_correct": boundary_correct,
            "note_context_correct": note_context_correct,
            "unit_correct": unit_correct,
            "grouping_correct": grouping_correct,
            "row_labels_correct": row_labels_correct,
        }
        failed_checks = [name for name, passed in checks.items() if not passed]
        risk_flags = []
        if table.unit_source == "unknown":
            risk_flags.append("unknown_table_unit")
        if not table.note_number:
            risk_flags.append("missing_note_number")
        if group_count > 1:
            risk_flags.append("continuation_group")
        if document["page_table_counts"][table.page_start] > 1:
            risk_flags.append("multiple_tables_on_page")
        if table.row_count > 30:
            risk_flags.append("large_table")
        if failed_checks:
            classification = "error"
            decision = "reject"
            reasons = failed_checks
        elif risk_flags:
            classification = "requires_human"
            decision = "adjudication_required"
            reasons = risk_flags
        else:
            classification = "clear"
            decision = "accept"
            reasons = []
        results.append(
            {
                "case_id": case["case_id"],
                "classification": classification,
                "reasons": reasons,
                "source": {
                    "filename": filename,
                    "document_version_id": document["version_id"],
                    "table_id": table.table_id,
                    "page": table.page_start,
                    "source_line_start": table.source_line_start,
                    "source_line_end": table.source_line_end,
                },
                "checks": checks,
                "risk_flags": risk_flags,
                "proposed_review": {
                    **checks,
                    "decision": decision,
                    "reviewer": "ai_assisted_pre_review_not_human",
                    "reviewed_at": now,
                    "notes": "; ".join(reasons),
                },
            }
        )

    counts = Counter(row["classification"] for row in results)
    reason_counts: Counter[str] = Counter()
    for row in results:
        reason_counts.update(row.get("reasons", []))
    payload = {
        "schema": "ai-knowledge-note-table-ai-pre-review/v1",
        "generated_at": now,
        "status": "ai_assisted_non_promotable",
        "promotion_eligible": False,
        "source_packet_sha256": hashlib.sha256(
            args.review_packet.read_bytes()
        ).hexdigest(),
        "summary": {
            "case_count": len(results),
            "classification_counts": dict(counts),
            "reason_counts": dict(reason_counts),
        },
        "cases": results,
    }
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(payload["summary"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
