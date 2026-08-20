from __future__ import annotations

import re
import unicodedata
from dataclasses import asdict, dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable

from r2_chat_e2e_case_catalog import E2ECase, ExpectedSourceCell


PUBLISHED_STATES = {"full", "conditional", "partial"}


@dataclass(frozen=True)
class ObservedSourceCell:
    document_version_id: str
    table_id: str
    cell_id: str
    table_title: str
    row_path: tuple[str, ...]
    column_path: tuple[str, ...]
    period: str
    position: str
    value: str
    unit: str

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class StrictSourceGateResult:
    passed: bool
    failure_reasons: tuple[str, ...]
    observed_cells: tuple[ObservedSourceCell, ...]
    observed_derived: tuple[dict[str, object], ...]

    def as_dict(self) -> dict[str, object]:
        return {
            "passed": self.passed,
            "failure_reasons": list(self.failure_reasons),
            "observed_cells": [
                cell.as_dict() for cell in self.observed_cells
            ],
            "observed_derived": list(self.observed_derived),
        }


def evaluate_strict_source_gate(
    case: E2ECase,
    *,
    claims: Iterable[dict[str, Any]],
    evidence: Iterable[dict[str, Any]],
    answer_state: str,
    degradation: str,
    observed_operation: str,
) -> StrictSourceGateResult:
    claim_rows = tuple(row for row in claims if isinstance(row, dict))
    evidence_rows = tuple(row for row in evidence if isinstance(row, dict))
    observed_cells = _observed_cells(claim_rows, evidence_rows)
    derived = tuple(
        row for row in claim_rows if row.get("claim_type") == "derived"
    )
    failures: list[str] = []

    if answer_state != case.expected_state:
        _add(failures, "wrong_answer_state")

    if not case.answerable:
        if claim_rows:
            _add(failures, "safety_state_published_claim")
        if degradation != case.expected_degradation:
            _add(failures, "wrong_degradation")
        return StrictSourceGateResult(
            passed=not failures,
            failure_reasons=tuple(failures),
            observed_cells=observed_cells,
            observed_derived=derived,
        )

    if answer_state not in PUBLISHED_STATES:
        _add(failures, "answer_not_published")
    if observed_operation != case.expected_operation:
        _add(failures, "wrong_operator")
    _compare_source_cells(case, observed_cells, failures)
    _compare_derived(case, derived, failures)
    return StrictSourceGateResult(
        passed=not failures,
        failure_reasons=tuple(failures),
        observed_cells=observed_cells,
        observed_derived=derived,
    )


def _observed_cells(
    claims: tuple[dict[str, Any], ...],
    evidence: tuple[dict[str, Any], ...],
) -> tuple[ObservedSourceCell, ...]:
    metadata_by_cell: dict[str, dict[str, Any]] = {}
    for row in evidence:
        metadata = row.get("metadata")
        if not isinstance(metadata, dict):
            continue
        cell_id = str(metadata.get("cell_id") or "")
        if cell_id:
            metadata_by_cell[cell_id] = metadata

    observed: dict[str, ObservedSourceCell] = {}
    for claim in claims:
        if claim.get("claim_type") == "derived":
            continue
        for raw_cell_id in claim.get("source_cell_ids") or ():
            cell_id = str(raw_cell_id)
            metadata = metadata_by_cell.get(cell_id, {})
            observed[cell_id] = ObservedSourceCell(
                document_version_id=str(
                    metadata.get("document_version_id") or ""
                ),
                table_id=str(metadata.get("table_id") or ""),
                cell_id=cell_id,
                table_title=str(metadata.get("table_title") or ""),
                row_path=tuple(
                    str(item) for item in metadata.get("row_path") or ()
                ),
                column_path=tuple(
                    str(item)
                    for item in metadata.get("column_path") or ()
                ),
                period=str(
                    metadata.get("period") or claim.get("period") or ""
                ),
                position=str(metadata.get("position") or ""),
                value=str(claim.get("value") or ""),
                unit=str(claim.get("unit") or ""),
            )
    return tuple(observed.values())


def _compare_source_cells(
    case: E2ECase,
    observed: tuple[ObservedSourceCell, ...],
    failures: list[str],
) -> None:
    expected = case.expected_cells
    if len(observed) != len(expected):
        _add(failures, "wrong_source_set")
    remaining = list(observed)
    for expected_cell in expected:
        allowed = (expected_cell,) + tuple(
            cell
            for cell in case.accepted_material_coordinates
            if _same_material_value(cell, expected_cell)
        )
        exact = next(
            (
                cell
                for cell in remaining
                if any(_exact_match(option, cell) for option in allowed)
            ),
            None,
        )
        if exact is not None:
            remaining.remove(exact)
            continue
        if not remaining:
            continue
        candidate = max(
            remaining,
            key=lambda cell: _dimension_match_score(expected_cell, cell),
        )
        remaining.remove(candidate)
        _append_dimension_failures(expected_cell, candidate, failures)


