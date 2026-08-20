from __future__ import annotations

import json
import re
import sys
import unicodedata
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher
from pathlib import Path


BACKEND_ROOT = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from ai_knowledge.application.cell_evidence import (  # noqa: E402
    parse_financial_cell_value,
)


ALLOWED_STATES = {
    "full",
    "conditional",
    "partial",
    "clarify",
    "insufficient",
    "review_required",
}
ALLOWED_COHORTS = {"new_ticker", "existing_ticker_new_target"}
ALLOWED_SCHEMAS = {
    "vn100-typed-table-qa-fresh50/v1",
    "vn100-typed-table-qa-postfix/v1",
    "vn100-typed-table-qa-fresh60/v1",
    "vn100-typed-table-qa-sealed60x/v1",
    "vn100-typed-table-qa-sealed60y/v1",
}
FRESH60_SCHEMA = "vn100-typed-table-qa-fresh60/v1"
SEALED60X_SCHEMA = "vn100-typed-table-qa-sealed60x/v1"
SEALED60Y_SCHEMA = "vn100-typed-table-qa-sealed60y/v1"
STRICT_SOURCE_SCHEMAS = {
    FRESH60_SCHEMA,
    SEALED60X_SCHEMA,
    SEALED60Y_SCHEMA,
}
SEALED60X_SECTORS = {
    "industrial_construction",
    "consumer_retail",
    "materials_energy_utilities",
    "insurance",
    "technology_transport_services",
    "cross_sector_safety",
}
SEALED60X_OPERATION_COUNTS = {
    "point_lookup": 22,
    "matrix_lookup": 14,
    "comparison": 10,
    "aggregation": 7,
    "table_summary": 7,
}


@dataclass(frozen=True)
class ExpectedSourceCell:
    document_version_id: str
    table_id: str
    cell_id: str
    table_title: str
    row_path: tuple[str, ...]
    column_path: tuple[str, ...]
    period: str
    position: str
    raw_value: str
    normalized_value: str
    unit: str
    source_locator: str
    source_lines: tuple[int, ...]
    source_unit: str = ""


@dataclass(frozen=True)
class ExpectedDerivedValue:
    operator: str
    normalized_value: str
    unit: str
    source_cell_ids: tuple[str, ...]


@dataclass(frozen=True)
class E2ECase:
    case_id: str
    cohort: str
    ticker: str
    sector: str
    table_archetype: str
    difficulty: str
    question: str
    expected_state: str
    expected_operation: str
    answerable: bool
    source_review: dict[str, object]
    catalog_schema: str = ""
    expected_cells: tuple[ExpectedSourceCell, ...] = ()
    accepted_material_coordinates: tuple[ExpectedSourceCell, ...] = ()
    expected_derived: ExpectedDerivedValue | None = None
    expected_degradation: str = ""


def load_case_catalog(path: Path | str) -> tuple[E2ECase, ...]:
    payload = json.loads(Path(path).read_text("utf-8-sig"))
    schema = str(payload.get("schema") or "")
    if schema not in ALLOWED_SCHEMAS:
        raise ValueError("unsupported R2 E2E catalog schema")
    rows = payload.get("cases")
    if not isinstance(rows, list):
        raise ValueError("fresh50 catalog cases must be a list")
    cases: list[E2ECase] = []
    for row in rows:
        expected = dict(row.get("expected") or {})
        source_review = dict(row.get("source_review") or {})
        expected_derived = source_review.get("expected_derived")
        cases.append(
            E2ECase(
            case_id=str(row.get("case_id") or ""),
            cohort=str(row.get("cohort") or ""),
            ticker=str(row.get("ticker") or "").upper(),
            sector=str(row.get("sector") or ""),
            table_archetype=str(row.get("table_archetype") or ""),
            difficulty=str(row.get("difficulty") or ""),
            question=str(row.get("question") or "").strip(),
            expected_state=str(expected.get("state") or ""),
            expected_operation=str(
                expected.get("operation") or ""
            ),
            answerable=bool(expected.get("answerable", False)),
            source_review=source_review,
            catalog_schema=schema,
            expected_cells=tuple(
                _source_cell(value)
                for value in source_review.get("expected_cells") or ()
            ),
            accepted_material_coordinates=tuple(
                _source_cell(value)
                for value in (
                    source_review.get("accepted_material_coordinates") or ()
                )
            ),
            expected_derived=(
                _derived_value(expected_derived)
                if isinstance(expected_derived, dict)
                and bool(expected_derived)
                else None
            ),
            expected_degradation=str(expected.get("degradation") or ""),
            )
        )
    return tuple(cases)


