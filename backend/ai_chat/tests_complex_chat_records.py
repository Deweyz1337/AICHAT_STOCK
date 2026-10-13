"""Offline controlled-record tests for concrete complex Chat ORM hydration."""

from __future__ import annotations

import hashlib
import unittest
from datetime import date, datetime, timezone
from decimal import Decimal
from types import SimpleNamespace as Row

from ai_chat.domain.complex_chat import ComplexObligation
from ai_chat.domain.contracts import AuthorizationContext, EvidenceReceipt
from ai_chat.infrastructure.complex_chat_authority import TrustedComplexChatAuthority
from ai_chat.infrastructure.complex_chat_records import (
    DjangoComplexChatRecords,
    GovernedModels,
)

SOURCE = "a" * 64
MANIFEST = "b" * 64
EDGE_HASH = "c" * 64
NOW = datetime(2026, 10, 14, tzinfo=timezone.utc)
AUTH = AuthorizationContext("tenant-1", "principal-1")


def _field(row, path):
    value = row
    for part in path.split("__"):
        value = getattr(value, part)
    return value


class Query:
    def __init__(self, rows):
        self.rows = rows

    def filter(self, **kwargs):
        return Query([row for row in self.rows if all(
            _field(row, key) == value for key, value in kwargs.items()
        )])

    def order_by(self, *keys):
        rows = list(self.rows)
        for key in reversed(keys):
            descending = key.startswith("-")
            rows.sort(key=lambda item: _field(item, key.lstrip("-")), reverse=descending)
        return Query(rows)

    def first(self):
        return self.rows[0] if self.rows else None


class Manager:
    def __init__(self, rows):
        self.rows = rows
        self.aliases = []

    def using(self, alias):
        self.aliases.append(alias)
        return Query(self.rows)


def model(rows):
    return Row(objects=Manager(rows))


class Fixture:
    def __init__(self):
        self.document = Row(id="doc-1", tenant_key="tenant-1", corpus_id="corpus-1",
                            ticker="SSI", period_end=date(2024, 12, 31), consolidated=True)
        self.version = Row(
            id="v-uuid", document_id="doc-1", document=self.document, version_id="v1",
            source_sha256=SOURCE, source_metadata={"official_published_at": "2025-04-01"},
            published_at=datetime(2025, 4, 2, tzinfo=timezone.utc),
            lifecycle="published", answer_acceptance="accepted", is_active=True,
        )
        content = "Nguồn ghi doanh thu 100 VND."
        self.chunk = Row(
            chunk_id="chunk-1", version=self.version, version_id="v-uuid",
            searchable=True, content=content,
            content_sha256=hashlib.sha256(content.encode()).hexdigest(),
            metadata={"source_locator": "page:1"},
        )
        self.fact = Row(
            tenant_key="tenant-1", corpus_id="corpus-1", document_version_id="v1",
            cell_id="cell-1", chunk_id="chunk-1", source_sha256=SOURCE,
            ticker="SSI", metric_key="operating_revenue", unit="VND",
            value=Decimal("100.000000000000"), period_end=date(2024, 12, 31),
            source_locator="page:1:table:1:cell:1", consolidated=True,
            projection_version="local-r1-projection/v1", row_label="Doanh thu",
            report_type="annual_audited_financial_statement",
            table_family="income_statement", column_label="Năm 2024",
        )
        self.release = Row(
            release_id="release-1", manifest_sha256=MANIFEST, status="active",
            tenant_key="tenant-1", corpus_id="corpus-1",
        )
        self.subject = Row(
            id="issuer-1", tenant_key="tenant-1", corpus_id="corpus-1",
            metadata={"ticker": "SSI"}, canonical_name="SSI",
            graph_eligible=True, review_status="accepted",
        )
        self.object = Row(
            id="person-1", tenant_key="tenant-1", corpus_id="corpus-1",
            metadata={}, canonical_name="Nguyễn A",
            graph_eligible=True, review_status="accepted",
        )
        self.source_candidate = Row(
            tenant_key="tenant-1", corpus_id="corpus-1",
            graph_eligible=True, review_status="accepted", access_policy_key="r3-relation-key",
            source_version=self.version, source_chunk=self.chunk,
        )
        self.relation = Row(
            id="rel-1", release=self.release, tombstoned_at=None,
            known_as_of=datetime(2025, 4, 2, tzinfo=timezone.utc),
            source_candidate=self.source_candidate, access_policy_key="r3-relation-key",
            attributes={"role": "chair"}, subject=self.subject, subject_id="issuer-1",
            object=self.object, object_id="person-1", predicate="HAS_BOARD_MEMBER",
            reporting_period_end=date(2024, 12, 31), valid_from=None, valid_to=None,
        )
        self.graph_evidence = Row(
            id="edge-1", relation=self.relation, document_version=self.version,
            chunk=self.chunk, revocation_ref="", evidence_sha256=EDGE_HASH,
            source_locator="page:1:line:3",
        )
        self.gate = Row(
            id="gate-1", version=self.version, gate="rights", decision="accepted",
            access_policy_key="r3-anchor-key",
            created_at=datetime(2025, 4, 3, tzinfo=timezone.utc),
        )
        self.temporal = Row(
            id="temporal-1", version=self.version, gate="temporal", decision="accepted",
            official_known_as_of=datetime(2025, 4, 1, tzinfo=timezone.utc),
            created_at=datetime(2025, 4, 3, tzinfo=timezone.utc),
        )
        self.models = GovernedModels(
            model([self.fact]), model([self.version]), model([self.chunk]),
            model([self.release]), model([self.relation]),
            model([self.graph_evidence]), model([self.gate, self.temporal]),
        )
        self.repo = DjangoComplexChatRecords(corpus_id="corpus-1",
            financial_database_alias="finance-fake", knowledge_database_alias="knowledge-fake",
            models=self.models)


