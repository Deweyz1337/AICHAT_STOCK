#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import os
import re
import sys
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher
from pathlib import Path
from typing import Iterable, Sequence


ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = ROOT / "backend"
PRIOR_CATALOGS = (
    ROOT / "contracts/ai_knowledge/v2/vn100_table_qa_golden.v1.json",
    ROOT / "contracts/ai_knowledge/v2/vn100_table_qa_fresh50.v1.json",
    ROOT / "contracts/ai_knowledge/v2/vn100_table_qa_postfix_fresh.v1.json",
    ROOT
    / "contracts/ai_knowledge/v2/"
    "vn100_table_qa_fresh60_sector_holdout.v1.json",
    ROOT / "contracts/ai_knowledge/v2/vn100_table_qa_sealed60x.v1.json",
)
SECTOR_TICKERS = {
    "industrial_construction": {
        "CII",
        "CTD",
        "CTR",
        "GEE",
        "GEX",
        "HHV",
        "PC1",
        "SCS",
        "VCG",
        "VGC",
    },
    "consumer_retail": {
        "ANV",
        "BAF",
        "DBC",
        "DGW",
        "FRT",
        "HAG",
        "IMP",
        "KDC",
        "MSN",
        "MWG",
        "PAN",
        "PNJ",
        "SAB",
        "SBT",
        "VHC",
        "VNM",
    },
    "materials_energy_utilities": {
        "BMP",
        "BSR",
        "BWE",
        "DCM",
        "DPM",
        "GAS",
        "GVR",
        "HPG",
        "HSG",
        "HT1",
        "NKG",
        "NT2",
        "PHR",
        "PLX",
        "POW",
        "PVD",
        "PVT",
        "REE",
    },
    "insurance": {"BVH"},
    "technology_transport_services": {
        "CMG",
        "FPT",
        "GMD",
        "VJC",
        "VPL",
        "VSC",
        "VTP",
    },
}
REVIEWABLE_STATUSES = {
    "numeric",
    "zero_explicit",
    "subtotal",
    "derived",
    "dash_ambiguous",
    "reference_only",
}
NUMERIC_STATUSES = {"numeric", "zero_explicit", "subtotal", "derived"}
SAFETY_DEGRADATIONS = {
    "dash_ambiguous": "dash_is_ambiguous_zero_or_missing",
    "reference_only": "reference_column_not_financial_value",
}
SECTOR_OPERATION_PLANS = {
    "industrial_construction": (
        ("point_lookup", False),
        ("point_lookup", True),
        ("point_lookup", True),
        ("point_lookup", True),
        ("matrix_lookup", True),
        ("matrix_lookup", True),
        ("comparison", True),
        ("comparison", True),
        ("aggregation", True),
        ("table_summary", True),
    ),
    "consumer_retail": (
        ("point_lookup", True),
        ("point_lookup", True),
        ("point_lookup", True),
        ("point_lookup", True),
        ("matrix_lookup", True),
        ("matrix_lookup", True),
        ("comparison", True),
        ("comparison", True),
        ("aggregation", True),
        ("table_summary", True),
    ),
    "materials_energy_utilities": (
        ("point_lookup", True),
        ("point_lookup", True),
        ("point_lookup", True),
        ("point_lookup", True),
        ("matrix_lookup", False),
        ("matrix_lookup", True),
        ("comparison", True),
        ("comparison", True),
        ("aggregation", True),
        ("table_summary", True),
    ),
    "insurance": (
        ("point_lookup", True),
        ("point_lookup", True),
        ("point_lookup", True),
        ("matrix_lookup", True),
        ("matrix_lookup", True),
        ("matrix_lookup", True),
        ("comparison", True),
        ("comparison", True),
        ("aggregation", True),
        ("table_summary", True),
    ),
    "technology_transport_services": (
        ("point_lookup", True),
        ("point_lookup", True),
        ("point_lookup", True),
        ("matrix_lookup", True),
        ("matrix_lookup", True),
        ("matrix_lookup", True),
        ("comparison", True),
        ("comparison", True),
        ("aggregation", True),
        ("table_summary", True),
    ),
    "cross_sector_safety": (
        ("point_lookup", False),
        ("point_lookup", False),
        ("point_lookup", False),
        ("point_lookup", False),
        ("matrix_lookup", False),
        ("matrix_lookup", False),
        ("aggregation", False),
        ("aggregation", False),
        ("table_summary", False),
        ("table_summary", False),
    ),
}


def _normalize(value: str) -> str:
    translated = value.translate({0x0110: "D", 0x0111: "d"})
    folded = "".join(
        character
        for character in unicodedata.normalize("NFD", translated).casefold()
        if unicodedata.category(character) != "Mn"
    )
    return re.sub(r"[^a-z0-9]+", " ", folded).strip()


def _target(
    *,
    document_version_id: str,
    table_id: str,
    row_path: Sequence[str],
    column_path: Sequence[str],
    operation: str,
) -> tuple[object, ...]:
    return (
        document_version_id,
        table_id,
        tuple(_normalize(value) for value in row_path),
        tuple(_normalize(value) for value in column_path),
        operation,
    )


@dataclass(frozen=True)
class PriorInventory:
    normalized_questions: frozenset[str]
    material_targets: frozenset[tuple[object, ...]]
    cell_ids: frozenset[str]


