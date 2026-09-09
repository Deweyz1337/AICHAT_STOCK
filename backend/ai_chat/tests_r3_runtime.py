from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

from django.test import TestCase, override_settings

from ai_chat.application.routing import AutomaticRoutePlanner, CoverageResolver, ObligationCompiler
from ai_chat.application.answer_validation import validate_answer_obligations
from ai_chat.application.executor import DeterministicExecutor
from ai_chat.application.verification import bind_verified_claims
from ai_chat.domain.contracts import Answer, AuthorizationContext, EvidenceReceipt, Obligation, TurnRequest
from ai_chat.infrastructure.graph import DjangoRelationshipKnowledgeRepository
from ai_knowledge.infrastructure.graph_repository import ActiveGraphRepository
from ai_knowledge.models import (
    AcceptanceStatus,
    GraphCompletenessStatus,
    GraphEntityType,
    GraphPredicate,
    GraphReleaseStatus,
    GraphReviewStatus,
    KnowledgeChunk,
    KnowledgeDocument,
    KnowledgeDocumentVersion,
    KnowledgeEntity,
    KnowledgeEntityAlias,
    KnowledgeGraphRelease,
    KnowledgeRelation,
    KnowledgeRelationCandidate,
    KnowledgeRelationEvidence,
    KnowledgeRelationSetCoverage,
)


