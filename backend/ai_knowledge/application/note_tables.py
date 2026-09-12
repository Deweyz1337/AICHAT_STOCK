from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass


NOTE_TABLE_EXTRACTOR_VERSION = "financial-note-table-extractor/v1"
NOTE_TABLE_FAMILY_VERSION = "financial-note-table-family/v1"
NOTE_TABLE_SEGMENTER_VERSION = "financial-note-table-segmenter/v1"

_HEADING_RE = re.compile(r"^(?P<marks>#{1,6})\s+(?P<title>.+?)\s*$")
_NOTE_NUMBER_RE = re.compile(r"^(?P<number>\d+(?:\.\d+)*)[\.\s:)-]+(?P<title>.+)$")
_TABLE_SEPARATOR_CELL_RE = re.compile(r"^:?-{3,}:?$")
_UNIT_RE = re.compile(
    r"(?im)^\s*(?:[-*]\s*)?(?:đơn\s+vị(?:\s+tính)?|đvt|currency|unit)"
    r"\s*[:：]\s*(?P<unit>[^\n|]+)"
)
_UNIT_TOKEN_RE = re.compile(
    r"(?i)\b(?:triệu|nghìn|tỷ)\s*(?:đồng|vnd)\b|\b(?:vnd|usd|eur|shares?|cổ\s+phiếu)\b|%"
)
_CONTINUED_RE = re.compile(r"(?i)\s*[\(\[]?(?:tiếp\s+theo|continued)[\)\]]?\s*$")
_NUMBER_RE = re.compile(r"^\(?[-+]?\d[\d.,\s%]*\)?$")
_NOTES_TITLE_PATTERNS = (
    "THUYET MINH BAO CAO TAI CHINH",
    "BAN THUYET MINH BAO CAO TAI CHINH",
    "NOTES TO THE CONSOLIDATED FINANCIAL STATEMENTS",
    "NOTES TO THE FINANCIAL STATEMENTS",
)
_NOTES_START_HEADING_PATTERNS = (
    "I. THONG TIN NGAN HANG",
    "I. DAC DIEM HOAT DONG CUA DOANH NGHIEP",
)
_NOTES_FORM_RE = re.compile(r"(?i)^M[ẪA]U\s+S[ỐO]\s+B\s*0?9|^B\s*0?9[A-Z]?\s*[-/]")


def _fold(value: str) -> str:
    translated = value.translate({0x0110: "D", 0x0111: "d"})
    return "".join(
        character
        for character in unicodedata.normalize("NFD", translated).upper()
        if unicodedata.category(character) != "Mn"
    )


def _clean_cell(value: str) -> str:
    return re.sub(r"\s+", " ", value.replace(r"\|", "|").strip().strip("*_`"))


def _parse_row(line: str) -> tuple[str, ...]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return tuple(_clean_cell(cell) for cell in re.split(r"(?<!\\)\|", stripped))


def _is_separator_row(row: tuple[str, ...]) -> bool:
    return any(cell for cell in row) and all(not cell or _TABLE_SEPARATOR_CELL_RE.fullmatch(cell) for cell in row)


def _canonical_heading(value: str) -> str:
    return _CONTINUED_RE.sub("", value).strip()


