"""Offline fixture evidence for the shared factory, aliases and R4 budget.

Run with config.settings_chat_integration_offline. These tests use disposable
SQLite model tables; they do not attest native search, live sources or models.
Existing complex Chat tests retain ownership of lifecycle/history fencing.
"""
from __future__ import annotations

import ast
import hashlib
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar
from unittest import skipUnless
from unittest.mock import patch

from ai_knowledge.application.ports import RetrievalFilter
from ai_knowledge.models import (
    KnowledgeChunk,
    KnowledgeDocument,
    KnowledgeDocumentVersion,
)
from django.conf import settings
from django.db import connections
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from ai_chat.application.factory import build_chat_service
from ai_chat.complex_chat_integration import (
    build_complex_executor,
    complex_chat_enabled,
)
from ai_chat.domain.contracts import AuthorizationContext
from ai_chat.infrastructure.complex_chat_authority import (
    ExplicitSourcePolicy,
    TrustedComplexChatAuthority,
)
from ai_chat.models import LocalStructuredFinancialFact

CORPUS = "chat-integration-offline-fixture-v1"
OWNER = AuthorizationContext("user:7", "user:7", service_plan="internal")
_IS_OFFLINE_PROFILE = (
    getattr(settings, "SETTINGS_MODULE", "") == "config.settings_chat_integration_offline"
)


