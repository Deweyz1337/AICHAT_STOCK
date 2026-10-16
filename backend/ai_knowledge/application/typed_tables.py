from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


TYPED_FINANCIAL_TABLE_SCHEMA_VERSION = "typed-financial-table/v2"
CANONICAL_FINANCIAL_TABLE_PARSER_VERSION = "canonical-financial-table-parser/v2"


class AxisKind(StrEnum):
    ROW = "row"
    COLUMN = "column"


class AxisRole(StrEnum):
    DIMENSION = "dimension"
    MEASURE = "measure"
    PERIOD = "period"
    POSITION = "position"
    SCOPE = "scope"
    LABEL = "label"


class CellRole(StrEnum):
    HEADER = "header"
    ROW_HEADER = "row_header"
    COLUMN_HEADER = "column_header"
    DATA = "data"
    REFERENCE = "reference"


class TypedValueStatus(StrEnum):
    NUMERIC = "numeric"
    ZERO_EXPLICIT = "zero_explicit"
    DASH_AMBIGUOUS = "dash_ambiguous"
    NOT_APPLICABLE = "not_applicable"
    MISSING = "missing"
    REFERENCE_ONLY = "reference_only"
    SUBTOTAL = "subtotal"
    DERIVED = "derived"


@dataclass(frozen=True)
class AxisMember:
    axis_id: str
    kind: AxisKind
    role: AxisRole
    path: tuple[str, ...]
    label: str
    confidence: float

    def as_dict(self) -> dict:
        return {
            "axis_id": self.axis_id,
            "kind": self.kind.value,
            "role": self.role.value,
            "path": list(self.path),
            "label": self.label,
            "confidence": self.confidence,
        }


@dataclass(frozen=True)
class TypedFinancialCell:
    cell_id: str
    row_index: int
    column_index: int
    row_path: tuple[str, ...]
    column_path: tuple[str, ...]
    role: CellRole
    raw_value: str
    normalized_value: str
    scaled_value: str
    status: TypedValueStatus
    measure: str
    period: str
    position: str
    unit: str
    currency: str
    source_line: int
    confidence: float

    def as_dict(self) -> dict:
        return {
            "cell_id": self.cell_id,
            "row_index": self.row_index,
            "column_index": self.column_index,
            "row_path": list(self.row_path),
            "column_path": list(self.column_path),
            "role": self.role.value,
            "raw_value": self.raw_value,
            "normalized_value": self.normalized_value,
            "scaled_value": self.scaled_value,
            "status": self.status.value,
            "measure": self.measure,
            "period": self.period,
            "position": self.position,
            "unit": self.unit,
            "currency": self.currency,
            "source_line": self.source_line,
            "confidence": self.confidence,
        }


