"""Pure source-port checks for the opt-in complex Chat bridge."""

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from unittest import TestCase

from ai_knowledge.infrastructure.graph_repository import PublishedGraphEdge

from ai_chat.application.complex_chat.planner import build_plan
from ai_chat.domain.complex_chat import (
    ComplexObligation,
    SourceCandidate,
    SourceGrantProof,
)
from ai_chat.domain.contracts import (
    Answer,
    AuthorizationContext,
    EvidenceReceipt,
    TurnRequest,
)
from ai_chat.infrastructure.complex_chat_sources import ComplexChatSources
from ai_chat.infrastructure.graph import DjangoRelationshipKnowledgeRepository

NOW = datetime(2026, 10, 13, 9, 0, tzinfo=timezone.utc)
SHA = "a" * 64
ANCHOR_SHA = "b" * 64
RELEASE_SHA = "c" * 64
AUTH = AuthorizationContext("public", "owner-1")
REQUEST = TurnRequest(text="Doanh thu FPT năm 2025?", idempotency_key="complex-1", ticker="FPT")
METRIC = ComplexObligation(obligation_id="metric:net_revenue:FPT:2025", kind="metric",
                           query_text="Doanh thu thuần FPT", metric_key="net_revenue",
                           entities=("FPT",), periods=("2025",))
RELATION = ComplexObligation(obligation_id="o2", kind="relationship",
                             query_text="HĐQT của FPT gồm những ai?", entities=("FPT",),
                             periods=("2025-12-31",))
DOCUMENT = ComplexObligation(obligation_id="o3", kind="document",
                             query_text="Giải thích chính sách FPT", entities=("FPT",), periods=())


def candidate(kind="R1"):
    obligation_id = {"R1": METRIC.obligation_id, "R2": "o3", "R3": "o2"}[kind]
    base = {"evidence_id": "ev-1", "obligation_id": obligation_id,
            "source_kind": kind, "source_id": "doc-1", "source_version": "version-1",
            "source_sha256": SHA, "evidence_sha256": ANCHOR_SHA, "text": "Bound source fact",
            "locator": "page=2|chunk=chunk-1", "coverage": "exact", "entity_id": "FPT",
            "period_end": date(2025, 12, 31), "known_as_of": NOW, "scope": "consolidated"}
    if kind == "R1":
        base.update(unit="VND", value="100", period_start=date(2025, 1, 1))
    if kind == "R3":
        base.update(source_id="relation-1", source_version="graph-v1",
                    release_id="release-1", release_sha256=RELEASE_SHA,
                    graph_subject="issuer-1", graph_predicate="HAS_BOARD_MEMBER",
                    graph_object="person-1", entity_role="Chủ tịch",
                    anchor_source_id="doc-1", anchor_source_version="version-1",
                    anchor_source_sha256=SHA, anchor_evidence_id="ev-1",
                    anchor_evidence_sha256=ANCHOR_SHA)
    return SourceCandidate(**base)


class Identity:
    def __init__(self, item=None):
        self.item = item or candidate()
        self.calls = 0

    def resolve_candidate(self, source_kind, obligation, raw_item, authority, *, now):
        self.calls += 1
        return self.item


class Authority:
    def __init__(self, *, revoked=False, changed_hash=False, anchor_revoked=False,
                 release_changed=False):
        self.revoked = revoked
        self.changed_hash = changed_hash
        self.anchor_revoked = anchor_revoked
        self.release_changed = release_changed

    def current_grant(self, item, owner, *, now):
        return SourceGrantProof(
            tenant_key=owner.tenant_key, principal_id=owner.principal_id,
            authorization_epoch="1", policy_epoch=owner.policy_version, source_epoch="1",
            source_id=item.source_id, source_version=item.source_version,
            source_sha256="d" * 64 if self.changed_hash else item.source_sha256,
            published=True, revoked=self.revoked, access=True, process=True,
            persist=True, display=True, external_processing=False,
            valid_until=now + timedelta(hours=1),
            release_id="other-release" if self.release_changed else item.release_id,
            release_sha256=item.release_sha256,
            anchor_source_id=item.anchor_source_id,
            anchor_source_version=item.anchor_source_version,
            anchor_source_sha256=item.anchor_source_sha256,
            anchor_published=True if item.source_kind == "R3" else None,
            anchor_revoked=self.anchor_revoked if item.source_kind == "R3" else None,
            anchor_access=True if item.source_kind == "R3" else None,
            anchor_process=True if item.source_kind == "R3" else None,
            anchor_persist=True if item.source_kind == "R3" else None,
            anchor_display=True if item.source_kind == "R3" else None,
            anchor_external_processing=False if item.source_kind == "R3" else None,
            anchor_valid_until=now + timedelta(hours=1) if item.source_kind == "R3" else None,
        )


