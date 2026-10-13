"""Bounded execution of a complex Chat turn using injected source/model ports."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timedelta
from decimal import Decimal, DecimalException
from typing import Any

from ...domain.complex_chat import (
    MAX_EVIDENCE,
    MAX_INPUT_TOKENS,
    MAX_OUTPUT_TOKENS,
    MAX_PLAN_SECONDS,
    MAX_SOURCE_CALLS,
    AcceptedSourceEvidence,
    ClaimDraft,
    ComplexChatPlan,
    ComplexObligation,
    DerivedEvidence,
    SourceBatch,
    SourceGap,
)
from ...domain.contracts import (
    Answer,
    AuthorizationContext,
    EvidenceReceipt,
    TurnRequest,
)
from .composer import ComposerDraft, ComposerPort, PreparedComposition
from .evidence import (
    EvidenceAdmissionError,
    SourceAuthorityPort,
    SourcePort,
    accepted_to_receipt,
    admit_candidate,
    allows_external_processing,
    normalize_gap_code,
    validate_grant,
)
from .math import derive_comparisons
from .planner import (
    ALL_SOURCE_GAPS_TEMPLATE,
    OUT_OF_SCOPE_TEMPLATE,
    build_plan,
    should_handle,
)

BeforeComposition = Callable[[], bool | None]
_NUMBER_RE = re.compile(r"(?<![A-Za-z0-9])[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?%?(?![A-Za-z0-9])")

_GAP_LIMITATIONS = {
    "source_identity_unavailable": "Chưa xác minh được định danh của một nguồn.",
    "source_authority_unavailable": "Chưa xác minh được quyền truy cập hiện tại của một nguồn.",
    "source_constraints_unsupported": "Một nguồn chưa hỗ trợ đầy đủ phạm vi được hỏi.",
    "graph_knowledge_cutoff_unsupported": "Chưa thể xác nhận dữ liệu quan hệ tại thời điểm được hỏi.",
    "source_binding_mismatch": "Thông tin nguồn không khớp với phạm vi yêu cầu.",
    "source_rights_changed": "Quyền sử dụng một nguồn đã thay đổi trong lúc kiểm tra.",
    "source_unavailable": "Một nguồn hiện không sẵn sàng.",
    "source_partial": "Dữ liệu nguồn mới bao phủ một phần phạm vi.",
    "source_error": "Một nguồn gặp lỗi trong lúc kiểm tra.",
    "no_evidence": "Chưa tìm thấy bằng chứng phù hợp trong phạm vi yêu cầu.",
    "unsupported_obligation": "Một phần yêu cầu chưa có nguồn hỗ trợ.",
    "deadline_exceeded": "Đã hết thời gian kiểm tra an toàn.",
    "evidence_limit_exceeded": "Câu hỏi vượt giới hạn bằng chứng an toàn.",
    "external_processing_forbidden": "Một nguồn không cho phép gửi nội dung tới bước tổng hợp.",
    "composition_unavailable": "Bước tổng hợp chưa sẵn sàng.",
    "composition_invalid": "Bước tổng hợp trả về nội dung không được xác nhận.",
}
_GENERIC_GAP_LIMITATION = "Một phần nguồn chưa thể xác minh nên kết quả còn giới hạn."


def _aware_now(clock: Callable[[], datetime]) -> datetime:
    value = clock()
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("clock must return an aware datetime")
    return value


def _numbers(text: str) -> set[str]:
    values = set()
    for token in _NUMBER_RE.findall(text):
        normalized = token.rstrip("%").replace(",", "")
        try:
            values.add(str(Decimal(normalized).normalize()))
        except (DecimalException, ValueError, TypeError):
            values.add(token)
    return values


def _candidate_evidence(item: AcceptedSourceEvidence) -> tuple[str, ...]:
    candidate = item.candidate
    return tuple(value for value in (
        candidate.text, candidate.value or "", candidate.unit or "",
        candidate.period_start.isoformat() if candidate.period_start else "",
        candidate.period_end.isoformat() if candidate.period_end else "",
        candidate.valid_from.isoformat() if candidate.valid_from else "",
        candidate.valid_to.isoformat() if candidate.valid_to else "",
    ) if value)


def _derived_evidence(item: DerivedEvidence) -> tuple[str, ...]:
    return (item.text, item.value, item.unit, item.formula)


def _claim_is_supported(
    claim: ClaimDraft,
    plan: ComplexChatPlan,
    evidence_by_id: dict[str, AcceptedSourceEvidence | DerivedEvidence],
) -> bool:
    obligations = {item.obligation_id: item for item in plan.obligations}
    if claim.obligation_id not in obligations or not claim.evidence_ids:
        return False
    if len(claim.evidence_ids) != len(set(claim.evidence_ids)):
        return False
    cited = [evidence_by_id.get(key) for key in claim.evidence_ids]
    if any(item is None for item in cited):
        return False
    typed = [item for item in cited if item is not None]
    obligation = obligations[claim.obligation_id]
    if claim.kind == "source_fact":
        if obligation.kind not in {"metric", "document", "relationship"} or len(typed) != 1:
            return False
        item = typed[0]
        if not isinstance(item, AcceptedSourceEvidence):
            return False
        if item.candidate.obligation_id != claim.obligation_id or item.candidate.text.strip() != claim.text.strip():
            return False
        if claim.value is not None and item.candidate.value != claim.value:
            return False
        if claim.unit is not None and item.candidate.unit != claim.unit:
            return False
    elif claim.kind == "calculation":
        if obligation.kind != "calculation":
            return False
        derived = [item for item in typed if isinstance(item, DerivedEvidence)]
        if len(derived) != 1:
            return False
        item = derived[0]
        if item.obligation_id != claim.obligation_id or item.text.strip() != claim.text.strip():
            return False
        if claim.value is not None and item.value != claim.value:
            return False
        if claim.unit is not None and item.unit != claim.unit:
            return False
        operands = set(item.operand_evidence_ids)
        if len(operands) != len(item.operand_evidence_ids):
            return False
        if set(claim.evidence_ids) != operands | {item.evidence_id}:
            return False
        cited_operands = [evidence_by_id.get(key) for key in item.operand_evidence_ids]
        if any(not isinstance(source, AcceptedSourceEvidence) for source in cited_operands):
            return False
        operand_obligations = {source.candidate.obligation_id for source in cited_operands}
        if operand_obligations != set(obligation.depends_on):
            return False
    elif claim.kind == "interpretation":
        if len(typed) < 2:
            return False
        if obligation.kind == "calculation":
            expected_source_obligations = set(obligation.depends_on)
            derived_items = [item for item in typed if isinstance(item, DerivedEvidence)]
            if len(derived_items) > 1 or any(item.obligation_id != claim.obligation_id for item in derived_items):
                return False
            source_items = [item for item in typed if isinstance(item, AcceptedSourceEvidence)]
            if not all(item.candidate.obligation_id in expected_source_obligations for item in source_items):
                return False
            if not all(isinstance(item, (AcceptedSourceEvidence, DerivedEvidence)) for item in typed):
                return False
            if derived_items:
                derived = derived_items[0]
                operand_ids = set(derived.operand_evidence_ids)
                source_ids = {item.candidate.evidence_id for item in source_items}
                if len(operand_ids) != len(derived.operand_evidence_ids):
                    return False
                if source_ids != operand_ids or set(claim.evidence_ids) != operand_ids | {derived.evidence_id}:
                    return False
        elif obligation.kind in {"metric", "document", "relationship"}:
            if not all(
                isinstance(item, AcceptedSourceEvidence)
                and item.candidate.obligation_id == claim.obligation_id
                for item in typed
            ):
                return False
        else:
            return False
    cited_text = " ".join(
        part
        for item in typed
        for part in (_candidate_evidence(item) if isinstance(item, AcceptedSourceEvidence) else _derived_evidence(item))
    )
    # A structured numeric field must match a cited value; the text may repeat only
    # numeric literals present in the cited evidence/formula.
    cited_numbers = _numbers(cited_text)
    if claim.value is not None:
        try:
            normalized_claim_value = str(Decimal(claim.value).normalize())
        except (DecimalException, ValueError, TypeError):
            return False
        if normalized_claim_value not in cited_numbers:
            return False
    return _numbers(claim.text).issubset(cited_numbers)


def _derived_receipt(item: DerivedEvidence) -> EvidenceReceipt:
    return EvidenceReceipt(
        evidence_id=item.evidence_id,
        source_type="calculation",
        source_ref=item.formula,
        claim_scope=item.obligation_id,
        metadata={
            "r4_complex_chat": True,
            "complex_derived": True,
            "operation": item.operation,
            "formula": item.formula,
            "value": item.value,
            "unit": item.unit,
            "entity_id": item.entity_id,
            "operand_evidence_ids": list(item.operand_evidence_ids),
            "obligation_id": item.obligation_id,
        },
    )


def _render_answer(claims: tuple[ClaimDraft, ...], gaps: tuple[SourceGap, ...]) -> str:
    lines: list[str] = []
    if claims:
        lines.append("Tổng hợp có điều kiện từ bằng chứng đã kiểm tra:")
    for claim in claims:
        if claim.kind == "interpretation":
            lines.append(f"- Diễn giải gợi ý, chưa qua đánh giá chất lượng: {claim.text}")
        else:
            lines.append(f"- {claim.text}")
    seen_gap_limitations: set[str] = set()
    for gap in gaps:
        limitation = _GAP_LIMITATIONS.get(gap.reason_code, _GENERIC_GAP_LIMITATION)
        if limitation not in seen_gap_limitations:
            seen_gap_limitations.add(limitation)
            lines.append(f"Giới hạn: {limitation}")
    if not lines:
        lines.append(ALL_SOURCE_GAPS_TEMPLATE)
    return "\n".join(lines)


class ComplexChatExecutor:
    """One-turn executor. It owns no database, transport, source repository, or global gate."""

    def __init__(
        self,
        *,
        source_port: SourcePort | None,
        source_authority: SourceAuthorityPort | None,
        composer: ComposerPort | None,
    ) -> None:
        self.source_port = source_port
        self.source_authority = source_authority
        self.composer = composer

    def should_handle(self, request: TurnRequest) -> bool:
        return should_handle(request)

    def plan(self, request: TurnRequest, *, now: datetime | None = None) -> ComplexChatPlan:
        return build_plan(request, now=now)

    def execute(
        self,
        request: TurnRequest,
        auth: AuthorizationContext,
        *,
        clock: Callable[[], datetime],
        before_composition: BeforeComposition | None = None,
        execution_deadline: datetime | None = None,
    ) -> Answer | None:
        if not self.should_handle(request):
            return None
        start = _aware_now(clock)
        deadline = start + timedelta(seconds=MAX_PLAN_SECONDS)
        if execution_deadline is not None:
            if (
                not isinstance(execution_deadline, datetime)
                or execution_deadline.tzinfo is None
                or execution_deadline.utcoffset() is None
            ):
                raise ValueError("execution_deadline must be an aware datetime")
            deadline = min(deadline, execution_deadline)
        plan = self.plan(request, now=start)
        model_call: dict[str, Any] = {
            "called": False,
            "status": "not_dispatched",
            "usage_status": "not_dispatched",
            "input_tokens": None,
            "output_tokens": None,
            "fixture": False,
        }
        gaps: list[SourceGap] = []
        accepted: list[AcceptedSourceEvidence] = []
        source_call_count = 0

        if plan.unsupported_reason:
            return self._answer(
                "out_of_scope", OUT_OF_SCOPE_TEMPLATE, plan,
                auth, (), (), (), model_call, source_call_count,
                extra={"evidence_free_template": "out_of_scope"},
            )
        if plan.clarification:
            return self._answer(
                "clarify", plan.clarification, plan, auth, (), (), (), model_call, source_call_count,
                extra={"evidence_free_template": "clarification"},
            )
        if type(auth) is not AuthorizationContext or not auth.principal_id or not auth.tenant_key:
            return self._answer(
                "failed", "Không thể xác minh người dùng cho lượt phân tích này.", plan, auth, (), (), (),
                model_call, source_call_count, extra={"failure_code": "authorization_required"},
            )

        batches: dict[str, SourceBatch] = {}
        for obligation in plan.obligations:
            if obligation.kind not in {"metric", "document", "relationship"}:
                continue
            if source_call_count >= MAX_SOURCE_CALLS:
                gaps.append(SourceGap(obligation_id=obligation.obligation_id, reason_code="evidence_limit_exceeded"))
                continue
            try:
                now = _aware_now(clock)
            except Exception:  # noqa: BLE001 - fail closed when the injected clock is invalid.
                gaps.append(SourceGap(obligation_id=obligation.obligation_id, reason_code="source_error"))
                continue
            if now >= deadline:
                gaps.append(SourceGap(obligation_id=obligation.obligation_id, reason_code="deadline_exceeded"))
                continue
            if self.source_port is None or not callable(getattr(self.source_port, "retrieve", None)):
                gaps.append(SourceGap(obligation_id=obligation.obligation_id, reason_code="source_unavailable"))
                continue
            source_call_count += 1
            try:
                batch = self.source_port.retrieve(obligation, request, auth, now=now, max_attempts=1)
            except Exception:  # noqa: BLE001 - source port failures become a bounded source gap.
                gaps.append(SourceGap(obligation_id=obligation.obligation_id, reason_code="source_error"))
                continue
            if type(batch) is not SourceBatch or batch.obligation_id != obligation.obligation_id:
                gaps.append(SourceGap(obligation_id=obligation.obligation_id, reason_code="source_binding_mismatch"))
                continue
            batches[obligation.obligation_id] = batch
            if batch.reason_code:
                gaps.append(SourceGap(
                    obligation_id=obligation.obligation_id,
                    reason_code=normalize_gap_code(batch.reason_code),
                    source_kind={"metric": "R1", "document": "R2", "relationship": "R3"}[obligation.kind],
                    coverage=batch.coverage,
                ))
            if batch.coverage in {"partial", "unknown", "error"}:
                gaps.append(SourceGap(
                    obligation_id=obligation.obligation_id,
                    reason_code="source_partial" if batch.coverage == "partial" else "source_error" if batch.coverage == "error" else "source_unavailable",
                    source_kind={"metric": "R1", "document": "R2", "relationship": "R3"}[obligation.kind],
                    coverage=batch.coverage,
                ))
            if not batch.candidates:
                gaps.append(SourceGap(
                    obligation_id=obligation.obligation_id,
                    reason_code="no_evidence" if batch.coverage == "none" else "source_partial",
                    source_kind={"metric": "R1", "document": "R2", "relationship": "R3"}[obligation.kind],
                    coverage=batch.coverage,
                ))
                continue
            if obligation.kind == "relationship" and self._requires_complete_relation_set(obligation) and not batch.complete_set:
                gaps.append(SourceGap(
                    obligation_id=obligation.obligation_id, reason_code="source_partial",
                    source_kind="R3", coverage=batch.coverage,
                ))
            for candidate in batch.candidates:
                if len(accepted) >= MAX_EVIDENCE:
                    gaps.append(SourceGap(obligation_id=obligation.obligation_id, reason_code="evidence_limit_exceeded"))
                    break
                try:
                    if self.source_authority is None:
                        raise EvidenceAdmissionError("source_authority_unavailable", "No source authority resolver")
                    item = admit_candidate(
                        candidate, obligation, plan, auth, self.source_authority, now=now,
                    )
                    accepted.append(item)
                except EvidenceAdmissionError as exc:
                    gaps.append(SourceGap(
                        obligation_id=obligation.obligation_id, reason_code=exc.reason_code,
                        source_kind=candidate.source_kind,
                    ))
                except Exception:  # noqa: BLE001 - reject unexpected admission failures as source gaps.
                    gaps.append(SourceGap(
                        obligation_id=obligation.obligation_id, reason_code="source_error",
                    ))
        if source_call_count > MAX_SOURCE_CALLS or len(accepted) > MAX_EVIDENCE:
            gaps.append(SourceGap(obligation_id="plan", reason_code="evidence_limit_exceeded"))

        # Recheck every source immediately before composition and use the fresh grant
        # in the durable Chat receipt. Identity/epoch drift removes that evidence.
        accepted_for_composition: list[AcceptedSourceEvidence] = []
        accepted_current: list[AcceptedSourceEvidence] = []
        for item in accepted:
            try:
                now = _aware_now(clock)
                if self.source_authority is None:
                    raise EvidenceAdmissionError("source_authority_unavailable", "No current grant resolver")
                current = self.source_authority.current_grant(item.candidate, auth, now=now)
                validate_grant(item.candidate, current, auth, now=now, require_external_processing=False)
                if (
                    current.source_epoch != item.grant.source_epoch
                    or current.authorization_epoch != item.grant.authorization_epoch
                    or current.policy_epoch != item.grant.policy_epoch
                ):
                    raise EvidenceAdmissionError("source_rights_changed", "Source epoch changed before composition")
                refreshed = replace(item, grant=current, admitted_at=now)
                accepted_current.append(refreshed)
                if allows_external_processing(item.candidate, current):
                    accepted_for_composition.append(refreshed)
                else:
                    gaps.append(SourceGap(
                        obligation_id=item.candidate.obligation_id,
                        reason_code="external_processing_forbidden", source_kind=item.candidate.source_kind,
                    ))
            except Exception as exc:  # noqa: BLE001 - authority failures must drop the source receipt.
                reason = exc.reason_code if isinstance(exc, EvidenceAdmissionError) else "source_authority_unavailable"
                gaps.append(SourceGap(
                    obligation_id=item.candidate.obligation_id,
                    reason_code=normalize_gap_code(reason), source_kind=item.candidate.source_kind,
                ))
        accepted = accepted_current

        # Calculations happen locally from current exact R1 evidence and never invoke a model.
        derived_all = derive_comparisons(plan, tuple(accepted))

        ext_ids = {item.candidate.evidence_id for item in accepted_for_composition}
        derived_for_composition = tuple(
            item for item in derived_all if set(item.operand_evidence_ids).issubset(ext_ids)
        )
        compose_evidence: tuple[AcceptedSourceEvidence | DerivedEvidence, ...] = tuple(accepted_for_composition) + derived_for_composition
        unique_ids = [
            item.candidate.evidence_id if isinstance(item, AcceptedSourceEvidence) else item.evidence_id
            for item in compose_evidence
        ]
        if len(unique_ids) != len(set(unique_ids)):
            gaps.append(SourceGap(obligation_id="plan", reason_code="source_binding_mismatch"))
            compose_evidence = ()

        required_sources = [
            item for item in plan.obligations
            if item.required and item.kind in {"metric", "document", "relationship"}
        ]
        gapped_obligations = {item.obligation_id for item in gaps}
        if (
            not accepted and not derived_all and required_sources
            and all(item.obligation_id in gapped_obligations for item in required_sources)
        ):
            return self._answer(
                "insufficient", ALL_SOURCE_GAPS_TEMPLATE, plan, auth, (), (), tuple(gaps),
                model_call, source_call_count,
                extra={"evidence_free_template": "all_source_gaps"},
            )

        if (
            self.composer is None
            or not callable(getattr(self.composer, "prepare", None))
            or not callable(getattr(self.composer, "dispatch", None))
        ):
            gaps.append(SourceGap(obligation_id="composition", reason_code="composition_unavailable"))
            return self._answer(
                "insufficient", "Tôi đã kiểm tra các nguồn có thể truy cập nhưng chưa có bộ tổng hợp để hoàn tất phân tích.",
                plan, auth, tuple(accepted), tuple(derived_all), tuple(gaps), model_call, source_call_count,
            )
        if not compose_evidence:
            gaps.append(SourceGap(obligation_id="composition", reason_code="external_processing_forbidden"))
            return self._answer(
                "insufficient", "Chưa có bằng chứng được phép gửi tới bước tổng hợp; tôi không tạo kết luận từ nguồn bị chặn.",
                plan, auth, tuple(accepted), tuple(derived_all), tuple(gaps), model_call, source_call_count,
            )
        if len(compose_evidence) > MAX_EVIDENCE:
            gaps.append(SourceGap(obligation_id="plan", reason_code="evidence_limit_exceeded"))
            return self._answer(
                "insufficient", "Bộ bằng chứng vượt giới hạn an toàn nên chưa thể tổng hợp.",
                plan, auth, tuple(accepted), tuple(derived_all), tuple(gaps), model_call, source_call_count,
            )
        input_bytes = len(plan.question.encode("utf-8")) + sum(
            len(text.encode("utf-8"))
            for item in compose_evidence
            for text in ((item.candidate.text, item.candidate.value or "") if isinstance(item, AcceptedSourceEvidence)
                         else (item.text, item.value, item.formula))
        ) + sum(len(item.reason_code) for item in gaps)
        if input_bytes > MAX_INPUT_TOKENS:
            gaps.append(SourceGap(obligation_id="composition", reason_code="evidence_limit_exceeded"))
            return self._answer(
                "insufficient", "Bằng chứng vượt giới hạn đầu vào; vui lòng thu hẹp câu hỏi.",
                plan, auth, tuple(accepted), tuple(derived_all), tuple(gaps), model_call, source_call_count,
            )
        try:
            if _aware_now(clock) >= deadline:
                raise TimeoutError("complex chat execution deadline exceeded")
        except Exception:  # noqa: BLE001 - clock/deadline uncertainty must stop before composition.
            gaps.append(SourceGap(obligation_id="composition", reason_code="deadline_exceeded"))
            return self._answer(
                "insufficient", "Hết thời gian kiểm tra trước bước tổng hợp.",
                plan, auth, tuple(accepted), tuple(derived_all), tuple(gaps), model_call, source_call_count,
            )
        try:
            prepared = self.composer.prepare(
                plan, compose_evidence, tuple(gaps), deadline=deadline,
                max_input_tokens=MAX_INPUT_TOKENS, max_output_tokens=MAX_OUTPUT_TOKENS,
            )
            if type(prepared) is not PreparedComposition:
                raise ValueError("composer preflight returned an invalid prepared request")
        except Exception:  # noqa: BLE001 - composer preflight failures must fail closed.
            gaps.append(SourceGap(obligation_id="composition", reason_code="composition_unavailable"))
            return self._answer(
                "insufficient", "Không thể chuẩn bị bước tổng hợp trong giới hạn an toàn.",
                plan, auth, tuple(accepted), tuple(derived_all), tuple(gaps), model_call, source_call_count,
            )
        if before_composition is not None:
            try:
                if before_composition() is False:
                    gaps.append(SourceGap(obligation_id="composition", reason_code="composition_unavailable"))
                    model_call["status"] = "not_dispatched"
                    return self._answer(
                        "failed", "Lượt phân tích không còn quyền thực thi trước khi tổng hợp.",
                        plan, auth, tuple(accepted), tuple(derived_all), tuple(gaps), model_call, source_call_count,
                    )
            except Exception:  # noqa: BLE001 - callback uncertainty must prevent model dispatch.
                gaps.append(SourceGap(obligation_id="composition", reason_code="composition_unavailable"))
                model_call["status"] = "not_dispatched"
                return self._answer(
                    "failed", "Không thể cấp quyền thực thi bước tổng hợp.",
                    plan, auth, tuple(accepted), tuple(derived_all), tuple(gaps), model_call, source_call_count,
                )

        # From this point on a single model dispatch may have occurred. Never retry,
        # including when the provider outcome or usage is unknown.
        model_call.update({"called": True, "status": "dispatched_unknown", "usage_status": "unknown"})
        try:
            draft = self.composer.dispatch(prepared)
        except Exception:  # noqa: BLE001 - dispatch outcome is unknown; never retry or claim success.
            gaps.append(SourceGap(obligation_id="composition", reason_code="composition_unavailable"))
            return self._answer(
                "review_required", "Bước tổng hợp đã được gửi nhưng kết quả hoặc mức sử dụng chưa xác định; kết quả được giữ để kiểm tra.",
                plan, auth, tuple(accepted), tuple(derived_all), tuple(gaps), model_call, source_call_count,
            )
        if type(draft) is not ComposerDraft:
            gaps.append(SourceGap(obligation_id="composition", reason_code="composition_invalid"))
            return self._answer(
                "review_required", "Bước tổng hợp đã chạy nhưng trả về định dạng không hợp lệ; kết quả được giữ để kiểm tra.",
                plan, auth, tuple(accepted), tuple(derived_all), tuple(gaps), model_call, source_call_count,
            )
        model_call.update({
            "status": "completed" if draft.usage_status == "confirmed" else "held_usage_unknown",
            "usage_status": draft.usage_status,
            "input_tokens": draft.input_tokens,
            "output_tokens": draft.output_tokens,
            "fixture": draft.fixture,
        })
        if draft.usage_status != "confirmed" or draft.fixture:
            return self._answer(
                "review_required", "Câu trả lời được giữ để kiểm tra vì usage chưa xác nhận hoặc đầu ra là fixture.",
                plan, auth, tuple(accepted), tuple(derived_all), tuple(gaps), model_call, source_call_count,
            )
        if draft.input_tokens > MAX_INPUT_TOKENS or draft.output_tokens > MAX_OUTPUT_TOKENS:
            gaps.append(SourceGap(obligation_id="composition", reason_code="evidence_limit_exceeded"))
            return self._answer(
                "review_required", "Usage vượt trần đã cấu hình; kết quả được giữ để kiểm tra.",
                plan, auth, tuple(accepted), tuple(derived_all), tuple(gaps), model_call, source_call_count,
            )
        evidence_by_id: dict[str, AcceptedSourceEvidence | DerivedEvidence] = {}
        for item in tuple(accepted_for_composition) + derived_for_composition:
            evidence_id = item.candidate.evidence_id if isinstance(item, AcceptedSourceEvidence) else item.evidence_id
            evidence_by_id[evidence_id] = item
        valid_claims = tuple(
            claim for claim in draft.claims
            if type(claim) is ClaimDraft and _claim_is_supported(claim, plan, evidence_by_id)
        )
        if len(valid_claims) != len(draft.claims):
            gaps.append(SourceGap(obligation_id="composition", reason_code="composition_invalid"))
        return self._answer(
            self._answer_state(plan, tuple(accepted), tuple(derived_all), tuple(gaps), valid_claims),
            _render_answer(valid_claims, tuple(gaps)), plan, auth,
            tuple(accepted), tuple(derived_all), tuple(gaps), model_call, source_call_count,
            claims=valid_claims,
        )

    @staticmethod
    def _requires_complete_relation_set(obligation: ComplexObligation) -> bool:
        folded = obligation.query_text.lower()
        return any(token in folded for token in ("mọi quan hệ", "tất cả quan hệ", "toàn bộ quan hệ", "all relationships", "every relationship"))

    @staticmethod
    def _answer_state(
        plan: ComplexChatPlan,
        accepted: tuple[AcceptedSourceEvidence, ...],
        derived: tuple[DerivedEvidence, ...],
        gaps: tuple[SourceGap, ...],
        claims: tuple[ClaimDraft, ...],
    ) -> str:
        if not claims:
            return "insufficient"
        source_by_id = {item.candidate.evidence_id: item.candidate for item in accepted}
        derived_by_id = {item.evidence_id: item for item in derived}
        complete = True
        for obligation in (item for item in plan.obligations if item.required):
            obligation_claims = [claim for claim in claims if claim.obligation_id == obligation.obligation_id]
            cited_ids = {evidence_id for claim in obligation_claims for evidence_id in claim.evidence_ids}
            if obligation.kind in {"metric", "document", "relationship"}:
                eligible = [
                    candidate for candidate in source_by_id.values()
                    if candidate.obligation_id == obligation.obligation_id
                    and candidate.coverage == "exact"
                ]
                if obligation.kind == "relationship" and len(plan.entities) == 2:
                    requested_pair = set(plan.entities)
                    eligible = [
                        candidate for candidate in eligible
                        if {candidate.graph_subject, candidate.graph_object} == requested_pair
                    ]
                if not any(candidate.evidence_id in cited_ids for candidate in eligible):
                    complete = False
                    break
            elif obligation.kind == "calculation":
                eligible_derived = [
                    item for item in derived_by_id.values()
                    if item.obligation_id == obligation.obligation_id
                    and item.entity_id in obligation.entities
                ]
                if not any(item.evidence_id in cited_ids for item in eligible_derived):
                    complete = False
                    break
            else:
                complete = False
                break
        if complete and not gaps:
            return "conditional" if any(item.kind == "interpretation" for item in claims) else "full"
        return "partial"

    @staticmethod
    def _answer(
        state: str,
        text: str,
        plan: ComplexChatPlan,
        auth: AuthorizationContext,
        accepted: tuple[AcceptedSourceEvidence, ...],
        derived: tuple[DerivedEvidence, ...],
        gaps: tuple[SourceGap, ...],
        model_call: dict[str, Any],
        source_call_count: int,
        *,
        claims: tuple[ClaimDraft, ...] = (),
        extra: dict[str, Any] | None = None,
    ) -> Answer:
        evidence = tuple(accepted_to_receipt(item) for item in accepted) + tuple(_derived_receipt(item) for item in derived)
        serialized_claims = tuple({
            "claim_id": item.claim_id,
            "obligation_id": item.obligation_id,
            "kind": item.kind,
            "text": item.text,
            "evidence_ids": list(item.evidence_ids),
            "value": item.value,
            "unit": item.unit,
        } for item in claims)
        route_metadata: dict[str, Any] = {
            "complex_chat": {
                "enabled": True,
                "version": "r4-complex-chat/v1",
                "plan_id": plan.plan_id,
                "request_hash": plan.request_hash,
                "intent": plan.intent,
                "entities": list(plan.entities),
                "periods": list(plan.periods),
                "requested_as_of": plan.requested_as_of.isoformat() if plan.requested_as_of else None,
                "source_call_count": source_call_count,
                "model_calls": 1 if model_call.get("called") else 0,
                "model_call": dict(model_call),
                "fixture": bool(model_call.get("fixture", False)),
                "semantic_quality_evaluated": False,
                "semantic_status": "conditional_unverified" if any(item.kind == "interpretation" for item in claims) else "not_present",
                "gaps": [
                    {"obligation_id": item.obligation_id, "reason_code": item.reason_code,
                     "source_kind": item.source_kind, "coverage": item.coverage}
                    for item in gaps
                ],
                "obligations": [
                    {"obligation_id": item.obligation_id, "kind": item.kind,
                     "metric_key": item.metric_key, "entities": list(item.entities),
                     "periods": list(item.periods), "depends_on": list(item.depends_on),
                     "required": item.required}
                    for item in plan.obligations
                ],
            },
        }
        if extra:
            route_metadata["complex_chat"].update(extra)
        degradation = None
        if gaps:
            if state in {"partial", "full", "conditional"}:
                degradation = "obligations_incomplete"
            elif state == "insufficient":
                degradation = "no_eligible_coverage"
            else:
                degradation = "insufficient_data"
        return Answer(
            state=state, text=text, capability_id="complex_question_answer", claims=serialized_claims,
            evidence=evidence, degradation=degradation, routing_metadata=route_metadata,
        )
