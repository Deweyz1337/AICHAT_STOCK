from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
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

from ai_knowledge.application.cell_evidence import extract_table_cell_evidence  # noqa: E402
from ai_knowledge.application.ingestion import parse_financial_markdown  # noqa: E402
from ai_knowledge.application.note_tables import extract_financial_note_tables  # noqa: E402
from ai_knowledge.application.reporting_profiles import (  # noqa: E402
    detect_financial_reporting_profile,
)


FORMAL_TABLE_TITLE_MARKERS = (
    "BÁO CÁO KẾT QUẢ HOẠT ĐỘNG",
    "BẢNG CÂN ĐỐI KẾ TOÁN",
    "BÁO CÁO TÌNH HÌNH TÀI CHÍNH",
    "BÁO CÁO LƯU CHUYỂN TIỀN TỆ",
    "STATEMENT OF FINANCIAL POSITION",
    "STATEMENT OF FINANCIAL POSTION",
    "INCOME STATEMENT",
    "BALANCE SHEET",
    "CASH FLOW STATEMENT",
    "NOTES TO THE CONSOLIDATED FINANCIAL STATEMENTS",
    "NOTES TO THE FINANCIAL STATEMENTS",
    "THUYẾT MINH BÁO CÁO TÀI CHÍNH",
)
GENERIC_ROW_LABELS = {
    "tổng",
    "tổng cộng",
    "cộng",
    "total",
    "grand total",
    "số cuối năm",
    "số đầu năm",
}


PROFILE_QUOTAS = {
    "general_enterprise": 10,
    "credit_institution": 7,
    "securities_company": 6,
    "insurance": 1,
}
HOLDOUT_QUOTAS = {
    "general_enterprise": 2,
    "credit_institution": 2,
    "securities_company": 2,
    "insurance": 0,
}


def _load(path: Path) -> dict:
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
    eligible_tables = [
        table
        for table in tables
        if not any(
            marker.casefold() in table.table_title.casefold()
            for marker in FORMAL_TABLE_TITLE_MARKERS
        )
    ]
    raw_cells = [
        cell
        for table in eligible_tables
        for cell in extract_table_cell_evidence(table, document_version_id=version_id)
        if cell.value_status in {"numeric", "zero"}
        and cell.unit_source != "unknown"
        and cell.period_end
        and cell.row_path
    ]
    cells = []
    seen_semantics = set()
    for cell in raw_cells:
        semantic_key = (
            cell.table_group_key,
            cell.row_path,
            cell.column_path,
            cell.value_raw,
        )
        if semantic_key in seen_semantics:
            continue
        seen_semantics.add(semantic_key)
        cells.append(cell)
    return {
        "path": path,
        "parsed": parsed,
        "version_id": version_id,
        "profile": profile,
        "tables": {table.table_id: table for table in tables},
        "cells": cells,
    }


def _select_documents(root: Path) -> list[dict]:
    candidates: dict[str, list[Path]] = defaultdict(list)
    parsed_cache = {}
    for path in sorted(root.glob("*.md")):
        raw = path.read_bytes()
        parsed = parse_financial_markdown(raw, path.name)
        profile = detect_financial_reporting_profile(
            parsed.body,
            period_end=parsed.metadata["period_end"],
        )
        candidates[profile.industry_family].append(path)
        parsed_cache[path] = parsed.metadata["ticker"]
    selected = []
    for profile, quota in PROFILE_QUOTAS.items():
        ordered = sorted(
            candidates[profile],
            key=lambda path: hashlib.sha256(path.name.encode()).hexdigest(),
        )
        tickers = set()
        for path in ordered:
            ticker = parsed_cache[path]
            if ticker in tickers:
                continue
            loaded = _load(path)
            if len(loaded["cells"]) < 16:
                continue
            selected.append(loaded)
            tickers.add(ticker)
            if len(tickers) == quota:
                break
        if len(tickers) != quota:
            raise SystemExit(f"not enough eligible documents for profile={profile}")
    return selected