_FAMILY_PATTERNS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("inventory", ("HANG TON KHO", "INVENTOR")),
    (
        "cash_and_cash_equivalents",
        (
            "TIEN VA CAC KHOAN TUONG DUONG TIEN",
            "CASH AND CASH EQUIVALENT",
        ),
    ),
    ("customer_deposits", ("TIEN GUI", "DEPOSIT")),
    (
        "loans_and_credit_quality",
        (
            "CHO VAY KHACH HANG",
            "CAC KHOAN CHO VAY",
            "CHO VAY HOAT DONG KY QUY",
            "CHO VAY GIAO DICH KY QUY",
            "DU NO CHO VAY",
            "LOAN TO CUSTOMER",
            "NO XAU",
        ),
    ),
    ("securities_portfolio", ("CHUNG KHOAN", "FVTPL", "AFS", "HTM", "TRAI PHIEU", "NAM GIU DEN NGAY DAO HAN")),
    ("receivables", ("PHAI THU", "RECEIVABLE")),
    ("payables", ("PHAI TRA", "PAYABLE")),
    ("borrowings_and_debt", ("KHOAN VAY", "VAY", "BORROWING", "DEBT")),
    ("fixed_assets", ("TAI SAN CO DINH", "FIXED ASSET")),
    ("construction_in_progress", ("XAY DUNG CO BAN DO DANG", "CONSTRUCTION IN PROGRESS")),
    ("revenue", ("DOANH THU", "REVENUE")),
    ("expenses", ("CHI PHI", "EXPENSE", "GIA VON")),
    ("tax", ("THUE", "TAX")),
    ("equity_and_eps", ("VON CHU SO HUU", "VON DIEU LE", "QUY MO VON", "EARNINGS PER SHARE", "LAI CO BAN TREN CO PHIEU")),
    ("related_parties", ("BEN LIEN QUAN", "RELATED PART")),
    ("segment_information", ("BO PHAN", "SEGMENT")),
    ("commitments_and_contingencies", ("CAM KET", "CONTINGEN", "COMMITMENT")),
    ("financial_risk", ("RUI RO TAI CHINH", "FINANCIAL RISK")),
)


def classify_table_family(*values: str) -> str:
    folded = " ".join(_fold(value) for value in values if value)
    for family, patterns in _FAMILY_PATTERNS:
        if any(pattern in folded for pattern in patterns):
            return family
    return "other_financial_note"


@dataclass(frozen=True)
class FinancialNoteTable:
    table_id: str
    group_key: str
    page_start: int
    page_end: int
    table_ordinal_on_page: int
    note_number: str
    note_title: str
    table_title: str
    table_family: str
    industry_profile: str
    unit: str
    unit_source: str
    column_labels: tuple[str, ...]
    row_labels: tuple[str, ...]
    source_line_start: int
    source_line_end: int
    row_count: int
    column_count: int
    raw_markdown: str
    extractor_version: str = NOTE_TABLE_EXTRACTOR_VERSION
    family_version: str = NOTE_TABLE_FAMILY_VERSION

    def metadata(self) -> dict:
        return {
            "table_id": self.table_id,
            "table_group_key": self.group_key,
            "table_ordinal_on_page": self.table_ordinal_on_page,
            "note_number": self.note_number,
            "note_title": self.note_title,
            "table_title": self.table_title,
            "table_family": self.table_family,
            "table_family_version": self.family_version,
            "industry_profile": self.industry_profile,
            "unit": self.unit,
            "unit_source": self.unit_source,
            "column_labels": list(self.column_labels),
            "row_labels": list(self.row_labels),
            "source_line_start": self.source_line_start,
            "source_line_end": self.source_line_end,
            "row_count": self.row_count,
            "column_count": self.column_count,
            "extractor_version": self.extractor_version,
        }


@dataclass(frozen=True)
class FinancialNoteTableSegment:
    segment_id: str
    table_id: str
    group_key: str
    segment_index: int
    segment_count: int
    page_start: int
    page_end: int
    source_line_start: int
    source_line_end: int
    retrieval_markdown: str
    raw_source_markdown: str
    repeated_header_line_count: int
    row_labels: tuple[str, ...]
    segmenter_version: str = NOTE_TABLE_SEGMENTER_VERSION

    def metadata(self) -> dict:
        return {
            "table_segment_id": self.segment_id,
            "table_id": self.table_id,
            "table_group_key": self.group_key,
            "segment_index": self.segment_index,
            "segment_count": self.segment_count,
            "source_line_start": self.source_line_start,
            "source_line_end": self.source_line_end,
            "repeated_header_line_count": self.repeated_header_line_count,
            "synthetic_repeated_header": self.repeated_header_line_count > 0,
            "segmenter_version": self.segmenter_version,
        }


def _table_header_line_count(lines: list[str]) -> int:
    rows = tuple(_parse_row(line) for line in lines)
    separator_index = next(
        (index for index, row in enumerate(rows) if _is_separator_row(row)),
        -1,
    )
    if separator_index < 0:
        return min(2, len(lines))
    body_start = separator_index + 1
    while body_start < len(rows) and body_start <= separator_index + 2:
        row = rows[body_start]
        first = next((cell for cell in row if cell), "")
        numeric_cells = sum(bool(_NUMBER_RE.fullmatch(cell)) for cell in row if cell)
        if first and numeric_cells:
            break
        body_start += 1
    return max(2, min(body_start, len(lines)))