def validate_case_catalog(
    cases: tuple[E2ECase, ...],
    baseline_questions: tuple[str, ...],
    *,
    baseline_cases: tuple[E2ECase, ...] = (),
) -> tuple[str, ...]:
    failures: list[str] = []
    seen_ids: set[str] = set()
    seen_questions: set[str] = set()
    seen_question_rows: list[str] = []
    baseline = tuple(_normalize(question) for question in baseline_questions)
    baseline_targets = {
        target
        for baseline_case in baseline_cases
        for target in _material_targets(baseline_case)
    }
    for case in cases:
        if case.case_id in seen_ids:
            failures.append(f"duplicate_case_id:{case.case_id}")
        seen_ids.add(case.case_id)
        normalized = _normalize(case.question)
        if normalized in seen_questions:
            failures.append(f"duplicate_normalized_question:{case.case_id}")
        elif (
            case.catalog_schema in STRICT_SOURCE_SCHEMAS
            and any(
                SequenceMatcher(None, normalized, prior).ratio() >= 0.92
                for prior in seen_question_rows
            )
        ):
            failures.append(f"internal_question_overlap:{case.case_id}")
        seen_questions.add(normalized)
        seen_question_rows.append(normalized)
        similarity_limit = (
            0.92
            if case.catalog_schema in STRICT_SOURCE_SCHEMAS
            else 0.97
        )
        if any(
            normalized == question
            or SequenceMatcher(None, normalized, question).ratio()
            >= similarity_limit
            for question in baseline
        ):
            failures.append(f"baseline_question_overlap:{case.case_id}")
        if (
            case.catalog_schema in STRICT_SOURCE_SCHEMAS
            and baseline_targets.intersection(_material_targets(case))
        ):
            failures.append(
                f"baseline_material_target_overlap:{case.case_id}"
            )
        if case.expected_state not in ALLOWED_STATES:
            failures.append(
                f"invalid_state:{case.case_id}:{case.expected_state}"
            )
        if case.cohort not in ALLOWED_COHORTS:
            failures.append(f"invalid_cohort:{case.case_id}:{case.cohort}")
        review = case.source_review
        if not review.get("document_version_id"):
            failures.append(f"missing_document_version:{case.case_id}")
        if not review.get("table_semantics"):
            failures.append(f"missing_table_semantics:{case.case_id}")
        if case.answerable:
            if not review.get("row_semantics"):
                failures.append(f"missing_row_semantics:{case.case_id}")
            if not review.get("column_semantics"):
                failures.append(f"missing_column_semantics:{case.case_id}")
        elif not review.get("unanswerable_reason"):
            failures.append(f"missing_unanswerable_reason:{case.case_id}")
        if case.catalog_schema in STRICT_SOURCE_SCHEMAS:
            failures.extend(_validate_fresh60_source_contract(case))

    if len(cases) == 50:
        expected_ids = [
            f"fresh50-{index:02d}" for index in range(1, 51)
        ]
        if [case.case_id for case in cases] != expected_ids:
            failures.append("invalid_case_id_sequence")
        new_tickers = {
            case.ticker for case in cases if case.cohort == "new_ticker"
        }
        existing_count = sum(
            case.cohort == "existing_ticker_new_target" for case in cases
        )
        if len(new_tickers) != 30:
            failures.append(f"invalid_new_ticker_count:{len(new_tickers)}")
        if existing_count != 20:
            failures.append(
                f"invalid_existing_ticker_count:{existing_count}"
            )
        answerable_count = sum(case.answerable for case in cases)
        if answerable_count < 35:
            failures.append(
                f"insufficient_answerable_cases:{answerable_count}"
            )
        safety_count = sum(
            case.expected_state
            in {"clarify", "review_required", "insufficient"}
            for case in cases
        )
        if safety_count < 10:
            failures.append(f"insufficient_safety_cases:{safety_count}")
    if cases and all(
        case.catalog_schema in {SEALED60X_SCHEMA, SEALED60Y_SCHEMA}
        for case in cases
    ):
        prefix = (
            "sealed60y"
            if cases[0].catalog_schema == SEALED60Y_SCHEMA
            else "sealed60x"
        )
        failures.extend(
            _validate_sealed60x_quotas(cases, case_prefix=prefix)
        )
    return tuple(failures)


