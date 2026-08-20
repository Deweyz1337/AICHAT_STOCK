from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from enum import StrEnum

from ai_knowledge.application.coverage import AnswerabilityDecision
from ai_knowledge.application.evidence import (
    EvidenceSufficiencyDecision,
    EvidenceSufficiencyPolicy,
    EvidenceVerifierStatus,
)
from ai_knowledge.application.hybrid import HybridRetrievalResult
from ai_knowledge.application.ports import RetrievedChunk


class ClaimVerificationStatus(StrEnum):
    VERIFIED = "verified"
    NOT_FOUND = "not_found"
    REVIEW_REQUIRED = "review_required"


class ClaimVerificationReason(StrEnum):
    EXACT_EXTRACT_PRESENT = "exact_extract_present"
    EXACT_EXTRACT_NOT_FOUND = "exact_extract_not_found"
    EMPTY_CLAIM = "empty_claim"
    CLAIM_TOO_SHORT = "claim_too_short"
    CLAIM_TOO_LONG = "claim_too_long"
    NO_CANDIDATES = "no_candidates"


@dataclass(frozen=True)
class ExtractiveCitation:
    citation_id: str
    chunk_id: str
    document_version_id: str
    ticker: str
    period_end: str
    page_start: int | None
    page_end: int | None
    section_path: str
    source_file: str
    quote: str
    character_start: int
    character_end: int

    def as_dict(self) -> dict:
        return {
            "citation_id": self.citation_id,
            "chunk_id": self.chunk_id,
            "document_version_id": self.document_version_id,
            "ticker": self.ticker,
            "period_end": self.period_end,
            "page_start": self.page_start,
            "page_end": self.page_end,
            "section_path": self.section_path,
            "source_file": self.source_file,
            "quote": self.quote,
            "character_start": self.character_start,
            "character_end": self.character_end,
        }


@dataclass(frozen=True)
class ClaimVerificationResult:
    claim_id: str
    claim_sha256: str
    status: ClaimVerificationStatus
    reason_codes: tuple[ClaimVerificationReason, ...]
    verifier_id: str
    candidate_count: int
    citations: tuple[ExtractiveCitation, ...] = ()

    @property
    def supporting_chunk_ids(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(citation.chunk_id for citation in self.citations))

    def as_dict(self) -> dict:
        return {
            "schema": "ai-knowledge-claim-verification/v1",
            "claim_id": self.claim_id,
            "claim_sha256": self.claim_sha256,
            "status": self.status.value,
            "reason_codes": [reason.value for reason in self.reason_codes],
            "verifier_id": self.verifier_id,
            "candidate_count": self.candidate_count,
            "citations": [citation.as_dict() for citation in self.citations],
        }


