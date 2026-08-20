from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Callable

from ai_knowledge.application.hybrid import HybridRetrievalResult
from ai_knowledge.application.ports import RetrievalFilter


class KnowledgeObligation(StrEnum):
    FINANCIAL_DOCUMENT_EVIDENCE = "financial_document_evidence"
    STRUCTURED_FINANCIAL_FACT = "structured_financial_fact"
    LIVE_MARKET_DATA = "live_market_data"
    LIVE_EXTERNAL_DATA = "live_external_data"
    EXTERNAL_FORECAST = "external_forecast"
    RECOMMENDATION = "recommendation"


class AnswerabilityStatus(StrEnum):
    RETRIEVABLE = "retrievable"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"


class AnswerabilityReason(StrEnum):
    COVERED = "covered"
    TENANT_NOT_COVERED = "tenant_not_covered"
    CORPUS_NOT_COVERED = "corpus_not_covered"
    LOCALE_NOT_SUPPORTED = "locale_not_supported"
    TICKER_REQUIRED = "ticker_required"
    TICKER_NOT_COVERED = "ticker_not_covered"
    REPORT_TYPE_NOT_COVERED = "report_type_not_covered"
    CONSOLIDATION_SCOPE_NOT_COVERED = "consolidation_scope_not_covered"
    PERIOD_NOT_COVERED = "period_not_covered"
    POINT_IN_TIME_METADATA_UNAVAILABLE = "point_in_time_metadata_unavailable"
    ROUTE_TO_STRUCTURED_AUTHORITY = "route_to_structured_authority"
    REQUIRES_LIVE_MARKET_DATA = "requires_live_market_data"
    REQUIRES_LIVE_EXTERNAL_DATA = "requires_live_external_data"
    REQUIRES_EXTERNAL_FORECAST = "requires_external_forecast"
    REQUIRES_RECOMMENDATION_POLICY = "requires_recommendation_policy"
    OBLIGATION_NOT_SUPPORTED = "obligation_not_supported"


@dataclass(frozen=True)
class RetrievalRequest:
    query: str
    tenant_key: str
    corpus_id: str
    obligations: tuple[KnowledgeObligation, ...]
    ticker: str | None = None
    period_end: date | None = None
    report_type: str | None = None
    consolidated: bool | None = None
    locale: str = "vi"
    known_as_of: date | None = None


@dataclass(frozen=True)
class CoveredDocumentScope:
    version_id: str
    ticker: str
    period_end: date
    report_type: str
    consolidated: bool
    language: str


@dataclass(frozen=True)
class AnswerabilityDecision:
    status: AnswerabilityStatus
    reason_codes: tuple[AnswerabilityReason, ...]
    coverage_id: str
    coverage_manifest_sha256: str
    retrieval_filter: RetrievalFilter | None = None
    matched_version_ids: tuple[str, ...] = ()

    @property
    def retrievable(self) -> bool:
        return self.status == AnswerabilityStatus.RETRIEVABLE

    def as_dict(self) -> dict:
        retrieval_filter = None
        if self.retrieval_filter is not None:
            retrieval_filter = {
                "tenant_key": self.retrieval_filter.tenant_key,
                "corpus_id": self.retrieval_filter.corpus_id,
                "ticker": self.retrieval_filter.ticker,
                "period_end": (
                    self.retrieval_filter.period_end.isoformat()
                    if self.retrieval_filter.period_end
                    else None
                ),
                "report_type": self.retrieval_filter.report_type,
                "consolidated": self.retrieval_filter.consolidated,
                "answer_eligible_only": self.retrieval_filter.answer_eligible_only,
            }
        return {
            "status": self.status.value,
            "reason_codes": [reason.value for reason in self.reason_codes],
            "coverage_id": self.coverage_id,
            "coverage_manifest_sha256": self.coverage_manifest_sha256,
            "retrieval_filter": retrieval_filter,
            "matched_version_ids": list(self.matched_version_ids),
        }


@dataclass(frozen=True)
class CoverageGatedRetrievalResult:
    decision: AnswerabilityDecision
    retrieval: HybridRetrievalResult | None


