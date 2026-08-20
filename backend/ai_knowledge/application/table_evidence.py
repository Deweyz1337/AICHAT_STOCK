from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from ai_knowledge.application.note_tables import FinancialNoteTable


TABLE_EVIDENCE_VERIFIER_VERSION = "financial-note-table-evidence/v1"
_ROW_UNIT_RE = re.compile(
    r"(?i)(?:triệu|nghìn|tỷ)\s*(?:đồng|vnd)|\b(?:vnd|usd|eur)\b"
    r"|vnd\s*/\s*cổ\s+phiếu|cổ\s+phiếu|phần\s+trăm|%"
    r"|\b(?:năm|tháng|ngày|lần)\b"
)
_PURE_VALUE_RE = re.compile(
    r"^\(?[-+]?\d[\d.,\s]*(?:%|(?:\s*(?:vnd|usd|eur|đồng|cổ phiếu)))?\)?$",
    re.IGNORECASE,
)


def _fold(value: str) -> str:
    translated = value.translate({0x0110: "D", 0x0111: "d"})
    normalized = "".join(
        character
        for character in unicodedata.normalize("NFD", translated).casefold()
        if unicodedata.category(character) != "Mn"
    )
    return re.sub(r"\s+", " ", normalized).strip()


@dataclass(frozen=True)
class TableEvidenceDecision:
    decision: str
    row_found: bool
    period_found: bool
    unit_available: bool
    resolved_unit: str
    unit_source: str
    matched_source_line: str
    verifier_version: str = TABLE_EVIDENCE_VERIFIER_VERSION


def verify_table_evidence(
    table: FinancialNoteTable,
    *,
    row_label: str,
    period_label: str = "",
) -> TableEvidenceDecision:
    """Verify that a requested row/period/unit is traceable to raw source text."""

    folded_row = _fold(row_label)
    matched_line = next(
        (
            line
            for line in table.raw_markdown.splitlines()
            if folded_row and folded_row in _fold(line)
        ),
        "",
    )
    row_found = bool(matched_line)
    period_found = not period_label or _fold(period_label) in _fold(table.raw_markdown)
    resolved_unit = table.unit if table.unit_source != "unknown" else ""
    unit_source = table.unit_source if resolved_unit else ""
    if not resolved_unit and matched_line:
        row_unit = _ROW_UNIT_RE.search(matched_line)
        if row_unit:
            resolved_unit = row_unit.group(0)
            unit_source = "explicit_row"
    if not resolved_unit:
        folded_headers = " ".join(_fold(label) for label in table.column_labels)
        if "so luong" in folded_headers:
            resolved_unit = "count"
            unit_source = "header_semantic"
        elif "ty le" in folded_headers or "phan tram" in folded_headers:
            resolved_unit = "%"
            unit_source = "header_semantic"
    if not resolved_unit and matched_line:
        cells = [cell.strip() for cell in matched_line.strip().strip("|").split("|")]
        value_cells = cells[1:] if len(cells) > 1 else []
        if value_cells and not any(_PURE_VALUE_RE.fullmatch(cell) for cell in value_cells):
            resolved_unit = "not_applicable"
            unit_source = "categorical_row"
    unit_available = bool(resolved_unit)
    if row_found and period_found and unit_available:
        decision = "verified"
    elif not row_found:
        decision = "not_found"
    else:
        decision = "review_required"
    return TableEvidenceDecision(
        decision=decision,
        row_found=row_found,
        period_found=period_found,
        unit_available=unit_available,
        resolved_unit=resolved_unit,
        unit_source=unit_source,
        matched_source_line=matched_line,
    )
