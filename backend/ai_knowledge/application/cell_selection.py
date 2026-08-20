from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from enum import StrEnum

from ai_knowledge.application.cell_evidence import FinancialTableCellEvidence
from ai_knowledge.application.note_query_planner import (
    FinancialNoteQueryPlan,
    NoteQueryIntent,
    canonicalize_financial_language,
)


CELL_SELECTOR_VERSION = "financial-note-cell-selector/v1"
_YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")
_DATE_RE = re.compile(
    r"\b(?P<day>\d{1,2})[./-](?P<month>\d{1,2})[./-](?P<year>\d{4})\b"
)


class CellSelectionStatus(StrEnum):
    READY = "ready"
    CLARIFICATION_REQUIRED = "clarification_required"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    REVIEW_REQUIRED = "review_required"


def _fold(value: str) -> str:
    value = re.sub(r"\(\s*0*\d+\s*\)", " ", value)
    translated = value.translate({0x0110: "D", 0x0111: "d"})
    normalized = "".join(
        character
        for character in unicodedata.normalize("NFD", translated).casefold()
        if unicodedata.category(character) != "Mn"
    )
    return re.sub(r"[^a-z0-9]+", " ", normalized).strip()


def _contains_phrase(text: str, phrase: str) -> bool:
    if not phrase:
        return False
    return re.search(
        rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])",
        text,
    ) is not None


def _surface(value: str) -> str:
    value = re.sub(r"\(\s*0*\d+\s*\)", " ", value)
    return re.sub(
        r"\s+",
        " ",
        unicodedata.normalize("NFC", value).casefold(),
    ).strip()


def _fold_title(value: str) -> str:
    folded = _fold(value)
    return re.sub(r"^\d+(?:\s+\d+)*\s+", "", folded).strip()


def _topic_matches(query: str, cell: FinancialTableCellEvidence) -> bool:
    return any(
        len(title) >= 5 and _contains_phrase(query, title)
        for title in (
            _fold_title(cell.table_title),
            _fold_title(cell.note_title),
        )
        if title
    )


def _row_match_score(
    cell: FinancialTableCellEvidence,
    query: str,
    *,
    transform,
) -> int:
    return max(
        (
            len(label)
            for part in cell.row_path
            if len(label := transform(part)) >= 3
            and _contains_phrase(query, label)
        ),
        default=0,
    )


def _split_topic(value: str) -> tuple[str, str]:
    """Split a row query from a trailing ``trong <table>`` topic.

    A leading "Trong ..." is normal Vietnamese sentence structure, not a
    row/topic delimiter.  The previous padded containment check treated it as
    a delimiter and then indexed a missing split part.
    """

    marker = " trong "
    index = value.rfind(marker)
    if index <= 0:
        return value, ""
    return value[:index].strip(), value[index + len(marker) :].strip()


@dataclass(frozen=True)
class CellSelectionResult:
    status: CellSelectionStatus
    evidence: tuple[FinancialTableCellEvidence, ...]
    reason: str
    selector_version: str = CELL_SELECTOR_VERSION