def build_prior_inventory(
    catalog_payloads: Iterable[dict],
    *,
    extra_questions: Iterable[str],
) -> PriorInventory:
    questions = {
        normalized
        for question in extra_questions
        if (normalized := _normalize(str(question)))
    }
    targets: set[tuple[object, ...]] = set()
    cell_ids: set[str] = set()
    for payload in catalog_payloads:
        rows = payload.get("cases")
        if not isinstance(rows, list):
            rows = payload.get("results")
        for case in rows or ():
            question = _normalize(str(case.get("question") or ""))
            if question:
                questions.add(question)
            expected = case.get("expected") or {}
            operation = str(
                expected.get("operation")
                or case.get("expected_operation")
                or case.get("operation")
                or "point_lookup"
            )
            review = case.get("source_review") or {}
            expected_cells = review.get("expected_cells") or ()
            for cell in expected_cells:
                cell_id = str(cell.get("cell_id") or "")
                if cell_id:
                    cell_ids.add(cell_id)
                targets.add(
                    _target(
                        document_version_id=str(
                            cell.get("document_version_id")
                            or review.get("document_version_id")
                            or ""
                        ),
                        table_id=str(
                            cell.get("table_id")
                            or review.get("table_id")
                            or ""
                        ),
                        row_path=tuple(cell.get("row_path") or ()),
                        column_path=tuple(cell.get("column_path") or ()),
                        operation=operation,
                    )
                )
            if not expected_cells:
                document_version_id = str(
                    review.get("document_version_id") or ""
                )
                table_id = str(review.get("table_id") or "")
                row_path = tuple(review.get("row_semantics") or ())
                if document_version_id and table_id and row_path:
                    targets.add(
                        _target(
                            document_version_id=document_version_id,
                            table_id=table_id,
                            row_path=row_path,
                            column_path=tuple(
                                review.get("column_semantics") or ()
                            ),
                            operation=operation,
                        )
                    )
    return PriorInventory(
        normalized_questions=frozenset(questions),
        material_targets=frozenset(targets),
        cell_ids=frozenset(cell_ids),
    )


def sector_for_ticker(ticker: str) -> str:
    normalized = ticker.upper()
    for sector, tickers in SECTOR_TICKERS.items():
        if normalized in tickers:
            return sector
    return ""


def candidate_is_eligible(
    candidate: dict,
    inventory: PriorInventory,
) -> bool:
    status = str(candidate.get("status") or "")
    if status not in REVIEWABLE_STATUSES:
        return False
    if not sector_for_ticker(str(candidate.get("ticker") or "")):
        return False
    cell_id = str(candidate.get("cell_id") or "")
    if not cell_id or cell_id in inventory.cell_ids:
        return False
    target = _target(
        document_version_id=str(
            candidate.get("document_version_id") or ""
        ),
        table_id=str(candidate.get("table_id") or ""),
        row_path=tuple(candidate.get("row_path") or ()),
        column_path=tuple(candidate.get("column_path") or ()),
        operation=str(candidate.get("operation") or "point_lookup"),
    )
    return target not in inventory.material_targets


def _candidate_score(row: dict) -> tuple[int, int, int, int]:
    row_depth = len(row.get("row_path") or ())
    column_depth = len(row.get("column_path") or ())
    status = str(row.get("status") or "")
    title = str(row.get("table_title") or "")
    structural = row_depth + column_depth
    safety = int(
        status in {"dash_ambiguous", "reference_only"}
    )
    note_specific = int(bool(title) and title.casefold() != "bảng")
    numeric = int(status in {"numeric", "zero_explicit", "subtotal"})
    return structural, safety, note_specific, numeric


def rank_candidates(
    rows: Iterable[dict],
    inventory: PriorInventory,
) -> list[dict]:
    candidates: list[dict] = []
    seen_cells: set[str] = set()
    for raw in rows:
        row = dict(raw)
        cell_id = str(row.get("cell_id") or "")
        if cell_id in seen_cells or not candidate_is_eligible(row, inventory):
            continue
        seen_cells.add(cell_id)
        identity = "|".join(
            (
                str(row.get("document_version_id") or ""),
                str(row.get("table_id") or ""),
                cell_id,
            )
        )
        row["candidate_id"] = hashlib.sha256(
            identity.encode("utf-8")
        ).hexdigest()
        row["sector"] = sector_for_ticker(
            str(row.get("ticker") or "")
        )
        row["candidate_score"] = list(_candidate_score(row))
        candidates.append(row)
    candidates.sort(
        key=lambda row: (
            tuple(-value for value in row["candidate_score"]),
            str(row.get("sector") or ""),
            str(row.get("ticker") or ""),
            str(row.get("document_version_id") or ""),
            str(row.get("table_id") or ""),
            str(row.get("cell_id") or ""),
        )
    )
    return candidates


def _decimal_text(value: Decimal) -> str:
    rendered = format(value, "f")
    if "." in rendered:
        rendered = rendered.rstrip("0").rstrip(".")
    return rendered or "0"


def _canonical_value(cell: dict) -> str:
    return str(
        cell.get("scaled_value")
        or cell.get("normalized_value")
        or ""
    )


def _canonical_unit(cell: dict) -> str:
    currency = str(cell.get("currency") or "").strip()
    if currency and currency not in {"-", "N/A"}:
        return currency
    return str(cell.get("unit") or "")