class R3RoutingTests(TestCase):
    databases = {"default"}

    def test_compiler_emits_typed_relationship_operation(self):
        obligation = ObligationCompiler().compile(
            TurnRequest(
                text="Ai vừa thuộc HĐQT vừa thuộc ban điều hành FPT?",
                idempotency_key="r3-compile",
            ),
            tickers=("FPT",),
        )[0]
        self.assertEqual(obligation.kind, "relationship")
        self.assertEqual(obligation.operation, "set_intersection")
        self.assertEqual(
            obligation.relation_predicates,
            (GraphPredicate.HAS_BOARD_MEMBER, GraphPredicate.HAS_EXECUTIVE),
        )

    def test_exact_graph_coverage_wins_over_exact_document_fallback(self):
        planner = AutomaticRoutePlanner(CoverageResolver(
            document_probe=lambda _obligation: True,
            relationship_probe=lambda _obligation: True,
        ))
        decision = planner.plan(
            TurnRequest(text="HĐQT của FPT gồm những ai?", idempotency_key="r3-route"),
            has_ticker=True,
        )
        self.assertEqual(decision.route_id, "R3")
        self.assertEqual(decision.execution_plan.steps[0].capability_id, "relationship_graph")

    def test_document_fallback_wins_when_graph_is_proven_absent(self):
        planner = AutomaticRoutePlanner(CoverageResolver(
            document_probe=lambda _obligation: True,
            relationship_probe=lambda _obligation: False,
        ))
        decision = planner.plan(
            TurnRequest(text="HĐQT của FPT gồm những ai?", idempotency_key="r2-fallback"),
            has_ticker=True,
        )
        self.assertEqual(decision.route_id, "R2")

    def test_executive_alias_compiles_as_complete_executive_relationship(self):
        obligation = ObligationCompiler().compile(
            TurnRequest(
                text="Danh sách người điều hành của ACC tại ngày31/12/2025 gồm những ai?",
                idempotency_key="r3-executive-alias",
                ticker="ACC",
            ),
            tickers=("ACC",),
        )[0]
        self.assertEqual(obligation.kind, "relationship")
        self.assertEqual(obligation.relation_predicates, (GraphPredicate.HAS_EXECUTIVE,))
        self.assertEqual(obligation.operation, "complete_set")
        self.assertEqual(obligation.period, "31/12/2025")

    def test_ban_giam_doc_alias_compiles_and_routes_as_executive_relationship(self):
        request = TurnRequest(
            text="Ban Giám đốc của ADP tại ngày 31/03/2026 gồm những ai?",
            idempotency_key="r3-ban-giam-doc",
            ticker="ADP",
        )
        obligation = ObligationCompiler().compile(request, tickers=("ADP",))[0]
        self.assertEqual(obligation.kind, "relationship")
        self.assertEqual(obligation.relation_predicates, (GraphPredicate.HAS_EXECUTIVE,))
        self.assertEqual(obligation.operation, "complete_set")
        self.assertEqual(obligation.period, "31/03/2026")

        decision = AutomaticRoutePlanner(CoverageResolver(
            relationship_probe=lambda _obligation: True,
            document_probe=lambda _obligation: True,
        )).plan(request, has_ticker=True)
        self.assertEqual(decision.route_id, "R3")
        self.assertEqual(decision.execution_plan.steps[0].capability_id, "relationship_graph")

    def test_slash_quarter_period_compiles_to_quarter_end(self):
        obligation = ObligationCompiler().compile(
            TurnRequest(
                text="Hội đồng quản trị của FRT tại quý 1/2026 gồm những ai?",
                idempotency_key="r3-quarter-slash",
                ticker="FRT",
            ),
            tickers=("FRT",),
        )[0]
        self.assertEqual(obligation.kind, "relationship")
        self.assertEqual(obligation.period, "2026-03-31")

    def test_unknown_factual_question_is_not_promoted_to_r3(self):
        decision = AutomaticRoutePlanner().plan(
            TurnRequest(
                text="Một câu hỏi thực tế bất kỳ của ACC?",
                idempotency_key="r3-unknown-factual",
                ticker="ACC",
            ),
            has_ticker=True,
        )
        self.assertNotEqual(decision.route_id, "R3")

    def test_informal_subsidiary_alias_routes_to_r3(self):
        decision = AutomaticRoutePlanner(CoverageResolver(
            document_probe=lambda _obligation: True,
            relationship_probe=lambda _obligation: True,
        )).plan(
            TurnRequest(text="cty con của fpt có những cty nào?", idempotency_key="r3-alias", ticker="FPT"),
            has_ticker=True,
        )
        obligation = decision.execution_plan.obligations[0]
        self.assertEqual(decision.route_id, "R3")
        self.assertEqual(obligation.relation_predicates, (GraphPredicate.HAS_SUBSIDIARY,))
        self.assertEqual(obligation.operation, "complete_set")

    def test_relationship_list_ending_in_la_gi_is_not_misclassified_as_education(self):
        cases = (
            (
                "Các công ty con của FPT tại ngày 31/03/2026 là gì?",
                GraphPredicate.HAS_SUBSIDIARY,
            ),
            (
                "Các công ty liên kết của FPT tại ngày 31/03/2026 là gì?",
                GraphPredicate.HAS_ASSOCIATE,
            ),
        )
        for text, predicate in cases:
            with self.subTest(text=text):
                obligations = ObligationCompiler().compile(
                    TurnRequest(text=text, idempotency_key="r3-list", ticker="FPT"),
                    tickers=("FPT",),
                )
                self.assertEqual(len(obligations), 1)
                self.assertEqual(obligations[0].kind, "relationship")
                self.assertEqual(obligations[0].relation_predicates, (predicate,))
                self.assertEqual(obligations[0].operation, "complete_set")
                self.assertEqual(obligations[0].period, "31/03/2026")

    def test_relationship_followup_inherits_predicate_from_verified_context(self):
        decision = AutomaticRoutePlanner(CoverageResolver(
            document_probe=lambda _obligation: True,
            relationship_probe=lambda _obligation: True,
        )).plan(
            TurnRequest(
                text="Trong số đó ai là Chủ tịch?",
                idempotency_key="r3-context",
                ticker="FPT",
                context={
                    "capability_id": "relationship_graph",
                    "claims": [{"predicate": GraphPredicate.HAS_BOARD_MEMBER}],
                },
            ),
            has_ticker=True,
        )
        self.assertEqual(decision.route_id, "R3")
        self.assertEqual(
            decision.execution_plan.obligations[0].relation_predicates,
            (GraphPredicate.HAS_BOARD_MEMBER,),
        )

    def test_named_person_role_question_queries_both_person_relation_families(self):
        obligations = ObligationCompiler().compile(
            TurnRequest(
                text="Bà Nguyễn Thị Mai Thanh giữ vai trò gì tại REE?",
                idempotency_key="r3-role",
                ticker="REE",
            ),
            tickers=("REE",),
        )
        self.assertEqual(
            obligations[0].relation_predicates,
            (GraphPredicate.HAS_BOARD_MEMBER, GraphPredicate.HAS_EXECUTIVE),
        )

    def test_classification_question_compiles_graph_and_document_obligations(self):
        decision = AutomaticRoutePlanner(CoverageResolver(
            document_probe=lambda _obligation: True,
            relationship_probe=lambda _obligation: True,
        )).plan(
            TurnRequest(
                text="GMD ASL có quyền biểu quyết 51%; BCTC xếp đơn vị này vào nhóm nào?",
                idempotency_key="r3-fusion-plan",
                ticker="GMD",
            ),
            has_ticker=True,
        )
        self.assertEqual(
            [step.route_id for step in decision.execution_plan.steps],
            ["R3", "R2"],
        )

    def test_executor_composes_evidence_bound_r2_r3_fusion(self):
        class Financial:
            def resolve_metric_keys(self, _text):
                return [], []

            def fetch_facts(self, _ticker, _metrics, _as_of):
                return {}

        class Graph:
            corpus_id = "test"

            def probe_coverage(self, _obligation, **_kwargs):
                return True

            def answer(self, _text, **_kwargs):
                return Answer(
                    "full",
                    "Quan hệ hiện tại: GMD ASL là công ty con.",
                    "relationship_graph",
                    ({"predicate": GraphPredicate.HAS_SUBSIDIARY, "evidence_ids": ["graph-1"]},),
                    (EvidenceReceipt("graph-1", "graph_relation", "release-1", "relation-1"),),
                )

        class Document:
            corpus_id = "test"

            def probe_coverage(self, _obligation, **_kwargs):
                return True

            def answer(self, _text, **_kwargs):
                return Answer(
                    "full",
                    "Thuyết minh phân loại theo quyền kiểm soát.",
                    "document_explanation",
                    ({"subject": "quyền kiểm soát", "evidence_ids": ["doc-1"]},),
                    (EvidenceReceipt("doc-1", "document_chunk", "version-1", "classification"),),
                )

        answer = DeterministicExecutor(
            Financial(),
            document_repository=Document(),
            relationship_repository=Graph(),
        ).execute(
            TurnRequest(
                text="GMD ASL có quyền biểu quyết 51%; BCTC xếp đơn vị này vào nhóm nào?",
                idempotency_key="r3-fusion-execute",
                ticker="GMD",
            ),
            AuthorizationContext("public", "test-user", "internal"),
        )
        verified = bind_verified_claims(answer)
        self.assertEqual(verified.state, "full")
        self.assertEqual({item.evidence_id for item in verified.evidence}, {"graph-1", "doc-1"})
        self.assertIn("Quan hệ R3", verified.text)
        self.assertIn("thuyết minh R2", verified.text)