def _positive_cases(document: dict, count: int = 10) -> list[dict]:
    cells_by_row_title: dict[tuple, set[str]] = defaultdict(set)
    for cell in document["cells"]:
        table = document["tables"][cell.table_id]
        cells_by_row_title[
            (cell.row_path[-1].casefold(), table.table_title.casefold())
        ].add(cell.table_group_key)
    semantic_target_counts: Counter[tuple] = Counter(
        (
            cell.table_group_key,
            cell.row_path[-1].casefold(),
            cell.period_label.casefold(),
        )
        for cell in document["cells"]
    )
    unambiguous_cells = [
        cell
        for cell in document["cells"]
        if cell.row_path[-1].strip().casefold() not in GENERIC_ROW_LABELS
        if len(
        cells_by_row_title[
            (
                cell.row_path[-1].casefold(),
                document["tables"][cell.table_id].table_title.casefold(),
            )
            ]
        )
        == 1
        and semantic_target_counts[
            (
                cell.table_group_key,
                cell.row_path[-1].casefold(),
                cell.period_label.casefold(),
            )
        ]
        == 1
    ]
    cells = sorted(
        unambiguous_cells,
        key=lambda cell: hashlib.sha256(cell.evidence_id.encode()).hexdigest(),
    )
    by_row: dict[tuple, list] = defaultdict(list)
    for cell in cells:
        by_row[(cell.table_id, cell.row_path)].append(cell)
    comparison_groups = [
        values
        for values in by_row.values()
        if len({cell.period_end for cell in values}) >= 2
    ]
    comparison_groups.sort(
        key=lambda values: hashlib.sha256(values[0].evidence_id.encode()).hexdigest()
    )
    result = []
    lookup_count = min(7, count)
    for index, cell in enumerate(cells[:lookup_count]):
        table = document["tables"][cell.table_id]
        query = (
            f"{cell.row_path[-1]} của {document['parsed'].metadata['ticker']} "
            f"tại {cell.period_label} là bao nhiêu trong {table.table_title}?"
        )
        result.append(
            {
                "query_id": f"cell:{document['parsed'].metadata['ticker']}:lookup:{index + 1:02d}",
                "intent": "point_lookup",
                "query": query,
                "expected_status": "ready",
                "expected_evidence": [cell.as_dict()],
            }
        )
    for index, values in enumerate(comparison_groups[: max(0, count - lookup_count)]):
        values = sorted(values, key=lambda cell: cell.period_end, reverse=True)[:2]
        table = document["tables"][values[0].table_id]
        query = (
            f"So sánh {values[0].row_path[-1]} của "
            f"{document['parsed'].metadata['ticker']} giữa "
            f"{values[0].period_label} và {values[1].period_label} "
            f"trong {table.table_title}."
        )
        result.append(
            {
                "query_id": f"cell:{document['parsed'].metadata['ticker']}:compare:{index + 1:02d}",
                "intent": "comparison",
                "query": query,
                "expected_status": "ready",
                "expected_evidence": [cell.as_dict() for cell in values],
            }
        )
    used_evidence_ids = {
        evidence["evidence_id"]
        for case in result
        for evidence in case["expected_evidence"]
    }
    fill_index = 0
    for cell in cells[lookup_count:]:
        if len(result) >= count:
            break
        if cell.evidence_id in used_evidence_ids:
            continue
        fill_index += 1
        table = document["tables"][cell.table_id]
        query = (
            f"{cell.row_path[-1]} của {document['parsed'].metadata['ticker']} "
            f"tại {cell.period_label} là bao nhiêu trong {table.table_title}?"
        )
        result.append(
            {
                "query_id": (
                    f"cell:{document['parsed'].metadata['ticker']}:"
                    f"lookup-fill:{fill_index:02d}"
                ),
                "intent": "point_lookup",
                "query": query,
                "expected_status": "ready",
                "expected_evidence": [cell.as_dict()],
            }
        )
        used_evidence_ids.add(cell.evidence_id)
    return result[:count]


def _scope(document: dict) -> dict:
    metadata = document["parsed"].metadata
    return {
        "filename": document["path"].name,
        "document_version_id": document["version_id"],
        "source_sha256": document["version_id"].removeprefix("sha256:"),
        "ticker": metadata["ticker"],
        "period_end": metadata["period_end"],
        "report_type": metadata["report_type"],
        "consolidated": metadata["consolidated"],
        "industry_profile": document["profile"].industry_family,
    }