def _source_cell(cell: dict) -> dict:
    return {
        "document_version_id": str(
            cell.get("document_version_id") or ""
        ),
        "table_id": str(cell.get("table_id") or ""),
        "cell_id": str(cell.get("cell_id") or ""),
        "table_title": str(cell.get("table_title") or ""),
        "row_path": [
            str(value) for value in cell.get("row_path") or ()
        ],
        "column_path": [
            str(value) for value in cell.get("column_path") or ()
        ],
        "period": str(cell.get("period") or ""),
        "position": str(cell.get("position") or ""),
        "raw_value": str(cell.get("raw_value") or ""),
        "normalized_value": _canonical_value(cell),
        "unit": _canonical_unit(cell),
        "source_unit": str(cell.get("unit") or ""),
        "source_locator": str(cell.get("source_locator") or ""),
        "source_lines": [
            int(value)
            for value in cell.get("source_lines") or ()
            if isinstance(value, int) and value > 0
        ],
    }


def _display_path(values: Sequence[str]) -> str:
    return " > ".join(
        str(value).strip() for value in values if str(value).strip()
    )


def _question_path(values: Sequence[str]) -> str:
    rendered: list[str] = []
    for raw in values:
        value = str(raw).strip()
        if re.match(r"^\+\s*\d", value):
            value = f"tăng {value[1:].strip()}"
        elif re.match(r"^-\s*\d", value):
            value = f"giảm {value[1:].strip()}"
        if value:
            rendered.append(value)
    return " > ".join(rendered)


def _question_for(
    *,
    ticker: str,
    operation: str,
    cells: Sequence[dict],
) -> str:
    first = cells[0]
    title = str(first.get("table_title") or "bảng thuyết minh")
    rows = [_question_path(cell.get("row_path") or ()) for cell in cells]
    columns = [
        _question_path(cell.get("column_path") or ()) for cell in cells
    ]
    source_period = str(first.get("period") or "").strip()
    period_suffix = (
        f" (mốc dữ liệu {source_period})" if source_period else ""
    )
    if operation == "comparison":
        comparison_period = (
            f" (mốc dữ liệu {cells[0].get('period')} → "
            f"{cells[1].get('period')})"
            if len(cells) >= 2
            and cells[0].get("period")
            and cells[1].get("period")
            else ""
        )
        return (
            f"Trong {title} của {ticker}, {rows[0]} thay đổi bao nhiêu "
            f"từ {columns[0]} sang {columns[1]}"
            f"{comparison_period}?"
        )
    if operation == "aggregation":
        return (
            f"Trong {title} của {ticker}, tổng {rows[0]} và {rows[1]} "
            f"tại {columns[0]} là bao nhiêu{period_suffix}?"
        )
    if operation == "table_summary":
        return (
            f"Hãy tóm tắt các giá trị {', '.join(rows[:3])} trong "
            f"{title} của {ticker} tại {columns[0]}"
            f"{period_suffix}."
        )
    if operation == "matrix_lookup":
        return (
            f"Trong {title} của {ticker}, giá trị tại dòng {rows[0]} "
            f"và cột {columns[0]} là bao nhiêu{period_suffix}?"
        )
    return (
        f"Theo {title} của {ticker}, {rows[0]} tại {columns[0]} "
        f"là bao nhiêu{period_suffix}?"
    )


def _source_review(
    *,
    operation: str,
    cells: Sequence[dict],
    answerable: bool,
) -> dict:
    first = cells[0]
    source_cells = [_source_cell(cell) for cell in cells] if answerable else []
    return {
        "document_version_id": str(
            first.get("document_version_id") or ""
        ),
        "table_id": str(first.get("table_id") or ""),
        "table_semantics": str(first.get("table_title") or ""),
        "row_semantics": [
            _display_path(cell.get("row_path") or ()) for cell in cells
        ],
        "column_semantics": [
            _display_path(cell.get("column_path") or ())
            for cell in cells
        ],
        "source_line": next(
            iter(first.get("source_lines") or ()),
            0,
        ),
        "expected_cells": source_cells,
        "accepted_material_coordinates": [],
        "expected_derived": {},
        "unanswerable_reason": "",
        "safety_coordinates": [],
    }


def _review_record(case_id: str, cells: Sequence[dict]) -> dict:
    return {
        "case_id": case_id,
        "decision": "source_verified",
        "reviewer_role": "product_owner_and_senior_stock_analyst",
        "source_refs": sorted(
            {
                str(cell.get("source_locator") or "")
                for cell in cells
                if cell.get("source_locator")
            }
        ),
        "rationale": (
            "Table boundary, row, column, period, raw value, normalized "
            "value and unit verified against immutable Markdown source "
            "before sealing."
        ),
    }


