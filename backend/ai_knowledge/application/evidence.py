from __future__ import annotations

import hashlib
import time
import uuid
from dataclasses import dataclass
from enum import StrEnum

from ai_knowledge.application.coverage import (
    AnswerabilityDecision,
    CoverageGatedKnowledgeSearchService,
    CoverageGatedRetrievalResult,
    RetrievalRequest,
)
from ai_knowledge.application.hybrid import HybridRetrievalResult


class EvidenceSufficiencyStatus(StrEnum):
    SUFFICIENT = "sufficient"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    REVIEW_REQUIRED = "review_required"


class EvidenceVerifierStatus(StrEnum):
    NOT_RUN = "not_run"
    VERIFIED = "verified"
    NOT_FOUND = "not_found"


class EvidenceSufficiencyReason(StrEnum):
    COVERAGE_DENIED = "coverage_denied"
    NO_CANDIDATES = "no_candidates"
    RETRIEVAL_SCOPE_VIOLATION = "retrieval_scope_violation"
    VERIFIER_NOT_RUN = "verifier_not_run"
    VERIFIER_IDENTITY_REQUIRED = "verifier_identity_required"
    VERIFIED_SUPPORT_PRESENT = "verified_support_present"
    VERIFIED_SUPPORT_NOT_RETRIEVED = "verified_support_not_retrieved"
    VERIFIED_SUPPORT_NOT_FOUND = "verified_support_not_found"


@dataclass(frozen=True)
class EvidenceSufficiencyDecision:
    status: EvidenceSufficiencyStatus
    reason_codes: tuple[EvidenceSufficiencyReason, ...]
    verifier_status: EvidenceVerifierStatus
    verifier_id: str | None = None
    supporting_chunk_ids: tuple[str, ...] = ()
    candidate_count: int = 0
    scope_violation_count: int = 0

    @property
    def publishable(self) -> bool:
        return self.status == EvidenceSufficiencyStatus.SUFFICIENT

    def as_dict(self) -> dict:
        return {
            "status": self.status.value,
            "reason_codes": [reason.value for reason in self.reason_codes],
            "verifier_status": self.verifier_status.value,
            "verifier_id": self.verifier_id,
            "supporting_chunk_ids": list(self.supporting_chunk_ids),
            "candidate_count": self.candidate_count,
            "scope_violation_count": self.scope_violation_count,
        }


