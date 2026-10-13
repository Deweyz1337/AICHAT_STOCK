"""Offline identity and policy checks for the complex Chat source boundary."""

import json
from dataclasses import asdict, replace
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import TestCase

from ai_chat.application.complex_chat.evidence import (
    EvidenceAdmissionError,
    validate_grant,
)
from ai_chat.domain.complex_chat import ComplexObligation, SourceCandidate
from ai_chat.domain.contracts import AuthorizationContext, EvidenceReceipt, TurnRequest
from ai_chat.infrastructure.complex_chat_authority import (
    CurrentSourceRecord,
    ExplicitSourcePolicy,
    ExplicitSourceRule,
    JsonFileSourcePolicyLoader,
    TrustedComplexChatAuthority,
    parse_explicit_policy,
)
from ai_chat.infrastructure.complex_chat_sources import ComplexChatSources

NOW = datetime(2026, 10, 13, 9, 0, tzinfo=timezone.utc)
AUTH = AuthorizationContext("public", "owner-1")
SOURCE_SHA = "a" * 64
EVIDENCE_SHA = "b" * 64
ANCHOR_SHA = "c" * 64
RELEASE_SHA = "d" * 64


def obligation(kind):
    if kind == "R1":
        return ComplexObligation(
            obligation_id="metric:net_revenue:FPT:2025", kind="metric",
            query_text="Doanh thu FPT năm 2025", metric_key="net_revenue",
            entities=("FPT",), periods=("2025",),
        )
    return ComplexObligation(
        obligation_id="doc:FPT:2025" if kind == "R2" else "graph:FPT:2025",
        kind="document" if kind == "R2" else "relationship",
        query_text="Nguồn FPT năm 2025", entities=("FPT",), periods=("2025",),
    )


def candidate(kind):
    base = {
        "evidence_id": {"R1": "fact-1", "R2": "receipt-2", "R3": "ev-3"}[kind],
        "obligation_id": obligation(kind).obligation_id,
        "source_kind": kind,
        "source_id": {"R1": "doc-1", "R2": "doc-2", "R3": "relation-3"}[kind],
        "source_version": {"R1": "version-1", "R2": "version-2", "R3": "release-1"}[kind],
        "source_sha256": SOURCE_SHA,
        "evidence_sha256": EVIDENCE_SHA,
        "text": "Verified source observation", "locator": "page=2|chunk=chunk-1",
        "coverage": "exact", "entity_id": "FPT",
        "period_end": date(2025, 12, 31), "known_as_of": NOW,
    }
    if kind == "R1":
        base.update(value="100", unit="VND", scope="consolidated",
                    period_start=date(2025, 1, 1))
    if kind == "R3":
        base.update(
            release_id="release-1", release_sha256=RELEASE_SHA,
            graph_subject="issuer-1", graph_predicate="HAS_BOARD_MEMBER",
            graph_object="person-1", entity_role="Chủ tịch",
            anchor_source_id="doc-3", anchor_source_version="version-3",
            anchor_source_sha256=ANCHOR_SHA, anchor_evidence_id="ev-3",
            anchor_evidence_sha256=EVIDENCE_SHA,
        )
    return SourceCandidate(**base)


def record(kind):
    item = candidate(kind)
    base = {
        "candidate": item,
        "record_kind": "typed_cell" if kind == "R1" else "document_chunk" if kind == "R2" else "graph_relation",
        "tenant_key": "public", "corpus_id": "reviewed-corpus",
        "primary_record_id": item.source_id,
        "primary_record_sha256": item.source_sha256,
        "document_version_id": "version-3" if kind == "R3" else item.source_version,
        "document_source_sha256": ANCHOR_SHA if kind == "R3" else SOURCE_SHA,
        "evidence_record_id": {"R1": "cell-1", "R2": "chunk-2", "R3": "ev-3"}[kind],
        "revision": "current-revision-1", "published": True, "revoked": False,
        "access_policy_key": "rights-approved-public",
    }
    if kind == "R3":
        base.update(release_record_id=item.release_id,
                    release_manifest_sha256=item.release_sha256,
                    anchor_document_id=item.anchor_source_id,
                    release_active=True, anchor_published=True, anchor_revoked=False,
                    anchor_access_policy_key="rights-approved-public")
    if kind == "R1":
        base.update(r1_period_kind="annual", r1_period_label="FY",
                    r1_report_type="annual_audited_financial_statement",
                    r1_statement_type="income_statement")
    return CurrentSourceRecord(**base)