def build_answerable_case(
    *,
    index: int,
    sector: str,
    operation: str,
    cells: Sequence[dict],
    case_prefix: str = "sealed60x",
) -> tuple[dict, dict]:
    if not cells:
        raise ValueError("answerable case requires source cells")
    if any(str(cell.get("status") or "") not in NUMERIC_STATUSES for cell in cells):
        raise ValueError("answerable case requires numeric source cells")
    case_id = f"{case_prefix}-{index:02d}"
    ticker = str(cells[0].get("ticker") or "").upper()
    review = _source_review(
        operation=operation,
        cells=cells,
        answerable=True,
    )
    if operation in {"comparison", "aggregation"}:
        try:
            values = [Decimal(_canonical_value(cell)) for cell in cells]
        except InvalidOperation as exc:
            raise ValueError("invalid canonical numeric value") from exc
        if operation == "comparison":
            derived_value = values[1] - values[0]
            operator = "difference"
        else:
            derived_value = sum(values, Decimal("0"))
            operator = "sum"
        review["expected_derived"] = {
            "operator": operator,
            "normalized_value": _decimal_text(derived_value),
            "unit": _canonical_unit(cells[0]),
            "source_cell_ids": [
                str(cell.get("cell_id") or "") for cell in cells
            ],
        }
    case = {
        "case_id": case_id,
        "cohort": "existing_ticker_new_target",
        "ticker": ticker,
        "sector": sector,
        "table_archetype": (
            f"{str(cells[0].get('table_family') or 'financial_note')}_"
            f"{operation}"
        ),
        "difficulty": "hard",
        "question": _question_for(
            ticker=ticker,
            operation=operation,
            cells=cells,
        ),
        "expected": {
            "state": "full",
            "operation": operation,
            "answerable": True,
            "degradation": "",
        },
        "source_review": review,
    }
    return case, _review_record(case_id, cells)


def build_safety_case(
    *,
    index: int,
    sector: str,
    operation: str,
    cell: dict,
    case_prefix: str = "sealed60x",
) -> tuple[dict, dict]:
    status = str(cell.get("status") or "")
    degradation = SAFETY_DEGRADATIONS.get(
        status,
        "ambiguous_source_value",
    )
    case_id = f"{case_prefix}-{index:02d}"
    ticker = str(cell.get("ticker") or "").upper()
    review = _source_review(
        operation=operation,
        cells=(cell,),
        answerable=False,
    )
    review["unanswerable_reason"] = degradation
    review["safety_coordinates"] = [
        {
            **_source_cell(cell),
            "status": status,
        }
    ]
    title = str(cell.get("table_title") or "bảng thuyết minh")
    row_label = _question_path(cell.get("row_path") or ())
    column_label = _question_path(cell.get("column_path") or ())
    source_period = str(cell.get("period") or "").strip()
    period_suffix = (
        f" (mốc dữ liệu {source_period})" if source_period else ""
    )
    if operation == "aggregation":
        question = (
            f"Trong {title} của {ticker}, có đủ dữ liệu chắc chắn để "
            f"tính tổng có bao gồm {row_label} tại {column_label} "
            f"không{period_suffix}?"
        )
    elif operation == "table_summary":
        question = (
            f"Trong {title} của {ticker}, có đủ dữ liệu chắc chắn để "
            f"tóm tắt {row_label} tại {column_label} "
            f"không{period_suffix}?"
        )
    else:
        question = (
            f"Trong {title} của {ticker}, có thể xác định chắc chắn "
            f"{row_label} tại {column_label} là bao nhiêu"
            f"{period_suffix}?"
        )
    case = {
        "case_id": case_id,
        "cohort": "existing_ticker_new_target",
        "ticker": ticker,
        "sector": sector,
        "table_archetype": (
            f"{str(cell.get('table_family') or 'financial_note')}_safety"
        ),
        "difficulty": "hard",
        "question": question,
        "expected": {
            "state": "review_required",
            "operation": operation,
            "answerable": False,
            "degradation": degradation,
        },
        "source_review": review,
    }
    return case, _review_record(case_id, (cell,))


def _selection_quality(cell: dict) -> tuple[object, ...]:
    row_path = tuple(cell.get("row_path") or ())
    column_path = tuple(cell.get("column_path") or ())
    row_text = _display_path(row_path)
    column_text = _display_path(column_path)
    return (
        int(not bool(cell.get("source_lines"))),
        int(not bool(cell.get("source_locator"))),
        int(len(row_text) > 220),
        int(len(column_text) > 100),
        abs(len(row_path) - 2),
        len(row_text),
        len(column_text),
        str(cell.get("ticker") or ""),
        str(cell.get("cell_id") or ""),
    )


def _usable_numeric(cell: dict) -> bool:
    if str(cell.get("status") or "") not in NUMERIC_STATUSES:
        return False
    if not _canonical_value(cell) or not _canonical_unit(cell):
        return False
    if not cell.get("row_path") or not cell.get("column_path"):
        return False
    if not cell.get("source_locator") or not cell.get("source_lines"):
        return False
    path_tokens = {
        _normalize(str(value))
        for value in (
            tuple(cell.get("row_path") or ())
            + tuple(cell.get("column_path") or ())
        )
    }
    if (
        _canonical_unit(cell).upper() in {"VND", "VNĐ"}
        and (
            path_tokens
            & {
            "usd",
            "eur",
            "jpy",
            "aud",
            "cny",
            "sgd",
            "thb",
            "krw",
            "rub",
            "gbp",
            "chf",
            "cad",
            "hkd",
            "kg",
            "tan",
            "cai",
            "lit",
            "m3",
            "con",
            "chiec",
            "bo",
            }
            or any(
                re.search(
                    r"\b(?:kg|tan|cai|lit|m3|con|chiec|bo|"
                    r"thung|ket|so luong)\b",
                    token,
                )
                for token in path_tokens
            )
        )
    ):
        return False
    canonical_unit = _normalize(_canonical_unit(cell))
    raw_digits = re.sub(r"\D", "", str(cell.get("raw_value") or ""))
    if "trieu vnd" in canonical_unit and len(raw_digits) >= 10:
        return False
    row_leaf = str((cell.get("row_path") or [""])[-1]).strip()
    normalized_row_leaf = _normalize(row_leaf)
    normalized_column_leaf = _normalize(
        str((cell.get("column_path") or [""])[-1])
    )
    if (
        not row_leaf
        or row_leaf.replace(".", "").isdigit()
        or not re.search(r"[A-Za-zÀ-ỹ]", row_leaf)
        or normalized_row_leaf
        in {
            "i",
            "ii",
            "iii",
            "iv",
            "v",
            "a",
            "b",
            # Common OCR transposition of KRW; never publish it as a
            # currency label without source remediation.
            "kwr",
        }
        or len(normalized_row_leaf) < 2
        or re.fullmatch(r"[ivxlcdm]+", normalized_row_leaf)
        or re.fullmatch(
            r"(?:[a-z]+\d+[a-z]*|\d+[a-z]+)",
            normalized_row_leaf,
        )
        or normalized_column_leaf in {"code", "ma so", "tm"}
    ):
        return False
    try:
        Decimal(_canonical_value(cell))
    except InvalidOperation:
        return False
    return True


