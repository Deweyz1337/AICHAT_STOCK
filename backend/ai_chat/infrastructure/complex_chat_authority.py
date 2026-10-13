"""Server-owned source identity and current-rights boundary for complex Chat.

The injected repository must hydrate immutable R1 typed cells, R2 document
chunks/cells, or R3 active-release relations and their document evidence from
governed records. A raw source answer and publication flag are never grants.
No repository or explicit policy means no source is admitted.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import asdict, dataclass, fields
from datetime import datetime
from pathlib import Path
from typing import Literal, Protocol

from ai_chat.domain.complex_chat import (
    ComplexObligation,
    SourceCandidate,
    SourceGrantProof,
    SourceKind,
    is_sha256,
)
from ai_chat.domain.contracts import AuthorizationContext, EvidenceReceipt

RecordKind = Literal["typed_cell", "document_chunk", "graph_relation"]
RuleKind = Literal["R1", "R2", "R3", "R3_ANCHOR"]
_BLOCKED_POLICY_KEYS = frozenset({"", "rights-pending", "rights-rejected"})


def _aware(value: datetime) -> bool:
    return isinstance(value, datetime) and value.tzinfo is not None and value.utcoffset() is not None


@dataclass(frozen=True, kw_only=True)
class CurrentSourceRecord:
    """Hydrated, current source record returned only by a trusted repository.

    R1 uses a versioned statement cell, R2 a versioned chunk or typed cell,
    and R3 a reviewed relation with active release and exact document anchor.
    ``revision`` changes when a repository-visible source status changes.
    """

    candidate: SourceCandidate
    record_kind: RecordKind
    tenant_key: str
    corpus_id: str
    primary_record_id: str
    primary_record_sha256: str
    document_version_id: str
    document_source_sha256: str
    evidence_record_id: str
    revision: str
    published: bool
    revoked: bool
    access_policy_key: str
    release_record_id: str | None = None
    release_manifest_sha256: str | None = None
    anchor_document_id: str | None = None
    release_active: bool | None = None
    anchor_published: bool | None = None
    anchor_revoked: bool | None = None
    anchor_access_policy_key: str | None = None
    r1_period_kind: str | None = None
    r1_period_label: str | None = None
    r1_report_type: str | None = None
    r1_statement_type: str | None = None

    def __post_init__(self) -> None:
        if type(self.candidate) is not SourceCandidate:
            raise ValueError("record requires a typed source candidate")
        for name in (
            "tenant_key", "corpus_id", "primary_record_id", "document_version_id",
            "evidence_record_id", "revision",
            "access_policy_key",
        ):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip() or len(value) > 512:
                raise ValueError(f"{name} must be nonempty and bounded")
        if type(self.published) is not bool or type(self.revoked) is not bool:
            raise ValueError("record publication and revocation must be explicit")
        if self.primary_record_id != self.candidate.source_id \
                or self.primary_record_sha256 != self.candidate.source_sha256 \
                or not is_sha256(self.primary_record_sha256) \
                or not is_sha256(self.document_source_sha256):
            raise ValueError("record source identity must match persisted bytes")
        kind = self.candidate.source_kind
        if kind == "R1":
            if self.record_kind != "typed_cell" \
                    or self.document_version_id != self.candidate.source_version \
                    or self.document_source_sha256 != self.candidate.source_sha256 \
                    or self.r1_period_kind not in {"annual", "quarter", "instant"} \
                    or not all(type(value) is str and value for value in (
                        self.r1_period_label, self.r1_report_type, self.r1_statement_type,
                    )):
                raise ValueError("R1 must bind its exact document version and typed cell")
        elif kind == "R2":
            if self.record_kind not in {"typed_cell", "document_chunk"} \
                    or self.document_version_id != self.candidate.source_version \
                    or self.document_source_sha256 != self.candidate.source_sha256:
                raise ValueError("R2 must bind its exact document version and evidence record")
        elif kind == "R3":
            if self.record_kind != "graph_relation" \
                    or self.candidate.source_version != self.candidate.release_id \
                    or self.release_record_id != self.candidate.release_id \
                    or self.release_manifest_sha256 != self.candidate.release_sha256 \
                    or self.anchor_document_id != self.candidate.anchor_source_id \
                    or self.document_version_id != self.candidate.anchor_source_version \
                    or self.document_source_sha256 != self.candidate.anchor_source_sha256 \
                    or self.evidence_record_id != self.candidate.anchor_evidence_id \
                    or type(self.release_active) is not bool \
                    or type(self.anchor_published) is not bool \
                    or type(self.anchor_revoked) is not bool \
                    or not isinstance(self.anchor_access_policy_key, str):
                raise ValueError("R3 must bind its active release and exact document anchor")
        else:
            raise ValueError("unsupported source record kind")


@dataclass(frozen=True, kw_only=True)
class ExplicitSourceRule:
    """One exact identity permission; all capabilities require explicit booleans."""

    kind: RuleKind
    corpus_id: str
    source_id: str
    source_version: str
    source_sha256: str
    access_policy_key: str
    access: bool
    process: bool
    persist: bool
    display: bool
    external_processing: bool
    valid_until: datetime
    release_id: str | None = None
    release_sha256: str | None = None

    def __post_init__(self) -> None:
        if self.kind not in {"R1", "R2", "R3", "R3_ANCHOR"}:
            raise ValueError("unknown rule kind")
        if any(not isinstance(getattr(self, name), str) or not getattr(self, name)
               for name in ("corpus_id", "source_id", "source_version", "access_policy_key")):
            raise ValueError("rule requires exact source and policy identities")
        if not is_sha256(self.source_sha256) or not _aware(self.valid_until):
            raise ValueError("rule requires a source SHA-256 and aware expiry")
        if any(type(getattr(self, name)) is not bool for name in (
            "access", "process", "persist", "display", "external_processing",
        )):
            raise ValueError("source rights must be explicit booleans")
        if self.kind == "R3":
            if not self.release_id or not is_sha256(self.release_sha256):
                raise ValueError("R3 rule must pin the graph release")
        elif self.release_id is not None or self.release_sha256 is not None:
            raise ValueError("only R3 relation rules may bind a release")

    def identity(self) -> tuple[str, ...]:
        return (self.kind, self.corpus_id, self.source_id, self.source_version, self.source_sha256,
                self.access_policy_key, self.release_id or "", self.release_sha256 or "")


@dataclass(frozen=True, kw_only=True)
class ExplicitSourcePolicy:
    """Fresh server-configured policy snapshot for one Chat principal."""

    tenant_key: str
    principal_id: str
    authorization_epoch: str
    policy_epoch: str
    valid_until: datetime
    rules: tuple[ExplicitSourceRule, ...]
    source_tenant_key: str | None = None
    source_corpus_id: str | None = None
    source_read: bool | None = None

    def __post_init__(self) -> None:
        if any(not isinstance(getattr(self, name), str) or not getattr(self, name)
               for name in ("tenant_key", "principal_id", "authorization_epoch", "policy_epoch")):
            raise ValueError("policy requires current principal and epoch identities")
        if not _aware(self.valid_until) or type(self.rules) is not tuple \
                or any(type(rule) is not ExplicitSourceRule for rule in self.rules):
            raise ValueError("policy requires aware expiry and typed rules")
        if len({self.source_tenant_key is None, self.source_corpus_id is None,
                self.source_read is None}) != 1:
            raise ValueError("source tenant, corpus and read permission must be paired")
        if self.source_tenant_key is not None and (
            not isinstance(self.source_tenant_key, str) or not self.source_tenant_key.strip()
            or not isinstance(self.source_corpus_id, str) or not self.source_corpus_id.strip()
        ):
            raise ValueError("source mapping requires exact tenant and corpus")
        if self.source_read is not None and type(self.source_read) is not bool:
            raise ValueError("source read permission must be an explicit bool")
        identities = [rule.identity() for rule in self.rules]
        if len(identities) != len(set(identities)):
            raise ValueError("duplicate exact source policy rule")

    def rule_for(self, kind: RuleKind, corpus_id: str, source_id: str, version: str, sha256: str,
                 policy_key: str, release_id: str | None = None,
                 release_sha256: str | None = None) -> ExplicitSourceRule | None:
        identity = (kind, corpus_id, source_id, version, sha256, policy_key,
                    release_id or "", release_sha256 or "")
        return next((rule for rule in self.rules if rule.identity() == identity), None)


class CurrentSourceRepository(Protocol):
    """Server-only, fresh governed-record lookups; never return raw answer data."""

    def resolve_record(self, source_kind: SourceKind, obligation: ComplexObligation,
                       raw_item: object, authority: AuthorizationContext, *,
                       now: datetime) -> CurrentSourceRecord | None: ...

    def current_record(self, candidate: SourceCandidate, authority: AuthorizationContext,
                       *, now: datetime) -> CurrentSourceRecord | None: ...


class CurrentPolicyLoader(Protocol):
    def current_policy(self, authority: AuthorizationContext, *,
                       now: datetime) -> ExplicitSourcePolicy | None: ...


def _no_duplicate_json_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate source policy JSON key")
        result[key] = value
    return result


def _policy_time(value: object) -> datetime:
    if not isinstance(value, str):
        raise TypeError("source policy expiry must be an aware ISO datetime")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("invalid source policy expiry") from exc
    if not _aware(parsed):
        raise ValueError("source policy expiry must be aware")
    return parsed


def parse_explicit_policy(payload: object) -> ExplicitSourcePolicy:
    """Reject unknown, missing, or inferred rights in an admin policy document."""

    common = {"schema", "tenant_key", "principal_id", "authorization_epoch",
              "policy_epoch", "valid_until", "rules"}
    schema = payload.get("schema") if type(payload) is dict else None
    required = common | ({"source_tenant_key", "source_corpus_id", "source_read"}
                         if schema == "r4-complex-chat-source-policy/v2" else set())
    if type(payload) is not dict or set(payload) != required \
            or schema not in {"r4-complex-chat-source-policy/v1",
                              "r4-complex-chat-source-policy/v2"} \
            or type(payload["rules"]) is not list:
        raise ValueError("unexpected source policy document")
    rule_fields = {field.name for field in fields(ExplicitSourceRule)}
    rules = []
    for item in payload["rules"]:
        if type(item) is not dict or set(item) != rule_fields:
            raise ValueError("source rights rule must state every field explicitly")
        rules.append(ExplicitSourceRule(**{
            **item, "valid_until": _policy_time(item["valid_until"]),
        }))
    return ExplicitSourcePolicy(
        tenant_key=payload["tenant_key"], principal_id=payload["principal_id"],
        authorization_epoch=payload["authorization_epoch"],
        policy_epoch=payload["policy_epoch"],
        valid_until=_policy_time(payload["valid_until"]), rules=tuple(rules),
        source_tenant_key=payload.get("source_tenant_key"),
        source_corpus_id=payload.get("source_corpus_id"),
        source_read=payload.get("source_read"),
    )


class JsonFileSourcePolicyLoader:
    """Re-read one explicitly configured principal policy at every grant check."""

    def __init__(self, path: str | Path):
        self.path = Path(path)

    def current_policy(self, authority: AuthorizationContext, *, now: datetime) -> ExplicitSourcePolicy:
        path = self.path
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 1_048_576:
            raise ValueError("explicit source policy file is unavailable")
        payload = json.loads(path.read_text(encoding="utf-8"),
                             object_pairs_hook=_no_duplicate_json_keys)
        policy = parse_explicit_policy(payload)
        if (policy.tenant_key, policy.principal_id) != (
            authority.tenant_key, authority.principal_id,
        ):
            raise ValueError("source policy does not belong to the current owner")
        return policy


def _record_epoch(record: CurrentSourceRecord) -> str:
    payload = {
        "candidate": asdict(record.candidate),
        "record_kind": record.record_kind,
        "tenant_key": record.tenant_key,
        "corpus_id": record.corpus_id,
        "primary_record_id": record.primary_record_id,
        "primary_record_sha256": record.primary_record_sha256,
        "document_version_id": record.document_version_id,
        "document_source_sha256": record.document_source_sha256,
        "evidence_record_id": record.evidence_record_id,
        "revision": record.revision,
        "published": record.published,
        "revoked": record.revoked,
        "access_policy_key": record.access_policy_key,
        "release_record_id": record.release_record_id,
        "release_manifest_sha256": record.release_manifest_sha256,
        "anchor_document_id": record.anchor_document_id,
        "release_active": record.release_active,
        "anchor_published": record.anchor_published,
        "anchor_revoked": record.anchor_revoked,
        "anchor_access_policy_key": record.anchor_access_policy_key,
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":"), default=lambda value: value.isoformat()).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _raw_matches(record: CurrentSourceRecord, obligation: ComplexObligation, raw_item: object) -> bool:
    candidate = record.candidate
    if candidate.obligation_id != obligation.obligation_id \
            or candidate.entity_id not in obligation.entities:
        return False
    if candidate.source_kind == "R1":
        if len(obligation.periods) != 1 or candidate.period_end is None:
            return False
        requested = obligation.periods[0]
        if requested == str(candidate.period_end.year):
            expected_start = candidate.period_end.replace(month=1, day=1)
        elif len(requested) == 7 and requested[:4].isdigit() \
                and requested[4:6] == "-Q" and requested[6] in "1234":
            expected_start = candidate.period_end.replace(
                month=(int(requested[6]) - 1) * 3 + 1, day=1,
            )
        elif requested == candidate.period_end.isoformat():
            expected_start = None
        else:
            return False
        if candidate.period_start is not None and candidate.period_start != expected_start:
            return False
        return isinstance(raw_item, dict) and (
            raw_item.get("metric") == obligation.metric_key
            and raw_item.get("document_version_id") == record.document_version_id
            and raw_item.get("cell_id") == record.evidence_record_id
            and raw_item.get("source_locator") == candidate.locator
            and raw_item.get("period_end") == (
                candidate.period_end.isoformat() if candidate.period_end else None
            )
            and type(raw_item.get("value")) is str and raw_item.get("value") == candidate.value
            and raw_item.get("unit") == candidate.unit
            and raw_item.get("period_kind") == record.r1_period_kind
            and raw_item.get("period") == record.r1_period_label
            and raw_item.get("report_type") == record.r1_report_type
            and raw_item.get("statement_type") == record.r1_statement_type
        )
    if not isinstance(raw_item, dict):
        return False
    receipt, claim = raw_item.get("receipt"), raw_item.get("claim")
    if type(receipt) is not EvidenceReceipt or type(claim) is not dict \
            or receipt.evidence_id != candidate.evidence_id:
        return False
    metadata = receipt.metadata if isinstance(receipt.metadata, dict) else {}
    if candidate.source_kind == "R2":
        evidence_record_id = metadata.get("cell_id") or metadata.get("chunk_id")
        if evidence_record_id is None and receipt.source_type == "document_chunk":
            evidence_record_id = receipt.source_ref
        locator_matches = metadata.get("source_locator") == candidate.locator
        if record.record_kind == "document_chunk":
            start, end = metadata.get("offset_start"), metadata.get("offset_end")
            if type(start) is int and type(end) is int:
                locator_matches = (
                    candidate.locator == f"chunk:{record.evidence_record_id}:offset:{start}:{end}"
                    and metadata.get("quote") == candidate.text
                )
        return metadata.get("document_version_id") == record.document_version_id \
            and evidence_record_id == record.evidence_record_id \
            and locator_matches \
            and candidate.evidence_id in tuple(claim.get("evidence_ids") or ())
    if metadata.get("source_locator") != candidate.locator:
        return False
    return (
        record.release_active is True
        and metadata.get("release_id") == candidate.release_id
        and metadata.get("relation_id") == candidate.source_id
        and metadata.get("predicate") == candidate.graph_predicate
        and metadata.get("ticker") == candidate.entity_id
        and metadata.get("evidence_sha256") == candidate.anchor_evidence_sha256
        and receipt.source_ref == record.document_version_id
        and record.evidence_record_id == candidate.anchor_evidence_id
        and claim.get("predicate") == candidate.graph_predicate
        and claim.get("object_id") == candidate.graph_object
        and claim.get("role") == candidate.entity_role
        and claim.get("ticker") == candidate.entity_id
        and candidate.evidence_id in tuple(claim.get("evidence_ids") or ())
    )


class TrustedComplexChatAuthority:
    """Implements both identity and current-grant ports over fresh server reads.

    ``repository.resolve_record(kind, obligation, raw_item, authority, now=)``
    must independently hydrate the matching governed DB record. Its
    ``current_record(candidate, authority, now=)`` must re-read that exact
    record, including current publication, revocation and release status.
    ``policy_loader.current_policy(authority, now=)`` must re-read an explicit
    source policy. Missing dependencies or rules deny by default.
    """

    def __init__(self, *, repository: CurrentSourceRepository | None = None,
                 policy_loader: CurrentPolicyLoader | None = None,
                 authorization_epoch_resolver: Callable | None = None):
        self.repository = repository
        self.policy_loader = policy_loader
        self.authorization_epoch_resolver = authorization_epoch_resolver

    def source_context(self, authority: AuthorizationContext, *, now: datetime):
        """Return a source-scoped read context only under a fresh exact v2 policy."""
        if type(authority) is not AuthorizationContext or not _aware(now) \
                or self.repository is None or self.policy_loader is None:
            return None
        try:
            policy = self.policy_loader.current_policy(authority, now=now)
        except Exception:  # noqa: BLE001 - unavailable current policy denies the source read
            return None
        return self._context_for_policy(policy, authority, now)

    def _context_for_policy(self, policy, authority, now):
        """Validate one freshly read policy before any governed record read."""
        corpus = getattr(self.repository, "corpus_id", None)
        if not isinstance(corpus, str) or not corpus:
            return None
        if type(policy) is not ExplicitSourcePolicy \
                or (policy.tenant_key, policy.principal_id) != (
                    authority.tenant_key, authority.principal_id,
                ) or policy.policy_epoch != authority.policy_version \
                or policy.source_corpus_id != corpus or now >= policy.valid_until:
            return None
        mapped = policy.source_tenant_key
        if not mapped or policy.source_read is not True:
            return None
        if self.authorization_epoch_resolver is None:
            # Private source tenant is the only safe default. A public/shared
            # mapping requires an independent current authorization epoch.
            if mapped != authority.tenant_key:
                return None
            current_epoch = authority.policy_version
        else:
            try:
                current_epoch = self.authorization_epoch_resolver(authority, now=now)
            except Exception:  # noqa: BLE001 - a missing current epoch denies the mapping
                return None
        if not isinstance(current_epoch, str) or not current_epoch \
                or current_epoch != policy.authorization_epoch:
            return None
        return AuthorizationContext(
            tenant_key=mapped, principal_id=authority.principal_id,
            service_plan=authority.service_plan, locale=authority.locale,
            policy_version=authority.policy_version,
        )

    def resolve_candidate(self, source_kind, obligation, raw_item, authority, *, now):
        if source_kind not in {"R1", "R2", "R3"} or type(obligation) is not ComplexObligation \
                or type(authority) is not AuthorizationContext or not _aware(now) \
                or self.repository is None \
                or not callable(getattr(self.repository, "resolve_record", None)):
            return None
        scoped = self.source_context(authority, now=now) \
            if getattr(self.repository, "source_tenant_resolver", None) is not None else None
        if getattr(self.repository, "source_tenant_resolver", None) is not None \
                and scoped is None:
            return None
        record = self.repository.resolve_record(
            source_kind, obligation, raw_item, authority, now=now,
        )
        if type(record) is not CurrentSourceRecord or record.candidate.source_kind != source_kind \
                or record.tenant_key != (scoped.tenant_key if scoped else authority.tenant_key) \
                or not _raw_matches(record, obligation, raw_item):
            return None
        return record.candidate

    def current_grant(self, candidate, authority, *, now):
        if type(candidate) is not SourceCandidate or type(authority) is not AuthorizationContext \
                or not _aware(now) or self.repository is None or self.policy_loader is None \
                or not callable(getattr(self.repository, "current_record", None)) \
                or not callable(getattr(self.policy_loader, "current_policy", None)):
            raise ValueError("current source repository and explicit policy are required")
        policy = self.policy_loader.current_policy(authority, now=now)
        has_source_mapping = getattr(self.repository, "source_tenant_resolver", None) is not None
        scoped = self._context_for_policy(policy, authority, now) if has_source_mapping else None
        if has_source_mapping and scoped is None:
            raise ValueError("source read mapping is no longer authorized")
        if type(policy) is not ExplicitSourcePolicy or (policy.tenant_key, policy.principal_id) != (
            authority.tenant_key, authority.principal_id,
        ):
            raise ValueError("source policy identity changed")
        record = self.repository.current_record(candidate, authority, now=now)
        if type(record) is not CurrentSourceRecord or record.candidate != candidate \
                or record.tenant_key != (scoped.tenant_key if scoped else authority.tenant_key) \
                or (policy.source_tenant_key is not None and (
                    policy.source_tenant_key != record.tenant_key
                    or policy.source_corpus_id != record.corpus_id
                )):
            raise ValueError("source record or policy identity changed")
        primary = policy.rule_for(
            candidate.source_kind, record.corpus_id, candidate.source_id, candidate.source_version,
            candidate.source_sha256, record.access_policy_key,
            candidate.release_id if candidate.source_kind == "R3" else None,
            candidate.release_sha256 if candidate.source_kind == "R3" else None,
        ) if record.access_policy_key not in _BLOCKED_POLICY_KEYS else None
        expiry = min(policy.valid_until, primary.valid_until) if primary else policy.valid_until
        anchor = None
        if candidate.source_kind == "R3" and record.anchor_access_policy_key not in _BLOCKED_POLICY_KEYS:
            anchor = policy.rule_for(
                "R3_ANCHOR", record.corpus_id, candidate.anchor_source_id, candidate.anchor_source_version,
                candidate.anchor_source_sha256, record.anchor_access_policy_key,
            )
        anchor_expiry = min(policy.valid_until, anchor.valid_until) if anchor else policy.valid_until
        enabled = primary is not None
        graph = candidate.source_kind == "R3"
        return SourceGrantProof(
            tenant_key=policy.tenant_key, principal_id=policy.principal_id,
            authorization_epoch=policy.authorization_epoch,
            policy_epoch=policy.policy_epoch, source_epoch=_record_epoch(record),
            source_id=candidate.source_id, source_version=candidate.source_version,
            source_sha256=candidate.source_sha256,
            published=record.published and (record.release_active is True if graph else True),
            revoked=record.revoked,
            access=enabled and primary.access, process=enabled and primary.process,
            persist=enabled and primary.persist, display=enabled and primary.display,
            external_processing=enabled and primary.external_processing,
            valid_until=expiry,
            release_id=candidate.release_id if graph else None,
            release_sha256=candidate.release_sha256 if graph else None,
            anchor_source_id=candidate.anchor_source_id if graph else None,
            anchor_source_version=candidate.anchor_source_version if graph else None,
            anchor_source_sha256=candidate.anchor_source_sha256 if graph else None,
            anchor_published=record.anchor_published if graph else None,
            anchor_revoked=record.anchor_revoked if graph else None,
            anchor_access=(anchor is not None and anchor.access) if graph else None,
            anchor_process=(anchor is not None and anchor.process) if graph else None,
            anchor_persist=(anchor is not None and anchor.persist) if graph else None,
            anchor_display=(anchor is not None and anchor.display) if graph else None,
            anchor_external_processing=(anchor is not None and anchor.external_processing) if graph else None,
            anchor_valid_until=anchor_expiry if graph else None,
        )