def _validate_sealed60x_quotas(
    cases: tuple[E2ECase, ...],
    *,
    case_prefix: str = "sealed60x",
) -> list[str]:
    failures: list[str] = []
    expected_ids = [
        f"{case_prefix}-{index:02d}" for index in range(1, 61)
    ]
    if [case.case_id for case in cases] != expected_ids:
        failures.append("invalid_sealed60x_case_id_sequence")
    answerable_count = sum(case.answerable for case in cases)
    if answerable_count != 48:
        failures.append(
            f"invalid_sealed60x_answerable_count:{answerable_count}"
        )
    sector_counts = Counter(case.sector for case in cases)
    for sector in sorted(SEALED60X_SECTORS):
        actual = sector_counts.get(sector, 0)
        if actual != 10:
            failures.append(
                f"invalid_sealed60x_sector_count:{sector}:{actual}"
            )
    unexpected_sectors = set(sector_counts) - SEALED60X_SECTORS
    for sector in sorted(unexpected_sectors):
        failures.append(
            "invalid_sealed60x_sector:"
            f"{sector}:{sector_counts[sector]}"
        )
    operation_counts = Counter(
        case.expected_operation for case in cases
    )
    for operation, expected in SEALED60X_OPERATION_COUNTS.items():
        actual = operation_counts.get(operation, 0)
        if actual != expected:
            failures.append(
                "invalid_sealed60x_operation_count:"
                f"{operation}:{actual}"
            )
    unexpected_operations = (
        set(operation_counts) - set(SEALED60X_OPERATION_COUNTS)
    )
    for operation in sorted(unexpected_operations):
        failures.append(
            "invalid_sealed60x_operation:"
            f"{operation}:{operation_counts[operation]}"
        )
    easy_count = sum(case.difficulty == "easy" for case in cases)
    if easy_count > 12:
        failures.append(
            f"invalid_sealed60x_easy_count:{easy_count}"
        )
    return failures


def _source_cell(value: object) -> ExpectedSourceCell:
    row = dict(value) if isinstance(value, dict) else {}
    raw_lines = row.get("source_lines")
    if raw_lines is None and row.get("source_line") is not None:
        raw_lines = [row.get("source_line")]
    return ExpectedSourceCell(
        document_version_id=str(row.get("document_version_id") or ""),
        table_id=str(row.get("table_id") or ""),
        cell_id=str(row.get("cell_id") or ""),
        table_title=str(row.get("table_title") or ""),
        row_path=tuple(str(item) for item in row.get("row_path") or ()),
        column_path=tuple(
            str(item) for item in row.get("column_path") or ()
        ),
        period=str(row.get("period") or ""),
        position=str(row.get("position") or ""),
        raw_value=str(row.get("raw_value") or ""),
        normalized_value=str(row.get("normalized_value") or ""),
        unit=str(row.get("unit") or ""),
        source_locator=str(row.get("source_locator") or ""),
        source_lines=tuple(
            int(item)
            for item in raw_lines or ()
            if str(item).lstrip("-").isdigit()
        ),
        source_unit=str(row.get("source_unit") or ""),
    )


def _derived_value(value: dict[str, object]) -> ExpectedDerivedValue:
    return ExpectedDerivedValue(
        operator=str(value.get("operator") or ""),
        normalized_value=str(value.get("normalized_value") or ""),
        unit=str(value.get("unit") or ""),
        source_cell_ids=tuple(
            str(item) for item in value.get("source_cell_ids") or ()
        ),
    )