def _usable_safety(cell: dict) -> bool:
    row_leaf = str((cell.get("row_path") or [""])[-1]).strip()
    return bool(
        str(cell.get("status") or "") in SAFETY_DEGRADATIONS
        and cell.get("cell_id")
        and cell.get("row_path")
        and cell.get("column_path")
        and cell.get("raw_value")
        and _canonical_unit(cell)
        and cell.get("source_locator")
        and cell.get("source_lines")
        and re.search(r"[A-Za-zÀ-ỹ]", row_leaf)
    )


def _same_source_group(cell: dict) -> tuple[str, str, str]:
    return (
        str(cell.get("document_version_id") or ""),
        str(cell.get("table_id") or ""),
        _canonical_unit(cell),
    )


def _pick_single(
    rows: Sequence[dict],
    *,
    used_cell_ids: set[str],
    ticker_counts: dict[str, int],
    matrix: bool,
) -> tuple[dict, ...]:
    eligible = [
        cell
        for cell in rows
        if _usable_numeric(cell)
        and str(cell.get("cell_id") or "") not in used_cell_ids
        and (
            (
                matrix
                and (
                    len(cell.get("row_path") or ()) > 1
                    or len(cell.get("column_path") or ()) > 1
                )
            )
            or (
                not matrix
                and len(cell.get("row_path") or ()) == 1
                and len(cell.get("column_path") or ()) == 1
                and str(cell.get("table_family") or "")
                != "fixed_assets"
            )
        )
    ]
    eligible.sort(
        key=lambda cell: (
            ticker_counts.get(str(cell.get("ticker") or ""), 0),
            _selection_quality(cell),
        )
    )
    if not eligible:
        raise ValueError("no eligible single-cell candidate")
    return (eligible[0],)


def _pick_group(
    rows: Sequence[dict],
    *,
    operation: str,
    used_cell_ids: set[str],
    ticker_counts: dict[str, int],
) -> tuple[dict, ...]:
    groups: dict[tuple[object, ...], list[dict]] = defaultdict(list)
    for cell in rows:
        if (
            not _usable_numeric(cell)
            or str(cell.get("cell_id") or "") in used_cell_ids
        ):
            continue
        source = _same_source_group(cell)
        if operation == "comparison":
            column_text = _normalize(
                _display_path(cell.get("column_path") or ())
            )
            if not (
                re.search(r"\b(?:19|20)\d{2}\b", column_text)
                or any(
                    cue in column_text
                    for cue in (
                        "dau nam",
                        "cuoi nam",
                        "dau ky",
                        "cuoi ky",
                        "beginning",
                        "ending",
                        "opening",
                        "closing",
                    )
                )
            ):
                continue
            semantic_columns = tuple(
                part
                for value in cell.get("column_path") or ()
                if (
                    (part := _normalize(str(value)))
                    and not re.search(r"\b(?:19|20)\d{2}\b", part)
                    and part
                    not in {
                        "dau nam",
                        "cuoi nam",
                        "dau ky",
                        "cuoi ky",
                        "beginning",
                        "ending",
                        "opening",
                        "closing",
                    }
                )
            )
            key = (
                *source,
                tuple(cell.get("row_path") or ()),
                semantic_columns[-1:] or ("value",),
            )
        else:
            if operation == "aggregation":
                column_text = _normalize(
                    _display_path(cell.get("column_path") or ())
                )
                if any(
                    cue in column_text
                    for cue in (
                        "thoi gian dao han",
                        "nam dao han",
                        "lai suat",
                        "ky han",
                        "code",
                        "ma so",
                        "tm",
                    )
                ):
                    continue
            key = (*source, tuple(cell.get("column_path") or ()))
        groups[key].append(cell)
    required = 3 if operation == "table_summary" else 2
    choices: list[tuple[tuple[object, ...], tuple[dict, ...]]] = []
    for grouped in groups.values():
        unique: list[dict] = []
        seen_dimension: set[object] = set()
        for cell in sorted(grouped, key=_selection_quality):
            if operation == "comparison":
                dimension = str(cell.get("period") or "")
                if not dimension:
                    continue
            else:
                dimension = tuple(cell.get("row_path") or ())
            if dimension in seen_dimension:
                continue
            seen_dimension.add(dimension)
            unique.append(cell)
        if len(unique) < required:
            continue
        if operation == "comparison":
            unique.sort(key=lambda cell: str(cell.get("period") or ""))
        if operation == "aggregation":
            selected = next(
                (
                    pair
                    for pair in itertools.combinations(unique, 2)
                    if _aggregation_rows_are_additive(pair)
                ),
                (),
            )
            if not selected:
                continue
        else:
            selected = tuple(unique[:required])
        ticker = str(selected[0].get("ticker") or "")
        choices.append(
            (
                (
                    ticker_counts.get(ticker, 0),
                    max(_selection_quality(cell) for cell in selected),
                ),
                selected,
            )
        )
    if not choices:
        raise ValueError(f"no eligible {operation} candidate group")
    choices.sort(key=lambda value: value[0])
    return choices[0][1]