@dataclass(frozen=True)
class TypedFinancialTable:
    schema_version: str
    parser_version: str
    table_id: str
    document_version_id: str
    source_locator: str
    ticker: str
    report_period: str
    report_type: str
    consolidated: bool | None
    note_number: str
    note_title: str
    table_title: str
    table_family: str
    industry_profile: str
    currency: str
    unit: str
    unit_source: str
    header_depth: int
    row_axis: tuple[AxisMember, ...]
    column_axis: tuple[AxisMember, ...]
    cells: tuple[TypedFinancialCell, ...]
    validation_issues: tuple[str, ...]
    searchable: bool
    # Read-time evidence for the bounded raw-statement compatibility lane.
    # This is intentionally excluded from serialized table contracts: it is
    # re-derived only from same-version, hash-verified source chunks.
    runtime_period_basis_evidence: tuple[dict, ...] = field(
        default=(), repr=False, compare=False
    )

    def __post_init__(self) -> None:
        if self.schema_version != TYPED_FINANCIAL_TABLE_SCHEMA_VERSION:
            raise ValueError("unsupported typed table schema")
        if self.header_depth < 1:
            raise ValueError("header_depth must be positive")
        if self.searchable and self.validation_issues:
            raise ValueError("searchable tables cannot contain validation issues")

    def as_dict(self) -> dict:
        return {
            "schema_version": self.schema_version,
            "parser_version": self.parser_version,
            "table_id": self.table_id,
            "document_version_id": self.document_version_id,
            "source_locator": self.source_locator,
            "ticker": self.ticker,
            "report_period": self.report_period,
            "report_type": self.report_type,
            "consolidated": self.consolidated,
            "note_number": self.note_number,
            "note_title": self.note_title,
            "table_title": self.table_title,
            "table_family": self.table_family,
            "industry_profile": self.industry_profile,
            "currency": self.currency,
            "unit": self.unit,
            "unit_source": self.unit_source,
            "header_depth": self.header_depth,
            "row_axis": [member.as_dict() for member in self.row_axis],
            "column_axis": [member.as_dict() for member in self.column_axis],
            "cells": [cell.as_dict() for cell in self.cells],
            "validation_issues": list(self.validation_issues),
            "searchable": self.searchable,
        }

    @classmethod
    def from_dict(cls, payload: dict) -> TypedFinancialTable:
        return cls(
            schema_version=str(payload["schema_version"]),
            parser_version=str(payload["parser_version"]),
            table_id=str(payload["table_id"]),
            document_version_id=str(payload["document_version_id"]),
            source_locator=str(payload["source_locator"]),
            ticker=str(payload["ticker"]),
            report_period=str(payload["report_period"]),
            report_type=str(payload["report_type"]),
            consolidated=payload.get("consolidated"),
            note_number=str(payload.get("note_number") or ""),
            note_title=str(payload.get("note_title") or ""),
            table_title=str(payload.get("table_title") or ""),
            table_family=str(payload["table_family"]),
            industry_profile=str(payload["industry_profile"]),
            currency=str(payload.get("currency") or ""),
            unit=str(payload.get("unit") or ""),
            unit_source=str(payload["unit_source"]),
            header_depth=int(payload["header_depth"]),
            row_axis=tuple(
                AxisMember(
                    axis_id=str(item["axis_id"]),
                    kind=AxisKind(item["kind"]),
                    role=AxisRole(item["role"]),
                    path=tuple(item.get("path") or ()),
                    label=str(item.get("label") or ""),
                    confidence=float(item["confidence"]),
                )
                for item in payload.get("row_axis") or ()
            ),
            column_axis=tuple(
                AxisMember(
                    axis_id=str(item["axis_id"]),
                    kind=AxisKind(item["kind"]),
                    role=AxisRole(item["role"]),
                    path=tuple(item.get("path") or ()),
                    label=str(item.get("label") or ""),
                    confidence=float(item["confidence"]),
                )
                for item in payload.get("column_axis") or ()
            ),
            cells=tuple(
                TypedFinancialCell(
                    cell_id=str(item["cell_id"]),
                    row_index=int(item["row_index"]),
                    column_index=int(item["column_index"]),
                    row_path=tuple(item.get("row_path") or ()),
                    column_path=tuple(item.get("column_path") or ()),
                    role=CellRole(item["role"]),
                    raw_value=str(item.get("raw_value") or ""),
                    normalized_value=str(item.get("normalized_value") or ""),
                    scaled_value=str(item.get("scaled_value") or ""),
                    status=TypedValueStatus(item["status"]),
                    measure=str(item.get("measure") or ""),
                    period=str(item.get("period") or ""),
                    position=str(item.get("position") or ""),
                    unit=str(item.get("unit") or ""),
                    currency=str(item.get("currency") or ""),
                    source_line=int(item["source_line"]),
                    confidence=float(item["confidence"]),
                )
                for item in payload.get("cells") or ()
            ),
            validation_issues=tuple(payload.get("validation_issues") or ()),
            searchable=bool(payload["searchable"]),
        )