class OfflineProfileDefinitionTests(SimpleTestCase):
    def test_settings_are_declarative_default_off_and_ignore_external_configuration(self):
        path = Path(__file__).resolve().parents[1] / "config/settings_chat_integration_offline.py"
        tree = ast.parse(path.read_text(encoding="utf-8"))
        self.assertFalse(any(isinstance(node, (ast.Import, ast.ImportFrom, ast.Call)) for node in ast.walk(tree)))
        values = {
            node.targets[0].id: ast.literal_eval(node.value)
            for node in tree.body if isinstance(node, ast.Assign)
        }
        self.assertEqual(set(values["DATABASES"]), {"default", "knowledge"})
        for database in values["DATABASES"].values():
            self.assertEqual(database, {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"})
        self.assertEqual(values["AI_CHAT_STRUCTURED_DATABASE_ALIAS"], "default")
        self.assertEqual(values["AI_CHAT_COMPLEX_FINANCIAL_DATABASE_ALIAS"], "default")
        self.assertEqual(values["AI_KNOWLEDGE_DATABASE_ALIAS"], "knowledge")
        self.assertEqual(values["AI_CHAT_COMPLEX_KNOWLEDGE_DATABASE_ALIAS"], "knowledge")
        self.assertEqual(values["AI_KNOWLEDGE_CORPUS_ID"], values["AI_CHAT_COMPLEX_CORPUS_ID"])
        for name in (
            "AI_CHAT_COMPLEX_ENABLED", "AI_CHAT_COMPLEX_WORKER_ENABLED",
            "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", "AI_CHAT_SEMANTIC_PLANNER_ENABLED",
            "AI_CHAT_R2_HYBRID_ENABLED", "AI_CHAT_AUTO_SYNC_LOCAL_R1",
            "AI_CHAT_G2_LIVE_CLAWDATA_ENABLED",
        ):
            self.assertIs(values[name], False, name)
        self.assertEqual(values["AI_CHAT_COMPLEX_MODEL_CONFIG"], {})
        self.assertIn("django.middleware.csrf.CsrfViewMiddleware", values["MIDDLEWARE"])


@skipUnless(
    _IS_OFFLINE_PROFILE,
    "Requires the dedicated two-alias memory profile; run scripts/run_chat_integration_offline.py.",
)
@override_settings(
    AI_CHAT_LOCAL_STRUCTURED_R1=True,
    AI_CHAT_LOCAL_FIXTURES=False,
    AI_CHAT_STRUCTURED_DATABASE_ALIAS="default",
    AI_KNOWLEDGE_DATABASE_ALIAS="knowledge",
    AI_KNOWLEDGE_CORPUS_ID=CORPUS,
    AI_CHAT_COMPLEX_CORPUS_ID=CORPUS,
    AI_CHAT_COMPLEX_FINANCIAL_DATABASE_ALIAS="default",
    AI_CHAT_COMPLEX_KNOWLEDGE_DATABASE_ALIAS="knowledge",
    AI_CHAT_R2_DOCUMENT_ENABLED=True,
    AI_KNOWLEDGE_TYPED_TABLE_QA_V2_ENABLED=True,
    AI_CHAT_R3_RELATIONSHIP_ENABLED=True,
    AI_CHAT_R2_HYBRID_ENABLED=False,
    AI_CHAT_SEMANTIC_PLANNER_ENABLED=False,
    AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED=False,
    AI_CHAT_G2_TEST_R1_AUXILIARY_PORTS_ENABLED=False,
    AI_CHAT_G2_R1_CLAWDATA_FALLBACK_ENABLED=False,
    AI_CHAT_COMPLEX_ENABLED=False,
    AI_CHAT_COMPLEX_WORKER_ENABLED=False,
    AI_CHAT_COMPLEX_MANUAL_WORKER=False,
    AI_CHAT_COMPLEX_MODEL_CONFIG={},
)
class SharedFactoryAliasFixtureTests(TestCase):
    # Django collects aliases even from skipped tests during system checks.
    databases: ClassVar[set[str]] = {"default", "knowledge"} if _IS_OFFLINE_PROFILE else set()

    @classmethod
    def setUpTestData(cls):
        LocalStructuredFinancialFact.objects.using("default").create(
            tenant_key="public", corpus_id=CORPUS, ticker="SSI", metric_key="operating_revenue",
            period_end=date(2024, 12, 31), document_period_end=date(2024, 12, 31),
            value=Decimal(100), unit="VND", consolidated=True,
            report_type="annual_audited_financial_statement", table_family="income_statement",
            row_label="Doanh thu", column_label="Năm 2024", confidence=Decimal(1),
            document_version_id="fixture-fact-v1", chunk_id="fixture-fact-chunk",
            table_id="fixture-table", cell_id="fixture-cell", source_uri="fixture://ssi/2024",
            source_file="fixture-ssi.txt", source_locator="page:1:cell:1", source_sha256="a" * 64,
        )
        # VSH has a published fixture document but no R1 projection. Discovery
        # must query knowledge, rather than relying solely on SSI fact rows.
        for ticker, tenant, corpus in (
            ("VSH", "public", CORPUS),
            ("FPT", "public", "other-corpus"),
            ("VHM", "other-tenant", CORPUS),
        ):
            doc = KnowledgeDocument.objects.using("knowledge").create(
                tenant_key=tenant, corpus_id=corpus, ticker=ticker,
                period_end=date(2024, 12, 31), report_type="annual_audited_financial_statement",
                consolidated=True,
            )
            content = f"Explicit offline fixture for {ticker}."
            version = KnowledgeDocumentVersion.objects.using("knowledge").create(
                document=doc, version_id=f"fixture-{ticker}-v1", source_sha256="b" * 64,
                content_sha256=hashlib.sha256(content.encode()).hexdigest(),
                source_uri=f"fixture://{ticker}/2024", source_file=f"fixture-{ticker}.txt",
                page_count=1, parser_version="fixture/v1", normalizer_version="fixture/v1",
                chunker_version="fixture/v1", lifecycle="published", is_active=True,
                mechanical_acceptance="accepted", retrieval_acceptance="accepted",
                answer_acceptance="accepted", published_at=timezone.now(),
            )
            KnowledgeChunk.objects.using("knowledge").create(
                chunk_id=f"fixture-{ticker}-chunk", version=version, ordinal=0,
                content=content, content_sha256=hashlib.sha256(content.encode()).hexdigest(),
                searchable=True,
            )

    def test_true_factory_reads_projection_default_and_source_documents_knowledge(self):
        service = build_chat_service()
        financial = service.executor._financial
        documents = service.executor._document
        relationships = service.executor._relationship
        self.assertEqual(financial.database_alias, "default")
        self.assertEqual(documents.repository.database_alias, "knowledge")
        self.assertEqual(relationships.repository.database_alias, "knowledge")
        self.assertEqual({financial.corpus_id, documents.corpus_id, relationships.corpus_id}, {CORPUS})
        with self.assertNumQueries(0, using="knowledge"), self.assertNumQueries(1, using="default"):
            self.assertEqual(list(financial._base().values_list("value", flat=True)), [Decimal(100)])
        with self.assertNumQueries(1, using="knowledge"), self.assertNumQueries(0, using="default"):
            selected = documents.repository._eligible_queryset(
                RetrievalFilter(tenant_key="public", corpus_id=CORPUS),
                database_alias=documents.repository.database_alias,
            )
            self.assertEqual(list(selected.values_list("chunk_id", flat=True)), ["fixture-VSH-chunk"])
        with self.assertNumQueries(1, using="knowledge"), self.assertNumQueries(0, using="default"):
            self.assertFalse(relationships.repository.has_active_release(tenant_key="public", corpus_id=CORPUS))

    def test_issuer_discovery_uses_knowledge_and_preserves_source_scope(self):
        financial = build_chat_service().executor._financial
        with self.assertNumQueries(1, using="knowledge"), self.assertNumQueries(1, using="default"):
            self.assertEqual(financial.ticker_universe(), {"SSI", "VSH"})
        self.assertNotIn("ai_knowledge_documents", connections["default"].introspection.table_names())

    def test_r4_requires_explicit_activation_and_current_public_source_mapping(self):
        self.assertFalse(complex_chat_enabled())
        now = timezone.now()
        policy = ExplicitSourcePolicy(
            tenant_key=OWNER.tenant_key, principal_id=OWNER.principal_id,
            authorization_epoch="fixture-auth-epoch", policy_epoch=OWNER.policy_version,
            valid_until=now + timedelta(hours=1), rules=(),
            source_tenant_key="public", source_corpus_id=CORPUS, source_read=True,
        )
        records = SimpleNamespace(corpus_id=CORPUS)
        authority = TrustedComplexChatAuthority(
            repository=records,
            policy_loader=SimpleNamespace(current_policy=lambda *_args, **_kwargs: policy),
            authorization_epoch_resolver=lambda _owner, *, now: "fixture-auth-epoch",
        )
        # Before an independent current epoch resolver, public mapping denies.
        authority.authorization_epoch_resolver = None
        self.assertIsNone(authority.source_context(OWNER, now=now))
        authority.authorization_epoch_resolver = lambda _owner, *, now: "fixture-auth-epoch"
        with override_settings(
            AI_CHAT_COMPLEX_ENABLED=True, AI_CHAT_COMPLEX_WORKER_ENABLED=True,
            AI_CHAT_COMPLEX_MANUAL_WORKER=True,
            AI_CHAT_COMPLEX_SOURCE_AUTHORITY=authority, AI_CHAT_COMPLEX_SOURCE_IDENTITY=authority,
        ):
            self.assertTrue(complex_chat_enabled())
            r4 = build_complex_executor(OWNER)
            r1 = build_chat_service().executor._financial
            self.assertEqual(r4.source_port.financial.database_alias, r1.database_alias)
            self.assertEqual(r4.source_port.financial.tenant_key, r1.tenant_key)
            self.assertEqual(r4.source_port.financial.corpus_id, r1.corpus_id)
            self.assertEqual(r4.source_port.document.repository.database_alias, "knowledge")
            self.assertEqual(r4.source_port.relationship.repository.database_alias, "knowledge")
            self.assertEqual(list(r4.source_port.financial._base().values_list("ticker", flat=True)), ["SSI"])
            self.assertIsNone(r4.composer)
            denied = build_complex_executor(replace(OWNER, principal_id="user:other"))
            self.assertIsNone(denied.source_port)
        self.assertFalse(complex_chat_enabled())

    def test_disabled_semantic_factory_and_injected_r4_core_one_dispatch(self):
        # This covers factory configuration and a separately injected R4 core;
        # API interception/lifecycle is covered by existing R4 integration tests.
        from ai_chat.application.complex_chat.executor import ComplexChatExecutor
        from ai_chat.application.complex_chat.planner import build_plan
        from ai_chat.domain.complex_chat import SourceBatch
        from ai_chat.tests_complex_chat import (
            AUTH,
            NOW,
            ClaimComposer,
            FakeAuthority,
            FakeSource,
            candidate,
            comparison_request,
        )
        request = comparison_request()
        plan = build_plan(request, now=NOW)
        batches = {}
        for obligation in plan.obligations:
            if obligation.kind == "metric":
                year = int(obligation.periods[0])
                item = candidate(obligation.obligation_id, year=year, value="100" if year == 2023 else "120")
                batches[obligation.obligation_id] = SourceBatch(
                    obligation_id=obligation.obligation_id, candidates=(item,), coverage="exact", complete_set=True,
                )
        composer = ClaimComposer(fixture=True)
        with patch("ai_chat.infrastructure.semantic_planner.OpenAICompatibleSemanticPlanner.plan") as semantic:
            service = build_chat_service()
            self.assertIsNone(service.semantic_planner)
            executor = ComplexChatExecutor(source_port=FakeSource(batches),
                source_authority=FakeAuthority(), composer=composer)
            answer = executor.execute(request, AUTH, clock=lambda: NOW)
            self.assertIsNotNone(answer)
            # Fixture composition is intentionally held at review_required:
            # it must never be published as accepted real-model claims.
            self.assertEqual(answer.state, "review_required")
            self.assertEqual(answer.claims, ())
            self.assertGreaterEqual(len(answer.evidence), 2)
            metadata = answer.routing_metadata["complex_chat"]
            self.assertEqual(metadata["model_calls"], 1)
            self.assertTrue(metadata["model_call"]["fixture"])
            self.assertFalse(metadata["semantic_quality_evaluated"])
            self.assertEqual(composer.calls, 1)
            semantic.assert_not_called()
        self.assertFalse(settings.AI_CHAT_SEMANTIC_PLANNER_ENABLED)