def raw(kind):
    if kind == "R1":
        return {
            "metric": "net_revenue", "document_version_id": "version-1", "cell_id": "cell-1",
            "source_locator": "page=2|chunk=chunk-1", "period_end": "2025-12-31",
            "value": "100", "unit": "VND",
            "period_kind": "annual", "period": "FY",
            "report_type": "annual_audited_financial_statement",
            "statement_type": "income_statement",
        }
    if kind == "R2":
        return {
            "claim": {"evidence_ids": ["receipt-2"]},
            "receipt": EvidenceReceipt(
                "receipt-2", "document_chunk", "version-2", "claim-2",
                {"document_version_id": "version-2", "chunk_id": "chunk-2",
                 "source_locator": "page=2|chunk=chunk-1"},
            ),
        }
    return {
        "claim": {"evidence_ids": ["ev-3"], "predicate": "HAS_BOARD_MEMBER",
                  "object_id": "person-1", "role": "Chủ tịch", "ticker": "FPT"},
        "receipt": EvidenceReceipt(
            "ev-3", "graph_relation", "version-3", "relation-3",
            {"release_id": "release-1", "relation_id": "relation-3",
             "predicate": "HAS_BOARD_MEMBER", "ticker": "FPT",
             "evidence_sha256": EVIDENCE_SHA,
             "source_locator": "page=2|chunk=chunk-1"},
        ),
    }


def rule(kind, item, *, external=True, expiry=None):
    anchor = kind == "R3_ANCHOR"
    return ExplicitSourceRule(
        kind=kind,
        corpus_id="reviewed-corpus",
        source_id=item.anchor_source_id if anchor else item.source_id,
        source_version=item.anchor_source_version if anchor else item.source_version,
        source_sha256=item.anchor_source_sha256 if anchor else item.source_sha256,
        access_policy_key="rights-approved-public",
        access=True, process=True, persist=True, display=True,
        external_processing=external,
        valid_until=expiry or NOW + timedelta(hours=1),
        release_id=item.release_id if kind == "R3" else None,
        release_sha256=item.release_sha256 if kind == "R3" else None,
    )


def policy(*rules):
    return ExplicitSourcePolicy(
        tenant_key="public", principal_id="owner-1", authorization_epoch="session-v1",
        policy_epoch=AUTH.policy_version, valid_until=NOW + timedelta(hours=2),
        rules=tuple(rules),
    )


class Repository:
    def __init__(self, source_record):
        self.source_record = source_record
        self.resolve_calls = 0
        self.current_calls = 0

    def resolve_record(self, source_kind, source_obligation, raw_item, authority, *, now):
        self.resolve_calls += 1
        return self.source_record

    def current_record(self, source_candidate, authority, *, now):
        self.current_calls += 1
        return self.source_record


class PolicyLoader:
    def __init__(self, current):
        self.current = current
        self.calls = 0

    def current_policy(self, authority, *, now):
        self.calls += 1
        return self.current