class Financial:
    def __init__(self, *, value="100", derived=False, metric_key="net_revenue",
                 returned_kind=None, returned_report_type=None):
        self.calls = 0
        self.last_period = None
        self.last_cutoff = None
        self.value = value
        self.derived = derived
        self.metric_key = metric_key
        self.returned_kind = returned_kind
        self.returned_report_type = returned_report_type
        self.last_kind = None

    def resolve_metric_keys(self, text):
        return [self.metric_key], []

    def fetch_facts(self, ticker, keys, as_of, *, knowledge_as_of=None,
                    period_kind=None):
        self.calls += 1
        self.last_period = as_of
        self.last_cutoff = knowledge_as_of
        self.last_kind = period_kind
        report_type = self.returned_report_type or (
            "annual_audited_financial_statement" if period_kind == "annual"
            else "quarterly_financial_statement"
        )
        period = "FY" if "annual" in report_type else f"Q{(int(as_of[5:7]) - 1) // 3 + 1}"
        return {"ok": True, "ticker": ticker, "facts": [{
            "metric": self.metric_key, "value": self.value, "unit": "VND",
            "period_end": as_of, "document_version_id": "version-1",
            "source_locator": "page=2|chunk=chunk-1",
            "statement_type": "derived" if self.derived else "income_statement",
            "period_kind": self.returned_kind or period_kind,
            "report_type": report_type, "period": period,
        }]}


class Relationship:
    def __init__(self, *, role="Chủ tịch", locator="page=2|chunk=chunk-1", complete=True):
        self.calls = 0
        self.role = role
        self.locator = locator
        self.complete = complete

    def answer(self, text, *, ticker, auth, obligation):
        self.calls += 1
        return Answer(
            state="full", text="FPT: director", capability_id="relationship_graph",
            claims=({"predicate": "HAS_BOARD_MEMBER", "object_id": "person-1", "role": self.role,
                     "ticker": "FPT",
                     "evidence_ids": ["ev-1"]},),
            evidence=(EvidenceReceipt("ev-1", "graph_relation", "version-1", "relation-1",
                                      {"release_id": "release-1", "relation_id": "relation-1",
                                       "predicate": "HAS_BOARD_MEMBER", "ticker": "FPT",
                                       "known_as_of": NOW.isoformat(), "period_end": "2025-12-31",
                                       "evidence_sha256": ANCHOR_SHA,
                                       "source_locator": self.locator}),),
            routing_metadata={"complete": self.complete},
        )


class Document:
    def __init__(self, *, locator="page=2|chunk=chunk-1"):
        self.calls = 0
        self.locator = locator

    def answer(self, text, *, ticker, auth, obligation):
        self.calls += 1
        return Answer(
            state="full", text="Chính sách đã công bố", capability_id="document_explanation",
            claims=({"evidence_ids": ["ev-1"]},),
            evidence=(EvidenceReceipt("ev-1", "document_chunk", "version-1", "claim-1",
                                      {"document_version_id": "version-1",
                                       "source_locator": self.locator}),),
        )


class GraphCoverage:
    def __init__(self, proven=True):
        self.proven = proven
        self.calls = 0

    def prove_complete_graph_query(self, obligation, answer, candidates, authority, *, now):
        self.calls += 1
        return self.proven


