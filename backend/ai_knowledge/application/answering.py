from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import re
import unicodedata

from ai_knowledge.application.cell_selection import (
    CellSelectionResult,
    CellSelectionStatus,
)
from ai_knowledge.application.note_query_planner import (
    FinancialNoteQueryPlan,
    NoteQueryIntent,
)


FINANCIAL_NOTE_ANSWER_COMPOSER_VERSION = "financial-note-answer-composer/v1"


@dataclass(frozen=True)
class FinancialNoteAnswer:
    state: str
    text: str
    claims: tuple[dict, ...]
    evidence: tuple[dict, ...]
    degradation: str | None = None
    composer_version: str = FINANCIAL_NOTE_ANSWER_COMPOSER_VERSION


def _format_decimal(value: str) -> str:
    try:
        number = Decimal(value)
    except (InvalidOperation, ValueError):
        return value
    sign = "-" if number < 0 else ""
    absolute = abs(number)
    rendered = format(absolute, "f")
    integer, dot, fraction = rendered.partition(".")
    integer = f"{int(integer):,}".replace(",", ".")
    fraction = fraction.rstrip("0")
    return f"{sign}{integer}{',' + fraction if dot and fraction else ''}"


def _fold(value: str) -> str:
    translated = str(value).translate({0x0110: "D", 0x0111: "d"})
    normalized = "".join(
        character
        for character in unicodedata.normalize("NFD", translated).casefold()
        if unicodedata.category(character) != "Mn"
    )
    return re.sub(r"[^a-z0-9]+", " ", normalized).strip()


def _display_row_label(query: str, row_path: tuple[str, ...]) -> str:
    folded_query = _fold(query)
    matches = [
        part
        for part in row_path
        if len(_fold(part)) >= 3 and _fold(part) in folded_query
    ]
    return max(matches, key=lambda value: len(_fold(value))) if matches else row_path[-1]


class FinancialNoteAnswerComposerV1:
    version = FINANCIAL_NOTE_ANSWER_COMPOSER_VERSION

    def compose(
        self,
        query: str,
        plan: FinancialNoteQueryPlan,
        selection: CellSelectionResult,
    ) -> FinancialNoteAnswer:
        if selection.status == CellSelectionStatus.CLARIFICATION_REQUIRED:
            return FinancialNoteAnswer(
                state="out_of_scope",
                text=(
                    "Câu hỏi khớp nhiều dòng hoặc nhiều bảng thuyết minh. "
                    "Vui lòng bổ sung tên khoản mục/bảng hoặc kỳ cần tra cứu."
                ),
                claims=(),
                evidence=(),
                degradation="clarify",
            )
        if selection.status == CellSelectionStatus.INSUFFICIENT_EVIDENCE:
            return FinancialNoteAnswer(
                state="insufficient",
                text=(
                    "Không tìm thấy cell evidence đủ điều kiện để trả lời "
                    "trong phạm vi tài liệu đã công bố."
                ),
                claims=(),
                evidence=(),
                degradation=selection.reason or "insufficient_evidence",
            )
        if selection.status == CellSelectionStatus.REVIEW_REQUIRED:
            return FinancialNoteAnswer(
                state="insufficient",
                text=(
                    "Đã tìm thấy dòng liên quan nhưng giá trị hoặc đơn vị "
                    "cần được kiểm tra thủ công trước khi công bố."
                ),
                claims=(),
                evidence=(),
                degradation="evidence_review_required",
            )
        claims = tuple(
            {
                "row_path": list(cell.row_path),
                "period_label": cell.period_label,
                "period_end": cell.period_end,
                "value_raw": cell.value_raw,
                "value_normalized": cell.value_normalized,
                "value_scaled": cell.value_scaled,
                "sign": cell.sign,
                "unit": cell.unit,
                "table_title": cell.table_title,
                "page": cell.page,
            }
            for cell in selection.evidence
        )
        receipts = tuple(
            {
                "evidence_id": cell.evidence_id,
                "source_type": "financial_note_cell",
                "source_ref": (
                    f"{cell.document_version_id}:page:{cell.page}:"
                    f"line:{cell.source_line}"
                ),
                "claim_scope": (
                    f"{cell.table_title} / {' > '.join(cell.row_path)} / "
                    f"{cell.period_label}"
                ),
                "metadata": {
                    "document_version_id": cell.document_version_id,
                    "table_id": cell.table_id,
                    "table_group_key": cell.table_group_key,
                    "page": cell.page,
                    "source_line": cell.source_line,
                    "period_end": cell.period_end,
                    "unit": cell.unit,
                    "citation_text": cell.citation_text,
                    "parser_version": cell.parser_version,
                    "evidence_version": cell.evidence_version,
                    "composer_version": self.version,
                },
            }
            for cell in selection.evidence
        )
        lines = []
        for cell in selection.evidence:
            label = _display_row_label(query, cell.row_path)
            rendered_unit = cell.unit
            if cell.value_raw.strip().endswith("%") and cell.unit == "%":
                rendered_unit = ""
            context = cell.period_label
            if cell.period_end and cell.period_end not in context:
                context = (
                    f"{context}; kỳ {cell.period_end}"
                    if context
                    else cell.period_end
                )
            lines.append(
                (
                    f"- {label}: {_format_decimal(cell.value_raw)} "
                    f"{rendered_unit}"
                ).rstrip()
                + f" ({context})"
            )
        if plan.intent == NoteQueryIntent.COMPARISON and len(selection.evidence) == 2:
            latest, earlier = selection.evidence
            try:
                delta = Decimal(latest.value_scaled) - Decimal(earlier.value_scaled)
                lines.append(
                    "Chênh lệch deterministic: "
                    f"{_format_decimal(format(delta, 'f'))} "
                    f"{latest.unit} theo scale đã chuẩn hóa."
                )
            except InvalidOperation:
                pass
        lines.append("Nguồn: bảng thuyết minh và dòng trích dẫn đính kèm.")
        return FinancialNoteAnswer(
            state="full",
            text="\n".join(lines),
            claims=claims,
            evidence=receipts,
        )