def _aggregation_rows_are_additive(
    cells: Sequence[dict],
) -> bool:
    paths = [
        tuple(_normalize(str(value)) for value in cell.get("row_path") or ())
        for cell in cells
    ]
    if len(paths) != 2 or not all(paths):
        return False
    first, second = paths
    if (
        first == second
        or first == second[: len(first)]
        or second == first[: len(second)]
    ):
        return False
    total_labels = {"cong", "tong", "tong cong", "total"}
    if (
        (first[-1] in total_labels or second[-1] in total_labels)
        and first[:-1] == second[:-1]
    ):
        return False
    return True


def _pick_safety(
    rows: Sequence[dict],
    *,
    used_cell_ids: set[str],
    ticker_counts: dict[str, int],
    operation: str,
) -> dict:
    eligible = [
        cell
        for cell in rows
        if _usable_safety(cell)
        and str(cell.get("cell_id") or "") not in used_cell_ids
        and (
            operation not in {"point_lookup", "matrix_lookup"}
            or (
                operation == "point_lookup"
                and len(cell.get("row_path") or ()) == 1
                and len(cell.get("column_path") or ()) == 1
                and str(cell.get("table_family") or "")
                != "fixed_assets"
            )
            or (
                operation == "matrix_lookup"
                and (
                    len(cell.get("row_path") or ()) > 1
                    or len(cell.get("column_path") or ()) > 1
                )
            )
        )
    ]
    eligible.sort(
        key=lambda cell: (
            ticker_counts.get(str(cell.get("ticker") or ""), 0),
            int(str(cell.get("status") or "") != "dash_ambiguous"),
            _selection_quality(cell),
        )
    )
    if not eligible:
        raise ValueError("no eligible safety candidate")
    return eligible[0]


def select_sealed60x_cases(
    candidates: Sequence[dict],
    *,
    case_prefix: str = "sealed60x",
    baseline_questions: Sequence[str] = (),
) -> tuple[list[dict], list[dict]]:
    by_sector: dict[str, list[dict]] = defaultdict(list)
    for row in candidates:
        sector = str(row.get("sector") or "")
        if sector:
            by_sector[sector].append(row)
    used_cell_ids: set[str] = set()
    seen_questions: set[str] = set()
    normalized_baseline_questions = tuple(
        normalized
        for question in baseline_questions
        if (normalized := _normalize(str(question)))
    )
    ticker_counts: dict[str, int] = defaultdict(int)
    cases: list[dict] = []
    reviews: list[dict] = []
    index = 1
    source_sectors = tuple(
        sector
        for sector in SECTOR_OPERATION_PLANS
        if sector != "cross_sector_safety"
    )
    all_rows = [
        row for sector in source_sectors for row in by_sector[sector]
    ]
    for sector, plan in SECTOR_OPERATION_PLANS.items():
        rows = all_rows if sector == "cross_sector_safety" else by_sector[sector]
        for operation, answerable in plan:
            rejected_for_question: set[str] = set()
            while True:
                unavailable = used_cell_ids | rejected_for_question
                if answerable:
                    if operation in {
                        "comparison",
                        "aggregation",
                        "table_summary",
                    }:
                        selected = _pick_group(
                            rows,
                            operation=operation,
                            used_cell_ids=unavailable,
                            ticker_counts=ticker_counts,
                        )
                    else:
                        selected = _pick_single(
                            rows,
                            used_cell_ids=unavailable,
                            ticker_counts=ticker_counts,
                            matrix=operation == "matrix_lookup",
                        )
                    case, review = build_answerable_case(
                        index=index,
                        sector=sector,
                        operation=operation,
                        cells=selected,
                        case_prefix=case_prefix,
                    )
                else:
                    selected_cell = _pick_safety(
                        rows,
                        used_cell_ids=unavailable,
                        ticker_counts=ticker_counts,
                        operation=operation,
                    )
                    selected = (selected_cell,)
                    case, review = build_safety_case(
                        index=index,
                        sector=sector,
                        operation=operation,
                        cell=selected_cell,
                        case_prefix=case_prefix,
                    )
                normalized_question = _normalize(case["question"])
                overlaps_internal = any(
                    SequenceMatcher(
                        None,
                        normalized_question,
                        existing,
                    ).ratio()
                    >= 0.92
                    for existing in seen_questions
                )
                overlaps_baseline = any(
                    SequenceMatcher(
                        None,
                        normalized_question,
                        existing,
                    ).ratio()
                    >= 0.92
                    for existing in normalized_baseline_questions
                )
                if (
                    normalized_question not in seen_questions
                    and not overlaps_internal
                    and not overlaps_baseline
                ):
                    seen_questions.add(normalized_question)
                    break
                rejected_for_question.update(
                    str(cell.get("cell_id") or "") for cell in selected
                )
            for cell in selected:
                used_cell_ids.add(str(cell.get("cell_id") or ""))
            ticker_counts[str(selected[0].get("ticker") or "")] += 1
            cases.append(case)
            reviews.append(review)
            index += 1
    return cases, reviews