class PublicGraphRepositoryDouble:
    """Exercises the existing R3 answer adapter without opening a database."""

    def resolve_subject_id(self, **kwargs):
        return "issuer-1"

    def latest_complete_period(self, **kwargs):
        return date(2025, 12, 31)

    def complete_relation_set(self, **kwargs):
        return True

    def find_one_hop(self, **kwargs):
        return (PublishedGraphEdge(
            relation_id="relation-1", release_id="release-1", subject_id="issuer-1",
            predicate="HAS_BOARD_MEMBER", object_id="person-1", object_name="Nguyễn Văn A",
            object_aliases=(), valid_from=None, valid_to=None, known_as_of=NOW,
            reporting_period_end=date(2025, 12, 31), attributes={"role": "Chủ tịch"},
            evidence=({"evidence_id": "ev-1", "document_version_id": "version-1",
                       "source_locator": "page=2|chunk=chunk-1",
                       "evidence_sha256": ANCHOR_SHA},), subject_ticker="FPT",
        ),)


class ComplexChatSourcesTests(TestCase):
    def test_denied_current_source_mapping_prevents_direct_document_io(self):
        document = Document()
        authority = Authority()
        authority.source_context = lambda owner, *, now: None
        result = ComplexChatSources(document=document, identity_resolver=Identity(candidate("R2")),
                                    source_authority=authority).retrieve(
            DOCUMENT, REQUEST, AUTH, now=NOW,
        )
        self.assertEqual((result.reason_code, document.calls),
                         ("source_authority_unavailable", 0))

    def test_direct_document_uses_mapped_source_tenant_but_grant_uses_chat_owner(self):
        owner = AuthorizationContext("user:7", "user:7", service_plan="premium")

        class CapturingDocument(Document):
            def answer(self, text, *, ticker, auth, obligation):
                self.last_auth = auth
                return super().answer(text, ticker=ticker, auth=auth, obligation=obligation)

        document = CapturingDocument()
        authority = Authority()
        authority.source_context = lambda caller, *, now: AuthorizationContext(
            "public", caller.principal_id, caller.service_plan,
            caller.locale, caller.policy_version,
        )
        result = ComplexChatSources(document=document,
            identity_resolver=Identity(candidate("R2")), source_authority=authority).retrieve(
            DOCUMENT, REQUEST, owner, now=NOW,
        )
        self.assertEqual((result.coverage, document.last_auth.tenant_key,
                          document.last_auth.principal_id), ("exact", "public", "user:7"))

    def test_metric_port_tenant_mismatch_refuses_before_fetch(self):
        financial = Financial()
        financial.tenant_key = "public"
        authority = Authority()
        authority.source_context = lambda caller, *, now: AuthorizationContext(
            "user:7", caller.principal_id, caller.service_plan,
            caller.locale, caller.policy_version,
        )
        owner = AuthorizationContext("user:7", "user:7", service_plan="premium")
        result = ComplexChatSources(financial=financial, identity_resolver=Identity(),
                                    source_authority=authority).retrieve(
            METRIC, REQUEST, owner, now=NOW,
        )
        self.assertEqual((result.reason_code, financial.calls),
                         ("source_binding_mismatch", 0))

    def test_missing_identity_refuses_before_financial_source_call(self):
        financial = Financial()
        result = ComplexChatSources(financial=financial, source_authority=Authority()).retrieve(
            METRIC, REQUEST, AUTH, now=NOW,
        )
        self.assertEqual(result.reason_code, "source_identity_unavailable")
        self.assertEqual(financial.calls, 0)

    def test_missing_current_authority_refuses_before_financial_source_call(self):
        financial = Financial()
        result = ComplexChatSources(financial=financial, identity_resolver=Identity()).retrieve(
            METRIC, REQUEST, AUTH, now=NOW,
        )
        self.assertEqual(result.reason_code, "source_authority_unavailable")
        self.assertEqual(financial.calls, 0)

    def test_metric_axis_identity_must_match_resolved_single_r1_key_before_fetch(self):
        financial = Financial()
        mislabeled = replace(METRIC, obligation_id="metric:profit_after_tax:FPT:2025")
        result = ComplexChatSources(financial=financial, identity_resolver=Identity(),
                                    source_authority=Authority()).retrieve(
            mislabeled, REQUEST, AUTH, now=NOW,
        )
        self.assertEqual((result.reason_code, financial.calls), ("source_binding_mismatch", 0))

    def test_current_planner_metric_axis_consumes_single_typed_r1_key(self):
        question = "Phân tích và đối chiếu chất lượng tăng trưởng doanh thu SSI năm 2023 và 2024"
        request = TurnRequest(text=question, idempotency_key="planner-axis", ticker="SSI")
        plan = build_plan(request)
        axis = next(item for item in plan.obligations
                    if item.obligation_id == "metric:operating_revenue:SSI:2023")
        self.assertEqual((axis.metric_key, axis.entities, axis.periods),
                         ("operating_revenue", ("SSI",), ("2023",)))
        axis_candidate = SourceCandidate(**{**candidate().__dict__,
            "obligation_id": axis.obligation_id, "entity_id": "SSI",
            "period_start": date(2023, 1, 1), "period_end": date(2023, 12, 31)})
        financial = Financial(metric_key="operating_revenue")
        result = ComplexChatSources(financial=financial,
            identity_resolver=Identity(axis_candidate), source_authority=Authority()).retrieve(
            axis, request, AUTH, now=NOW,
        )
        self.assertEqual((result.coverage, financial.last_period, len(result.candidates)),
                         ("exact", "2023-12-31", 1))

    def test_current_grant_accepts_exact_metric_candidate_without_model(self):
        financial = Financial()
        result = ComplexChatSources(financial=financial, identity_resolver=Identity(),
                                    source_authority=Authority()).retrieve(
            METRIC, REQUEST, AUTH, now=NOW,
        )
        self.assertEqual((result.coverage, len(result.candidates), financial.calls), ("exact", 1, 1))
        self.assertFalse(result.complete_set)

    def test_revoked_or_drifted_source_is_gap(self):
        for authority in (Authority(revoked=True), Authority(changed_hash=True)):
            with self.subTest(authority=authority.__dict__):
                result = ComplexChatSources(financial=Financial(), identity_resolver=Identity(),
                                            source_authority=authority).retrieve(
                    METRIC, REQUEST, AUTH, now=NOW,
                )
                self.assertEqual(result.candidates, ())
                self.assertEqual(result.reason_code,
                                 "source_binding_mismatch" if authority.changed_hash else "source_rights_changed")

    def test_raw_value_mismatch_is_gap_even_when_resolver_grant_agree(self):
        drift = SourceCandidate(**{**candidate().__dict__, "value": "101"})
        result = ComplexChatSources(financial=Financial(), identity_resolver=Identity(drift),
                                    source_authority=Authority()).retrieve(
            METRIC, REQUEST, AUTH, now=NOW,
        )
        self.assertEqual(result.candidates, ())
        self.assertEqual(result.reason_code, "source_binding_mismatch")

    def test_float_or_composite_r1_fact_cannot_be_claimed_as_one_direct_source(self):
        for financial, reason in (
            (Financial(value=100.0), "source_binding_mismatch"),
            (Financial(derived=True), "source_constraints_unsupported"),
        ):
            with self.subTest(financial=financial.__dict__):
                result = ComplexChatSources(financial=financial,
                    identity_resolver=Identity(), source_authority=Authority()).retrieve(
                    METRIC, REQUEST, AUTH, now=NOW,
                )
                self.assertEqual((result.candidates, result.reason_code), ((), reason))

    def test_historical_graph_knowledge_cutoff_never_calls_r3(self):
        graph = Relationship()
        request = TurnRequest(text=RELATION.query_text, idempotency_key="complex-2",
                              ticker="FPT", known_as_of="2025-12-31")
        result = ComplexChatSources(relationship=graph, identity_resolver=Identity(candidate("R3")),
                                    source_authority=Authority()).retrieve(
            RELATION, request, AUTH, now=NOW,
        )
        self.assertEqual(result.reason_code, "graph_knowledge_cutoff_unsupported")
        self.assertEqual(graph.calls, 0)

    def test_context_knowledge_cutoff_also_refuses_active_graph_without_source_call(self):
        graph = Relationship()
        request = TurnRequest(text=RELATION.query_text, idempotency_key="complex-context",
                              ticker="FPT", context={"known_as_of": "2025-12-31"})
        result = ComplexChatSources(relationship=graph,
            identity_resolver=Identity(candidate("R3")), source_authority=Authority()).retrieve(
            RELATION, request, AUTH, now=NOW,
        )
        self.assertEqual((result.reason_code, graph.calls),
                         ("graph_knowledge_cutoff_unsupported", 0))

    def test_quarter_period_dispatches_exact_calendar_end(self):
        financial = Financial()
        quarter = ComplexObligation(obligation_id="metric:net_revenue:FPT:2025-Q1", kind="metric",
            query_text="Doanh thu thuần FPT", metric_key="net_revenue",
            entities=("FPT",), periods=("2025-Q1",))
        q_candidate = SourceCandidate(**{**candidate().__dict__,
            "obligation_id": quarter.obligation_id,
            "period_start": date(2025, 1, 1), "period_end": date(2025, 3, 31)})
        result = ComplexChatSources(financial=financial,
            identity_resolver=Identity(q_candidate), source_authority=Authority()).retrieve(
            quarter, REQUEST, AUTH, now=NOW,
        )
        self.assertEqual((result.coverage, financial.last_period), ("exact", "2025-03-31"))

    def test_flow_fy_q4_same_end_cannot_cross_duration_basis(self):
        quarter = ComplexObligation(obligation_id="metric:net_revenue:FPT:2025-Q4", kind="metric",
            query_text="Doanh thu quý IV", metric_key="net_revenue",
            entities=("FPT",), periods=("2025-Q4",))
        quarter_candidate = SourceCandidate(**{**candidate().__dict__,
            "obligation_id": quarter.obligation_id,
            "period_start": date(2025, 10, 1)})
        cases = (
            (METRIC, candidate(), Financial(returned_kind="quarter",
                returned_report_type="quarterly_financial_statement"), "annual"),
            (quarter, quarter_candidate, Financial(returned_kind="annual",
                returned_report_type="annual_audited_financial_statement"), "quarter"),
        )
        for obligation, resolved, financial, requested in cases:
            with self.subTest(requested=requested):
                result = ComplexChatSources(financial=financial,
                    identity_resolver=Identity(resolved), source_authority=Authority()).retrieve(
                    obligation, REQUEST, AUTH, now=NOW,
                )
                self.assertEqual(financial.last_kind, requested)
                self.assertEqual((result.candidates, result.reason_code),
                                 ((), "source_binding_mismatch"))

    def test_flow_date_without_duration_is_not_misread_as_instant_stock(self):
        dated = replace(METRIC, obligation_id="metric:net_revenue:FPT:2025-12-31",
                        periods=("2025-12-31",))
        financial = Financial()
        result = ComplexChatSources(financial=financial, identity_resolver=Identity(),
                                    source_authority=Authority()).retrieve(
            dated, REQUEST, AUTH, now=NOW,
        )
        self.assertEqual((result.reason_code, financial.calls),
                         ("source_constraints_unsupported", 0))

    def test_document_source_is_direct_and_still_needs_trusted_identity_and_grant(self):
        document = Document()
        result = ComplexChatSources(document=document, identity_resolver=Identity(candidate("R2")),
                                    source_authority=Authority()).retrieve(
            DOCUMENT, REQUEST, AUTH, now=NOW,
        )
        self.assertEqual((result.coverage, len(result.candidates), document.calls), ("exact", 1, 1))
        self.assertEqual(result.candidates[0].source_kind, "R2")

    def test_document_locator_drift_refuses_otherwise_valid_identity(self):
        result = ComplexChatSources(document=Document(locator="different-page"),
            identity_resolver=Identity(candidate("R2")), source_authority=Authority()).retrieve(
            DOCUMENT, REQUEST, AUTH, now=NOW,
        )
        self.assertEqual((result.candidates, result.reason_code),
                         ((), "source_binding_mismatch"))

    def test_r3_release_and_anchor_bind_complete_set(self):
        graph = Relationship()
        coverage = GraphCoverage()
        result = ComplexChatSources(relationship=graph, identity_resolver=Identity(candidate("R3")),
                                    source_authority=Authority(), graph_coverage=coverage).retrieve(
            RELATION, REQUEST, AUTH, now=NOW,
        )
        self.assertEqual((result.coverage, result.complete_set, graph.calls, coverage.calls),
                         ("exact", True, 1, 1))

    def test_r3_release_complete_flag_alone_cannot_prove_uncapped_query(self):
        result = ComplexChatSources(relationship=Relationship(),
            identity_resolver=Identity(candidate("R3")), source_authority=Authority()).retrieve(
            RELATION, REQUEST, AUTH, now=NOW,
        )
        self.assertEqual((result.coverage, result.complete_set, result.reason_code),
                         ("partial", False, "source_partial"))

    def test_existing_r3_public_answer_adapter_is_consumed_without_db_or_model(self):
        graph = DjangoRelationshipKnowledgeRepository(repository=PublicGraphRepositoryDouble())
        result = ComplexChatSources(relationship=graph,
            identity_resolver=Identity(candidate("R3")), source_authority=Authority()).retrieve(
            RELATION, REQUEST, AUTH, now=NOW,
        )
        self.assertEqual((result.coverage, result.complete_set, len(result.candidates)),
                         ("partial", False, 1))
        self.assertEqual(result.candidates[0].source_id, "relation-1")

    def test_r3_release_drift_never_yields_complete_set(self):
        drift = SourceCandidate(**{**candidate("R3").__dict__, "release_id": "other-release"})
        result = ComplexChatSources(relationship=Relationship(), identity_resolver=Identity(drift),
                                    source_authority=Authority()).retrieve(
            RELATION, REQUEST, AUTH, now=NOW,
        )
        self.assertEqual(result.candidates, ())
        self.assertEqual(result.reason_code, "source_binding_mismatch")

    def test_r3_current_release_or_anchor_rights_must_survive_grant(self):
        for source_authority, reason in (
            (Authority(release_changed=True), "source_binding_mismatch"),
            (Authority(anchor_revoked=True), "source_rights_changed"),
        ):
            with self.subTest(source_authority=source_authority.__dict__):
                result = ComplexChatSources(relationship=Relationship(),
                    identity_resolver=Identity(candidate("R3")),
                    source_authority=source_authority).retrieve(
                    RELATION, REQUEST, AUTH, now=NOW,
                )
                self.assertEqual(result.candidates, ())
                self.assertEqual(result.reason_code, reason)

    def test_r3_claim_role_or_locator_drift_refuses_evidence(self):
        for graph in (Relationship(role="Thành viên"), Relationship(locator="other-locator")):
            with self.subTest(graph=graph.__dict__):
                result = ComplexChatSources(relationship=graph,
                    identity_resolver=Identity(candidate("R3")),
                    source_authority=Authority()).retrieve(
                    RELATION, REQUEST, AUTH, now=NOW,
                )
                self.assertEqual(result.candidates, ())
                self.assertEqual(result.reason_code, "source_binding_mismatch")

    def test_r3_raw_temporal_drift_refuses_even_with_trusted_grant(self):
        class TemporalDrift(Relationship):
            def answer(self, text, *, ticker, auth, obligation):
                answer = super().answer(text, ticker=ticker, auth=auth, obligation=obligation)
                receipt = answer.evidence[0]
                drifted = replace(receipt, metadata={**receipt.metadata, "known_as_of": "2025-01-01T00:00:00+00:00"})
                return replace(answer, evidence=(drifted,))

        result = ComplexChatSources(relationship=TemporalDrift(),
            identity_resolver=Identity(candidate("R3")), source_authority=Authority()).retrieve(
            RELATION, REQUEST, AUTH, now=NOW,
        )
        self.assertEqual((result.candidates, result.reason_code),
                         ((), "source_binding_mismatch"))

    def test_r3_unproven_full_coverage_is_partial(self):
        result = ComplexChatSources(relationship=Relationship(complete=False),
            identity_resolver=Identity(candidate("R3")), source_authority=Authority()).retrieve(
            RELATION, REQUEST, AUTH, now=NOW,
        )
        self.assertEqual((result.coverage, result.complete_set, len(result.candidates)),
                         ("partial", False, 1))
