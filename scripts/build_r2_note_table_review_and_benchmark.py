from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections import defaultdict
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


PANEL_FILES = (
    "HPG__2025-12-31__HN__ANNUAL_AUDITED.md",
    "VHM__2025-12-31__HN__ANNUAL_AUDITED.md",
    "FRT__2026-03-31__HN__QUARTERLY.md",
    "MWG__2024-12-31__HN__ANNUAL_AUDITED.md",
    "ACB__2025-12-31__HN__ANNUAL_AUDITED.md",
    "TCB__2026-03-31__HN__QUARTERLY.md",
    "STB__2026-03-31__HN__QUARTERLY.md",
    "SSI__2025-12-31__HN__ANNUAL_AUDITED.md",
    "VCI__2024-12-31__SINGLE__ANNUAL_AUDITED.md",
    "HCM__2026-03-31__SINGLE__QUARTERLY.md",
    "BVH__2025-12-31__HN__ANNUAL_AUDITED.md",
    "BVH__2026-03-31__HN__QUARTERLY.md",
)
HOLDOUT_FILES = frozenset(
    {
        "STB__2026-03-31__HN__QUARTERLY.md",
        "VCI__2024-12-31__SINGLE__ANNUAL_AUDITED.md",
        "BVH__2026-03-31__HN__QUARTERLY.md",
    }
)


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _size_bucket(row_count: int) -> str:
    if row_count <= 5:
        return "xs_1_5"
    if row_count <= 12:
        return "small_6_12"
    if row_count <= 30:
        return "medium_13_30"
    return "large_31_plus"


def _load_tables(path: Path) -> tuple[dict, list]:
    raw = path.read_bytes()
    parsed = parse_financial_markdown(raw, path.name)
    version_id = f"sha256:{_sha256(raw)}"
    profile = detect_financial_reporting_profile(
        parsed.body,
        period_end=parsed.metadata["period_end"],
    )
    tables = list(
        extract_financial_note_tables(
            parsed.pages,
            document_version_id=version_id,
            industry_profile=profile.industry_family,
        )
    )
    document = {
        "filename": path.name,
        "source_sha256": _sha256(raw),
        "document_version_id": version_id,
        "ticker": parsed.metadata["ticker"],
        "period_end": parsed.metadata["period_end"],
        "report_type": parsed.metadata["report_type"],
        "consolidated": parsed.metadata["consolidated"],
        "industry_profile": profile.industry_family,
    }
    return document, tables


def _review_record(document: dict, table) -> dict:
    return {
        "case_id": f"review:{table.table_id}",
        "document": document,
        "table": {
            **table.metadata(),
            "page_start": table.page_start,
            "page_end": table.page_end,
            "raw_markdown": table.raw_markdown,
        },
        "strata": {
            "industry_profile": table.industry_profile,
            "size_bucket": _size_bucket(table.row_count),
            "table_family": table.table_family,
            "unit_source": table.unit_source,
            "continuation_group": table.group_key != table.table_id,
        },
        "review": {
            "boundary_correct": None,
            "note_context_correct": None,
            "unit_correct": None,
            "grouping_correct": None,
            "row_labels_correct": None,
            "decision": None,
            "reviewer": None,
            "reviewed_at": None,
            "notes": "",
        },
    }


def _stratified_sample(records: list[dict], limit: int) -> list[dict]:
    profiles: dict[str, list[dict]] = defaultdict(list)
    for record in records:
        profiles[record["strata"]["industry_profile"]].append(record)

    def take_round_robin(values: list[dict], count: int) -> list[dict]:
        strata: dict[tuple, list[dict]] = defaultdict(list)
        for record in values:
            key = (
                record["strata"]["size_bucket"],
                record["strata"]["table_family"],
                record["strata"]["unit_source"],
                record["strata"]["continuation_group"],
            )
            strata[key].append(record)
        for rows in strata.values():
            rows.sort(key=lambda row: hashlib.sha256(row["case_id"].encode()).hexdigest())
        chosen: list[dict] = []
        keys = sorted(strata, key=repr)
        while len(chosen) < min(count, len(values)):
            progressed = False
            for key in keys:
                if strata[key]:
                    chosen.append(strata[key].pop(0))
                    progressed = True
                    if len(chosen) == count:
                        break
            if not progressed:
                break
        return chosen

    selected: list[dict] = []
    profile_names = sorted(profiles)
    base_quota, remainder = divmod(min(limit, len(records)), len(profile_names))
    for index, profile in enumerate(profile_names):
        quota = base_quota + (1 if index < remainder else 0)
        selected.extend(take_round_robin(profiles[profile], quota))
    if len(selected) < min(limit, len(records)):
        selected_ids = {row["case_id"] for row in selected}
        remainder_pool = [row for row in records if row["case_id"] not in selected_ids]
        selected.extend(take_round_robin(remainder_pool, limit - len(selected)))
    return selected


