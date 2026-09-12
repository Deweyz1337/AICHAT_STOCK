"""Actual graph adapter shape at the canonical publication boundary, no DB I/O."""

from dataclasses import replace
from datetime import date, datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from ai_chat.application.answer_validation import validate_answer_obligations
from ai_chat.application.verification import bind_verified_claims
from ai_chat.application.executor import DeterministicExecutor
from ai_chat.application.planned_execution import execute_resolved_plan
from ai_chat.application.request_normalization import normalize_obligations
from ai_chat.domain.contracts import AnswerRequirements, AuthorizationContext, CandidateRoute, ExecutionPlan, ExecutionStep, Obligation, TurnRequest
from ai_chat.infrastructure.graph import DjangoRelationshipKnowledgeRepository
from ai_knowledge.infrastructure.graph_repository import ActiveGraphRepository


class CanonicalGraphAdapterTests(SimpleTestCase):
    def _answer(self, *, issuer_ticker="FPT", official_publication="2026-02-01", reviewed_known_as_of=None, operation="lookup", run_pipeline=False, complete=True):
        reviews = [] if reviewed_known_as_of is None else [SimpleNamespace(
            gate="temporal", decision="accepted", official_known_as_of=reviewed_known_as_of,
            created_at=datetime(2026, 3, 1, tzinfo=timezone.utc),
        )]
        version = SimpleNamespace(
            version_id="source-v1", document=SimpleNamespace(consolidated=True),
            source_metadata={"official_published_at": official_publication},
            graph_source_gate_decisions=SimpleNamespace(all=lambda: reviews),
        )
        receipt = SimpleNamespace(
            id="source-evidence", document_version=version, chunk_id="source-chunk",
            page_start=4, page_end=4, source_locator="fixture:page:4", evidence_sha256="hash",
            revocation_ref="",
        )
        relation = SimpleNamespace(
            id="relation", release=SimpleNamespace(release_id="release-active"),
            subject_id="issuer", subject=SimpleNamespace(
                entity_type="issuer", graph_eligible=True, review_status="accepted",
                metadata={"ticker": issuer_ticker},
            ),
            predicate="HAS_BOARD_MEMBER", object_id="person", object=SimpleNamespace(
                canonical_name="Ông Nguyễn Văn A", aliases=SimpleNamespace(all=lambda: ()),
            ),
            valid_from=None, valid_to=None, known_as_of=datetime(2026, 2, 1, tzinfo=timezone.utc),
            reporting_period_end=date(2025, 12, 31), attributes={"role": "Chủ tịch HĐQT"},
            evidence=SimpleNamespace(all=lambda: (receipt,)), access_policy_key="approved-public",
        )
        queryset = MagicMock()
        for method in ("filter", "exclude", "select_related", "prefetch_related", "distinct", "order_by"):
            getattr(queryset, method).return_value = queryset
        queryset.__getitem__.return_value = [relation]
        repository = ActiveGraphRepository(database_alias="default", access_allowed=lambda policy: policy == "approved-public")
        obligation = Obligation(
            "board", "relationship", ("FPT",), operation=operation, relation_predicates=("HAS_BOARD_MEMBER",),
            requirements=AnswerRequirements(
                qualitative_concept="board_of_directors", requested_period=date(2025, 12, 31),
                requested_scope="consolidated", knowledge_as_of="2026-03-31",
            ),
        )
        text = "Hội đồng quản trị FPT năm 2025 có bao nhiêu thành viên?" if operation == "count" else "Danh sách đầy đủ Hội đồng quản trị FPT năm 2025 gồm những ai?"
        request = TurnRequest(text, "graph-pipeline", known_as_of="2026-03-31")
        if run_pipeline:
            obligation = normalize_obligations(request, (replace(obligation, requirements=None),))[0]
        with patch("ai_knowledge.infrastructure.graph_repository.KnowledgeRelation.objects") as manager, patch(
            "ai_knowledge.infrastructure.graph_repository.Prefetch", return_value=object(),
        ), patch.object(repository, "resolve_subject_id", return_value="issuer"), patch.object(
            repository, "latest_complete_period", return_value=date(2025, 12, 31),
        ), patch.object(repository, "complete_relation_set", return_value=complete):
            manager.using.return_value = queryset
            adapter = DjangoRelationshipKnowledgeRepository(repository, corpus_id="corpus")
            auth = AuthorizationContext("tenant-a", "reviewer")
            if run_pipeline:
                execution_plan = ExecutionPlan("canonical-graph-test", "automatic", (obligation,),
                    (ExecutionStep("graph-step", obligation.obligation_id, "R3", "relationship_graph"),),
                    (CandidateRoute(obligation.obligation_id, "R3", "relationship_graph", "exact", 1.0, "reviewed-test"),))
                answer = execute_resolved_plan(DeterministicExecutor(SimpleNamespace(), relationship_repository=adapter), request, auth, execution_plan)
                answer = validate_answer_obligations(request, answer, obligations=(obligation,))
            else:
                answer = adapter.answer(text, ticker="FPT", auth=auth, obligation=obligation)
        return answer, obligation, queryset

    def test_actual_graph_edge_and_adapter_preserve_admitted_issuer_ticker(self):
        answer, obligation, queryset = self._answer()
        self.assertEqual(answer.state, "full", answer)
        self.assertEqual({claim["ticker"] for claim in answer.claims}, {"FPT"})
        self.assertEqual({receipt.metadata["ticker"] for receipt in answer.evidence}, {"FPT"})
        self.assertEqual(answer.evidence[0].metadata["official_published_at"], "2026-02-01")
        gates = queryset.filter.call_args_list[0].kwargs
        self.assertEqual(gates["subject__entity_type"], "issuer")
        self.assertEqual(gates["subject__tenant_key"], "tenant-a")
        self.assertEqual(gates["subject__corpus_id"], "corpus")
        result = validate_answer_obligations(TurnRequest("FPT board", "graph-positive"), bind_verified_claims(answer), obligations=(obligation,))
        self.assertEqual(result.state, "full", result)

    def test_missing_or_conflicting_issuer_metadata_is_not_filled_from_request(self):
        for ticker in (None, "ACB"):
            with self.subTest(ticker=ticker):
                answer, _, _ = self._answer(issuer_ticker=ticker)
                self.assertEqual(answer.state, "insufficient")
                self.assertEqual(answer.claims, ())
                self.assertEqual(answer.degradation, "graph_issuer_unverified_or_mismatched")

    def test_reviewed_availability_date_is_not_relabelled_as_publication_date(self):
        known = datetime(2026, 2, 1, tzinfo=timezone.utc)
        answer, obligation, _ = self._answer(official_publication=None, reviewed_known_as_of=known)
        self.assertIsNone(answer.evidence[0].metadata["official_published_at"])
        self.assertEqual(answer.evidence[0].metadata["official_known_as_of"], known.isoformat())
        result = validate_answer_obligations(TurnRequest("FPT board", "graph-cutoff"), bind_verified_claims(answer), obligations=(obligation,))
        self.assertEqual(result.state, "insufficient", result)
        self.assertEqual(result.claims, ())

    def test_governed_graph_count_and_complete_list_survive_full_canonical_pipeline(self):
        for operation in ("count", "complete_set"):
            with self.subTest(operation=operation):
                answer, _, _ = self._answer(operation=operation, run_pipeline=True)
                self.assertEqual(answer.state, "full", answer)
                self.assertTrue(answer.claims)
                if operation == "count":
                    self.assertEqual(answer.claims[0]["value"], 1)
                    self.assertEqual(answer.claims[0]["unit"], "entities")
                else:
                    self.assertEqual(answer.claims[0]["object_name"], "Ông Nguyễn Văn A")

    def test_graph_count_without_complete_set_proof_cannot_publish_a_total(self):
        answer, _, _ = self._answer(operation="count", run_pipeline=True, complete=False)
        self.assertNotEqual(answer.state, "full")
        self.assertFalse(answer.claims)