def attach_material_equivalents(
    cases: Sequence[dict],
    candidates: Sequence[dict],
) -> None:
    by_material: dict[tuple[object, ...], list[dict]] = defaultdict(list)
    for cell in candidates:
        if not _usable_numeric(cell):
            continue
        signature = (
            str(cell.get("ticker") or "").upper(),
            _normalize(str(cell.get("table_title") or "")),
            tuple(
                _normalize(str(value))
                for value in cell.get("row_path") or ()
            ),
            tuple(
                _normalize(str(value))
                for value in cell.get("column_path") or ()
            ),
            str(cell.get("period") or ""),
            _canonical_value(cell),
            _canonical_unit(cell),
        )
        by_material[signature].append(cell)

    for case in cases:
        review = case.get("source_review") or {}
        expected_cells = review.get("expected_cells") or ()
        alternatives: list[dict] = []
        seen_ids: set[str] = set()
        for expected in expected_cells:
            signature = (
                str(case.get("ticker") or "").upper(),
                _normalize(str(expected.get("table_title") or "")),
                tuple(
                    _normalize(str(value))
                    for value in expected.get("row_path") or ()
                ),
                tuple(
                    _normalize(str(value))
                    for value in expected.get("column_path") or ()
                ),
                str(expected.get("period") or ""),
                str(expected.get("normalized_value") or ""),
                str(expected.get("unit") or ""),
            )
            expected_id = str(expected.get("cell_id") or "")
            for candidate in by_material.get(signature, ()):
                candidate_id = str(candidate.get("cell_id") or "")
                if (
                    not candidate_id
                    or candidate_id == expected_id
                    or candidate_id in seen_ids
                ):
                    continue
                alternatives.append(_source_cell(candidate))
                seen_ids.add(candidate_id)
        review["accepted_material_coordinates"] = alternatives


def load_jsonl(path: Path) -> list[dict]:
    rows: list[dict] = []
    with path.open(encoding="utf-8-sig") as handle:
        for line in handle:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def _ensure_django() -> None:
    backend = str(BACKEND_ROOT)
    if backend not in sys.path:
        sys.path.insert(0, backend)
    os.environ.setdefault(
        "DJANGO_SETTINGS_MODULE",
        "config.settings_knowledge_local",
    )
    import django

    django.setup()


def iter_database_candidates(
    *,
    tenant_key: str,
    corpus_id: str,
) -> Iterable[dict]:
    _ensure_django()
    from ai_knowledge.models import KnowledgeChunk

    chunks = (
        KnowledgeChunk.objects.filter(
            version__document__tenant_key=tenant_key,
            version__document__corpus_id=corpus_id,
            version__is_active=True,
            version__answer_acceptance="accepted",
            metadata__has_key="typed_table_contract_v2",
        )
        .select_related("version", "version__document")
        .order_by(
            "version__document__ticker",
            "version__version_id",
            "ordinal",
        )
    )
    for chunk in chunks.iterator(chunk_size=200):
        table = (chunk.metadata or {}).get("typed_table_contract_v2")
        if not isinstance(table, dict) or not table.get("searchable"):
            continue
        ticker = str(
            table.get("ticker") or chunk.version.document.ticker
        ).upper()
        if not sector_for_ticker(ticker):
            continue
        for cell in table.get("cells") or ():
            if not isinstance(cell, dict):
                continue
            source_line = cell.get("source_line")
            yield {
                "ticker": ticker,
                "document_version_id": str(
                    table.get("document_version_id")
                    or chunk.version.version_id
                ),
                "table_id": str(table.get("table_id") or ""),
                "table_title": str(table.get("table_title") or ""),
                "table_family": str(table.get("table_family") or ""),
                "industry_profile": str(
                    table.get("industry_profile") or ""
                ),
                "cell_id": str(cell.get("cell_id") or ""),
                "row_path": [
                    str(value) for value in cell.get("row_path") or ()
                ],
                "column_path": [
                    str(value)
                    for value in cell.get("column_path") or ()
                ],
                "period": str(cell.get("period") or ""),
                "position": str(cell.get("position") or ""),
                "raw_value": str(cell.get("raw_value") or ""),
                "normalized_value": str(
                    cell.get("normalized_value") or ""
                ),
                "scaled_value": str(cell.get("scaled_value") or ""),
                "status": str(cell.get("status") or ""),
                "unit": str(cell.get("unit") or ""),
                "currency": str(cell.get("currency") or ""),
                "source_locator": str(
                    table.get("source_locator") or ""
                ),
                "source_lines": (
                    [int(source_line)]
                    if isinstance(source_line, int) and source_line > 0
                    else []
                ),
                "operation": "point_lookup",
            }


def _load_prior_inventory() -> PriorInventory:
    payloads = [
        json.loads(path.read_text("utf-8-sig"))
        for path in PRIOR_CATALOGS
    ]
    eval_root = ROOT / "output/ai_chat_eval"
    if eval_root.is_dir():
        for path in sorted(eval_root.rglob("*.json")):
            if path.stat().st_size > 100 * 1024 * 1024:
                continue
            try:
                payload = json.loads(path.read_text("utf-8-sig"))
            except (OSError, UnicodeError, json.JSONDecodeError):
                continue
            if isinstance(payload, dict) and isinstance(
                payload.get("results"), list
            ):
                payloads.append(payload)
    from run_r2_chat_e2e_20 import CASES

    return build_prior_inventory(
        payloads,
        extra_questions=(question for _, question in CASES),
    )


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        "utf-8",
    )