def segment_financial_note_table(
    table: FinancialNoteTable,
    *,
    max_data_rows: int = 18,
) -> tuple[FinancialNoteTableSegment, ...]:
    """Split large tables while preserving exact source anchors.

    Repeated Markdown headers exist only in ``retrieval_markdown``. The
    ``raw_source_markdown`` and source line range always point to source text.
    """

    if max_data_rows < 1:
        raise ValueError("max_data_rows must be positive")
    lines = table.raw_markdown.splitlines()
    header_count = _table_header_line_count(lines)
    header_lines = lines[:header_count]
    data_lines = lines[header_count:]
    batches = [
        data_lines[index : index + max_data_rows]
        for index in range(0, len(data_lines), max_data_rows)
    ] or [[]]
    segment_count = len(batches)
    segments: list[FinancialNoteTableSegment] = []
    for segment_index, batch in enumerate(batches):
        raw_lines = (header_lines + batch) if segment_count == 1 else batch
        raw_source = "\n".join(raw_lines)
        repeated = header_lines if segment_count > 1 else []
        retrieval = "\n".join(repeated + batch) if segment_count > 1 else table.raw_markdown
        data_offset = segment_index * max_data_rows
        if segment_count == 1:
            source_start = table.source_line_start
            source_end = table.source_line_end
        else:
            source_start = table.source_line_start + header_count + data_offset
            source_end = source_start + max(0, len(batch) - 1)
        rows = tuple(_parse_row(line) for line in batch)
        labels = tuple(
            dict.fromkeys(
                first
                for row in rows
                if (first := next((cell for cell in row if cell), ""))
                and not _NUMBER_RE.fullmatch(first)
            )
        )
        segment_id = hashlib.sha256(
            (
                f"{table.table_id}:{segment_index}:{source_start}:{source_end}:"
                f"{NOTE_TABLE_SEGMENTER_VERSION}"
            ).encode("utf-8")
        ).hexdigest()
        segments.append(
            FinancialNoteTableSegment(
                segment_id=segment_id,
                table_id=table.table_id,
                group_key=table.group_key,
                segment_index=segment_index,
                segment_count=segment_count,
                page_start=table.page_start,
                page_end=table.page_end,
                source_line_start=source_start,
                source_line_end=source_end,
                retrieval_markdown=retrieval,
                raw_source_markdown=raw_source,
                repeated_header_line_count=len(repeated),
                row_labels=labels,
            )
        )
    return tuple(segments)