@override_settings(AI_CHAT_V2_ENABLED=True, AI_CHAT_V2_ASYNC_EXECUTION=False)
class R3HttpCapabilityGateTests(TestCase):
    def test_runtime_catalog_keeps_r3_gated_when_feature_is_disabled(self):
        with override_settings(AI_CHAT_R3_RELATIONSHIP_ENABLED=False):
            response = self.client.get("/api/v2/ai/chat/capabilities")

        self.assertEqual(response.status_code, 200)
        descriptor = next(
            item
            for item in response.json()["capabilities"]
            if item["capability_id"] == "relationship_graph"
        )
        self.assertEqual(descriptor["status"], "gated")

    def test_runtime_catalog_and_explicit_request_enable_r3_together(self):
        with override_settings(AI_CHAT_R3_RELATIONSHIP_ENABLED=True):
            catalog = self.client.get("/api/v2/ai/chat/capabilities")
            response = self.client.post(
                "/api/v2/ai/chat/turns",
                {
                    "text": "HĐQT của FPT gồm những ai?",
                    "ticker": "FPT",
                    "capability_id": "relationship_graph",
                    "idempotency_key": "r3-explicit-enabled",
                },
                content_type="application/json",
            )

        descriptor = next(
            item
            for item in catalog.json()["capabilities"]
            if item["capability_id"] == "relationship_graph"
        )
        self.assertEqual(descriptor["status"], "enabled")
        self.assertEqual(response.status_code, 202)


