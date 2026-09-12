"""Composition root for the Chat v2 application.

Keeping repository construction out of the HTTP view lets the Celery worker
execute the same application service without importing the delivery layer.
"""

from __future__ import annotations

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from ai_chat.application.executor import DeterministicExecutor
from ai_chat.application.service import ChatApplicationService
from ai_chat.infrastructure.repository import ChatTurnRepository
from ai_chat.infrastructure.clawdata import (
    ClawdataCorporateActionRepository,
    ClawdataFactorRankingRepository,
    ClawdataFactorRepository,
    ClawdataFinancialRepository,
    ClawdataMacroRepository,
    ClawdataMarketRepository,
    ClawdataMarketSnapshotRepository,
    ClawdataPerformanceRepository,
    ClawdataProfileRepository,
    ClawdataScreenerRepository,
    ClawdataValuationRepository,
)


def _document_repository():
    if not getattr(settings, "AI_CHAT_R2_DOCUMENT_ENABLED", False):
        return None
    if getattr(settings, "AI_KNOWLEDGE_TYPED_TABLE_QA_V2_ENABLED", False):
        from ai_chat.infrastructure.knowledge import DjangoFinancialNoteKnowledgeRepositoryV2

        return DjangoFinancialNoteKnowledgeRepositoryV2()
    from ai_chat.infrastructure.knowledge import DjangoFinancialNoteKnowledgeRepository

    return DjangoFinancialNoteKnowledgeRepository()


def _relationship_repository():
    if not getattr(settings, "AI_CHAT_R3_RELATIONSHIP_ENABLED", False):
        return None
    from ai_chat.infrastructure.graph import DjangoRelationshipKnowledgeRepository

    return DjangoRelationshipKnowledgeRepository()


def _semantic_planner():
    if not getattr(settings, "AI_CHAT_SEMANTIC_PLANNER_ENABLED", False):
        return None, "shadow", 0.75
    mode = str(getattr(settings, "AI_CHAT_SEMANTIC_PLANNER_MODE", "shadow")).lower()
    if mode not in {"shadow", "primary"}:
        raise ImproperlyConfigured(
            "AI_CHAT_SEMANTIC_PLANNER_MODE must be shadow or primary"
        )
    base_url = str(getattr(settings, "AI_CHAT_SEMANTIC_PLANNER_BASE_URL", "")).strip()
    api_key = str(getattr(settings, "AI_CHAT_SEMANTIC_PLANNER_API_KEY", "")).strip()
    model = str(getattr(settings, "AI_CHAT_SEMANTIC_PLANNER_MODEL", "")).strip()
    if not base_url or not api_key or not model:
        raise ImproperlyConfigured(
            "Enabled chatbot semantic planner requires its dedicated base URL, API key and model"
        )
    from ai_chat.infrastructure.semantic_planner import OpenAICompatibleSemanticPlanner

    planner = OpenAICompatibleSemanticPlanner(
        base_url=base_url,
        api_key=api_key,
        model=model,
        timeout_sec=float(getattr(settings, "AI_CHAT_SEMANTIC_PLANNER_TIMEOUT_SEC", 12)),
        max_output_tokens=int(getattr(settings, "AI_CHAT_SEMANTIC_PLANNER_MAX_OUTPUT_TOKENS", 300)),
        reasoning_effort=str(
            getattr(settings, "AI_CHAT_SEMANTIC_PLANNER_REASONING_EFFORT", "")
        ),
    )
    min_confidence = float(
        getattr(settings, "AI_CHAT_SEMANTIC_PLANNER_MIN_CONFIDENCE", 0.75)
    )
    if not 0.0 <= min_confidence <= 1.0:
        raise ImproperlyConfigured(
            "AI_CHAT_SEMANTIC_PLANNER_MIN_CONFIDENCE must be between 0 and 1"
        )
    return planner, mode, min_confidence


def build_chat_service() -> ChatApplicationService:
    document_repository = _document_repository()
    relationship_repository = _relationship_repository()
    semantic_planner, semantic_planner_mode, semantic_planner_min_confidence = _semantic_planner()
    if getattr(settings, "AI_CHAT_LOCAL_STRUCTURED_R1", False):
        from ai_chat.infrastructure.local_structured import LocalStructuredFinancialRepository

        executor = DeterministicExecutor(
            LocalStructuredFinancialRepository(
                database_alias=str(
                    getattr(settings, "AI_CHAT_STRUCTURED_DATABASE_ALIAS", "default")
                )
            ),
            document_repository=document_repository,
            relationship_repository=relationship_repository,
        )
    elif getattr(settings, "AI_CHAT_LOCAL_FIXTURES", False):
        from ai_chat.infrastructure.local_fixtures import fixture_service_components

        (
            financial,
            market,
            market_snapshot,
            macro,
            factor,
            screener,
            performance,
            valuation,
            profile,
            corporate_action,
            factor_ranking,
        ) = fixture_service_components()
        executor = DeterministicExecutor(
            financial,
            market_repository=market,
            market_snapshot_repository=market_snapshot,
            macro_repository=macro,
            factor_repository=factor,
            screener_repository=screener,
            performance_repository=performance,
            valuation_repository=valuation,
            profile_repository=profile,
            corporate_action_repository=corporate_action,
            factor_ranking_repository=factor_ranking,
            document_repository=document_repository,
            relationship_repository=relationship_repository,
        )
    else:
        executor = DeterministicExecutor(
            ClawdataFinancialRepository(),
            market_repository=ClawdataMarketRepository(),
            market_snapshot_repository=ClawdataMarketSnapshotRepository(),
            macro_repository=ClawdataMacroRepository(),
            factor_repository=ClawdataFactorRepository(),
            screener_repository=ClawdataScreenerRepository(),
            performance_repository=ClawdataPerformanceRepository(),
            valuation_repository=ClawdataValuationRepository(),
            profile_repository=ClawdataProfileRepository(),
            corporate_action_repository=ClawdataCorporateActionRepository(),
            factor_ranking_repository=ClawdataFactorRankingRepository(),
            document_repository=document_repository,
            relationship_repository=relationship_repository,
        )
    document_allowed_plans = (
        frozenset(
            getattr(
                settings,
                "AI_CHAT_R2_ALLOWED_PLANS",
                ("premium", "enterprise", "internal"),
            )
        )
        if document_repository is not None
        else None
    )
    return ChatApplicationService(
        ChatTurnRepository(),
        executor,
        document_allowed_plans=document_allowed_plans,
        semantic_planner=semantic_planner,
        semantic_planner_mode=semantic_planner_mode,
        semantic_planner_min_confidence=semantic_planner_min_confidence,
    )