class GovernedRecordTests(unittest.TestCase):
    def setUp(self):
        self.fixture = Fixture()
        self.metric = ComplexObligation(
            obligation_id="metric:operating_revenue:SSI:2024", kind="metric",
            query_text="Đánh giá doanh thu", entities=("SSI",), periods=("2024",),
            metric_key="operating_revenue",
        )
        self.document = ComplexObligation(
            obligation_id="doc:SSI:2024", kind="document", query_text="Giải thích doanh thu",
            entities=("SSI",), periods=("2024",),
        )
        self.graph = ComplexObligation(
            obligation_id="relation:SSI:2024", kind="relationship",
            query_text="Ai là chủ tịch?", entities=("SSI",), periods=("2024",),
        )

    def test_r1_cell_version_sha_chunk_and_locator_reread(self):
        f = self.fixture
        raw = {
            "document_version_id": "v1", "cell_id": "cell-1",
            "metric": "operating_revenue", "value": str(f.fact.value),
            "unit": "VND", "period_end": "2024-12-31",
            "source_locator": f.fact.source_locator,
            "period_kind": "annual", "period": "FY",
            "report_type": f.fact.report_type, "statement_type": f.fact.table_family,
        }
        record = f.repo.resolve_record("R1", self.metric, raw, AUTH, now=NOW)
        self.assertEqual(record.candidate.source_sha256, SOURCE)
        self.assertEqual(record.candidate.source_id, "cell-1")
        self.assertEqual(f.repo.current_record(record.candidate, AUTH, now=NOW), record)
        self.assertEqual(f.models.financial_fact.objects.aliases, ["finance-fake", "finance-fake"])
        self.assertEqual(f.models.document_version.objects.aliases,
                         ["knowledge-fake", "knowledge-fake"])
        f.fact.source_sha256 = "0" * 64
        self.assertIsNone(f.repo.current_record(record.candidate, AUTH, now=NOW))

    def test_r1_current_publication_and_chunk_hash_required(self):
        f = self.fixture
        self.assertIsNotNone(f.repo._r1("m", "v1", "cell-1", AUTH, NOW))
        f.version.is_active = False
        self.assertIsNone(f.repo._r1("m", "v1", "cell-1", AUTH, NOW))
        f.version.is_active = True
        f.chunk.content = "changed"
        self.assertIsNone(f.repo._r1("m", "v1", "cell-1", AUTH, NOW))

    def test_r1_publication_does_not_create_rights(self):
        record = self.fixture.repo._r1("m", "v1", "cell-1", AUTH, NOW)
        self.assertTrue(record.published)
        self.assertEqual(record.access_policy_key, "rights-pending")

    def test_r1_source_policy_decision_is_fresh_server_input(self):
        f = self.fixture
        decisions = ["reviewed-key", "rights-rejected"]
        calls = []

        def lookup(kind, version, authority, *, now):
            calls.append((kind, version.version_id, authority.tenant_key, now))
            return decisions.pop(0)

        repo = DjangoComplexChatRecords(corpus_id="corpus-1", models=f.models,
                                        source_policy_key=lookup)
        first = repo._r1("m", "v1", "cell-1", AUTH, NOW)
        second = repo.current_record(first.candidate, AUTH, now=NOW)
        self.assertEqual(first.access_policy_key, "reviewed-key")
        self.assertEqual(second.access_policy_key, "rights-rejected")
        self.assertEqual(len(calls), 2)

    def test_r1_actual_identity_port_accepts_only_matching_row(self):
        f = self.fixture
        raw = {
            "document_version_id": "v1", "cell_id": "cell-1",
            "metric": "operating_revenue", "value": str(f.fact.value),
            "unit": "VND", "period_end": "2024-12-31",
            "source_locator": f.fact.source_locator,
            "period_kind": "annual", "period": "FY",
            "report_type": f.fact.report_type, "statement_type": f.fact.table_family,
        }
        identity = TrustedComplexChatAuthority(repository=f.repo)
        self.assertIsNotNone(identity.resolve_candidate("R1", self.metric, raw, AUTH,
                                                       now=NOW))
        raw["source_locator"] = "wrong"
        self.assertIsNone(identity.resolve_candidate("R1", self.metric, raw, AUTH,
                                                     now=NOW))

    def test_r1_same_december_end_rejects_quarter_row_for_annual_obligation(self):
        f = self.fixture
        # The persisted typed cell has the real R1 row shape, including source
        # report type and column duration. Its end date equals the annual end.
        f.fact.report_type = "quarterly_financial_statement"
        f.fact.column_label = "Quý IV năm 2024"
        raw = {
            "document_version_id": "v1", "cell_id": "cell-1",
            "metric": "operating_revenue", "value": str(f.fact.value),
            "unit": "VND", "period_end": "2024-12-31",
            "source_locator": f.fact.source_locator,
            "period_kind": "quarter", "period": "Q4",
            "report_type": f.fact.report_type, "statement_type": f.fact.table_family,
        }
        current = f.repo.resolve_record("R1", self.metric, raw, AUTH, now=NOW)
        self.assertIsNotNone(current)
        self.assertEqual(current.candidate.period_start, date(2024, 10, 1))
        identity = TrustedComplexChatAuthority(repository=f.repo)
        self.assertIsNone(identity.resolve_candidate("R1", self.metric, raw, AUTH, now=NOW))

        quarter = ComplexObligation(
            obligation_id="metric:operating_revenue:SSI:2024-Q4", kind="metric",
            query_text="Doanh thu quý IV", entities=("SSI",), periods=("2024-Q4",),
            metric_key="operating_revenue",
        )
        admitted = identity.resolve_candidate("R1", quarter, raw, AUTH, now=NOW)
        self.assertIsNotNone(admitted)
        self.assertEqual(admitted.period_start, date(2024, 10, 1))

    def test_r1_balance_sheet_remains_instant_at_asof_date(self):
        f = self.fixture
        f.fact.metric_key = "short_term_receivables"
        f.fact.table_family = "balance_sheet"
        f.fact.column_label = "Tại ngày 31/12/2024"
        asof = ComplexObligation(
            obligation_id="metric:short_term_receivables:SSI:2024-12-31", kind="metric",
            query_text="Phải thu ngắn hạn tại 31/12/2024", entities=("SSI",),
            periods=("2024-12-31",), metric_key="short_term_receivables",
        )
        raw = {
            "document_version_id": "v1", "cell_id": "cell-1",
            "metric": "short_term_receivables", "value": str(f.fact.value),
            "unit": "VND", "period_end": "2024-12-31",
            "source_locator": f.fact.source_locator,
            "period_kind": "instant", "period": "FY",
            "report_type": f.fact.report_type, "statement_type": "balance_sheet",
        }
        identity = TrustedComplexChatAuthority(repository=f.repo)
        resolved = identity.resolve_candidate("R1", asof, raw, AUTH, now=NOW)
        self.assertIsNotNone(resolved)
        self.assertIsNone(resolved.period_start)

    def test_r2_quote_offsets_and_chunk_bytes_reread(self):
        f = self.fixture
        quote = "doanh thu 100"
        start = f.chunk.content.index(quote)
        receipt = EvidenceReceipt(
            "q1", "document_chunk", "chunk-1", "doanh thu",
            {"document_version_id": "v1", "quote": quote,
             "offset_start": start, "offset_end": start + len(quote),
             "source_locator": "page:1"},
        )
        record = f.repo.resolve_record("R2", self.document,
                                       {"receipt": receipt}, AUTH, now=NOW)
        self.assertEqual(record.candidate.text, quote)
        self.assertEqual(record.candidate.source_id, "chunk-1")
        self.assertEqual(f.repo.current_record(record.candidate, AUTH, now=NOW), record)
        f.chunk.content = f.chunk.content.replace("100", "900")
        self.assertIsNone(f.repo.current_record(record.candidate, AUTH, now=NOW))

    def test_r2_rejects_unverified_quote_or_unpersisted_cell(self):
        f = self.fixture
        receipt = EvidenceReceipt("q1", "document_chunk", "chunk-1", "scope", {
            "document_version_id": "v1", "quote": "invented", "offset_start": 0,
            "offset_end": 8,
        })
        self.assertIsNone(f.repo.resolve_record("R2", self.document,
                          {"receipt": receipt}, AUTH, now=NOW))

    def test_r2_actual_identity_port_binds_quote_and_offset(self):
        f = self.fixture
        quote = "doanh thu 100"
        start = f.chunk.content.index(quote)
        receipt = EvidenceReceipt("q1", "document_chunk", "chunk-1", "scope", {
            "document_version_id": "v1", "quote": quote,
            "offset_start": start, "offset_end": start + len(quote),
            "source_locator": "page:1",
        })
        raw = {"receipt": receipt, "claim": {"evidence_ids": ["q1"]}}
        identity = TrustedComplexChatAuthority(repository=f.repo)
        self.assertIsNotNone(identity.resolve_candidate("R2", self.document,
                                                       raw, AUTH, now=NOW))
        receipt.metadata["quote"] = "tampered"
        self.assertIsNone(identity.resolve_candidate("R2", self.document,
                                                     raw, AUTH, now=NOW))
        receipt = EvidenceReceipt("c1", "typed_financial_table_cell", "v1:t:line:1", "scope", {
            "document_version_id": "v1", "cell_id": "not-projected",
            "source_locator": "page:1",
        })
        self.assertIsNone(f.repo.resolve_record("R2", self.document,
                          {"receipt": receipt}, AUTH, now=NOW))

    def test_r3_active_release_anchor_and_latest_rights_reread(self):
        f = self.fixture
        receipt = EvidenceReceipt("edge-1", "graph_relation", "v1", "rel-1", {
            "relation_id": "rel-1",
        })
        record = f.repo.resolve_record("R3", self.graph,
                                       {"receipt": receipt}, AUTH, now=NOW)
        self.assertEqual(record.candidate.release_sha256, MANIFEST)
        self.assertEqual(record.candidate.anchor_evidence_sha256, EDGE_HASH)
        self.assertEqual(record.anchor_access_policy_key, "r3-anchor-key")
        self.assertEqual(f.repo.current_record(record.candidate, AUTH, now=NOW), record)
        f.gate.decision = "rejected"
        changed = f.repo.current_record(record.candidate, AUTH, now=NOW)
        self.assertEqual(changed.anchor_access_policy_key, "rights-pending")
        self.assertNotEqual(changed.revision, record.revision)

    def test_r3_tombstone_revocation_or_inactive_release_denies(self):
        f = self.fixture
        record = f.repo._r3("g", "edge-1", "rel-1", AUTH, NOW)
        self.assertIsNotNone(record)
        f.relation.tombstoned_at = NOW
        self.assertIsNone(f.repo.current_record(record.candidate, AUTH, now=NOW))
        f.relation.tombstoned_at = None
        f.graph_evidence.revocation_ref = "revoked"
        self.assertIsNone(f.repo.current_record(record.candidate, AUTH, now=NOW))
        f.graph_evidence.revocation_ref = ""
        f.release.status = "staged"
        self.assertIsNone(f.repo.current_record(record.candidate, AUTH, now=NOW))

    def test_r3_temporal_source_and_chunk_drift_denies(self):
        f = self.fixture
        record = f.repo._r3("g", "edge-1", "rel-1", AUTH, NOW)
        self.assertIsNotNone(record)
        f.temporal.decision = "rejected"
        self.assertIsNone(f.repo.current_record(record.candidate, AUTH, now=NOW))
        f.temporal.decision = "accepted"
        f.source_candidate.access_policy_key = "different"
        self.assertIsNone(f.repo.current_record(record.candidate, AUTH, now=NOW))
        f.source_candidate.access_policy_key = "r3-relation-key"
        f.chunk.content = "mutated"
        self.assertIsNone(f.repo.current_record(record.candidate, AUTH, now=NOW))

    def test_r3_object_and_source_candidate_cross_scope_denied_before_text(self):
        f = self.fixture
        record = f.repo._r3("g", "edge-1", "rel-1", AUTH, NOW)
        self.assertIsNotNone(record)
        for item in (f.object, f.source_candidate):
            for field, wrong in (("tenant_key", "other"), ("corpus_id", "other")):
                with self.subTest(record=item, field=field):
                    original = getattr(item, field)
                    setattr(item, field, wrong)
                    self.assertIsNone(f.repo._r3("g", "edge-1", "rel-1", AUTH, NOW))
                    self.assertIsNone(f.repo.current_record(record.candidate, AUTH, now=NOW))
                    setattr(item, field, original)

    def test_wrong_tenant_or_corpus_denied_at_record_layer(self):
        f = self.fixture
        record = f.repo._r1("m", "v1", "cell-1", AUTH, NOW)
        self.assertIsNone(f.repo.current_record(
            record.candidate, AuthorizationContext("other", "p"), now=NOW))
        f.document.corpus_id = "other"
        self.assertIsNone(f.repo.current_record(record.candidate, AUTH, now=NOW))

    def test_explicit_source_tenant_resolver_scopes_orm_queries(self):
        f = self.fixture
        f.document.tenant_key = "public"
        f.fact.tenant_key = "public"
        f.release.tenant_key = "public"
        f.subject.tenant_key = "public"
        f.object.tenant_key = "public"
        f.source_candidate.tenant_key = "public"
        f.repo.source_tenant_resolver = lambda owner, *, now: AuthorizationContext(
            "public", owner.principal_id, service_plan=owner.service_plan,
            locale=owner.locale, policy_version=owner.policy_version,
        )
        record = f.repo._r1("m", "v1", "cell-1", AUTH, NOW)
        self.assertEqual(record.tenant_key, "public")
        self.assertIsNotNone(f.repo._r3("g", "edge-1", "rel-1", AUTH, NOW))
        f.repo.source_tenant_resolver = lambda owner, *, now: None
        self.assertIsNone(f.repo.current_record(record.candidate, AUTH, now=NOW))


if __name__ == "__main__":
    unittest.main()