def _table_labels(rows: tuple[tuple[str, ...], ...]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    separator_index = next(
        (index for index, row in enumerate(rows) if _is_separator_row(row)),
        -1,
    )
    if separator_index < 0:
        return (), ()
    headers: list[str] = []
    for row in rows[:separator_index]:
        headers.extend(cell for cell in row if cell)
    body_start = separator_index + 1
    while body_start < len(rows) and body_start <= separator_index + 2:
        row = rows[body_start]
        first = next((cell for cell in row if cell), "")
        numeric_cells = sum(bool(_NUMBER_RE.fullmatch(cell)) for cell in row if cell)
        if first and numeric_cells:
            break
        headers.extend(cell for cell in row if cell)
        body_start += 1
    row_labels: list[str] = []
    for row in rows[body_start:]:
        first = next((cell for cell in row if cell), "")
        if first and not _NUMBER_RE.fullmatch(first):
            row_labels.append(first)
    return tuple(dict.fromkeys(headers)), tuple(dict.fromkeys(row_labels))


def extract_financial_note_tables(
    pages: tuple[tuple[int, str], ...],
    *,
    document_version_id: str,
    industry_profile: str = "unknown",
) -> tuple[FinancialNoteTable, ...]:
    """Extract source-faithful Markdown tables and attach soft semantic metadata.

    The extractor never rewrites cells or treats a family label as accounting
    truth. It preserves the raw table for citation and records line/page anchors.
    Heading context carries across page boundaries so continuation pages remain
    associated with the originating note.
    """

    extracted: list[FinancialNoteTable] = []
    active_note_number = ""
    active_note_title = ""
    active_heading = ""
    active_unit = ""
    active_unit_source = "unknown"
    in_financial_notes = False
    last_group_by_signature: dict[str, tuple[int, str]] = {}

    for page, content in pages:
        lines = content.splitlines()
        table_ordinal = 0
        index = 0
        while index < len(lines):
            stripped_line = lines[index].strip()
            if not stripped_line.startswith("|"):
                folded_line = _fold(stripped_line.lstrip("#").strip())
                if any(pattern in folded_line for pattern in _NOTES_TITLE_PATTERNS):
                    in_financial_notes = True
                if _NOTES_FORM_RE.search(stripped_line):
                    in_financial_notes = True
                unit_on_line = _UNIT_RE.search(stripped_line)
                if unit_on_line:
                    active_unit = _clean_cell(unit_on_line.group("unit"))
                    active_unit_source = "explicit_context"

            heading_match = _HEADING_RE.match(lines[index].strip())
            if heading_match:
                active_heading = _canonical_heading(heading_match.group("title"))
                if any(
                    active_heading and pattern in _fold(active_heading)
                    for pattern in _NOTES_START_HEADING_PATTERNS
                ):
                    in_financial_notes = True
                numbered = _NOTE_NUMBER_RE.match(active_heading)
                if numbered:
                    active_note_number = numbered.group("number")
                    active_note_title = numbered.group("title").strip()
                index += 1
                continue

            if not in_financial_notes or not lines[index].lstrip().startswith("|"):
                index += 1
                continue

            start = index
            block: list[str] = []
            while index < len(lines) and lines[index].lstrip().startswith("|"):
                block.append(lines[index].rstrip())
                index += 1
            rows = tuple(_parse_row(line) for line in block)
            if len(rows) < 2 or not any(_is_separator_row(row) for row in rows):
                continue

            table_ordinal += 1
            context_start = max(0, start - 8)
            context = "\n".join(lines[context_start:start])
            unit_match = _UNIT_RE.search(context)
            if unit_match:
                unit = _clean_cell(unit_match.group("unit"))
                unit_source = "explicit_near_table"
            else:
                unit = active_unit
                unit_source = active_unit_source if active_unit else "unknown"
            columns, row_labels = _table_labels(rows)
            if not unit:
                unit_tokens = tuple(
                    dict.fromkeys(
                        token.group(0)
                        for label in columns
                        for token in _UNIT_TOKEN_RE.finditer(label)
                    )
                )
                unit = "; ".join(unit_tokens)
                if unit:
                    unit_source = "header_inferred"
            table_title = active_heading or active_note_title
            family = classify_table_family(active_note_title, table_title, " ".join(row_labels[:12]))
            raw = "\n".join(block)
            stable_input = (
                f"{document_version_id}:{page}:{table_ordinal}:{start + 1}:"
                f"{hashlib.sha256(raw.encode('utf-8')).hexdigest()}:{NOTE_TABLE_EXTRACTOR_VERSION}"
            )
            table_id = hashlib.sha256(stable_input.encode("utf-8")).hexdigest()
            group_signature = "|".join(
                (
                    document_version_id,
                    active_note_number,
                    _fold(_canonical_heading(active_note_title or table_title)),
                    family,
                    _fold(unit),
                    "|".join(_fold(label) for label in columns),
                )
            )
            previous_group = last_group_by_signature.get(group_signature)
            if previous_group and previous_group[0] < page:
                group_key = previous_group[1]
            else:
                group_key = hashlib.sha256(
                    f"{group_signature}:{page}:{table_ordinal}".encode("utf-8")
                ).hexdigest()
            last_group_by_signature[group_signature] = (page, group_key)
            extracted.append(
                FinancialNoteTable(
                    table_id=table_id,
                    group_key=group_key,
                    page_start=page,
                    page_end=page,
                    table_ordinal_on_page=table_ordinal,
                    note_number=active_note_number,
                    note_title=active_note_title,
                    table_title=table_title,
                    table_family=family,
                    industry_profile=industry_profile,
                    unit=unit,
                    unit_source=unit_source,
                    column_labels=columns,
                    row_labels=row_labels,
                    source_line_start=start + 1,
                    source_line_end=index,
                    row_count=max(0, len(rows) - 1),
                    column_count=max((len(row) for row in rows), default=0),
                    raw_markdown=raw,
                )
            )
    return tuple(extracted)