class TrustedComplexChatAuthorityTests(TestCase):
    def test_private_source_scope_requires_current_exact_v2_owner_policy(self):
        owner = AuthorizationContext("user:7", "user:7", service_plan="premium")
        source = replace(record("R1"), tenant_key="user:7")
        repository = Repository(source)
        repository.corpus_id = "reviewed-corpus"
        scoped_policy = replace(policy(rule("R1", source.candidate)),
            tenant_key="user:7", principal_id="user:7",
            source_tenant_key="user:7", source_corpus_id="reviewed-corpus",
            source_read=True, authorization_epoch=owner.policy_version)
        loader = PolicyLoader(scoped_policy)
        trusted = TrustedComplexChatAuthority(repository=repository, policy_loader=loader)
        repository.source_tenant_resolver = trusted.source_context
        self.assertEqual(trusted.source_context(owner, now=NOW).tenant_key, "user:7")
        self.assertIsNotNone(trusted.current_grant(source.candidate, owner, now=NOW))
        loader.current = replace(scoped_policy, source_read=False)
        self.assertIsNone(trusted.source_context(owner, now=NOW))
        loader.current = replace(scoped_policy, source_corpus_id="other-corpus")
        self.assertIsNone(trusted.source_context(owner, now=NOW))
        loader.current = replace(scoped_policy, valid_until=NOW - timedelta(seconds=1))
        self.assertIsNone(trusted.source_context(owner, now=NOW))

    def test_denied_source_mapping_never_reads_current_record(self):
        owner = AuthorizationContext("user:7", "user:7", service_plan="premium")
        source = replace(record("R1"), tenant_key="user:7")
        repository = Repository(source)
        repository.corpus_id = "reviewed-corpus"
        approved = replace(policy(rule("R1", source.candidate)),
            tenant_key="user:7", principal_id="user:7",
            source_tenant_key="user:7", source_corpus_id="reviewed-corpus",
            source_read=True, authorization_epoch=owner.policy_version)
        loader = PolicyLoader(approved)
        trusted = TrustedComplexChatAuthority(repository=repository, policy_loader=loader)
        repository.source_tenant_resolver = trusted.source_context
        denied = (
            replace(approved, source_read=False),
            replace(approved, valid_until=NOW - timedelta(seconds=1)),
            replace(approved, authorization_epoch="stale-epoch"),
            replace(approved, policy_epoch="stale-policy"),
            replace(approved, source_corpus_id="other-corpus"),
        )
        for current in denied:
            with self.subTest(policy=current):
                loader.current = current
                with self.assertRaises(ValueError):
                    trusted.current_grant(source.candidate, owner, now=NOW)
                self.assertEqual(repository.current_calls, 0)

    def test_public_source_mapping_requires_explicit_current_epoch_resolver(self):
        owner = AuthorizationContext("user:7", "user:7", service_plan="premium")
        source = record("R1")
        repository = Repository(source)
        repository.corpus_id = "reviewed-corpus"
        scoped_policy = replace(policy(rule("R1", source.candidate)),
            tenant_key="user:7", principal_id="user:7",
            source_tenant_key="public", source_corpus_id="reviewed-corpus",
            source_read=True, authorization_epoch="admin-grant-epoch-4")
        loader = PolicyLoader(scoped_policy)
        trusted = TrustedComplexChatAuthority(repository=repository, policy_loader=loader)
        repository.source_tenant_resolver = trusted.source_context
        self.assertIsNone(trusted.source_context(owner, now=NOW))
        with self.assertRaises(ValueError):
            trusted.current_grant(source.candidate, owner, now=NOW)
        epochs = ["admin-grant-epoch-4"]
        trusted.authorization_epoch_resolver = lambda _owner, *, now: epochs[0]
        self.assertEqual(trusted.source_context(owner, now=NOW).tenant_key, "public")
        proof = trusted.current_grant(source.candidate, owner, now=NOW)
        validate_grant(source.candidate, proof, owner, now=NOW)
        epochs[0] = "admin-grant-epoch-5"
        self.assertIsNone(trusted.source_context(owner, now=NOW))
        with self.assertRaises(ValueError):
            trusted.current_grant(source.candidate, owner, now=NOW)

    def test_v2_policy_document_requires_exact_source_mapping(self):
        source = record("R1")
        explicit = rule("R1", source.candidate)
        payload = {
            "schema": "r4-complex-chat-source-policy/v2",
            "tenant_key": "user:7", "principal_id": "user:7",
            "authorization_epoch": "admin-grant-epoch-4", "policy_epoch": "r1-v1",
            "valid_until": (NOW + timedelta(hours=2)).isoformat(),
            "source_tenant_key": "public", "source_corpus_id": "reviewed-corpus",
            "source_read": True,
            "rules": [{**asdict(explicit), "valid_until": explicit.valid_until.isoformat()}],
        }
        self.assertEqual(parse_explicit_policy(payload).source_tenant_key, "public")
        del payload["source_corpus_id"]
        with self.assertRaises(ValueError):
            parse_explicit_policy(payload)

    def test_trusted_resolver_is_consumed_by_complex_source_bridge(self):
        source = record("R1")

        class FinancialPort:
            def resolve_metric_keys(self, text):
                return ["net_revenue"], []

            def fetch_facts(self, ticker, keys, as_of, *, knowledge_as_of=None,
                            period_kind=None):
                self.last_kind = period_kind
                return {"ok": True, "ticker": ticker, "facts": [raw("R1")]}

        repository = Repository(source)
        repository.corpus_id = "reviewed-corpus"
        scoped_policy = replace(policy(rule("R1", source.candidate)),
            source_tenant_key="public", source_corpus_id="reviewed-corpus",
            source_read=True, authorization_epoch=AUTH.policy_version)
        trusted = TrustedComplexChatAuthority(
            repository=repository, policy_loader=PolicyLoader(scoped_policy),
        )
        batch = ComplexChatSources(financial=FinancialPort(), identity_resolver=trusted,
            source_authority=trusted).retrieve(
            obligation("R1"), TurnRequest(text="Doanh thu FPT năm 2025", idempotency_key="auth-bridge"),
            AUTH, now=NOW,
        )
        self.assertEqual((batch.coverage, batch.candidates), ("exact", (source.candidate,)))

    def test_admin_policy_json_requires_every_right_and_fresh_owner_read(self):
        source = record("R1")
        explicit = rule("R1", source.candidate)
        payload = {
            "schema": "r4-complex-chat-source-policy/v1",
            "tenant_key": "public", "principal_id": "owner-1",
            "authorization_epoch": "session-v1", "policy_epoch": AUTH.policy_version,
            "valid_until": (NOW + timedelta(hours=2)).isoformat(),
            "rules": [{**asdict(explicit), "valid_until": explicit.valid_until.isoformat()}],
        }
        missing_right = json.loads(json.dumps(payload))
        del missing_right["rules"][0]["external_processing"]
        with self.assertRaises(ValueError):
            parse_explicit_policy(missing_right)
        class PolicyPathDouble:
            def __init__(self, value):
                self.value = value

            def is_symlink(self):
                return False

            def is_file(self):
                return True

            def stat(self):
                return SimpleNamespace(st_size=len(self.value))

            def read_text(self, *, encoding):
                return self.value

        path = PolicyPathDouble(json.dumps(payload))
        loader = JsonFileSourcePolicyLoader("unused")
        loader.path = path
        self.assertEqual(loader.current_policy(AUTH, now=NOW).rules, (explicit,))
        payload["rules"] = []
        path.value = json.dumps(payload)
        self.assertEqual(loader.current_policy(AUTH, now=NOW).rules, ())

    def test_r1_current_cell_and_explicit_policy_are_both_required(self):
        source = record("R1")
        repository = Repository(source)
        loader = PolicyLoader(policy(rule("R1", source.candidate)))
        authority = TrustedComplexChatAuthority(repository=repository, policy_loader=loader)
        resolved = authority.resolve_candidate("R1", obligation("R1"), raw("R1"), AUTH, now=NOW)
        proof = authority.current_grant(resolved, AUTH, now=NOW)
        validate_grant(resolved, proof, AUTH, now=NOW, require_external_processing=True)
        self.assertEqual((repository.resolve_calls, repository.current_calls, loader.calls), (1, 1, 1))
        self.assertEqual((proof.source_id, proof.source_sha256, proof.authorization_epoch),
                         ("doc-1", SOURCE_SHA, "session-v1"))

    def test_r1_raw_cell_drift_refuses_identity_before_policy(self):
        source = record("R1")
        wrong = {**raw("R1"), "cell_id": "other-cell"}
        repository = Repository(source)
        loader = PolicyLoader(policy(rule("R1", source.candidate)))
        authority = TrustedComplexChatAuthority(repository=repository, policy_loader=loader)
        self.assertIsNone(authority.resolve_candidate("R1", obligation("R1"), wrong, AUTH, now=NOW))
        self.assertEqual(loader.calls, 0)

    def test_missing_dependency_or_rule_denies_by_default(self):
        source = record("R1")
        self.assertIsNone(TrustedComplexChatAuthority().resolve_candidate(
            "R1", obligation("R1"), raw("R1"), AUTH, now=NOW,
        ))
        with self.assertRaises(ValueError):
            TrustedComplexChatAuthority(repository=Repository(source)).current_grant(
                source.candidate, AUTH, now=NOW,
            )
        denied = TrustedComplexChatAuthority(
            repository=Repository(source), policy_loader=PolicyLoader(policy()),
        ).current_grant(source.candidate, AUTH, now=NOW)
        self.assertFalse(denied.access)
        with self.assertRaises(EvidenceAdmissionError):
            validate_grant(source.candidate, denied, AUTH, now=NOW)

    def test_same_source_identity_in_other_corpus_has_no_grant(self):
        source = record("R1")
        wrong_corpus = replace(rule("R1", source.candidate), corpus_id="another-corpus")
        authority = TrustedComplexChatAuthority(
            repository=Repository(source), policy_loader=PolicyLoader(policy(wrong_corpus)),
        )
        denied = authority.current_grant(source.candidate, AUTH, now=NOW)
        self.assertFalse(denied.access)

    def test_revocation_is_read_again_and_changes_source_epoch(self):
        source = record("R1")
        repository = Repository(source)
        authority = TrustedComplexChatAuthority(
            repository=repository, policy_loader=PolicyLoader(policy(rule("R1", source.candidate))),
        )
        first = authority.current_grant(source.candidate, AUTH, now=NOW)
        repository.source_record = replace(source, revoked=True, revision="revoked-revision")
        second = authority.current_grant(source.candidate, AUTH, now=NOW)
        self.assertNotEqual(first.source_epoch, second.source_epoch)
        self.assertTrue(second.revoked)
        with self.assertRaises(EvidenceAdmissionError):
            validate_grant(source.candidate, second, AUTH, now=NOW)

    def test_policy_principal_and_epoch_are_not_inferred_from_publication(self):
        source = record("R1")
        wrong_principal = replace(policy(rule("R1", source.candidate)), principal_id="another-owner")
        authority = TrustedComplexChatAuthority(
            repository=Repository(source), policy_loader=PolicyLoader(wrong_principal),
        )
        with self.assertRaises(ValueError):
            authority.current_grant(source.candidate, AUTH, now=NOW)
        wrong_epoch = replace(policy(rule("R1", source.candidate)), policy_epoch="stale-policy")
        authority = TrustedComplexChatAuthority(
            repository=Repository(source), policy_loader=PolicyLoader(wrong_epoch),
        )
        proof = authority.current_grant(source.candidate, AUTH, now=NOW)
        with self.assertRaises(EvidenceAdmissionError):
            validate_grant(source.candidate, proof, AUTH, now=NOW)

    def test_r2_chunk_version_and_locator_are_bound(self):
        source = record("R2")
        authority = TrustedComplexChatAuthority(
            repository=Repository(source), policy_loader=PolicyLoader(policy(rule("R2", source.candidate))),
        )
        self.assertEqual(authority.resolve_candidate("R2", obligation("R2"), raw("R2"), AUTH, now=NOW),
                         source.candidate)
        wrong = raw("R2")
        wrong["receipt"] = replace(wrong["receipt"], metadata={
            **wrong["receipt"].metadata, "source_locator": "another-page",
        })
        self.assertIsNone(authority.resolve_candidate("R2", obligation("R2"), wrong, AUTH, now=NOW))

    def test_r3_release_and_document_anchor_need_distinct_explicit_rules(self):
        source = record("R3")
        item = source.candidate
        repository = Repository(source)
        loader = PolicyLoader(policy(rule("R3", item), rule("R3_ANCHOR", item)))
        authority = TrustedComplexChatAuthority(repository=repository, policy_loader=loader)
        self.assertEqual(authority.resolve_candidate("R3", obligation("R3"), raw("R3"), AUTH, now=NOW), item)
        proof = authority.current_grant(item, AUTH, now=NOW)
        validate_grant(item, proof, AUTH, now=NOW, require_external_processing=True)
        loader.current = policy(rule("R3", item))
        missing_anchor = authority.current_grant(item, AUTH, now=NOW)
        self.assertFalse(missing_anchor.anchor_access)
        with self.assertRaises(EvidenceAdmissionError):
            validate_grant(item, missing_anchor, AUTH, now=NOW)

    def test_r3_anchor_revocation_or_release_rotation_refuses_current_grant(self):
        source = record("R3")
        item = source.candidate
        repository = Repository(source)
        authority = TrustedComplexChatAuthority(
            repository=repository,
            policy_loader=PolicyLoader(policy(rule("R3", item), rule("R3_ANCHOR", item))),
        )
        repository.source_record = replace(source, anchor_revoked=True, revision="anchor-revoked")
        anchor_proof = authority.current_grant(item, AUTH, now=NOW)
        with self.assertRaises(EvidenceAdmissionError):
            validate_grant(item, anchor_proof, AUTH, now=NOW)
        repository.source_record = replace(source,
            candidate=replace(item, release_sha256="e" * 64),
            release_manifest_sha256="e" * 64)
        with self.assertRaises(ValueError):
            authority.current_grant(item, AUTH, now=NOW)

    def test_expiry_and_external_processing_remain_explicit(self):
        source = record("R2")
        item = source.candidate
        authority = TrustedComplexChatAuthority(
            repository=Repository(source),
            policy_loader=PolicyLoader(policy(rule("R2", item, external=False))),
        )
        proof = authority.current_grant(item, AUTH, now=NOW)
        validate_grant(item, proof, AUTH, now=NOW)
        with self.assertRaises(EvidenceAdmissionError):
            validate_grant(item, proof, AUTH, now=NOW, require_external_processing=True)
        expired_policy = replace(policy(rule("R2", item)), valid_until=NOW - timedelta(seconds=1))
        authority = TrustedComplexChatAuthority(
            repository=Repository(source), policy_loader=PolicyLoader(expired_policy),
        )
        expired = authority.current_grant(item, AUTH, now=NOW)
        with self.assertRaises(EvidenceAdmissionError):
            validate_grant(item, expired, AUTH, now=NOW)
