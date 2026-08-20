from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from enum import StrEnum

from ai_knowledge.application.note_tables import FinancialNoteTable
from ai_knowledge.domain.financial_vocabulary import (
    fold_financial_text,
    unit_multiplier,
)


CELL_EVIDENCE_VERSION = "financial-note-cell-evidence/v1"
TABLE_GRID_PARSER_VERSION = "financial-note-table-grid/v1"

_SEPARATOR_CELL_RE = re.compile(r"^:?-{3,}:?$")
_YEAR_RE = re.compile(r"\b(20\d{2}|19\d{2})\b")
_DATE_RE = re.compile(
    r"\b(?P<day>\d{1,2})[./-](?P<month>\d{1,2})[./-](?P<year>\d{4})\b"
)
_STRONG_ROW_UNIT_RE = re.compile(
    r"(?i)(?:triệu|nghìn|tỷ)\s*(?:đồng|vnd)|vnd\s*/\s*cổ\s+phiếu"
    r"|cổ\s+phiếu|phần\s+trăm|%"
)
_COLUMN_UNIT_RE = re.compile(
    r"(?i)(?:triệu|nghìn|tỷ)\s*(?:đồng|vnd)|vnd\s*/\s*cổ\s+phiếu"
    r"|\b(?:vnd|usd|eur)\b|cổ\s+phiếu|phần\s+trăm|%"
)
_PURE_NUMBER_RE = re.compile(
    r"^\(?[-+]?\d[\d.,\s]*(?:%|(?:\s*(?:vnd|usd|eur|đồng)))?\)?$",
    re.IGNORECASE,
)
_REFERENCE_COLUMN_RE = re.compile(
    r"(?i)(?:^|\b)(?:stt|số\s+thứ\s+tự|mã\s+số|mã\s+chỉ\s+tiêu"
    r"|thuyết\s+minh|note|notes?|reference|ref\.?)(?:\b|$)"
)


class CellValueStatus(StrEnum):
    NUMERIC = "numeric"
    ZERO = "zero"
    MISSING = "missing"
    TEXT = "text"
    REVIEW_REQUIRED = "review_required"


@dataclass(frozen=True)
class ParsedCellValue:
    status: CellValueStatus
    raw: str
    normalized: str
    scaled_value: str
    sign: int | None
    is_percent: bool
    reason: str


@dataclass(frozen=True)
class FinancialTableCellEvidence:
    evidence_id: str
    document_version_id: str
    table_id: str
    table_group_key: str
    page: int
    source_line: int
    note_title: str
    table_title: str
    row_index: int
    column_index: int
    row_path: tuple[str, ...]
    column_path: tuple[str, ...]
    period_label: str
    period_end: str
    value_raw: str
    value_normalized: str
    value_scaled: str
    value_status: str
    sign: int | None
    unit: str
    unit_source: str
    citation_text: str
    parser_version: str = TABLE_GRID_PARSER_VERSION
    evidence_version: str = CELL_EVIDENCE_VERSION

    def as_dict(self) -> dict:
        return {
            "evidence_id": self.evidence_id,
            "document_version_id": self.document_version_id,
            "table_id": self.table_id,
            "table_group_key": self.table_group_key,
            "page": self.page,
            "source_line": self.source_line,
            "note_title": self.note_title,
            "table_title": self.table_title,
            "row_index": self.row_index,
            "column_index": self.column_index,
            "row_path": list(self.row_path),
            "column_path": list(self.column_path),
            "period_label": self.period_label,
            "period_end": self.period_end,
            "value_raw": self.value_raw,
            "value_normalized": self.value_normalized,
            "value_scaled": self.value_scaled,
            "value_status": self.value_status,
            "sign": self.sign,
            "unit": self.unit,
            "unit_source": self.unit_source,
            "citation_text": self.citation_text,
            "parser_version": self.parser_version,
            "evidence_version": self.evidence_version,
        }


_fold = fold_financial_text


def _clean(value: str) -> str:
    return re.sub(r"\s+", " ", value.replace(r"\|", "|").strip().strip("*_`"))


def _row(line: str) -> tuple[str, ...]:
    value = line.strip()
    if value.startswith("|"):
        value = value[1:]
    if value.endswith("|"):
        value = value[:-1]
    return tuple(_clean(cell) for cell in re.split(r"(?<!\\)\|", value))


def _separator(row: tuple[str, ...]) -> bool:
    return bool(row) and all(
        not cell or _SEPARATOR_CELL_RE.fullmatch(cell) for cell in row
    )


