from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Protocol

from ai_knowledge.application.table_execution import (
    ExecutionResult,
    ExecutionStatus,
)
from ai_knowledge.application.typed_query import (
    FinancialOperation,
    FinancialQueryPlanV2,
)
from ai_knowledge.application.verified_claims import (
    VerifiedClaimLedger,
    VerifiedFinancialClaim,
)


GROUNDED_ANSWER_RENDERER_VERSION = "grounded-answer-renderer/v2"
GENERATED_ANSWER_VERIFIER_VERSION = "generated-answer-verifier/v2"

_CITATION_RE = re.compile(r"\[claim:([a-f0-9]{64})\]")
_NUMBER_RE = re.compile(
    r"(?<![\w])(-?\d+(?:[.,]\d+)?)\s*(nghìn|triệu|tỷ)?",
    re.IGNORECASE,
)
_SCALE = {
    "": Decimal(1),
    "nghìn": Decimal(1_000),
    "triệu": Decimal(1_000_000),
    "tỷ": Decimal(1_000_000_000),
}


class GroundedGeneratorPort(Protocol):
    def generate(
        self,
        *,
        query: str,
        claims: tuple[dict, ...],
        locale: str,
    ) -> str: ...


@dataclass(frozen=True)
class GeneratedAnswerVerification:
    accepted: bool
    reasons: tuple[str, ...]
    verifier_version: str = GENERATED_ANSWER_VERIFIER_VERSION


@dataclass(frozen=True)
class GroundedAnswer:
    state: str
    text: str
    claims: tuple[dict, ...]
    evidence: tuple[dict, ...]
    degradation: str | None = None
    generator_used: bool = False
    renderer_version: str = GROUNDED_ANSWER_RENDERER_VERSION


def _decimal(value: str) -> Decimal | None:
    try:
        return Decimal(value.replace(".", "").replace(",", "."))
    except (InvalidOperation, ValueError):
        return None


def _format_decimal(value: str) -> str:
    try:
        number = Decimal(value)
    except (InvalidOperation, ValueError):
        return value
    sign = "-" if number < 0 else ""
    rendered = format(abs(number), "f")
    integer, dot, fraction = rendered.partition(".")
    integer = f"{int(integer):,}".replace(",", ".")
    fraction = fraction.rstrip("0")
    return f"{sign}{integer}{',' + fraction if dot and fraction else ''}"


class GeneratedAnswerVerifier:
    version = GENERATED_ANSWER_VERIFIER_VERSION

    def verify(
        self,
        text: str,
        ledger: VerifiedClaimLedger,
    ) -> GeneratedAnswerVerification:
        allowed_ids = {claim.claim_id for claim in ledger.publishable}
        allowed_numbers = {
            Decimal(claim.value)
            for claim in ledger.publishable
            if _plain_decimal(claim.value) is not None
        }
        reasons: list[str] = []
        without_citations = _CITATION_RE.sub("", text)
        for match in _NUMBER_RE.finditer(without_citations):
            surface = match.group(0).strip()
            number = _decimal(match.group(1))
            if number is None:
                reasons.append(f"invalid_numeric_surface:{surface}")
                continue
            scale = _SCALE[(match.group(2) or "").casefold()]
            if number * scale not in allowed_numbers:
                reasons.append(f"unsupported_numeric_surface:{surface}")

        sentences = tuple(
            sentence.strip()
            for sentence in re.split(r"(?<=[.!?])\s+", text)
            if sentence.strip()
        )
        for index, sentence in enumerate(sentences, start=1):
            citations = set(_CITATION_RE.findall(sentence))
            if not citations:
                reasons.append(f"uncited_factual_sentence:{index}")
            elif not citations <= allowed_ids:
                reasons.append(f"unsupported_claim_citation:{index}")
        return GeneratedAnswerVerification(
            accepted=not reasons,
            reasons=tuple(dict.fromkeys(reasons)),
        )


def _plain_decimal(value: str) -> Decimal | None:
    try:
        return Decimal(value)
    except (InvalidOperation, ValueError):
        return None