QUERY_TEMPLATES = (
    "{ticker} có {row} trong mục {topic} là bao nhiêu ở {period}?",
    "Tra thuyết minh {topic}: {row} của {ticker} kỳ {period}",
    "Trong báo cáo {period}, {ticker} trình bày {row} thuộc {topic} ở đâu?",
    "Cho tôi số liệu và nguồn về {row} trong {topic} của {ticker}",
)


def _benchmark_cases(document: dict, tables: list, count: int = 20) -> list[dict]:
    usable = [
        table
        for table in tables
        if table.row_labels and (table.note_title or table.table_title)
    ]
    usable.sort(
        key=lambda table: hashlib.sha256(
            f"{document['filename']}:{table.table_id}".encode()
        ).hexdigest()
    )
    cases = []
    for index, table in enumerate(usable[:count]):
        row = table.row_labels[index % len(table.row_labels)]
        query = QUERY_TEMPLATES[index % len(QUERY_TEMPLATES)].format(
            ticker=document["ticker"],
            row=row,
            period=document["period_end"],
            topic=table.table_title or table.note_title,
        )
        cases.append(
            {
                "query_id": f"note-table:{document['ticker']}:{index + 1:02d}:{table.table_id[:12]}",
                "query": query,
                "scope": {
                    "ticker": document["ticker"],
                    "period_end": document["period_end"],
                    "report_type": document["report_type"],
                    "consolidated": document["consolidated"],
                },
                "expected": {
                    "document_version_id": document["document_version_id"],
                    "table_id": table.table_id,
                    "table_group_key": table.group_key,
                    "page_start": table.page_start,
                    "row_label": row,
                    "unit": table.unit,
                    "unit_source": table.unit_source,
                    "source_line_start": table.source_line_start,
                    "source_line_end": table.source_line_end,
                },
                "draft_provenance": "deterministic_source_derived_requires_independent_review",
            }
        )
    return cases


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--corpus-root", required=True, type=Path)
    parser.add_argument(
        "--output-dir",
        default=REPO_ROOT / "output" / "ai_knowledge_eval" / "r2_note_table_v2",
        type=Path,
    )
    parser.add_argument("--review-size", default=300, type=int)
    args = parser.parse_args()
    corpus_root = args.corpus_root.resolve()
    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    all_review_records: list[dict] = []
    panel: dict[str, tuple[dict, list]] = {}
    for path in sorted(corpus_root.glob("*.md")):
        document, tables = _load_tables(path)
        all_review_records.extend(_review_record(document, table) for table in tables)
        if path.name in PANEL_FILES:
            panel[path.name] = (document, tables)
    missing = sorted(set(PANEL_FILES) - set(panel))
    if missing:
        raise SystemExit(f"missing panel files: {missing}")

    generated_at = datetime.now(timezone.utc).isoformat()
    review_packet = {
        "schema": "ai-knowledge-note-table-human-review/v1",
        "generated_at": generated_at,
        "status": "awaiting_independent_human_review",
        "promotion_eligible": False,
        "selection": "deterministic_stratified_round_robin",
        "population_count": len(all_review_records),
        "sample_count": min(args.review_size, len(all_review_records)),
        "cases": _stratified_sample(all_review_records, args.review_size),
    }
    (output_dir / "note_table_human_review_packet.v1.json").write_text(
        json.dumps(review_packet, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    development: list[dict] = []
    holdout: list[dict] = []
    panel_manifest = []
    for filename in PANEL_FILES:
        document, tables = panel[filename]
        cases = _benchmark_cases(document, tables)
        split = "holdout_sealed" if filename in HOLDOUT_FILES else "development"
        panel_manifest.append({**document, "split": split, "case_count": len(cases)})
        (holdout if filename in HOLDOUT_FILES else development).extend(cases)
    benchmark = {
        "schema": "ai-knowledge-note-table-retrieval-benchmark-draft/v1",
        "generated_at": generated_at,
        "status": "draft_requires_independent_human_review",
        "promotion_eligible": False,
        "query_generation": "deterministic_source_derived_investor_style_templates",
        "panel": panel_manifest,
        "development": development,
        "holdout_sealed": {
            "case_count": len(holdout),
            "artifact": "note_table_retrieval_holdout_sealed.v1.json",
            "policy": "do_not_evaluate_until_candidate_and_thresholds_are_frozen",
        },
    }
    (output_dir / "note_table_retrieval_benchmark_draft.v1.json").write_text(
        json.dumps(benchmark, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (output_dir / "note_table_retrieval_holdout_sealed.v1.json").write_text(
        json.dumps(
            {
                "schema": "ai-knowledge-note-table-retrieval-holdout/v1",
                "generated_at": generated_at,
                "status": "sealed_requires_independent_review",
                "promotion_eligible": False,
                "cases": holdout,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "review_cases": review_packet["sample_count"],
                "development_cases": len(development),
                "holdout_cases": len(holdout),
                "output_dir": str(output_dir),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