def _period(column_path: tuple[str, ...]) -> tuple[str, str]:
    label = " / ".join(part for part in column_path if part)
    date_match = _DATE_RE.search(label)
    if date_match:
        try:
            resolved = date(
                int(date_match.group("year")),
                int(date_match.group("month")),
                int(date_match.group("day")),
            )
            return label, resolved.isoformat()
        except ValueError:
            return label, ""
    year_match = _YEAR_RE.search(label)
    if year_match:
        return label, f"{year_match.group(1)}-12-31"
    return label, ""


def _period_with_document_fallback(
    column_path: tuple[str, ...],
    document_period_end: str,
    *,
    allow_implicit_current: bool,
) -> tuple[str, str]:
    label, period_end = _period(column_path)
    if period_end or not document_period_end:
        return label, period_end
    folded = _fold(label)
    if any(
        marker in folded
        for marker in (
            "so dau ky",
            "dau ky",
            "so dau nam",
            "dau nam",
            "ky truoc",
            "nam truoc",
        )
    ):
        return label, ""
    if any(
        marker in folded
        for marker in (
            "so cuoi ky",
            "cuoi ky",
            "so cuoi nam",
            "cuoi nam",
            "tai ngay bao cao",
        )
    ):
        return label, document_period_end
    if allow_implicit_current:
        return label, document_period_end
    return label, ""


_unit_multiplier = unit_multiplier


def _canonical_number(value: str) -> tuple[str, bool]:
    compact = re.sub(r"\s+", "", value)
    is_percent = compact.endswith("%")
    compact = compact.rstrip("%")
    compact = re.sub(r"(?i)(vnd|usd|eur|đồng)$", "", compact)
    if "." in compact and "," in compact:
        if compact.rfind(",") > compact.rfind("."):
            compact = compact.replace(".", "").replace(",", ".")
        else:
            compact = compact.replace(",", "")
    elif compact.count(".") > 1:
        compact = compact.replace(".", "")
    elif compact.count(",") > 1:
        compact = compact.replace(",", "")
    elif "." in compact:
        left, right = compact.rsplit(".", 1)
        if len(right) == 3 and left.lstrip("+-").isdigit():
            compact = left + right
    elif "," in compact:
        left, right = compact.rsplit(",", 1)
        if len(right) == 3 and left.lstrip("+-").isdigit():
            compact = left + right
        else:
            compact = left + "." + right
    return compact, is_percent


def parse_financial_cell_value(raw: str, *, unit: str = "") -> ParsedCellValue:
    value = _clean(raw)
    if not value or value.casefold() in {"n/a", "na", "không áp dụng"}:
        return ParsedCellValue(CellValueStatus.MISSING, value, "", "", None, False, "blank_or_na")
    if value in {"-", "–", "—"}:
        return ParsedCellValue(
            CellValueStatus.REVIEW_REQUIRED,
            value,
            "",
            "",
            None,
            False,
            "dash_is_ambiguous_zero_or_missing",
        )
    if not _PURE_NUMBER_RE.fullmatch(value):
        return ParsedCellValue(CellValueStatus.TEXT, value, "", "", None, False, "non_numeric_cell")
    negative_parentheses = value.startswith("(") and value.endswith(")")
    stripped = value[1:-1] if negative_parentheses else value
    canonical, is_percent = _canonical_number(stripped)
    if negative_parentheses and not canonical.startswith("-"):
        canonical = f"-{canonical}"
    try:
        number = Decimal(canonical)
    except InvalidOperation:
        return ParsedCellValue(
            CellValueStatus.REVIEW_REQUIRED,
            value,
            "",
            "",
            None,
            is_percent,
            "ambiguous_numeric_format",
        )
    normalized = format(number, "f")
    scaled = number * _unit_multiplier(unit)
    status = CellValueStatus.ZERO if number == 0 else CellValueStatus.NUMERIC
    return ParsedCellValue(
        status,
        value,
        normalized,
        format(scaled, "f"),
        0 if number == 0 else (-1 if number < 0 else 1),
        is_percent,
        "",
    )


def _resolve_unit(
    table: FinancialNoteTable,
    *,
    row_label: str,
    column_path: tuple[str, ...],
) -> tuple[str, str]:
    folded_context = _fold(f"{row_label} {' '.join(column_path)}")
    if re.search(r"\bso\s+nam\b|\bnam\s+su\s+dung\b", folded_context):
        return "năm", "header_semantic"
    if re.search(r"\bso\s+thang\b", folded_context):
        return "tháng", "header_semantic"
    row_match = _STRONG_ROW_UNIT_RE.search(row_label)
    if row_match:
        return row_match.group(0), "explicit_row"
    column_match = _COLUMN_UNIT_RE.search(" ".join(column_path))
    if column_match:
        return column_match.group(0), "explicit_column"
    if table.unit and ";" not in table.unit:
        return table.unit, table.unit_source
    duration_match = re.search(
        r"(?:thoi gian|ky han|tuoi tho).{0,40}\b(nam|thang|ngay)\b",
        folded_context,
    )
    if duration_match:
        return duration_match.group(1), "header_semantic"
    if "so luong" in folded_context:
        return "count", "header_semantic"
    if "ty le" in folded_context:
        return "%", "header_semantic"
    if re.search(r"(?:he so|vong quay|so lan).{0,30}\blan\b", folded_context):
        return "lần", "header_semantic"
    return "", "unknown"