class CorpusCoveragePolicy:
    """Deterministic corpus-scope gate over structured router obligations."""

    def __init__(self, manifest: dict):
        if manifest.get("schema") != "ai-knowledge-corpus-coverage/v1":
            raise ValueError("Unsupported corpus coverage schema")
        self.manifest = manifest
        self.coverage_id = str(manifest["coverage_id"])
        self.tenant_key = str(manifest["tenant_key"])
        self.corpus_id = str(manifest["corpus_id"])
        self.supported_locales = frozenset(str(value) for value in manifest["supported_query_locales"])
        self.ticker_required = bool(manifest.get("ticker_required", True))
        self.historical_known_as_of_supported = bool(
            manifest.get("temporal_policy", {}).get("historical_known_as_of_supported", False)
        )
        self.supported_obligations = frozenset(
            KnowledgeObligation(value) for value in manifest["supported_obligations"]
        )
        self.unsupported_reason = {
            KnowledgeObligation(key): AnswerabilityReason(value)
            for key, value in manifest.get("unsupported_obligation_reasons", {}).items()
        }
        self.documents = tuple(
            CoveredDocumentScope(
                version_id=str(row["version_id"]),
                ticker=str(row["ticker"]).upper(),
                period_end=date.fromisoformat(row["period_end"]),
                report_type=str(row["report_type"]),
                consolidated=bool(row["consolidated"]),
                language=str(row["language"]),
            )
            for row in manifest["documents"]
        )
        canonical = json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        self.manifest_sha256 = hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @classmethod
    def from_path(cls, path: Path) -> "CorpusCoveragePolicy":
        return cls(json.loads(path.resolve().read_text(encoding="utf-8")))

    def decide(self, request: RetrievalRequest) -> AnswerabilityDecision:
        reasons: list[AnswerabilityReason] = []
        if request.tenant_key != self.tenant_key:
            reasons.append(AnswerabilityReason.TENANT_NOT_COVERED)
        if request.corpus_id != self.corpus_id:
            reasons.append(AnswerabilityReason.CORPUS_NOT_COVERED)
        if request.locale not in self.supported_locales:
            reasons.append(AnswerabilityReason.LOCALE_NOT_SUPPORTED)
        if request.known_as_of is not None and not self.historical_known_as_of_supported:
            reasons.append(AnswerabilityReason.POINT_IN_TIME_METADATA_UNAVAILABLE)

        for obligation in request.obligations:
            if obligation not in self.supported_obligations:
                reasons.append(
                    self.unsupported_reason.get(obligation, AnswerabilityReason.OBLIGATION_NOT_SUPPORTED)
                )
        if not request.obligations:
            reasons.append(AnswerabilityReason.OBLIGATION_NOT_SUPPORTED)
        if reasons:
            return self._denied(reasons)

        ticker = str(request.ticker or "").strip().upper()
        if self.ticker_required and not ticker:
            return self._denied([AnswerabilityReason.TICKER_REQUIRED])
        scopes = tuple(row for row in self.documents if not ticker or row.ticker == ticker)
        if not scopes:
            return self._denied([AnswerabilityReason.TICKER_NOT_COVERED])

        if request.report_type:
            scopes = tuple(row for row in scopes if row.report_type == request.report_type)
            if not scopes:
                return self._denied([AnswerabilityReason.REPORT_TYPE_NOT_COVERED])
        if request.consolidated is not None:
            scopes = tuple(row for row in scopes if row.consolidated == request.consolidated)
            if not scopes:
                return self._denied([AnswerabilityReason.CONSOLIDATION_SCOPE_NOT_COVERED])
        if request.period_end:
            scopes = tuple(row for row in scopes if row.period_end == request.period_end)
            if not scopes:
                return self._denied([AnswerabilityReason.PERIOD_NOT_COVERED])
            resolved_period = request.period_end
        else:
            resolved_period = max(row.period_end for row in scopes)
            scopes = tuple(row for row in scopes if row.period_end == resolved_period)

        retrieval_filter = RetrievalFilter(
            tenant_key=request.tenant_key,
            corpus_id=request.corpus_id,
            ticker=ticker or None,
            period_end=resolved_period,
            report_type=request.report_type,
            consolidated=request.consolidated,
        )
        return AnswerabilityDecision(
            status=AnswerabilityStatus.RETRIEVABLE,
            reason_codes=(AnswerabilityReason.COVERED,),
            coverage_id=self.coverage_id,
            coverage_manifest_sha256=self.manifest_sha256,
            retrieval_filter=retrieval_filter,
            matched_version_ids=tuple(sorted(row.version_id for row in scopes)),
        )

    def _denied(self, reasons: list[AnswerabilityReason]) -> AnswerabilityDecision:
        return AnswerabilityDecision(
            status=AnswerabilityStatus.INSUFFICIENT_EVIDENCE,
            reason_codes=tuple(dict.fromkeys(reasons)),
            coverage_id=self.coverage_id,
            coverage_manifest_sha256=self.manifest_sha256,
        )


class CoverageGatedKnowledgeSearchService:
    """Runs embedding and retrieval only after the coverage policy permits it."""

    def __init__(self, coverage_policy: CorpusCoveragePolicy, retrieval_service):
        self.coverage_policy = coverage_policy
        self.retrieval_service = retrieval_service

    def search(
        self,
        request: RetrievalRequest,
        query_embedding_provider: Callable[[str], list[float]],
        *,
        index_id: str,
        **retrieval_options,
    ) -> CoverageGatedRetrievalResult:
        decision = self.coverage_policy.decide(request)
        if not decision.retrievable:
            return CoverageGatedRetrievalResult(decision=decision, retrieval=None)
        query_embedding = query_embedding_provider(request.query)
        retrieval = self.retrieval_service.search(
            request.query,
            query_embedding,
            decision.retrieval_filter,
            index_id=index_id,
            **retrieval_options,
        )
        return CoverageGatedRetrievalResult(decision=decision, retrieval=retrieval)