class ExactExtractClaimVerifier:
    """Verifies only raw excerpts found inside the bounded retrieval set.

    This deliberately rejects paraphrases. It proves extract/citation binding,
    not semantic entailment, arithmetic or financial interpretation.
    """

    verifier_id = "exact-extract-claim-verifier/v1"

    def __init__(self, *, minimum_length: int = 12, maximum_length: int = 600, max_citations: int = 3):
        if minimum_length < 1 or maximum_length < minimum_length or max_citations < 1:
            raise ValueError("Invalid exact-extract verifier limits")
        self.minimum_length = minimum_length
        self.maximum_length = maximum_length
        self.max_citations = max_citations

    def verify(
        self,
        *,
        claim_id: str,
        claim_text: str,
        candidates: tuple[RetrievedChunk, ...],
    ) -> ClaimVerificationResult:
        normalized_claim_id = str(claim_id or "").strip()
        if not normalized_claim_id or len(normalized_claim_id) > 160:
            raise ValueError("claim_id must contain 1-160 characters")
        claim = str(claim_text or "").strip()
        claim_sha256 = hashlib.sha256(claim.encode("utf-8")).hexdigest()
        base = {
            "claim_id": normalized_claim_id,
            "claim_sha256": claim_sha256,
            "verifier_id": self.verifier_id,
            "candidate_count": len(candidates),
        }
        if not claim:
            return ClaimVerificationResult(
                **base,
                status=ClaimVerificationStatus.REVIEW_REQUIRED,
                reason_codes=(ClaimVerificationReason.EMPTY_CLAIM,),
            )
        if len(claim) < self.minimum_length:
            return ClaimVerificationResult(
                **base,
                status=ClaimVerificationStatus.REVIEW_REQUIRED,
                reason_codes=(ClaimVerificationReason.CLAIM_TOO_SHORT,),
            )
        if len(claim) > self.maximum_length:
            return ClaimVerificationResult(
                **base,
                status=ClaimVerificationStatus.REVIEW_REQUIRED,
                reason_codes=(ClaimVerificationReason.CLAIM_TOO_LONG,),
            )
        if not candidates:
            return ClaimVerificationResult(
                **base,
                status=ClaimVerificationStatus.NOT_FOUND,
                reason_codes=(ClaimVerificationReason.NO_CANDIDATES,),
            )

        citations = []
        for chunk in candidates:
            offset = chunk.content.find(claim)
            if offset < 0:
                continue
            end = offset + len(claim)
            identity = f"{self.verifier_id}\0{chunk.chunk_id}\0{offset}\0{end}\0{claim_sha256}"
            citations.append(
                ExtractiveCitation(
                    citation_id=hashlib.sha256(identity.encode("utf-8")).hexdigest(),
                    chunk_id=chunk.chunk_id,
                    document_version_id=chunk.document_version_id,
                    ticker=chunk.ticker,
                    period_end=chunk.period_end,
                    page_start=chunk.page_start,
                    page_end=chunk.page_end,
                    section_path=chunk.section_path,
                    source_file=chunk.source_file,
                    quote=chunk.content[offset:end],
                    character_start=offset,
                    character_end=end,
                )
            )
            if len(citations) >= self.max_citations:
                break
        if citations:
            return ClaimVerificationResult(
                **base,
                status=ClaimVerificationStatus.VERIFIED,
                reason_codes=(ClaimVerificationReason.EXACT_EXTRACT_PRESENT,),
                citations=tuple(citations),
            )
        return ClaimVerificationResult(
            **base,
            status=ClaimVerificationStatus.NOT_FOUND,
            reason_codes=(ClaimVerificationReason.EXACT_EXTRACT_NOT_FOUND,),
        )


@dataclass(frozen=True)
class CitationGatedClaimResult:
    verification: ClaimVerificationResult
    evidence_decision: EvidenceSufficiencyDecision


class ExtractiveClaimEvidenceService:
    """Binds exact extraction to the existing fail-closed evidence policy."""

    def __init__(self, verifier: ExactExtractClaimVerifier | None = None):
        self.verifier = verifier or ExactExtractClaimVerifier()
        self.evidence_policy = EvidenceSufficiencyPolicy()

    def verify(
        self,
        coverage: AnswerabilityDecision,
        retrieval: HybridRetrievalResult | None,
        *,
        claim_id: str,
        claim_text: str,
    ) -> CitationGatedClaimResult:
        candidates = tuple(row.chunk for row in retrieval.chunks) if retrieval is not None else ()
        verification = self.verifier.verify(
            claim_id=claim_id,
            claim_text=claim_text,
            candidates=candidates,
        )
        verifier_status = {
            ClaimVerificationStatus.VERIFIED: EvidenceVerifierStatus.VERIFIED,
            ClaimVerificationStatus.NOT_FOUND: EvidenceVerifierStatus.NOT_FOUND,
            ClaimVerificationStatus.REVIEW_REQUIRED: EvidenceVerifierStatus.NOT_RUN,
        }[verification.status]
        decision = self.evidence_policy.decide(
            coverage,
            retrieval,
            verifier_status=verifier_status,
            verifier_id=verification.verifier_id,
            verified_support_chunk_ids=verification.supporting_chunk_ids,
        )
        return CitationGatedClaimResult(verification=verification, evidence_decision=decision)