def _validate_fresh60_source_contract(case: E2ECase) -> list[str]:
    failures: list[str] = []
    if case.answerable and not case.expected_cells:
        failures.append(f"missing_expected_cells:{case.case_id}")
    if not case.answerable and not case.expected_degradation:
        failures.append(f"missing_expected_degradation:{case.case_id}")
    if not case.answerable:
        safety_coordinates = case.source_review.get(
            "safety_coordinates"
        ) or ()
        if not safety_coordinates:
            failures.append(f"missing_safety_coordinates:{case.case_id}")
        for index, raw_coordinate in enumerate(safety_coordinates):
            coordinate = (
                dict(raw_coordinate)
                if isinstance(raw_coordinate, dict)
                else {}
            )
            required = (
                "document_version_id",
                "table_id",
                "cell_id",
                "table_title",
                "row_path",
                "column_path",
                "raw_value",
                "status",
                "unit",
                "source_locator",
                "source_lines",
            )
            for field in required:
                if not coordinate.get(field):
                    failures.append(
                        "missing_safety_coordinate_"
                        f"{field}:{case.case_id}:{index}"
                    )
    for index, cell in enumerate(case.expected_cells):
        required = {
            "document_version_id": cell.document_version_id,
            "table_id": cell.table_id,
            "cell_id": cell.cell_id,
            "table_title": cell.table_title,
            "row_path": cell.row_path,
            "column_path": cell.column_path,
            "raw_value": cell.raw_value,
            "normalized_value": cell.normalized_value,
            "unit": cell.unit,
            "source_locator": cell.source_locator,
            "source_lines": cell.source_lines,
        }
        for field, value in required.items():
            if not value:
                failures.append(
                    f"missing_expected_cell_{field}:{case.case_id}:{index}"
                )
        try:
            Decimal(cell.normalized_value)
        except (InvalidOperation, ValueError):
            failures.append(
                "invalid_expected_cell_normalized_value:"
                f"{case.case_id}:{index}"
            )
        else:
            if case.catalog_schema in {
                SEALED60X_SCHEMA,
                SEALED60Y_SCHEMA,
            }:
                parsed = parse_financial_cell_value(
                    cell.raw_value,
                    unit=cell.source_unit or cell.unit,
                )
                parsed_value = parsed.scaled_value or parsed.normalized
                try:
                    value_matches = (
                        bool(parsed_value)
                        and Decimal(parsed_value)
                        == Decimal(cell.normalized_value)
                    )
                except (InvalidOperation, ValueError):
                    value_matches = False
                if not value_matches:
                    failures.append(
                        "expected_cell_value_mismatch:"
                        f"{case.case_id}:{index}"
                    )
        if any(line <= 0 for line in cell.source_lines):
            failures.append(
                f"invalid_expected_cell_source_lines:{case.case_id}:{index}"
            )
    if (
        case.answerable
        and case.expected_operation in {"comparison", "aggregation"}
    ):
        if case.expected_derived is None:
            failures.append(f"missing_expected_derived:{case.case_id}")
        else:
            expected_ids = {cell.cell_id for cell in case.expected_cells}
            if set(case.expected_derived.source_cell_ids) != expected_ids:
                failures.append(
                    f"derived_source_cells_mismatch:{case.case_id}"
                )
            try:
                Decimal(case.expected_derived.normalized_value)
            except (InvalidOperation, ValueError):
                failures.append(
                    f"invalid_expected_derived_value:{case.case_id}"
                )
            if not case.expected_derived.operator:
                failures.append(
                    f"missing_expected_derived_operator:{case.case_id}"
                )
            if not case.expected_derived.unit:
                failures.append(
                    f"missing_expected_derived_unit:{case.case_id}"
                )
            source_values: dict[str, Decimal] = {}
            for cell in case.expected_cells:
                try:
                    source_values[cell.cell_id] = Decimal(
                        cell.normalized_value
                    )
                except (InvalidOperation, ValueError):
                    continue
            ordered_values = [
                source_values.get(cell_id)
                for cell_id in case.expected_derived.source_cell_ids
            ]
            recomputed: Decimal | None = None
            if all(value is not None for value in ordered_values):
                values = [
                    value
                    for value in ordered_values
                    if value is not None
                ]
                if case.expected_derived.operator == "difference":
                    if len(values) == 2:
                        recomputed = values[1] - values[0]
                elif case.expected_derived.operator == "sum":
                    recomputed = sum(values, Decimal("0"))
            try:
                derived_matches = (
                    recomputed is not None
                    and recomputed
                    == Decimal(case.expected_derived.normalized_value)
                )
            except (InvalidOperation, ValueError):
                derived_matches = False
            if not derived_matches:
                failures.append(
                    f"expected_derived_value_mismatch:{case.case_id}"
                )
    return failures


def _material_targets(case: E2ECase) -> set[tuple[object, ...]]:
    if case.expected_cells:
        return {
            (
                cell.document_version_id,
                cell.table_id,
                tuple(_normalize(value) for value in cell.row_path),
                tuple(_normalize(value) for value in cell.column_path),
                case.expected_operation,
            )
            for cell in case.expected_cells
        }
    review = case.source_review
    document_version_id = str(
        review.get("document_version_id") or ""
    )
    table_id = str(review.get("table_id") or "")
    row_path = tuple(
        _normalize(str(value))
        for value in review.get("row_semantics") or ()
    )
    column_path = tuple(
        _normalize(str(value))
        for value in review.get("column_semantics") or ()
    )
    if not document_version_id or not table_id or not row_path:
        return set()
    return {
        (
            document_version_id,
            table_id,
            row_path,
            column_path,
            case.expected_operation,
        )
    }


def _normalize(value: str) -> str:
    translated = value.translate({0x0110: "D", 0x0111: "d"})
    folded = "".join(
        character
        for character in unicodedata.normalize("NFD", translated).casefold()
        if unicodedata.category(character) != "Mn"
    )
    return re.sub(r"[^a-z0-9]+", " ", folded).strip()