class R3ActiveReleaseAdapterTests(TestCase):
    databases = {"default"}

    def setUp(self):
        document = KnowledgeDocument.objects.create(
            tenant_key="public",
            corpus_id="r3-runtime",
            ticker="FPT",
            period_end=date(2025, 12, 31),
            report_type="annual_audited_financial_statement",
            consolidated=True,
        )
        self.version = KnowledgeDocumentVersion.objects.create(
            document=document,
            version_id="sha256:" + "1" * 64,
            source_sha256="2" * 64,
            content_sha256="3" * 64,
            source_uri="urn:sha256:" + "2" * 64,
            source_file="FPT.pdf",
            source_metadata={},
            page_count=1,
            parser_version="test",
            normalizer_version="test",
            chunker_version="test",
            lifecycle="published",
            mechanical_acceptance=AcceptanceStatus.ACCEPTED,
            retrieval_acceptance=AcceptanceStatus.ACCEPTED,
            answer_acceptance=AcceptanceStatus.ACCEPTED,
            is_active=True,
        )
        self.chunk = KnowledgeChunk.objects.create(
            chunk_id="4" * 64,
            version=self.version,
            ordinal=0,
            page_start=4,
            page_end=4,
            content="Hội đồng quản trị | Ông Trương Gia Bình | Chủ tịch",
            content_sha256="5" * 64,
            searchable=True,
        )
        self.subject = KnowledgeEntity.objects.create(
            tenant_key="public",
            corpus_id="r3-runtime",
            entity_type=GraphEntityType.ISSUER,
            canonical_name="Công ty Cổ phần FPT",
            authority_kind="reviewed_registry",
            authority_ref="tax:0101248141",
            review_status=GraphReviewStatus.ACCEPTED,
            graph_eligible=True,
            metadata={"ticker": "FPT"},
        )
        KnowledgeEntityAlias.objects.create(
            entity=self.subject,
            alias="FPT",
            alias_normalized="fpt",
            alias_type="ticker",
            review_status=GraphReviewStatus.PENDING,
        )
        self.person = KnowledgeEntity.objects.create(
            tenant_key="public",
            corpus_id="r3-runtime",
            entity_type=GraphEntityType.PERSON,
            canonical_name="Ông Trương Gia Bình",
            authority_kind="reviewed_identity",
            authority_ref="person:truong-gia-binh",
            review_status=GraphReviewStatus.ACCEPTED,
            graph_eligible=True,
        )
        self.release = KnowledgeGraphRelease.objects.create(
            release_id="r3-runtime-active",
            tenant_key="public",
            corpus_id="r3-runtime",
            schema_version="v1",
            extractor_version="v1",
            manifest_sha256="6" * 64,
            manifest={},
            status=GraphReleaseStatus.ACTIVE,
        )
        self._add_relation(GraphPredicate.HAS_BOARD_MEMBER, "7")
        KnowledgeRelationSetCoverage.objects.create(
            tenant_key="public",
            corpus_id="r3-runtime",
            subject=self.subject,
            predicate=GraphPredicate.HAS_BOARD_MEMBER,
            reporting_period_end=date(2025, 12, 31),
            expected_cardinality=1,
            extracted_cardinality=1,
            completeness_status=GraphCompletenessStatus.COMPLETE,
            review_status=GraphReviewStatus.ACCEPTED,
            evidence=[],
        )
        self.adapter = DjangoRelationshipKnowledgeRepository(
            ActiveGraphRepository(database_alias="default", access_allowed=lambda _policy: True),
            corpus_id="r3-runtime",
        )
        self.auth = AuthorizationContext("public", "test-user", "internal")

    def _add_relation(self, predicate: str, digest: str) -> None:
        candidate = KnowledgeRelationCandidate.objects.create(
            tenant_key="public",
            corpus_id="r3-runtime",
            subject=self.subject,
            predicate=predicate,
            object=self.person,
            source_version=self.version,
            source_chunk=self.chunk,
            reporting_period_end=date(2025, 12, 31),
            known_as_of=datetime(2026, 3, 31, tzinfo=timezone.utc),
            attributes={"role": "Chủ tịch HĐQT" if predicate == GraphPredicate.HAS_BOARD_MEMBER else "Thành viên Ban điều hành"},
            extraction_method="test",
            extraction_version="test/v1",
            confidence=Decimal("0.9500"),
            review_status=GraphReviewStatus.ACCEPTED,
            graph_eligible=True,
            access_policy_key="approved-test",
        )
        relation = KnowledgeRelation.objects.create(
            release=self.release,
            source_candidate=candidate,
            subject=self.subject,
            predicate=predicate,
            object=self.person,
            reporting_period_end=date(2025, 12, 31),
            known_as_of=candidate.known_as_of,
            attributes=candidate.attributes,
            access_policy_key="approved-test",
        )
        KnowledgeRelationEvidence.objects.create(
            relation=relation,
            document_version=self.version,
            chunk=self.chunk,
            page_start=4,
            page_end=4,
            evidence_sha256=digest * 64,
            access_policy_snapshot={"status": "approved"},
        )

    @staticmethod
    def _obligation(*predicates: str, operation: str = "complete_set") -> Obligation:
        return Obligation(
            "relationship-1",
            "relationship",
            ("FPT",),
            concept_id="relationship_graph",
            period="2025",
            operation=operation,
            fetch_all=True,
            query_text="HĐQT của FPT gồm những ai?",
            relation_predicates=tuple(predicates),
        )

    def test_complete_active_release_returns_bound_full_answer(self):
        obligation = self._obligation(GraphPredicate.HAS_BOARD_MEMBER)
        self.assertTrue(self.adapter.probe_coverage(obligation, tenant_key="public"))
        answer = self.adapter.answer(
            obligation.query_text,
            ticker="FPT",
            auth=self.auth,
            obligation=obligation,
        )
        verified = bind_verified_claims(answer)
        validated = validate_answer_obligations(
            TurnRequest(
                text=obligation.query_text,
                idempotency_key="r3-validated",
                ticker="FPT",
            ),
            verified,
        )
        self.assertEqual(verified.state, "full")
        self.assertEqual(validated.state, "full")
        self.assertIn("Trương Gia Bình", verified.text)
        self.assertTrue(verified.claims[0]["complete"])
        self.assertEqual(verified.claims[0]["verification_status"], "verified")

    def test_duplicate_issuer_is_disambiguated_by_requested_complete_set(self):
        duplicate = KnowledgeEntity.objects.create(
            tenant_key="public",
            corpus_id="r3-runtime",
            entity_type=GraphEntityType.ISSUER,
            canonical_name="CÔNG TY CỔ PHẦN FPT",
            authority_kind="document_metadata_ticker",
            authority_ref="ticker:FPT",
            review_status=GraphReviewStatus.ACCEPTED,
            graph_eligible=True,
            metadata={"ticker": "FPT"},
        )
        KnowledgeEntityAlias.objects.create(
            entity=duplicate,
            alias="FPT",
            alias_normalized="fpt",
            alias_type="ticker",
            review_status=GraphReviewStatus.PENDING,
        )

        subject_id = self.adapter.repository.resolve_subject_id(
            tenant_key="public",
            corpus_id="r3-runtime",
            ticker="FPT",
            predicates=(GraphPredicate.HAS_BOARD_MEMBER,),
        )

        self.assertEqual(subject_id, str(self.subject.id))
        self.assertTrue(
            self.adapter.probe_coverage(
                self._obligation(GraphPredicate.HAS_BOARD_MEMBER),
                tenant_key="public",
            )
        )

    def test_incomplete_coverage_never_claims_a_complete_roster(self):
        coverage = KnowledgeRelationSetCoverage.objects.get(
            subject=self.subject,
            predicate=GraphPredicate.HAS_BOARD_MEMBER,
        )
        coverage.completeness_status = GraphCompletenessStatus.PARTIAL
        coverage.review_status = GraphReviewStatus.PENDING
        coverage.expected_cardinality = None
        coverage.save(update_fields=["completeness_status", "review_status", "expected_cardinality"])
        obligation = self._obligation(GraphPredicate.HAS_BOARD_MEMBER)
        self.assertIsNone(self.adapter.probe_coverage(obligation, tenant_key="public"))
        answer = self.adapter.answer(
            obligation.query_text,
            ticker="FPT",
            auth=self.auth,
            obligation=obligation,
        )
        self.assertEqual(answer.state, "partial")
        self.assertFalse(answer.routing_metadata["complete"])
        self.assertIn("chưa có gate", answer.text)

    def test_intersection_requires_two_complete_sets_and_uses_both_evidence_sets(self):
        self._add_relation(GraphPredicate.HAS_EXECUTIVE, "8")
        KnowledgeRelationSetCoverage.objects.create(
            tenant_key="public",
            corpus_id="r3-runtime",
            subject=self.subject,
            predicate=GraphPredicate.HAS_EXECUTIVE,
            reporting_period_end=date(2025, 12, 31),
            expected_cardinality=1,
            extracted_cardinality=1,
            completeness_status=GraphCompletenessStatus.COMPLETE,
            review_status=GraphReviewStatus.ACCEPTED,
            evidence=[],
        )
        obligation = self._obligation(
            GraphPredicate.HAS_BOARD_MEMBER,
            GraphPredicate.HAS_EXECUTIVE,
            operation="set_intersection",
        )
        answer = self.adapter.answer(
            "Ai vừa thuộc HĐQT vừa thuộc ban điều hành FPT?",
            ticker="FPT",
            auth=self.auth,
            obligation=obligation,
        )
        verified = bind_verified_claims(answer)
        self.assertEqual(verified.state, "full")
        self.assertEqual({claim["concept_id"] for claim in verified.claims}, {
            "board_of_directors",
            "executive_management",
        })
        self.assertTrue(all(len(claim["evidence_ids"]) == 2 for claim in verified.claims))

    def test_retired_release_is_never_served(self):
        self.release.status = GraphReleaseStatus.RETIRED
        self.release.save(update_fields=["status"])
        obligation = self._obligation(GraphPredicate.HAS_BOARD_MEMBER)
        self.assertFalse(self.adapter.probe_coverage(obligation, tenant_key="public"))
