from __future__ import annotations

from ai_knowledge.application.canonical_table_parser import (
    CanonicalFinancialTableParserV2,
)
from ai_knowledge.application.note_tables import (
    FinancialNoteTable,
    classify_table_family,
)
from ai_knowledge.application.typed_tables import TypedFinancialTable
from ai_knowledge.application.typed_tables import (
    CANONICAL_FINANCIAL_TABLE_PARSER_VERSION,
    TYPED_FINANCIAL_TABLE_SCHEMA_VERSION,
)


def typed_table_from_v1_contract(
    contract: dict,
    *,
    document_version_id: str,
    ticker: str,
    report_period: str,
    report_type: str,
    consolidated: bool | None,
    document_unit: str = "",
) -> TypedFinancialTable:
    raw = str(contract.get("raw_markdown") or "")
    table_id = str(contract.get("table_id") or "")
    group_key = str(contract.get("table_group_key") or "")
    if not raw or not table_id or not group_key:
        raise ValueError("incomplete_v1_table_contract")
    profile = contract.get("reporting_profile") or {}
    inferred_family = classify_table_family(
        str(contract.get("note_title") or ""),
        str(contract.get("table_title") or ""),
    )
    source = FinancialNoteTable(
        table_id=table_id,
        group_key=group_key,
        page_start=int(contract.get("page_start") or 0),
        page_end=int(contract.get("page_end") or 0),
        table_ordinal_on_page=int(
            contract.get("table_ordinal_on_page") or 0
        ),
        note_number=str(contract.get("note_number") or ""),
        note_title=str(contract.get("note_title") or ""),
        table_title=str(contract.get("table_title") or ""),
        table_family=(
            inferred_family
            if inferred_family != "other_financial_note"
            else str(
                contract.get("table_family") or "other_financial_note"
            )
        ),
        industry_profile=str(
            profile.get("industry_family") or "unknown"
        ),
        unit=str(contract.get("unit") or ""),
        unit_source=str(contract.get("unit_source") or "unknown"),
        column_labels=tuple(contract.get("column_labels") or ()),
        row_labels=tuple(contract.get("row_labels") or ()),
        source_line_start=int(contract.get("source_line_start") or 0),
        source_line_end=int(contract.get("source_line_end") or 0),
        row_count=int(contract.get("row_count") or 0),
        column_count=int(contract.get("column_count") or 0),
        raw_markdown=raw,
        extractor_version=str(
            contract.get("extractor_version")
            or "financial-note-table-extractor/v1"
        ),
    )
    return CanonicalFinancialTableParserV2().parse(
        source,
        document_version_id=document_version_id,
        ticker=ticker,
        report_period=report_period,
        report_type=report_type,
        consolidated=consolidated,
        document_unit=document_unit,
    )


def unresolved_typed_table_from_v1_contract(
    contract: dict,
    *,
    document_version_id: str,
    ticker: str,
    report_period: str,
    report_type: str,
    consolidated: bool | None,
    reason: str,
) -> TypedFinancialTable:
    table_id = str(contract.get("table_id") or "")
    if not table_id:
        raise ValueError("missing_table_id")
    profile = contract.get("reporting_profile") or {}
    page_start = int(contract.get("page_start") or 0)
    line_start = int(contract.get("source_line_start") or 0)
    line_end = int(contract.get("source_line_end") or 0)
    return TypedFinancialTable(
        schema_version=TYPED_FINANCIAL_TABLE_SCHEMA_VERSION,
        parser_version=CANONICAL_FINANCIAL_TABLE_PARSER_VERSION,
        table_id=table_id,
        document_version_id=document_version_id,
        source_locator=(
            f"{document_version_id}:page:{page_start}:"
            f"lines:{line_start}-{line_end}"
        ),
        ticker=ticker,
        report_period=report_period,
        report_type=report_type,
        consolidated=consolidated,
        note_number=str(contract.get("note_number") or ""),
        note_title=str(contract.get("note_title") or ""),
        table_title=str(contract.get("table_title") or ""),
        table_family=str(
            contract.get("table_family") or "other_financial_note"
        ),
        industry_profile=str(
            profile.get("industry_family") or "unknown"
        ),
        currency="",
        unit=str(contract.get("unit") or ""),
        unit_source=str(contract.get("unit_source") or "unknown"),
        header_depth=1,
        row_axis=(),
        column_axis=(),
        cells=(),
        validation_issues=(f"unresolved_structure:{reason}",),
        searchable=False,
    )