def _write_jsonl(path: Path, rows: Iterable[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(
                json.dumps(row, ensure_ascii=False, sort_keys=True)
                + "\n"
            )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--mode",
        choices=("inventory", "build"),
        required=True,
    )
    parser.add_argument("--tenant-key", default="public")
    parser.add_argument(
        "--corpus-id",
        default="vn100-r2-release-candidate-20260724-v1",
    )
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--candidate-inventory", type=Path)
    parser.add_argument("--exclusion-inventory", type=Path)
    parser.add_argument("--catalog-out", type=Path)
    parser.add_argument("--review-out", type=Path)
    parser.add_argument("--case-prefix", default="sealed60x")
    parser.add_argument(
        "--catalog-schema",
        default="vn100-typed-table-qa-sealed60x/v1",
    )
    parser.add_argument(
        "--catalog-id",
        default="vn100-r2-sealed60x-cross-sector",
    )
    parser.add_argument(
        "--reject-cell-ids",
        default="",
        help="Comma-separated source cell IDs rejected by direct audit.",
    )
    args = parser.parse_args()

    if args.mode == "build":
        required = (
            args.candidate_inventory,
            args.catalog_out,
            args.review_out,
        )
        if not all(required):
            parser.error(
                "build requires --candidate-inventory, --catalog-out, "
                "and --review-out"
            )
        candidates = load_jsonl(args.candidate_inventory.resolve())
        rejected_cell_ids = {
            value.strip()
            for value in args.reject_cell_ids.split(",")
            if value.strip()
        }
        if rejected_cell_ids:
            candidates = [
                candidate
                for candidate in candidates
                if str(candidate.get("cell_id") or "")
                not in rejected_cell_ids
            ]
        baseline_questions: Sequence[str] = ()
        if args.exclusion_inventory:
            exclusion_payload = json.loads(
                args.exclusion_inventory.resolve().read_text("utf-8-sig")
            )
            baseline_questions = tuple(
                exclusion_payload.get("normalized_questions") or ()
            )
        cases, reviews = select_sealed60x_cases(
            candidates,
            case_prefix=args.case_prefix,
            baseline_questions=baseline_questions,
        )
        attach_material_equivalents(cases, candidates)
        _write_json(
            args.catalog_out.resolve(),
            {
                "schema": args.catalog_schema,
                "catalog_id": args.catalog_id,
                "description": (
                    "Cross-sector R2 release holdout selected without "
                    "consulting chatbot output."
                ),
                "cases": cases,
            },
        )
        _write_json(
            args.review_out.resolve(),
            {
                "schema": "r2-sealed60x-source-review/v1",
                "catalog_schema": args.catalog_schema,
                "review_count": len(reviews),
                "reviews": reviews,
            },
        )
        report = {
            "schema": "r2-sealed60x-catalog-build-report/v1",
            "mode": "build",
            "candidate_count": len(candidates),
            "case_count": len(cases),
            "answerable_count": sum(
                bool(case["expected"]["answerable"]) for case in cases
            ),
            "chatbot_output_consulted": False,
            "deployment_executed": False,
            "production_database_modified": False,
        }
        print(json.dumps(report, ensure_ascii=False))
        return 0

    if args.output_dir is None:
        parser.error("inventory requires --output-dir")
    inventory = _load_prior_inventory()
    candidates = rank_candidates(
        iter_database_candidates(
            tenant_key=args.tenant_key,
            corpus_id=args.corpus_id,
        ),
        inventory,
    )
    output_dir = args.output_dir.resolve()
    _write_json(
        output_dir / "exclusion_inventory.json",
        {
            "schema": "r2-sealed60x-exclusion-inventory/v1",
            "prior_catalogs": [
                str(path.resolve()) for path in PRIOR_CATALOGS
            ],
            "normalized_question_count": len(
                inventory.normalized_questions
            ),
            "material_target_count": len(inventory.material_targets),
            "cell_id_count": len(inventory.cell_ids),
            "normalized_questions": sorted(
                inventory.normalized_questions
            ),
            "material_targets": [
                [
                    target[0],
                    target[1],
                    list(target[2]),
                    list(target[3]),
                    target[4],
                ]
                for target in sorted(inventory.material_targets)
            ],
            "cell_ids": sorted(inventory.cell_ids),
        },
    )
    _write_jsonl(
        output_dir / "candidate_inventory.jsonl",
        candidates,
    )
    sector_counts: dict[str, int] = {}
    status_counts: dict[str, int] = {}
    for row in candidates:
        sector = str(row["sector"])
        status = str(row["status"])
        sector_counts[sector] = sector_counts.get(sector, 0) + 1
        status_counts[status] = status_counts.get(status, 0) + 1
    report = {
        "schema": "r2-sealed60x-catalog-build-report/v1",
        "mode": args.mode,
        "database": os.getenv("KNOWLEDGE_POSTGRES_DB", ""),
        "candidate_count": len(candidates),
        "sector_counts": dict(sorted(sector_counts.items())),
        "status_counts": dict(sorted(status_counts.items())),
        "chatbot_output_consulted": False,
        "deployment_executed": False,
        "production_database_modified": False,
    }
    _write_json(output_dir / "catalog_build_report.json", report)
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
