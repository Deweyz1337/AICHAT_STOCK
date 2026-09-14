from __future__ import annotations

import hashlib
import re
import unicodedata
from calendar import monthrange
from datetime import date
from decimal import Decimal

from ai_knowledge.application.cell_evidence import (
    CellValueStatus,
    parse_financial_cell_value,
)
from ai_knowledge.application.note_tables import FinancialNoteTable
from ai_knowledge.application.typed_tables import (
    AxisKind,
    AxisMember,
    AxisRole,
    CANONICAL_FINANCIAL_TABLE_PARSER_VERSION,
    CellRole,
    TYPED_FINANCIAL_TABLE_SCHEMA_VERSION,
    TypedFinancialCell,
    TypedFinancialTable,
    TypedValueStatus,
)
from ai_knowledge.domain.financial_vocabulary import (
    fold_financial_text,
    unit_multiplier,
)


_SEPARATOR_CELL_RE = re.compile(r"^:?-{3,}:?$")
_REFERENCE_COLUMN_RE = re.compile(
    r"\b(?:stt|so thu tu|ma so|ma chi tieu|thuyet minh|note|reference|ref)\b"
)
_NUMERIC_SURFACE_RE = re.compile(r"^\(?[-+]?\d[\d.,\s%]*\)?$")

_MEASURE_PATTERNS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("accumulated_depreciation", ("hao mon luy ke", "khau hao luy ke")),
    ("carrying_amount", ("gia tri con lai", "gia tri ghi so")),
    ("fair_value", ("gia tri hop ly",)),
    ("provision", ("du phong",)),
    ("gross_amount", ("gia goc",)),
    ("cost", ("nguyen gia",)),
    ("loan_balance", ("du no",)),
)


def _clean(value: str) -> str:
    return re.sub(r"\s+", " ", value.replace(r"\|", "|").strip().strip("*_`"))


_fold = fold_financial_text


def _parse_row(line: str) -> tuple[str, ...]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return tuple(_clean(cell) for cell in re.split(r"(?<!\\)\|", stripped))


def parse_markdown_grid(raw_markdown: str) -> tuple[tuple[str, ...], ...]:
    rows = tuple(
        _parse_row(line)
        for line in raw_markdown.splitlines()
        if "|" in line and line.strip()
    )
    if not rows:
        raise ValueError("financial table markdown contains no rows")
    width = max(len(row) for row in rows)
    return tuple(row + ("",) * (width - len(row)) for row in rows)


def _is_separator(row: tuple[str, ...]) -> bool:
    return any(cell for cell in row) and all(
        not cell or _SEPARATOR_CELL_RE.fullmatch(cell)
        for cell in row
    )


def infer_header_depth(rows: tuple[tuple[str, ...], ...]) -> int:
    separator_index = next(
        (index for index, row in enumerate(rows) if _is_separator(row)),
        -1,
    )
    if separator_index < 1:
        raise ValueError("financial table markdown has no header separator")
    return separator_index


def build_column_paths(
    rows: tuple[tuple[str, ...], ...],
    header_depth: int,
    supplemental_headers: tuple[tuple[str, ...], ...] = (),
) -> tuple[tuple[str, ...], ...]:
    header_rows = (*rows[:header_depth], *supplemental_headers)
    propagated_rows = []
    for row in header_rows:
        active = ""
        propagated = []
        for column_index, value in enumerate(row):
            if value:
                active = value
            elif column_index > 0 and active:
                value = active
            propagated.append(value)
        propagated_rows.append(tuple(propagated))
    paths = []
    for column_index in range(len(rows[0])):
        parts = []
        for header_row in propagated_rows:
            value = header_row[column_index]
            if value and (not parts or parts[-1] != value):
                parts.append(value)
        paths.append(tuple(parts))
    return tuple(paths)


def _supplemental_header_rows(
    rows: tuple[tuple[str, ...], ...],
    separator_index: int,
) -> tuple[tuple[tuple[str, ...], ...], int]:
    """Keep unit/measure header rows that appear after Markdown's separator."""
    headers = []
    data_start = separator_index + 1
    while data_start < len(rows) and len(headers) < 2:
        row = rows[data_start]
        if row[0] or not any(value for value in row[1:]):
            break
        if any(_looks_numeric(value) for value in row[1:] if value):
            break
        headers.append(row)
        data_start += 1
    return tuple(headers), data_start


def _looks_numeric(value: str) -> bool:
    return bool(
        value in {"-", "–", "—"}
        or _NUMERIC_SURFACE_RE.fullmatch(_clean(value))
    )