class FinancialNoteCellSelectorV1:
    version = CELL_SELECTOR_VERSION

    def select(
        self,
        query: str,
        plan: FinancialNoteQueryPlan,
        evidence: tuple[FinancialTableCellEvidence, ...],
    ) -> CellSelectionResult:
        folded_query = _fold(query)
        topic_row_query, topic_suffix = _split_topic(folded_query)
        suffix_topic = bool(
            topic_suffix
            and any(_topic_matches(topic_suffix, cell) for cell in evidence)
        )
        full_query_topic = any(
            _topic_matches(folded_query, cell) for cell in evidence
        )
        explicit_topic = suffix_topic or full_query_topic
        if plan.clarification_required and not explicit_topic:
            return CellSelectionResult(
                CellSelectionStatus.CLARIFICATION_REQUIRED,
                (),
                "query_plan_requires_clarification",
        )
        if explicit_topic:
            if suffix_topic:
                row_query, topic_query = topic_row_query, topic_suffix
            else:
                row_query = folded_query
                topic_query = folded_query
        else:
            row_query = folded_query
            topic_query = ""
        period_query = row_query
        table_title_matches = [
            cell
            for cell in evidence
            if topic_query
            if len(_fold_title(cell.table_title)) >= 5
            and _contains_phrase(topic_query, _fold_title(cell.table_title))
        ]
        scoped_evidence = evidence
        topic_scoped = False
        if table_title_matches:
            longest_title = max(
                len(_fold_title(cell.table_title))
                for cell in table_title_matches
            )
            scoped_evidence = tuple(
                cell
                for cell in table_title_matches
                if len(_fold_title(cell.table_title)) == longest_title
            )
            topic_scoped = True
            if topic_query == folded_query:
                for title in {
                    _fold_title(cell.table_title) for cell in scoped_evidence
                }:
                    row_query = row_query.replace(title, " ", 1)
        else:
            note_title_matches = [
                cell
                for cell in evidence
                if topic_query
                if len(_fold_title(cell.note_title)) >= 5
                and _contains_phrase(topic_query, _fold_title(cell.note_title))
            ]
            if note_title_matches:
                longest_title = max(
                    len(_fold_title(cell.note_title))
                    for cell in note_title_matches
                )
                scoped_evidence = tuple(
                    cell
                    for cell in note_title_matches
                    if len(_fold_title(cell.note_title)) == longest_title
                )
                topic_scoped = True
                if topic_query == folded_query:
                    for title in {
                        _fold_title(cell.note_title) for cell in scoped_evidence
                    }:
                        row_query = row_query.replace(title, " ", 1)
        for period_label in sorted(
            {
                _fold(cell.period_label)
                for cell in scoped_evidence
                if cell.period_label and cell.period_end
            },
            key=len,
            reverse=True,
        ):
            if len(period_label) >= 3 and _contains_phrase(row_query, period_label):
                row_query = row_query.replace(period_label, " ")
        years = set(_YEAR_RE.findall(period_query))
        requested_dates = {
            f"{match.group('year')}-{int(match.group('month')):02d}-{int(match.group('day')):02d}"
            for match in _DATE_RE.finditer(query)
            if match.group(0).replace("-", " ").replace("/", " ").replace(".", " ")
            in period_query
        }
        surface_query, _ = _split_topic(_surface(query))
        for period_label in sorted(
            {
                _surface(cell.period_label)
                for cell in scoped_evidence
                if cell.period_label and cell.period_end
            },
            key=len,
            reverse=True,
        ):
            if len(period_label) >= 3:
                surface_query = surface_query.replace(period_label, " ")
        surface_row_matches = [
            cell
            for cell in scoped_evidence
            if cell.row_path
            and _row_match_score(cell, surface_query, transform=_surface)
        ]
        semantic_row_query = canonicalize_financial_language(row_query)
        semantic_row_matches = [
            cell
            for cell in scoped_evidence
            if cell.row_path
            and _row_match_score(
                cell,
                semantic_row_query,
                transform=canonicalize_financial_language,
            )
        ]
        surface_ids = {cell.evidence_id for cell in surface_row_matches}
        row_matches = list(
            {
                cell.evidence_id: cell
                for cell in (*surface_row_matches, *semantic_row_matches)
            }.values()
        )
        if not row_matches:
            return CellSelectionResult(
                CellSelectionStatus.INSUFFICIENT_EVIDENCE,
                (),
                "no_row_match",
            )
        best_row_score = max(
            (
                max(
                    _row_match_score(
                        cell,
                        semantic_row_query,
                        transform=canonicalize_financial_language,
                    ),
                    _row_match_score(cell, surface_query, transform=_surface),
                ),
                cell.evidence_id in surface_ids,
            )
            for cell in row_matches
        )
        row_matches = [
            cell
            for cell in row_matches
            if (
                max(
                    _row_match_score(
                        cell,
                        semantic_row_query,
                        transform=canonicalize_financial_language,
                    ),
                    _row_match_score(cell, surface_query, transform=_surface),
                ),
                cell.evidence_id in surface_ids,
            )
            == best_row_score
        ]
        exact_column_matches = [
            cell
            for cell in row_matches
            if len(_fold(cell.period_label)) >= 3
            and _contains_phrase(period_query, _fold(cell.period_label))
        ]
        if exact_column_matches:
            if plan.intent == NoteQueryIntent.COMPARISON:
                matched_labels = {
                    _fold(cell.period_label) for cell in exact_column_matches
                }
                maximal_labels = {
                    label
                    for label in matched_labels
                    if not any(
                        label != other and _contains_phrase(other, label)
                        for other in matched_labels
                    )
                }
                row_matches = [
                    cell
                    for cell in exact_column_matches
                    if _fold(cell.period_label) in maximal_labels
                ]
            else:
                longest_label = max(
                    len(_fold(cell.period_label)) for cell in exact_column_matches
                )
                row_matches = [
                    cell
                    for cell in exact_column_matches
                    if len(_fold(cell.period_label)) == longest_label
                ]
        elif requested_dates:
            period_matches = [
                cell for cell in row_matches if cell.period_end in requested_dates
            ]
            if not period_matches:
                return CellSelectionResult(
                    CellSelectionStatus.INSUFFICIENT_EVIDENCE,
                    (),
                    "requested_period_not_found",
                )
            row_matches = period_matches
        elif years:
            period_matches = [
                cell
                for cell in row_matches
                if any(year in f"{cell.period_label} {cell.period_end}" for year in years)
            ]
            if not period_matches:
                return CellSelectionResult(
                    CellSelectionStatus.INSUFFICIENT_EVIDENCE,
                    (),
                    "requested_period_not_found",
                )
            row_matches = period_matches
        usable = [
            cell
            for cell in row_matches
            if cell.value_status in {"numeric", "zero"}
            and cell.unit_source != "unknown"
        ]
        if not usable:
            return CellSelectionResult(
                CellSelectionStatus.REVIEW_REQUIRED,
                tuple(row_matches),
                "row_found_but_numeric_unit_evidence_not_ready",
            )
        if plan.intent == NoteQueryIntent.COMPARISON:
            if (
                len({cell.table_group_key for cell in usable}) > 1
                and not topic_scoped
            ):
                return CellSelectionResult(
                    CellSelectionStatus.CLARIFICATION_REQUIRED,
                    tuple(usable),
                    "comparison_matches_multiple_table_groups",
                )
            by_period = {}
            for cell in usable:
                key = (
                    cell.period_end or cell.period_label,
                    cell.column_path,
                )
                by_period.setdefault(key, cell)
            if len(by_period) < 2:
                return CellSelectionResult(
                    CellSelectionStatus.INSUFFICIENT_EVIDENCE,
                    tuple(usable),
                    "comparison_requires_two_periods",
                )
            selected = tuple(
                by_period[key] for key in sorted(by_period, reverse=True)
            )
            return CellSelectionResult(CellSelectionStatus.READY, selected, "")
        distinct_targets = {
            (cell.table_group_key, cell.row_path, cell.period_end or cell.period_label)
            for cell in usable
        }
        if len(distinct_targets) > 1:
            return CellSelectionResult(
                CellSelectionStatus.CLARIFICATION_REQUIRED,
                tuple(usable),
                "multiple_cells_match_query",
            )
        return CellSelectionResult(
            CellSelectionStatus.READY,
            (usable[0],),
            "",
        )
