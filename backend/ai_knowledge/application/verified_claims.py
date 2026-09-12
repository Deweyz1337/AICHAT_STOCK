from __future__ import annotations

import hashlib
from dataclasses import dataclass, replace
from enum import StrEnum

from ai_knowledge.application.table_execution import (
    ExecutionResult,
    ExecutionStatus,
    ExecutionValue,
)
from ai_knowledge.application.typed_tables import TypedValueStatus


VERIFIED_FINANCIAL_CLAIM_SCHEMA_VERSION = "verified-financial-claim/v2"


class ClaimStatus(StrEnum):
    ACCEPTED = "accepted"
    REJECTED = "rejected"


def _claim_id(
    *,
    claim_type: str,
    subject: str,
    predicate: str,
    value: str,
    unit: str,
    period: str,
    scope: str,
    source_cell_ids: tuple[str, ...],
) -> str:
    payload = "\x1f".join(
        (
            VERIFIED_FINANCIAL_CLAIM_SCHEMA_VERSION,
            claim_type,
            subject,
            predicate,
            value,
            unit,
            period,
            scope,
            *sorted(set(source_cell_ids)),
        )
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class VerifiedFinancialClaim:
    claim_id: str
    claim_type: str
    subject: str
    predicate: str
    value: str
    unit: str
    period: str
    scope: str
    source_cell_ids: tuple[str, ...]
    execution_trace_id: str
    status: ClaimStatus
    verification_reasons: tuple[str, ...]
    schema_version: str = VERIFIED_FINANCIAL_CLAIM_SCHEMA_VERSION

    @classmethod
    def create(
        cls,
        *,
        claim_type: str,
        subject: str,
        predicate: str,
        value: str,
        unit: str,
        period: str,
        scope: str,
        source_cell_ids: tuple[str, ...],
        execution_trace_id: str,
    ) -> VerifiedFinancialClaim:
        evidence = tuple(sorted(set(source_cell_ids)))
        return cls(
            claim_id=_claim_id(
                claim_type=claim_type,
                subject=subject,
                predicate=predicate,
                value=value,
                unit=unit,
                period=period,
                scope=scope,
                source_cell_ids=evidence,
            ),
            claim_type=claim_type,
            subject=subject,
            predicate=predicate,
            value=value,
            unit=unit,
            period=period,
            scope=scope,
            source_cell_ids=evidence,
            execution_trace_id=execution_trace_id,
            status=ClaimStatus.REJECTED,
            verification_reasons=("not_verified",),
        )

    def as_dict(self) -> dict:
        return {
            "schema_version": self.schema_version,
            "claim_id": self.claim_id,
            "claim_type": self.claim_type,
            "subject": self.subject,
            "predicate": self.predicate,
            "value": self.value,
            "unit": self.unit,
            "period": self.period,
            "scope": self.scope,
            "source_cell_ids": list(self.source_cell_ids),
            "execution_trace_id": self.execution_trace_id,
            "status": self.status.value,
            "verification_reasons": list(self.verification_reasons),
        }


@dataclass(frozen=True)
class VerifiedClaimLedger:
    execution_trace_id: str
    claims: tuple[VerifiedFinancialClaim, ...]

    @property
    def publishable(self) -> tuple[VerifiedFinancialClaim, ...]:
        return tuple(
            claim
            for claim in self.claims
            if claim.status == ClaimStatus.ACCEPTED
        )

    @classmethod
    def from_execution(
        cls,
        execution: ExecutionResult,
    ) -> VerifiedClaimLedger:
        cells_by_id = {cell.cell_id: cell for cell in execution.cells}
        evidence_by_cell_id = {
            evidence.cell_id: evidence for evidence in execution.evidence
        }
        claims: dict[str, VerifiedFinancialClaim] = {}
        for value in execution.values:
            source_cells = tuple(
                cells_by_id[cell_id]
                for cell_id in value.source_cell_ids
                if cell_id in cells_by_id
            )
            subjects = []
            for cell in source_cells:
                if not cell.row_path:
                    continue
                row_subject = " / ".join(cell.row_path)
                leaf = cell.row_path[-1].strip(" *-+").casefold()
                evidence = evidence_by_cell_id.get(cell.cell_id)
                if (
                    leaf in {"cộng", "tổng cộng", "total"}
                    and evidence is not None
                    and evidence.table_title
                ):
                    # Continuation tables may attach the grand-total row to
                    # the last visible group.  The total belongs to the table,
                    # not that lender/group, so publish the table title plus
                    # the literal total label.
                    row_subject = f"{evidence.table_title} / {cell.row_path[-1]}"
                if row_subject not in subjects:
                    subjects.append(row_subject)
            subject = " / ".join(subjects)
            claim = VerifiedFinancialClaim.create(
                claim_type="derived" if value.derived else "observed",
                subject=subject,
                predicate=value.measure,
                value=value.normalized_value,
                unit=value.unit,
                period=value.period,
                scope=value.scope,
                source_cell_ids=value.source_cell_ids,
                execution_trace_id=execution.trace.trace_id,
            )
            verified = cls.verify(claim, execution)
            claims.setdefault(verified.claim_id, verified)
        return cls(
            execution_trace_id=execution.trace.trace_id,
            claims=tuple(claims.values()),
        )

    @staticmethod
    def verify(
        claim: VerifiedFinancialClaim,
        execution: ExecutionResult,
    ) -> VerifiedFinancialClaim:
        reasons: list[str] = []
        if execution.status != ExecutionStatus.READY:
            reasons.append("execution_not_ready")
        if not claim.execution_trace_id:
            reasons.append("missing_execution_trace")
        elif claim.execution_trace_id != execution.trace.trace_id:
            reasons.append("execution_trace_mismatch")
        if not claim.source_cell_ids:
            reasons.append("missing_source_cells")
        input_ids = set(execution.trace.input_cell_ids)
        if any(cell_id not in input_ids for cell_id in claim.source_cell_ids):
            reasons.append("source_cell_outside_execution_input")
        cell_by_id = {cell.cell_id: cell for cell in execution.cells}
        publishable_statuses = {
            TypedValueStatus.NUMERIC,
            TypedValueStatus.ZERO_EXPLICIT,
            TypedValueStatus.SUBTOTAL,
            TypedValueStatus.DERIVED,
        }
        if any(
            cell_id not in cell_by_id
            or cell_by_id[cell_id].status not in publishable_statuses
            for cell_id in claim.source_cell_ids
        ):
            reasons.append("source_cell_not_publishable")
        matching_value = next(
            (
                value
                for value in execution.values
                if VerifiedClaimLedger._matches_value(claim, value)
            ),
            None,
        )
        if matching_value is None:
            reasons.append("claim_not_supported_by_execution_output")
        return replace(
            claim,
            status=(
                ClaimStatus.REJECTED if reasons else ClaimStatus.ACCEPTED
            ),
            verification_reasons=tuple(reasons or ("verified",)),
        )

    @staticmethod
    def _matches_value(
        claim: VerifiedFinancialClaim,
        value: ExecutionValue,
    ) -> bool:
        return (
            claim.claim_type == ("derived" if value.derived else "observed")
            and claim.predicate == value.measure
            and claim.value == value.normalized_value
            and claim.unit == value.unit
            and claim.period == value.period
            and claim.scope == value.scope
            and set(claim.source_cell_ids) == set(value.source_cell_ids)
        )
