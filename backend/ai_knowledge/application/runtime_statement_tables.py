"""Ephemeral parsing for eligible legacy statement chunks without table contracts.

This is a read-time compatibility path only. It never writes parser output back
to the knowledge corpus; callers must pass chunks from the normal eligibility
query and the parser still requires an explicit statement heading, period, and
unit in the source table itself.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import replace
from datetime import date

from ai_knowledge.application.bctc_markdown import recognize_statement_families
from ai_knowledge.application.canonical_table_parser import (
    CanonicalFinancialTableParserV2,
    build_column_paths,
    infer_header_depth,
    parse_markdown_grid,
)
from ai_knowledge.application.note_tables import FinancialNoteTable
from ai_knowledge.application.typed_tables import CellRole, TypedValueStatus
from ai_knowledge.domain.financial_vocabulary import fold_financial_text


_STATEMENT_FAMILIES = frozenset({"balance_sheet", "income_statement", "cash_flow"})
_CONTRACT_METADATA_KEYS = frozenset({
    "typed_table_contract_v2",
    "table_contract",
    "table_id",
    "table_group_key",
    "table_segment_id",
})
_DESCRIPTION_HEADER_TERMS = (
    "chi tieu",
    "noi dung",
    "dien giai",
    "description",
    "item",
    "particulars",
)
_PERIOD_YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")
_EXPLICIT_UNIT_RE = re.compile(
    r"(?i)\b(?:triệu|nghìn|tỷ)\s*(?:đồng|vnd)\b|\b(?:vnd|usd|eur)\b"
)
_VI_YEAR_ENDED_RE = re.compile(
    r"\bcho nam ket thuc ngay 31 thang 12 nam (20\d{2})\b"
)
_EN_YEAR_ENDED_RE = re.compile(
    r"\bfor the year ended (?:31 december|december 31) (20\d{2})\b"
)


def _pipe_blocks(content: str):
    lines = str(content or "").splitlines()
    start = None
    for index, line in enumerate(lines):
        if "|" in line:
            if start is None:
                start = index
            continue
        if start is not None:
            yield lines, start, index
            start = None
    if start is not None:
        yield lines, start, len(lines)


def _has_supported_statement_heading(content: str, section_type: str) -> bool:
    return section_type in {
        item.family for item in recognize_statement_families(content)
    }


def _annual_basis_year(line: str) -> int | None:
    folded = fold_financial_text(line)
    match = _VI_YEAR_ENDED_RE.search(folded) or _EN_YEAR_ENDED_RE.search(folded)
    return int(match.group(1)) if match else None


def _verified_annual_period_basis(chunk, context_chunks=()) -> tuple[dict, ...]:
    """Return explicit same-source annual basis lines for one raw table.

    The report-type/year metadata only narrows the candidate. The annual basis
    itself must be stated in a hash-verified, single-page chunk from the same
    exact source version and PDF hash.
    """

    version = getattr(chunk, "version", None)
    document = getattr(version, "document", None)
    version_id = str(getattr(version, "version_id", "") or "")
    source_sha = str(getattr(version, "source_sha256", "") or "").lower()
    report_type = str(getattr(document, "report_type", "") or "").strip().lower()
    period = getattr(document, "period_end", None)
    try:
        period = period if isinstance(period, date) else date.fromisoformat(str(period))
    except (TypeError, ValueError):
        return ()
    if (
        not version_id
        or not re.fullmatch(r"[0-9a-f]{64}", source_sha)
        or report_type != "annual_audited_financial_statement"
        or (period.month, period.day) != (12, 31)
    ):
        return ()

    evidence = []
    seen = set()
    for context in context_chunks:
        if not bool(getattr(context, "searchable", False)):
            continue
        context_version = getattr(context, "version", None)
        context_version_id = str(getattr(context_version, "version_id", "") or "")
        context_source_sha = str(
            getattr(context_version, "source_sha256", "") or ""
        ).lower()
        if context_version_id != version_id or context_source_sha != source_sha:
            continue
        page = getattr(context, "page_start", None)
        page_end = getattr(context, "page_end", None)
        try:
            page = int(page)
            if page_end is not None and int(page_end) != page:
                continue
        except (TypeError, ValueError):
            continue
        # The explicit statement basis is expected in the bounded report
        # front matter, not in an unrelated later note or table.
        if not 1 <= page <= 8:
            continue
        content = str(getattr(context, "content", "") or "")
        content_sha = str(getattr(context, "content_sha256", "") or "").lower()
        if (
            not re.fullmatch(r"[0-9a-f]{64}", content_sha)
            or hashlib.sha256(content.encode("utf-8")).hexdigest() != content_sha
        ):
            continue
        context_chunk_id = str(getattr(context, "chunk_id", "") or "")
        if not context_chunk_id:
            continue
        for line_number, raw_line in enumerate(content.splitlines(), start=1):
            if _annual_basis_year(raw_line) != period.year:
                continue
            identity = (context_chunk_id, line_number, content_sha)
            if identity in seen:
                continue
            seen.add(identity)
            evidence_id = hashlib.sha256(
                (
                    f"annual-period-basis:{version_id}:{context_chunk_id}:"
                    f"{line_number}:{content_sha}"
                ).encode("utf-8")
            ).hexdigest()
            evidence.append(
                {
                    "evidence_id": evidence_id,
                    "basis_kind": "explicit_year_ended_annual_period",
                    "document_version_id": version_id,
                    "source_sha256": source_sha,
                    "source_uri": str(
                        getattr(context_version, "source_uri", "") or ""
                    ),
                    "chunk_id": context_chunk_id,
                    "content_sha256": content_sha,
                    "page": page,
                    "line_start": line_number,
                    "line_end": line_number,
                    "line_number_basis": "chunk_content_1based",
                    "excerpt": raw_line.strip(),
                    "period": period.isoformat(),
                    "basis_year": period.year,
                    "report_type": report_type,
                }
            )
    return tuple(evidence)


def _candidate_table(chunk, block_index: int, lines: list[str], start: int, end: int):
    raw_markdown = "\n".join(lines[start:end]).strip()
    if not raw_markdown:
        return None
    try:
        rows = parse_markdown_grid(raw_markdown)
        header_depth = infer_header_depth(rows)
    except ValueError:
        return None
    if header_depth < 1 or len(rows) <= header_depth + 1:
        return None

    header_rows = rows[:header_depth]
    folded_headers = fold_financial_text(
        " ".join(" ".join(row) for row in header_rows)
    )
    if not any(term in folded_headers for term in _DESCRIPTION_HEADER_TERMS):
        return None
    column_paths = build_column_paths(rows, header_depth)
    period_columns = tuple(
        path for path in column_paths
        if _PERIOD_YEAR_RE.search(" ".join(path))
    )
    # Do not borrow a document-level unit: every period column must publish its
    # own unit in the table header for this raw, uncontracted parsing path.
    if not period_columns or any(
        not _EXPLICIT_UNIT_RE.search(" ".join(path))
        for path in period_columns
    ):
        return None

    chunk_metadata = dict(getattr(chunk, "metadata", None) or {})
    page = getattr(chunk, "page_start", None)
    if page is None:
        page = chunk_metadata.get("page")
    try:
        page = int(page)
    except (TypeError, ValueError):
        return None
    if page < 1:
        return None
    page_end = getattr(chunk, "page_end", None)
    if page_end is not None:
        try:
            if int(page_end) != page:
                return None
        except (TypeError, ValueError):
            return None

    version = getattr(chunk, "version", None)
    document = getattr(version, "document", None)
    version_id = str(getattr(version, "version_id", "") or "")
    ticker = str(getattr(document, "ticker", "") or "").strip().upper()
    report_period = getattr(document, "period_end", None)
    if not version_id or not ticker or report_period is None:
        return None
    try:
        report_period_date = (
            report_period if isinstance(report_period, date)
            else date.fromisoformat(str(report_period))
        )
    except (TypeError, ValueError):
        return None
    header_years = {
        int(year)
        for path in period_columns
        for year in _PERIOD_YEAR_RE.findall(" ".join(path))
    }
    if not header_years or max(header_years) != report_period_date.year:
        return None
    report_period = report_period_date.isoformat()

    content = str(getattr(chunk, "content", "") or "")
    expected_content_hash = str(getattr(chunk, "content_sha256", "") or "")
    if not expected_content_hash or hashlib.sha256(
        content.encode("utf-8")
    ).hexdigest() != expected_content_hash:
        return None

    source_heading = next(
        (
            line.strip().lstrip("# ").strip()
            for line in reversed(lines[:start])
            if line.strip().startswith("#")
        ),
        "",
    )
    chunk_id = str(getattr(chunk, "chunk_id", "") or "")
    if not chunk_id:
        return None
    table_id = "runtime-statement:" + hashlib.sha256(
        f"{version_id}:{chunk_id}:{start + 1}:{end}".encode("utf-8")
    ).hexdigest()
    source_start = start + 1
    source_end = end
    table = FinancialNoteTable(
        table_id=table_id,
        group_key=table_id,
        page_start=page,
        page_end=page,
        table_ordinal_on_page=block_index,
        note_number="",
        note_title=source_heading,
        table_title=source_heading,
        table_family=str(getattr(chunk, "section_type", "")),
        industry_profile="unknown",
        unit="",
        unit_source="unknown",
        column_labels=tuple(cell for row in header_rows for cell in row if cell),
        row_labels=(),
        source_line_start=source_start,
        source_line_end=source_end,
        row_count=len(rows),
        column_count=len(rows[0]),
        raw_markdown=raw_markdown,
        extractor_version="runtime-raw-statement/v1",
    )
    parsed = CanonicalFinancialTableParserV2().parse(
        table,
        document_version_id=version_id,
        ticker=ticker,
        report_period=report_period,
        report_type=str(getattr(document, "report_type", "") or ""),
        consolidated=getattr(document, "consolidated", None),
        document_unit="",
    )
    if not parsed.searchable or not parsed.unit or not parsed.currency:
        return None
    data_cells = tuple(
        cell for cell in parsed.cells
        if cell.role == CellRole.DATA
        and cell.status in {TypedValueStatus.NUMERIC, TypedValueStatus.ZERO_EXPLICIT}
    )
    if not data_cells or not any(cell.period for cell in data_cells):
        return None
    if any(
        date.fromisoformat(cell.period) > report_period_date
        for cell in data_cells if cell.period
    ):
        return None
    return parsed


def parse_eligible_raw_statement_chunk(chunk, *, annual_basis_chunks=()):
    """Return ephemeral canonical tables for a page-level statement chunk.

    Eligibility (tenant, corpus, publication lifecycle, acceptance, ticker,
    requested period, and source cutoff) is enforced by the repository query
    before this helper is called. Chunks carrying any existing table contract
    are intentionally excluded, even if that contract is malformed or rejected.
    """

    if not bool(getattr(chunk, "searchable", False)):
        return ()
    section_type = str(getattr(chunk, "section_type", "") or "")
    if section_type not in _STATEMENT_FAMILIES:
        return ()
    metadata = dict(getattr(chunk, "metadata", None) or {})
    if _CONTRACT_METADATA_KEYS.intersection(metadata):
        return ()
    content = str(getattr(chunk, "content", "") or "")
    if not _has_supported_statement_heading(content, section_type):
        return ()
    tables = []
    for block_index, (lines, start, end) in enumerate(_pipe_blocks(content)):
        table = _candidate_table(chunk, block_index, lines, start, end)
        if table is not None:
            tables.append(table)
    annual_basis = _verified_annual_period_basis(chunk, annual_basis_chunks)
    if annual_basis:
        tables = [
            replace(table, runtime_period_basis_evidence=annual_basis)
            for table in tables
        ]
    return tuple(tables)