def _stub_column_count(data_rows: tuple[tuple[str, ...], ...], column_paths: tuple[tuple[str, ...], ...] = ()) -> int:
    # Some statements put numeric account codes before the row description.
    # Those codes are labels, not the first monetary data column.
    for index, path in enumerate(column_paths):
        if index and _fold(" ".join(path)) in {"chi tieu", "noi dung", "item", "items", "description"}:
            if all(_is_reference_column(prior) for prior in column_paths[:index]):
                return index + 1
    width = len(data_rows[0]) if data_rows else 0
    count = 0
    for column_index in range(width):
        values = tuple(
            row[column_index]
            for row in data_rows
            if row[column_index]
        )
        if values and not any(_looks_numeric(value) for value in values):
            count += 1
            continue
        break
    return max(1, count) if width else 0


def build_row_path(
    row: tuple[str, ...],
    stub_columns: int,
) -> tuple[str, ...]:
    return tuple(value for value in row[:stub_columns] if value)


def build_row_paths(
    rows: tuple[tuple[str, ...], ...],
    stub_columns: int,
) -> tuple[tuple[str, ...], ...]:
    """Preserve section-only rows as parents of following financial rows."""
    paths: list[tuple[str, ...]] = []
    active_group: tuple[str, ...] = ()
    for row in rows:
        base_path = build_row_path(row, stub_columns)
        has_measure_content = any(
            value.strip() for value in row[stub_columns:]
        )
        if base_path and not has_measure_content:
            active_group = base_path
            paths.append(base_path)
            continue
        if active_group and base_path:
            paths.append((*active_group, *base_path))
            continue
        paths.append(base_path)
    return tuple(paths)


def infer_measure(path: tuple[str, ...], table_family: str) -> str:
    folded = _fold(" ".join(path))
    for measure, patterns in _MEASURE_PATTERNS:
        if any(pattern in folded for pattern in patterns):
            return measure
    if table_family == "inventory":
        return "inventory_amount"
    if table_family == "loans_and_credit_quality":
        return "loan_amount"
    return "value"


def _path_date(path: tuple[str, ...]) -> str:
    joined = " ".join(path)
    match = re.search(
        r"(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](20\d{2})(?!\d)",
        joined,
    )
    if not match:
        match = re.search(
            r"\bngay\s+(\d{1,2})\s+thang\s+(\d{1,2})\s+nam\s+(20\d{2})\b",
            _fold(joined),
        )
    if not match:
        return ""
    try:
        return date(
            int(match.group(3)),
            int(match.group(2)),
            int(match.group(1)),
        ).isoformat()
    except ValueError:
        return ""


def infer_position(
    path: tuple[str, ...],
    report_period: str = "",
) -> str:
    folded = _fold(" ".join(path))
    if any(
        value in folded
        for value in (
            "so cuoi ky",
            "cuoi ky",
            "cuoi nam",
            "ky nay",
            "current period",
        )
    ):
        return "closing"
    if any(
        value in folded
        for value in (
            "so dau ky",
            "dau ky",
            "dau nam",
            "ky truoc",
            "previous period",
        )
    ):
        return "opening"
    explicit_period = _path_date(path)
    if explicit_period and report_period:
        if explicit_period == report_period:
            return "closing"
        if explicit_period < report_period:
            return "opening"
    return ""


def infer_period(
    path: tuple[str, ...],
    report_period: str,
    position: str,
) -> str:
    from ai_knowledge.application.source_temporal import explicit_quarter_period

    explicit_period = _path_date(path)
    if explicit_period:
        return explicit_period
    folded = _fold(" ".join(path))
    # Comparative duration columns refer to the same reporting interval one
    # year earlier, not to an opening balance or the current reporting date.
    previous_year = bool(re.search(r"\b(?:nam truoc|previous year|prior year)\b", folded))
    current_year = bool(re.search(r"\b(?:nam nay|current year)\b", folded))
    if previous_year or current_year:
        if previous_year and current_year:
            return ""
        try:
            anchor = date.fromisoformat(report_period)
        except ValueError:
            return ""
        year = anchor.year - int(previous_year)
        explicit_years = {int(value) for value in re.findall(r"\b20\d{2}\b", folded)}
        if explicit_years and explicit_years != {year}:
            return ""
        quarters = {int(value) for value in re.findall(r"\b(?:quy\s*|quarter\s*|q)([1-4])\b", folded)}
        if len(quarters) > 1:
            return ""
        month = next(iter(quarters)) * 3 if quarters else anchor.month
        day = monthrange(year, month)[1] if quarters else min(anchor.day, monthrange(year, month)[1])
        return date(year, month, day).isoformat()
    stated_quarter = explicit_quarter_period(path)
    if stated_quarter:
        return stated_quarter.isoformat()
    if position == "opening" and "dau nam" in folded and report_period:
        try:
            return date.fromisoformat(report_period).replace(
                month=1,
                day=1,
            ).isoformat()
        except ValueError:
            return ""
    return report_period if position != "opening" else ""