class GroundedAnswerRenderer:
    version = GROUNDED_ANSWER_RENDERER_VERSION

    def __init__(
        self,
        *,
        generator: GroundedGeneratorPort | None = None,
        verifier: GeneratedAnswerVerifier | None = None,
    ):
        self.generator = generator
        self.verifier = verifier or GeneratedAnswerVerifier()

    def render_clarification(
        self,
        plan: FinancialQueryPlanV2,
    ) -> GroundedAnswer:
        return GroundedAnswer(
            state="clarify",
            text=plan.clarification_prompt,
            claims=(),
            evidence=(),
            degradation="query_plan_requires_clarification",
        )

    def render(
        self,
        query: str,
        plan: FinancialQueryPlanV2,
        execution: ExecutionResult,
        ledger: VerifiedClaimLedger,
        *,
        locale: str = "vi",
    ) -> GroundedAnswer:
        if plan.clarification_required:
            return self.render_clarification(plan)
        if execution.status == ExecutionStatus.CLARIFICATION_REQUIRED:
            clarification_text = {
                "materially_different_summary_tables": (
                    "Tôi tìm thấy nhiều bảng phù hợp nhưng khác nội dung. "
                    "Vui lòng bổ sung tên bảng hoặc số thuyết minh cần tóm tắt."
                ),
                "materially_different_top_candidates": (
                    "Tôi tìm thấy nhiều ô có giá trị khác nhau. Vui lòng chọn "
                    "rõ khoản mục, cột và kỳ cần tra."
                ),
                "requested_row_dimension_missing": (
                    "Một khoản mục được yêu cầu chưa có trong cùng bảng. "
                    "Vui lòng xác nhận lại tên dòng cần tra."
                ),
            }.get(
                execution.reason,
                (
                    "Có nhiều giá trị phù hợp nhưng khác nhau. "
                    "Vui lòng bổ sung khoản mục, cột hoặc kỳ cần tra."
                ),
            )
            return GroundedAnswer(
                state="clarify",
                text=clarification_text,
                claims=(),
                evidence=(),
                degradation=execution.reason,
            )
        if execution.status == ExecutionStatus.REVIEW_REQUIRED:
            return GroundedAnswer(
                state="review_required",
                text=(
                    "Đã tìm thấy dữ liệu liên quan nhưng cấu trúc hoặc giá trị "
                    "cần được kiểm tra trước khi công bố."
                ),
                claims=(),
                evidence=(),
                degradation=execution.reason,
            )
        if execution.status != ExecutionStatus.READY:
            reason = execution.reason or execution.status.value
            if reason.endswith("_missing_operand"):
                text = (
                    "Thiếu ít nhất một toán hạng đã được kiểm chứng để thực "
                    "hiện phép tính yêu cầu."
                )
            elif reason == "ambiguous_period":
                text = (
                    "Các toán hạng chưa xác định được cùng kỳ hoặc thứ tự kỳ "
                    "để thực hiện phép tính."
                )
            elif reason == "incomplete_set":
                text = (
                    "Danh sách nguồn chưa được chứng minh là đầy đủ nên chưa "
                    "thể thực hiện phép tập hợp hoặc xếp hạng."
                )
            elif reason == "division_by_zero":
                text = (
                    "Mẫu số bằng 0; phép chia không tạo được kết quả tài chính "
                    "hợp lệ."
                )
            elif execution.status == ExecutionStatus.UNSUPPORTED_OPERATION:
                text = "Phép toán yêu cầu chưa được hỗ trợ bởi executor hiện tại."
            else:
                text = (
                    "Chưa tìm thấy bằng chứng đủ điều kiện trong báo cáo "
                    "đã được lập chỉ mục."
                )
            return GroundedAnswer(
                state="insufficient",
                text=text,
                claims=(),
                evidence=(),
                degradation=reason,
            )
        claims = ledger.publishable
        if not claims:
            return GroundedAnswer(
                state="review_required",
                text=(
                    "Kết quả thực thi chưa tạo được claim có thể kiểm chứng."
                ),
                claims=(),
                evidence=(),
                degradation="no_publishable_claims",
            )

        claim_dicts = tuple(claim.as_dict() for claim in claims)
        receipts = self._receipts(plan, execution, claims)
        if (
            plan.operation
            in {
                FinancialOperation.TABLE_SUMMARY,
                FinancialOperation.MULTI_TABLE_COMPOSITION,
            }
            and self.generator is not None
        ):
            generated = self.generator.generate(
                query=query,
                claims=claim_dicts,
                locale=locale,
            )
            verification = self.verifier.verify(generated, ledger)
            if verification.accepted:
                return GroundedAnswer(
                    state="full",
                    text=generated,
                    claims=claim_dicts,
                    evidence=receipts,
                    generator_used=True,
                )
            return GroundedAnswer(
                state="review_required",
                text=self._deterministic_text(plan, claims),
                claims=claim_dicts,
                evidence=receipts,
                degradation="generated_answer_rejected:"
                + ",".join(verification.reasons),
                generator_used=True,
            )
        return GroundedAnswer(
            state="full",
            text=self._deterministic_text(plan, claims),
            claims=claim_dicts,
            evidence=receipts,
        )

    @staticmethod
    def _deterministic_text(
        plan: FinancialQueryPlanV2,
        claims: tuple[VerifiedFinancialClaim, ...],
    ) -> str:
        lines = []
        for claim in claims:
            subject = claim.subject or plan.ticker or "Khoản mục"
            qualifier = " (tính toán)" if claim.claim_type == "derived" else ""
            verification = (
                f"Được tính từ "
                f"{len(claim.source_cell_ids)} số liệu đã xác minh"
                if claim.claim_type == "derived"
                else "Đã xác minh"
            )
            lines.append(
                f"- {verification} — {subject}: "
                f"{_format_decimal(claim.value)} {claim.unit}"
                f" ({claim.period}; {claim.scope}){qualifier} "
                f"[claim:{claim.claim_id}]"
            )
        return "\n".join(lines)

    @staticmethod
    def _receipts(
        plan: FinancialQueryPlanV2,
        execution: ExecutionResult,
        claims: tuple[VerifiedFinancialClaim, ...],
    ) -> tuple[dict, ...]:
        evidence_by_cell = {
            evidence.cell_id: evidence for evidence in execution.evidence
        }
        receipts = []
        for claim in claims:
            for cell_id in claim.source_cell_ids:
                evidence = evidence_by_cell.get(cell_id)
                if evidence is None:
                    continue
                page_match = re.search(r":page:(\d+)", evidence.source_locator)
                page = int(page_match.group(1)) if page_match else None
                metadata = {
                    "document_version_id": evidence.document_version_id,
                    "table_id": evidence.table_id,
                    "cell_id": cell_id,
                    "source_locator": evidence.source_locator,
                    "page_start": page,
                    "page_end": page,
                    "source_line": evidence.source_line,
                    "table_title": evidence.table_title,
                    "row_path": list(evidence.row_path),
                    "column_path": list(evidence.column_path),
                    "period": evidence.period or claim.period,
                    "scope": claim.scope,
                    "ticker": plan.ticker,
                    "report_type": plan.report_type,
                    # Keep source classification distinct from the user's
                    # requested report type; plans intentionally do not set it
                    # as evidence about a candidate document.
                    "source_report_type": evidence.source_report_type,
                    "position": evidence.position,
                    "verification_status": (
                        "calculated_from_verified_sources"
                        if claim.claim_type == "derived"
                        else "verified"
                    ),
                    "parser_version": evidence.parser_version,
                    "executor_version": execution.trace.executor_version,
                    "execution_trace_id": execution.trace.trace_id,
                    "operation": plan.operation.value,
                    "answer_shape": plan.answer_shape.value,
                }
                if evidence.runtime_period_basis_evidence:
                    metadata["source_period_basis_evidence"] = [
                        dict(item)
                        for item in evidence.runtime_period_basis_evidence
                    ]
                receipts.append(
                    {
                        "evidence_id": f"{claim.claim_id}:{cell_id}",
                        "source_type": "typed_financial_table_cell",
                        "source_ref": (
                            f"{evidence.document_version_id}:"
                            f"{evidence.table_id}:line:{evidence.source_line}"
                        ),
                        "claim_scope": claim.claim_id,
                        "metadata": metadata,
                    }
                )
        unique = {
            receipt["evidence_id"]: receipt for receipt in receipts
        }
        return tuple(unique.values())