class ExtractiveAnswerStatus(StrEnum):
    READY = "ready"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    REVIEW_REQUIRED = "review_required"


@dataclass(frozen=True)
class ExtractiveClaimDraft:
    claim_id: str
    text: str


@dataclass(frozen=True)
class ExtractiveAnswerClaim:
    claim_id: str
    text: str
    verification: ClaimVerificationResult
    evidence_decision: EvidenceSufficiencyDecision

    def as_dict(self) -> dict:
        return {
            "claim_id": self.claim_id,
            "text": self.text,
            "verification": self.verification.as_dict(),
            "evidence_decision": self.evidence_decision.as_dict(),
        }


@dataclass(frozen=True)
class ExtractiveDocumentAnswer:
    answer_id: str
    status: ExtractiveAnswerStatus
    claims: tuple[ExtractiveAnswerClaim, ...]

    @property
    def publishable(self) -> bool:
        return self.status == ExtractiveAnswerStatus.READY

    def as_dict(self) -> dict:
        return {
            "schema": "ai-knowledge-extractive-document-answer/v1",
            "answer_id": self.answer_id,
            "status": self.status.value,
            "publishable": self.publishable,
            "claims": [claim.as_dict() for claim in self.claims],
        }


class ExtractiveDocumentAnswerService:
    """Builds an atomic answer only from independently verified raw extracts."""

    def __init__(self, claim_service: ExtractiveClaimEvidenceService | None = None):
        self.claim_service = claim_service or ExtractiveClaimEvidenceService()

    def compose(
        self,
        coverage: AnswerabilityDecision,
        retrieval: HybridRetrievalResult | None,
        drafts: tuple[ExtractiveClaimDraft, ...],
    ) -> ExtractiveDocumentAnswer:
        if not drafts:
            return ExtractiveDocumentAnswer(
                answer_id=self._answer_id(()),
                status=ExtractiveAnswerStatus.REVIEW_REQUIRED,
                claims=(),
            )
        if len(drafts) > 10:
            raise ValueError("Extractive answers are limited to 10 claims")
        ids = [str(draft.claim_id).strip() for draft in drafts]
        if len(set(ids)) != len(ids):
            raise ValueError("Extractive answer claim IDs must be unique")
        texts = [str(draft.text or "").strip() for draft in drafts]
        if any(not text or len(text) > 600 for text in texts):
            raise ValueError("Extractive answer claim text must contain 1-600 characters")
        claims = []
        for draft in drafts:
            result = self.claim_service.verify(
                coverage,
                retrieval,
                claim_id=draft.claim_id,
                claim_text=draft.text,
            )
            claims.append(
                ExtractiveAnswerClaim(
                    claim_id=str(draft.claim_id).strip(),
                    text=str(draft.text).strip(),
                    verification=result.verification,
                    evidence_decision=result.evidence_decision,
                )
            )
        if all(claim.evidence_decision.publishable for claim in claims):
            status = ExtractiveAnswerStatus.READY
        elif any(
            claim.evidence_decision.status.value == "insufficient_evidence" for claim in claims
        ):
            status = ExtractiveAnswerStatus.INSUFFICIENT_EVIDENCE
        else:
            status = ExtractiveAnswerStatus.REVIEW_REQUIRED
        return ExtractiveDocumentAnswer(
            answer_id=self._answer_id(tuple(claims)),
            status=status,
            claims=tuple(claims),
        )

    @staticmethod
    def _answer_id(claims: tuple[ExtractiveAnswerClaim, ...]) -> str:
        payload = [
            {
                "claim_id": claim.claim_id,
                "claim_sha256": claim.verification.claim_sha256,
                "supporting_chunk_ids": claim.verification.supporting_chunk_ids,
            }
            for claim in claims
        ]
        canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