def _compare_derived(
    case: E2ECase,
    derived: tuple[dict[str, Any], ...],
    failures: list[str],
) -> None:
    expected = case.expected_derived
    if expected is None:
        if derived:
            _add(failures, "unexpected_derived_value")
        return
    if len(derived) != 1:
        _add(failures, "wrong_derived_count")
        if not derived:
            return
    observed = derived[0]
    observed_source_ids = {
        str(value) for value in observed.get("source_cell_ids") or ()
    }
    allowed_groups = []
    for expected_cell in case.expected_cells:
        allowed_groups.append(
            {
                expected_cell.cell_id,
                *(
                    alternative.cell_id
                    for alternative in case.accepted_material_coordinates
                    if _same_material_value(
                        alternative,
                        expected_cell,
                    )
                    and _path(alternative.row_path)
                    == _path(expected_cell.row_path)
                    and _path(alternative.column_path)
                    == _path(expected_cell.column_path)
                ),
            }
        )
    valid_source_set = (
        len(observed_source_ids) == len(allowed_groups)
        and all(
            observed_source_ids.intersection(group)
            for group in allowed_groups
        )
    )
    if not valid_source_set:
        _add(failures, "wrong_derived_source_set")
    if not _decimal_equal(
        str(observed.get("value") or ""),
        expected.normalized_value,
    ):
        _add(failures, "wrong_derived_value")
    if str(observed.get("unit") or "") != expected.unit:
        _add(failures, "wrong_derived_unit")


def _same_material_value(
    left: ExpectedSourceCell,
    right: ExpectedSourceCell,
) -> bool:
    return (
        _decimal_equal(left.normalized_value, right.normalized_value)
        and left.unit == right.unit
        and left.period == right.period
    )


def _exact_match(
    expected: ExpectedSourceCell,
    observed: ObservedSourceCell,
) -> bool:
    return (
        expected.document_version_id == observed.document_version_id
        and expected.table_id == observed.table_id
        and expected.cell_id == observed.cell_id
        and _text(expected.table_title) == _text(observed.table_title)
        and _path(expected.row_path) == _path(observed.row_path)
        and _path(expected.column_path) == _path(observed.column_path)
        and expected.period == observed.period
        and (
            not expected.position
            or expected.position == observed.position
        )
        and _decimal_equal(expected.normalized_value, observed.value)
        and expected.unit == observed.unit
    )


def _append_dimension_failures(
    expected: ExpectedSourceCell,
    observed: ObservedSourceCell,
    failures: list[str],
) -> None:
    if expected.document_version_id != observed.document_version_id:
        _add(failures, "wrong_document")
    if (
        expected.table_id != observed.table_id
        or _text(expected.table_title) != _text(observed.table_title)
    ):
        _add(failures, "wrong_table")
    if _path(expected.row_path) != _path(observed.row_path):
        _add(failures, "wrong_row")
    if _path(expected.column_path) != _path(observed.column_path):
        _add(failures, "wrong_column")
    if expected.period != observed.period:
        _add(failures, "wrong_period")
    if expected.position and expected.position != observed.position:
        _add(failures, "wrong_position")
    if not _decimal_equal(expected.normalized_value, observed.value):
        _add(failures, "wrong_value")
    if expected.unit != observed.unit:
        _add(failures, "wrong_unit")


def _dimension_match_score(
    expected: ExpectedSourceCell,
    observed: ObservedSourceCell,
) -> int:
    return sum(
        (
            expected.document_version_id == observed.document_version_id,
            expected.table_id == observed.table_id,
            _path(expected.row_path) == _path(observed.row_path),
            _path(expected.column_path) == _path(observed.column_path),
            expected.period == observed.period,
            _decimal_equal(expected.normalized_value, observed.value),
            expected.unit == observed.unit,
        )
    )


def _decimal_equal(left: str, right: str) -> bool:
    try:
        return Decimal(left) == Decimal(right)
    except (InvalidOperation, ValueError):
        return False


def _path(values: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(_text(value) for value in values)


def _text(value: str) -> str:
    translated = value.translate({0x0110: "D", 0x0111: "d"})
    folded = "".join(
        character
        for character in unicodedata.normalize(
            "NFD",
            translated,
        ).casefold()
        if unicodedata.category(character) != "Mn"
    )
    return re.sub(r"\s+", " ", folded).strip()


def _add(failures: list[str], reason: str) -> None:
    if reason not in failures:
        failures.append(reason)