class EvidenceSufficiencyPolicy:
    """Fail-closed evidence gate independent from retrieval similarity scores.

    Retrieval scores rank candidates; they do not prove that a candidate supports
    a claim. A request becomes publishable only after an explicit verifier has
    identified supporting chunks inside the bounded, scope-valid evidence set.
    """

    def decide(
        self,
        coverage: AnswerabilityDecision,
        retrieval: HybridRetrievalResult | None,
        *,
        verifier_status: EvidenceVerifierStatus = EvidenceVerifierStatus.NOT_RUN,
        verifier_id: str | None = None,
        verified_support_chunk_ids: tuple[str, ...] = (),
    ) -> EvidenceSufficiencyDecision:
        normalized_verifier_id = str(verifier_id or "").strip() or None
        if not coverage.retrievable:
            return EvidenceSufficiencyDecision(
                status=EvidenceSufficiencyStatus.INSUFFICIENT_EVIDENCE,
                reason_codes=(EvidenceSufficiencyReason.COVERAGE_DENIED,),
                verifier_status=verifier_status,
                verifier_id=normalized_verifier_id,
            )

        candidates = tuple(retrieval.chunks) if retrieval is not None else ()
        if not candidates:
            return EvidenceSufficiencyDecision(
                status=EvidenceSufficiencyStatus.INSUFFICIENT_EVIDENCE,
                reason_codes=(EvidenceSufficiencyReason.NO_CANDIDATES,),
                verifier_status=verifier_status,
                verifier_id=normalized_verifier_id,
            )

        scope_violations = self._scope_violation_count(coverage, retrieval)
        if scope_violations:
            return EvidenceSufficiencyDecision(
                status=EvidenceSufficiencyStatus.INSUFFICIENT_EVIDENCE,
                reason_codes=(EvidenceSufficiencyReason.RETRIEVAL_SCOPE_VIOLATION,),
                verifier_status=verifier_status,
                verifier_id=normalized_verifier_id,
                candidate_count=len(candidates),
                scope_violation_count=scope_violations,
            )

        if verifier_status != EvidenceVerifierStatus.NOT_RUN and normalized_verifier_id is None:
            return EvidenceSufficiencyDecision(
                status=EvidenceSufficiencyStatus.REVIEW_REQUIRED,
                reason_codes=(EvidenceSufficiencyReason.VERIFIER_IDENTITY_REQUIRED,),
                verifier_status=verifier_status,
                candidate_count=len(candidates),
            )

        candidate_ids = {row.chunk.chunk_id for row in candidates}
        verified_ids = tuple(dict.fromkeys(verified_support_chunk_ids))
        missing_verified_ids = tuple(chunk_id for chunk_id in verified_ids if chunk_id not in candidate_ids)
        if verifier_status == EvidenceVerifierStatus.VERIFIED:
            if verified_ids and not missing_verified_ids:
                return EvidenceSufficiencyDecision(
                    status=EvidenceSufficiencyStatus.SUFFICIENT,
                    reason_codes=(EvidenceSufficiencyReason.VERIFIED_SUPPORT_PRESENT,),
                    verifier_status=verifier_status,
                    verifier_id=normalized_verifier_id,
                    supporting_chunk_ids=verified_ids,
                    candidate_count=len(candidates),
                )
            return EvidenceSufficiencyDecision(
                status=EvidenceSufficiencyStatus.INSUFFICIENT_EVIDENCE,
                reason_codes=(EvidenceSufficiencyReason.VERIFIED_SUPPORT_NOT_RETRIEVED,),
                verifier_status=verifier_status,
                verifier_id=normalized_verifier_id,
                candidate_count=len(candidates),
            )
        if verifier_status == EvidenceVerifierStatus.NOT_FOUND:
            return EvidenceSufficiencyDecision(
                status=EvidenceSufficiencyStatus.INSUFFICIENT_EVIDENCE,
                reason_codes=(EvidenceSufficiencyReason.VERIFIED_SUPPORT_NOT_FOUND,),
                verifier_status=verifier_status,
                verifier_id=normalized_verifier_id,
                candidate_count=len(candidates),
            )
        return EvidenceSufficiencyDecision(
            status=EvidenceSufficiencyStatus.REVIEW_REQUIRED,
            reason_codes=(EvidenceSufficiencyReason.VERIFIER_NOT_RUN,),
            verifier_status=verifier_status,
            verifier_id=normalized_verifier_id,
            candidate_count=len(candidates),
        )

    @staticmethod
    def _scope_violation_count(
        coverage: AnswerabilityDecision,
        retrieval: HybridRetrievalResult,
    ) -> int:
        expected_versions = set(coverage.matched_version_ids)
        retrieval_filter = coverage.retrieval_filter
        violations = 0
        for row in retrieval.chunks:
            chunk = row.chunk
            invalid = chunk.document_version_id not in expected_versions
            if retrieval_filter is not None:
                invalid = invalid or (
                    retrieval_filter.ticker is not None
                    and chunk.ticker.upper() != retrieval_filter.ticker.upper()
                )
                invalid = invalid or (
                    retrieval_filter.period_end is not None
                    and chunk.period_end != retrieval_filter.period_end.isoformat()
                )
                invalid = invalid or (
                    retrieval_filter.report_type is not None
                    and chunk.report_type != retrieval_filter.report_type
                )
                invalid = invalid or (
                    retrieval_filter.consolidated is not None
                    and chunk.consolidated != retrieval_filter.consolidated
                )
            violations += int(invalid)
        return violations