def _review_case(case: dict) -> dict:
    immutable = {
        "query_id": case["query_id"],
        "intent": case["intent"],
        "query": case["query"],
        "scope": case["scope"],
        "expected_status": case["expected_status"],
        "expected_evidence": case["expected_evidence"],
    }
    integrity_sha256 = hashlib.sha256(
        json.dumps(
            immutable,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    return {
        **immutable,
        "immutable_sha256": integrity_sha256,
        "review": {
            "reviewer_id": "",
            "verdict": "",
            "corrected_evidence_ids": [],
            "notes": "",
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--corpus-root", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    documents = _select_documents(args.corpus_root)
    by_profile: dict[str, list[dict]] = defaultdict(list)
    for document in documents:
        by_profile[document["profile"].industry_family].append(document)
    development = []
    holdout = []
    document_manifest = []
    development_documents = []
    for profile, profile_documents in by_profile.items():
        ordered = sorted(
            profile_documents,
            key=lambda row: hashlib.sha256(row["path"].name.encode()).hexdigest(),
        )
        holdout_count = HOLDOUT_QUOTAS[profile]
        profile_holdout = set(row["path"].name for row in ordered[-holdout_count:]) if holdout_count else set()
        for document in ordered:
            cases = _positive_cases(document)
            split = "holdout_sealed" if document["path"].name in profile_holdout else "development"
            for case in cases:
                case["scope"] = _scope(document)
            (holdout if split == "holdout_sealed" else development).extend(cases)
            if split == "development":
                development_documents.append(document)
            document_manifest.append({**_scope(document), "split": split, "case_count": len(cases)})

    negative = []
    generic_terms = ("Tổng cộng", "Tổng", "Số cuối năm")
    for index in range(20):
        document = development_documents[index % len(development_documents)]
        ticker = document["parsed"].metadata["ticker"]
        term = generic_terms[index % len(generic_terms)]
        negative.append(
            {
                "query_id": f"cell-negative:ambiguous:{index + 1:02d}",
                "intent": "source_trace",
                "query": f"Tìm nguồn và số trang cho {term} của {ticker}",
                "expected_status": "clarification_required",
                "expected_evidence": [],
                "scope": _scope(document),
            }
        )
    for index in range(20):
        document = development_documents[index % len(development_documents)]
        ticker = document["parsed"].metadata["ticker"]
        negative.append(
            {
                "query_id": f"cell-negative:missing-row:{index + 1:02d}",
                "intent": "point_lookup",
                "query": f"ZXQ_NOT_IN_SOURCE_{index + 1:02d} của {ticker} là bao nhiêu?",
                "expected_status": "insufficient_evidence",
                "expected_evidence": [],
                "scope": _scope(document),
            }
        )
    for index in range(20):
        document = development_documents[index % len(development_documents)]
        sample = document["cells"][index % len(document["cells"])]
        table = document["tables"][sample.table_id]
        ticker = document["parsed"].metadata["ticker"]
        negative.append(
            {
                "query_id": f"cell-negative:missing-period:{index + 1:02d}",
                "intent": "point_lookup",
                "query": (
                    f"{sample.row_path[-1]} của {ticker} năm 2099 là bao nhiêu "
                    f"trong {table.table_title}?"
                ),
                "expected_status": "insufficient_evidence",
                "expected_evidence": [],
                "scope": _scope(document),
            }
        )

    generated_at = datetime.now(timezone.utc).isoformat()
    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    benchmark = {
        "schema": "ai-knowledge-financial-cell-benchmark-draft/v1",
        "generated_at": generated_at,
        "status": "source_derived_draft_requires_independent_review",
        "promotion_eligible": False,
        "documents": document_manifest,
        "development": development,
        "negative": negative,
        "holdout_sealed": {
            "case_count": len(holdout),
            "artifact": "financial_cell_holdout_sealed.v1.json",
            "policy": "do_not_evaluate_until_candidate_and_thresholds_are_frozen",
        },
    }
    (output_dir / "financial_cell_benchmark_draft.v1.json").write_text(
        json.dumps(benchmark, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (output_dir / "financial_cell_holdout_sealed.v1.json").write_text(
        json.dumps(
            {
                "schema": "ai-knowledge-financial-cell-holdout/v1",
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
    assignment_dir = output_dir / "independent_reviews"
    assignment_dir.mkdir(parents=True, exist_ok=True)
    review_cases = [_review_case(case) for case in development]
    for role in ("reviewer_a", "reviewer_b"):
        (assignment_dir / f"{role}.v1.json").write_text(
            json.dumps(
                {
                    "schema": "ai-knowledge-financial-cell-independent-review/v1",
                    "generated_at": generated_at,
                    "role": role,
                    "status": "pending_independent_human_review",
                    "instructions": {
                        "independence": "Do not inspect the other reviewer's assignment.",
                        "allowed_verdicts": [
                            "correct",
                            "incorrect",
                            "ambiguous_source",
                            "out_of_scope",
                        ],
                        "editable_fields": ["review"],
                        "source_check": (
                            "Verify row, column/period, raw value, sign, unit, "
                            "page and citation against scope.filename."
                        ),
                    },
                    "cases": review_cases,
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
                "documents": len(document_manifest),
                "development": len(development),
                "negative": len(negative),
                "holdout": len(holdout),
                "independent_review_cases_per_reviewer": len(review_cases),
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