def _is_reference_column(path: tuple[str, ...]) -> bool:
    return bool(_REFERENCE_COLUMN_RE.search(_fold(" ".join(path))))


def _typed_status(
    parsed_status: CellValueStatus,
    *,
    reference: bool,
) -> TypedValueStatus:
    if reference:
        return TypedValueStatus.REFERENCE_ONLY
    return {
        CellValueStatus.NUMERIC: TypedValueStatus.NUMERIC,
        CellValueStatus.ZERO: TypedValueStatus.ZERO_EXPLICIT,
        CellValueStatus.MISSING: TypedValueStatus.MISSING,
        CellValueStatus.TEXT: TypedValueStatus.NOT_APPLICABLE,
        CellValueStatus.REVIEW_REQUIRED: TypedValueStatus.DASH_AMBIGUOUS,
    }[parsed_status]


def _stable_id(*parts: object) -> str:
    payload = "\x1f".join(str(part) for part in parts)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _currency(unit: str) -> str:
    folded = _fold(unit)
    if "vnd" in folded or "dong" in folded:
        return "VND"
    for currency in ("USD", "EUR"):
        if currency.casefold() in unit.casefold():
            return currency
    return ""


def _column_unit(path: tuple[str, ...]) -> str:
    folded = _fold(" ".join(path))
    if "%" in " ".join(path):
        return "%"
    if "trieu" in folded and (
        "vnd" in folded or "dong" in folded
    ):
        return "Triệu VND"
    if unit_multiplier(folded) == Decimal("1000") and (
        "vnd" in folded or "dong" in folded
    ):
        return "Nghìn VND"
    if "vnd" in folded or "dong viet nam" in folded:
        return "VND"
    return ""


def infer_document_unit(contents: tuple[str, ...]) -> str:
    """Infer only an explicitly evidenced document-wide reporting unit."""
    folded = "\n".join(_fold(content) for content in contents if content)
    if not folded:
        return ""
    explicit_million = (
        "the hien bang trieu dong",
        "trinh bay bang trieu dong",
        "don vi tinh trieu dong",
        "don vi trieu dong",
    )
    explicit_vnd = (
        "the hien bang dong viet nam",
        "trinh bay bang dong viet nam",
        "don vi tinh vnd",
        "don vi vnd",
    )
    if any(phrase in folded for phrase in explicit_million):
        return "Triệu VND"
    if any(phrase in folded for phrase in explicit_vnd):
        return "VND"
    million_count = len(re.findall(r"\btrieu (?:dong|vnd)\b", folded))
    vnd_count = len(re.findall(r"\bvnd\b", folded))
    if million_count and million_count >= vnd_count:
        return "Triệu VND"
    if vnd_count or "dong viet nam" in folded:
        return "VND"
    return ""