@dataclass(frozen=True)
class RetrievalTrace:
    trace_id: str
    query_sha256: str
    index_id: str
    elapsed_ms: float
    coverage_decision: AnswerabilityDecision
    evidence_decision: EvidenceSufficiencyDecision
    retrieval: HybridRetrievalResult | None
    retrieval_config: dict

    def as_dict(self) -> dict:
        candidates = []
        if self.retrieval is not None:
            for row in self.retrieval.chunks:
                chunk = row.chunk
                candidates.append(
                    {
                        "chunk_id": chunk.chunk_id,
                        "document_version_id": chunk.document_version_id,
                        "ticker": chunk.ticker,
                        "period_end": chunk.period_end,
                        "report_type": chunk.report_type,
                        "consolidated": chunk.consolidated,
                        "page_start": chunk.page_start,
                        "page_end": chunk.page_end,
                        "section_path": chunk.section_path,
                        "section_type": chunk.section_type,
                        "fusion_score": row.fusion_score,
                        "lexical_rank": row.lexical_rank,
                        "lexical_score": row.lexical_score,
                        "vector_rank": row.vector_rank,
                        "vector_similarity": row.vector_similarity,
                        "matched_channels": list(row.matched_channels),
                    }
                )
        retrieval_summary = None
        if self.retrieval is not None:
            retrieval_summary = {
                "lexical_count": self.retrieval.lexical_count,
                "vector_count": self.retrieval.vector_count,
                "max_lexical_score": self.retrieval.max_lexical_score,
                "max_vector_similarity": self.retrieval.max_vector_similarity,
                "legacy_score_gate_diagnostic": self.retrieval.insufficient_evidence,
            }
        return {
            "schema": "ai-knowledge-retrieval-trace/v1",
            "trace_id": self.trace_id,
            "query_sha256": self.query_sha256,
            "index_id": self.index_id,
            "elapsed_ms": round(self.elapsed_ms, 3),
            "coverage_decision": self.coverage_decision.as_dict(),
            "evidence_decision": self.evidence_decision.as_dict(),
            "retrieval_config": self.retrieval_config,
            "retrieval_summary": retrieval_summary,
            "candidates": candidates,
        }


@dataclass(frozen=True)
class EvidenceGatedRetrievalResult:
    result: CoverageGatedRetrievalResult
    evidence_decision: EvidenceSufficiencyDecision
    trace: RetrievalTrace


class EvidenceGatedKnowledgeSearchService:
    """Adds a server-side trace and explicit evidence gate to covered retrieval."""

    _TRACE_OPTION_ALLOWLIST = frozenset(
        {
            "limit",
            "channel_limit",
            "lexical_weight",
            "vector_weight",
            "rrf_k",
            "insufficient_lexical_threshold",
            "insufficient_similarity_threshold",
        }
    )

    def __init__(self, coverage_gated_service: CoverageGatedKnowledgeSearchService):
        self.coverage_gated_service = coverage_gated_service
        self.evidence_policy = EvidenceSufficiencyPolicy()

    def search(
        self,
        request: RetrievalRequest,
        query_embedding_provider,
        *,
        index_id: str,
        verifier_status: EvidenceVerifierStatus = EvidenceVerifierStatus.NOT_RUN,
        verifier_id: str | None = None,
        verified_support_chunk_ids: tuple[str, ...] = (),
        **retrieval_options,
    ) -> EvidenceGatedRetrievalResult:
        started = time.perf_counter()
        result = self.coverage_gated_service.search(
            request,
            query_embedding_provider,
            index_id=index_id,
            **retrieval_options,
        )
        evidence_decision = self.evidence_policy.decide(
            result.decision,
            result.retrieval,
            verifier_status=verifier_status,
            verifier_id=verifier_id,
            verified_support_chunk_ids=verified_support_chunk_ids,
        )
        trace = RetrievalTrace(
            trace_id=str(uuid.uuid4()),
            query_sha256=hashlib.sha256(request.query.encode("utf-8")).hexdigest(),
            index_id=index_id,
            elapsed_ms=(time.perf_counter() - started) * 1000,
            coverage_decision=result.decision,
            evidence_decision=evidence_decision,
            retrieval=result.retrieval,
            retrieval_config={
                key: value
                for key, value in retrieval_options.items()
                if key in self._TRACE_OPTION_ALLOWLIST
                and (value is None or isinstance(value, (bool, int, float, str)))
            },
        )
        return EvidenceGatedRetrievalResult(
            result=result,
            evidence_decision=evidence_decision,
            trace=trace,
        )