def _is_reference_column(column_path: tuple[str, ...]) -> bool:
    """Return true for identifiers which must never become financial values."""

    label = " ".join(part for part in column_path if part)
    return bool(label and _REFERENCE_COLUMN_RE.search(label))


def extract_table_cell_evidence(
    table: FinancialNoteTable,
    *,
    document_version_id: str,
    document_period_end: str = "",
) -> tuple[FinancialTableCellEvidence, ...]:
    lines = table.raw_markdown.splitlines()
    rows = tuple(_row(line) for line in lines)
    separator_index = next(
        (index for index, row in enumerate(rows) if _separator(row)),
        -1,
    )
    if separator_index < 1:
        return ()
    column_count = max(len(row) for row in rows)
    header_rows = rows[:separator_index]
    column_paths = tuple(
        tuple(
            dict.fromkeys(
                row[index] for row in header_rows if index < len(row) and row[index]
            )
        )
        for index in range(column_count)
    )
    period_columns = [
        index
        for index in range(1, column_count)
        if _period(column_paths[index])[1]
    ]
    if period_columns:
        value_start = min(period_columns)
    else:
        data_rows = rows[separator_index + 1 :]
        numeric_density = []
        for index in range(1, column_count):
            populated = [
                row[index] for row in data_rows if index < len(row) and row[index]
            ]
            numeric = sum(
                parse_financial_cell_value(value).status
                in {
                    CellValueStatus.NUMERIC,
                    CellValueStatus.ZERO,
                    CellValueStatus.REVIEW_REQUIRED,
                }
                for value in populated
            )
            numeric_density.append(
                (index, numeric / len(populated) if populated else 0.0)
            )
        value_start = next(
            (index for index, density in numeric_density if density >= 0.5),
            1,
        )
    evidence: list[FinancialTableCellEvidence] = []
    for row_index, row in enumerate(rows[separator_index + 1 :], start=separator_index + 1):
        label_cells = [
            row[index]
            for index in range(min(value_start, len(row)))
            if row[index]
            and not _PURE_NUMBER_RE.fullmatch(row[index])
            and row[index] not in {"-", "–", "—"}
        ]
        if not label_cells:
            continue
        row_path = tuple(dict.fromkeys(label_cells))
        row_label = row_path[-1]
        citation_text = lines[row_index]
        for column_index in range(value_start, min(len(row), column_count)):
            raw_value = row[column_index]
            column_path = column_paths[column_index]
            if _is_reference_column(column_path):
                continue
            period_label, period_end = _period_with_document_fallback(
                column_path,
                document_period_end,
                allow_implicit_current=not period_columns,
            )
            unit, unit_source = _resolve_unit(
                table,
                row_label=row_label,
                column_path=column_path,
            )
            parsed = parse_financial_cell_value(raw_value, unit=unit)
            if parsed.is_percent:
                unit = "%"
                unit_source = "explicit_cell"
                parsed = parse_financial_cell_value(raw_value, unit=unit)
            evidence_id = hashlib.sha256(
                (
                    f"{document_version_id}:{table.table_id}:{row_index}:"
                    f"{column_index}:{raw_value}:{CELL_EVIDENCE_VERSION}"
                ).encode("utf-8")
            ).hexdigest()
            evidence.append(
                FinancialTableCellEvidence(
                    evidence_id=evidence_id,
                    document_version_id=document_version_id,
                    table_id=table.table_id,
                    table_group_key=table.group_key,
                    page=table.page_start,
                    source_line=table.source_line_start + row_index,
                    note_title=table.note_title,
                    table_title=table.table_title,
                    row_index=row_index - separator_index - 1,
                    column_index=column_index,
                    row_path=row_path,
                    column_path=column_path,
                    period_label=period_label,
                    period_end=period_end,
                    value_raw=raw_value,
                    value_normalized=parsed.normalized,
                    value_scaled=parsed.scaled_value,
                    value_status=parsed.status.value,
                    sign=parsed.sign,
                    unit=unit,
                    unit_source=unit_source,
                    citation_text=citation_text,
                )
            )
    return tuple(evidence)