class CanonicalFinancialTableParserV2:
    version = CANONICAL_FINANCIAL_TABLE_PARSER_VERSION

    def parse(
        self,
        table: FinancialNoteTable,
        *,
        document_version_id: str,
        ticker: str,
        report_period: str,
        report_type: str,
        consolidated: bool | None,
        document_unit: str = "",
    ) -> TypedFinancialTable:
        rows = parse_markdown_grid(table.raw_markdown)
        header_depth = infer_header_depth(rows)
        separator_index = header_depth
        supplemental_headers, data_start = _supplemental_header_rows(
            rows,
            separator_index,
        )
        data_rows = tuple(rows[data_start:])
        column_paths = build_column_paths(
            rows,
            header_depth,
            supplemental_headers,
        )
        stub_columns = _stub_column_count(data_rows, column_paths)
        row_paths = build_row_paths(data_rows, stub_columns)
        row_axis = []
        seen_rows = set()
        for row_path in row_paths:
            if row_path and row_path not in seen_rows:
                seen_rows.add(row_path)
                row_axis.append(
                    AxisMember(
                        axis_id=_stable_id(table.table_id, "row", *row_path),
                        kind=AxisKind.ROW,
                        role=AxisRole.DIMENSION,
                        path=row_path,
                        label=row_path[-1],
                        confidence=1.0,
                    )
                )

        column_axis = []
        for column_index, path in enumerate(column_paths[stub_columns:], stub_columns):
            measure = infer_measure(path, table.table_family)
            role = AxisRole.MEASURE if measure != "value" else AxisRole.LABEL
            column_axis.append(
                AxisMember(
                    axis_id=_stable_id(table.table_id, "column", column_index, *path),
                    kind=AxisKind.COLUMN,
                    role=role,
                    path=path,
                    label=path[-1] if path else "",
                    confidence=1.0,
                )
            )

        cells = []
        validation_issues = []
        path_units = {
            unit
            for path in column_paths[stub_columns:]
            if (unit := _column_unit(path))
        }
        explicit_column_unit = (
            next(iter(path_units))
            if len(path_units) == 1
            else ""
        )
        resolved_table_unit = (
            explicit_column_unit or table.unit or document_unit
        )
        resolved_unit_source = (
            "column_header"
            if explicit_column_unit
            else table.unit_source if table.unit else "document"
            if document_unit else "unknown"
        )
        currency = _currency(resolved_table_unit)
        for data_index, row in enumerate(data_rows):
            row_index = data_start + data_index
            row_path = row_paths[data_index]
            if not row_path:
                continue
            for column_index in range(stub_columns, len(row)):
                raw = row[column_index]
                path = column_paths[column_index]
                reference = _is_reference_column(path)
                cell_unit = (
                    "%"
                    if "%" in raw
                    else _column_unit(path) or resolved_table_unit
                )
                parsed = parse_financial_cell_value(raw, unit=cell_unit)
                status = _typed_status(parsed.status, reference=reference)
                cell_id = _stable_id(
                    document_version_id,
                    table.table_id,
                    row_index,
                    column_index,
                    raw,
                )
                if (
                    status in {
                        TypedValueStatus.NUMERIC,
                        TypedValueStatus.ZERO_EXPLICIT,
                    }
                    and not cell_unit
                ):
                    validation_issues.append(f"unresolved_unit:{cell_id}")
                coordinate_path = (*row_path, *path)
                position = infer_position(coordinate_path, report_period)
                period = infer_period(
                    coordinate_path,
                    report_period,
                    position,
                )
                cells.append(
                    TypedFinancialCell(
                        cell_id=cell_id,
                        row_index=row_index,
                        column_index=column_index,
                        row_path=row_path,
                        column_path=path,
                        role=CellRole.REFERENCE if reference else CellRole.DATA,
                        raw_value=raw,
                        normalized_value=parsed.normalized,
                        scaled_value=parsed.scaled_value,
                        status=status,
                        measure=infer_measure(
                            (*row_path, *path),
                            table.table_family,
                        ),
                        period=period,
                        position=position,
                        unit=cell_unit,
                        currency=_currency(cell_unit),
                        source_line=table.source_line_start + row_index,
                        confidence=1.0 if status != TypedValueStatus.DASH_AMBIGUOUS else 0.0,
                    )
                )

        if table.table_family == "loans_and_credit_quality":
            validation_issues.extend(_flat_column_total_issues(cells))
        issues = tuple(dict.fromkeys(validation_issues))
        return TypedFinancialTable(
            schema_version=TYPED_FINANCIAL_TABLE_SCHEMA_VERSION,
            parser_version=self.version,
            table_id=table.table_id,
            document_version_id=document_version_id,
            source_locator=(
                f"{document_version_id}:page:{table.page_start}:"
                f"lines:{table.source_line_start}-{table.source_line_end}"
            ),
            ticker=ticker,
            report_period=report_period,
            report_type=report_type,
            consolidated=consolidated,
            note_number=table.note_number,
            note_title=table.note_title,
            table_title=table.table_title,
            table_family=table.table_family,
            industry_profile=table.industry_profile,
            currency=currency,
            unit=resolved_table_unit,
            unit_source=resolved_unit_source,
            header_depth=header_depth,
            row_axis=tuple(row_axis),
            column_axis=tuple(column_axis),
            cells=tuple(cells),
            validation_issues=issues,
            searchable=not issues,
        )


def _flat_column_total_issues(cells: list[TypedFinancialCell]) -> tuple[str, ...]:
    """Check explicit flat loan totals, never sum a hierarchy or infer blanks.

    Subtotal trees, percentages and partially disclosed columns need a richer
    equation contract. This bounded check leaves those cases unclassified.
    """
    columns: dict[int, list[TypedFinancialCell]] = {}
    for cell in cells:
        if cell.role == CellRole.DATA:
            columns.setdefault(cell.column_index, []).append(cell)
    issues = []
    for column, items in columns.items():
        if len(items) < 3 or any(len(c.row_path) != 1 for c in items):
            continue
        items.sort(key=lambda c: c.row_index)
        totals = [c for c in items if fold_financial_text(c.row_path[-1]) in {"tong cong", "total"}]
        if len(totals) != 1 or totals[0] != items[-1]:
            continue
        if any(c.status not in {TypedValueStatus.NUMERIC, TypedValueStatus.ZERO_EXPLICIT}
               or c.normalized_value is None or c.unit == "%" for c in items):
            continue
        if len({(c.unit, c.period, c.measure) for c in items}) != 1:
            continue
        values = [Decimal(c.normalized_value) for c in items]
        # Allow presentation rounding only for scaled monetary columns.
        tolerance = Decimal(len(items)) / 2 if unit_multiplier(items[0].unit) > 1 else Decimal(0)
        if abs(sum(values[:-1]) - values[-1]) > tolerance:
            issues.append(f"column_total_mismatch:{column}")
    return tuple(issues)
