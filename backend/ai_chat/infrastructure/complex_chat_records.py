"""Fresh governed-record reads for the complex Chat identity/rights boundary.

This module reads existing R1/R2/R3 tables only.  Publication and a graph
rights review are eligibility facts, never Chat processing or display grants.
Those capabilities come solely from the separate explicit policy loader.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timezone

from ai_knowledge.application.source_temporal import (
    column_matches_period_kind,
    column_period_conflicts,
    official_publication_date,
)

from ai_chat.domain.complex_chat import ComplexObligation, SourceCandidate, is_sha256
from ai_chat.domain.contracts import AuthorizationContext, EvidenceReceipt
from ai_chat.infrastructure.complex_chat_authority import CurrentSourceRecord


@dataclass(frozen=True)
class GovernedModels:
    financial_fact: object
    document_version: object
    chunk: object
    graph_release: object
    relation: object
    relation_evidence: object
    source_gate: object


def _django_models() -> GovernedModels:
    from ai_knowledge.models import (
        KnowledgeChunk,
        KnowledgeDocumentVersion,
        KnowledgeGraphRelease,
        KnowledgeGraphSourceGateDecision,
        KnowledgeRelation,
        KnowledgeRelationEvidence,
    )

    from ai_chat.models import LocalStructuredFinancialFact

    return GovernedModels(
        financial_fact=LocalStructuredFinancialFact,
        document_version=KnowledgeDocumentVersion,
        chunk=KnowledgeChunk,
        graph_release=KnowledgeGraphRelease,
        relation=KnowledgeRelation,
        relation_evidence=KnowledgeRelationEvidence,
        source_gate=KnowledgeGraphSourceGateDecision,
    )


def _first(model: object, alias: str, **filters):
    return model.objects.using(alias).filter(**filters).first()


def _sha(payload: object) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                     separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _current_version(version: object, tenant: str, corpus: str) -> bool:
    doc = getattr(version, "document", None)
    return bool(
        doc is not None and doc.tenant_key == tenant and doc.corpus_id == corpus
        and version.is_active is True and version.lifecycle == "published"
        and version.answer_acceptance == "accepted"
        and is_sha256(version.source_sha256)
    )


def _known_time(version: object) -> datetime | None:
    published = official_publication_date(getattr(version, "source_metadata", None))
    if published is None:
        return None
    # Date-only official metadata proves no earlier instant within that day.
    official = datetime.combine(published, time.max, tzinfo=timezone.utc)
    internal = getattr(version, "published_at", None)
    if internal is None or internal.tzinfo is None or internal.utcoffset() is None:
        return None
    return max(official, internal.astimezone(timezone.utc))


def _policy_key(reader: Callable | None, kind: str, version: object,
                authority: AuthorizationContext, now: datetime) -> str:
    if reader is None:
        return "rights-pending"
    value = reader(kind, version, authority, now=now)
    if not isinstance(value, str) or not value.strip() or len(value) > 96:
        return "rights-pending"
    return value


class DjangoComplexChatRecords:
    """Concrete ORM implementation of ``CurrentSourceRepository``.

    ``models`` is an injectable model bundle for offline query tests.  R1/R2
    have no native Chat-rights policy column; ``source_policy_key`` must be a
    server-owned, freshly read source-publication policy lookup.  Omitting it
    yields ``rights-pending`` and cannot admit a grant.  A policy JSON file
    alone cannot substitute for that source-side decision.
    """

    def __init__(self, *, corpus_id: str,
                 financial_database_alias: str = "default",
                 knowledge_database_alias: str | None = None,
                 models: GovernedModels | None = None,
                 source_policy_key: Callable | None = None,
                 source_tenant_resolver: Callable | None = None):
        from ai_knowledge.db_router import (
            knowledge_database_alias as configured_knowledge_alias,
        )

        if not isinstance(corpus_id, str) or not corpus_id.strip():
            raise ValueError("An exact governed corpus is required")
        knowledge_database_alias = knowledge_database_alias or configured_knowledge_alias()
        if any(not isinstance(alias, str) or not alias.strip()
               for alias in (financial_database_alias, knowledge_database_alias)):
            raise ValueError("Both governed database aliases are required")
        self.corpus_id = corpus_id
        self.financial_database_alias = financial_database_alias
        self.knowledge_database_alias = knowledge_database_alias
        self.models = models or _django_models()
        self.source_policy_key = source_policy_key
        self.source_tenant_resolver = source_tenant_resolver

    def _source_tenant(self, authority: AuthorizationContext, now: datetime) -> str | None:
        if self.source_tenant_resolver is None:
            return authority.tenant_key
        scoped = self.source_tenant_resolver(authority, now=now)
        if type(scoped) is not AuthorizationContext \
                or scoped.principal_id != authority.principal_id \
                or scoped.policy_version != authority.policy_version:
            return None
        return scoped.tenant_key

    def resolve_record(self, source_kind, obligation, raw_item, authority, *, now):
        if type(obligation) is not ComplexObligation or type(authority) is not AuthorizationContext:
            return None
        if source_kind == "R1" and type(raw_item) is dict:
            version = raw_item.get("document_version_id")
            cell = raw_item.get("cell_id")
            if not isinstance(version, str) or not isinstance(cell, str):
                return None
            return self._r1(obligation.obligation_id, version, cell, authority, now)
        if source_kind in {"R2", "R3"} and type(raw_item) is dict:
            receipt = raw_item.get("receipt")
            if type(receipt) is not EvidenceReceipt or type(receipt.metadata) is not dict:
                return None
            meta = receipt.metadata
            if source_kind == "R2":
                version = meta.get("document_version_id")
                item = meta.get("cell_id") or meta.get("chunk_id")
                if item is None and receipt.source_type == "document_chunk":
                    item = receipt.source_ref
                if not isinstance(version, str) or not isinstance(item, str):
                    return None
                return self._r2(obligation.obligation_id, receipt.evidence_id,
                                version, item, authority, now, receipt=receipt)
            relation_id = meta.get("relation_id")
            if not isinstance(relation_id, str):
                return None
            return self._r3(obligation.obligation_id, receipt.evidence_id,
                            relation_id, authority, now)
        return None

    def current_record(self, candidate, authority, *, now):
        if type(candidate) is not SourceCandidate or type(authority) is not AuthorizationContext:
            return None
        if candidate.source_kind == "R1":
            return self._r1(candidate.obligation_id, candidate.source_version,
                            candidate.source_id, authority, now)
        if candidate.source_kind == "R2":
            return self._r2(candidate.obligation_id, candidate.evidence_id,
                            candidate.source_version, candidate.source_id, authority,
                            now, prior=candidate)
        if candidate.source_kind == "R3":
            return self._r3(candidate.obligation_id, candidate.evidence_id,
                            candidate.source_id, authority, now)
        return None

    def _version(self, version_id: str, authority: AuthorizationContext):
        version = _first(self.models.document_version, self.knowledge_database_alias,
                         version_id=version_id)
        if version is None:
            return None
        return version

    def _r1(self, obligation_id, version_id, cell_id, authority, now):
        source_tenant = self._source_tenant(authority, now)
        if source_tenant is None:
            return None
        row = _first(self.models.financial_fact, self.financial_database_alias,
                     tenant_key=source_tenant, corpus_id=self.corpus_id,
                     document_version_id=version_id, cell_id=cell_id)
        version = self._version(version_id, authority)
        if row is None or version is None \
                or not _current_version(version, source_tenant, self.corpus_id) \
                or row.source_sha256 != version.source_sha256 \
                or row.ticker != version.document.ticker \
                or row.chunk_id is None or not row.source_locator:
            return None
        chunk = _first(self.models.chunk, self.knowledge_database_alias, chunk_id=row.chunk_id,
                       version=version, searchable=True)
        known = _known_time(version)
        if chunk is None or known is None or known > now or not is_sha256(chunk.content_sha256) \
                or hashlib.sha256(chunk.content.encode("utf-8")).hexdigest() != chunk.content_sha256:
            return None
        from clawdata.financial_facts import METRICS

        spec = next((item for item in METRICS if item.key == row.metric_key
                     and item.source == "statement"), None)
        if spec is None or row.table_family != spec.statement_type \
                or column_period_conflicts((row.column_label,), row.period_end):
            return None
        if row.table_family in {"income_statement", "cash_flow"}:
            if row.report_type.startswith("annual"):
                period_kind = "annual"
                period_start = date(row.period_end.year, 1, 1)
            elif row.report_type.startswith("quarterly"):
                period_kind = "quarter"
                period_start = date(row.period_end.year, row.period_end.month - 2, 1)
            else:
                return None
            if not column_matches_period_kind((row.column_label,), period_kind):
                return None
        else:
            period_kind = "instant"
            period_start = None
        period_label = "FY" if "annual" in row.report_type else f"Q{(row.period_end.month - 1) // 3 + 1}"
        unit = spec.unit
        if row.unit and row.unit != unit:
            return None
        value = str(row.value)
        projection = [version.source_sha256, row.cell_id, row.chunk_id,
                      row.metric_key, row.period_end.isoformat(), value,
                      unit, row.source_locator, row.consolidated, row.projection_version,
                      row.table_family, row.report_type, row.column_label, period_kind]
        candidate = SourceCandidate(
            evidence_id=f"r1:{row.cell_id}", obligation_id=obligation_id,
            source_kind="R1", source_id=row.cell_id, source_version=version.version_id,
            source_sha256=version.source_sha256, evidence_sha256=_sha(projection),
            text=f"{row.metric_key} {row.period_end.isoformat()}: {value} {unit}",
            locator=row.source_locator, coverage="exact", entity_id=row.ticker,
            period_start=period_start, period_end=row.period_end, known_as_of=known,
            scope="consolidated" if row.consolidated else "separate",
            unit=unit, value=value,
        )
        return CurrentSourceRecord(
            candidate=candidate, record_kind="typed_cell", tenant_key=source_tenant,
            corpus_id=self.corpus_id, primary_record_id=row.cell_id,
            primary_record_sha256=version.source_sha256,
            document_version_id=version.version_id,
            document_source_sha256=version.source_sha256, evidence_record_id=row.cell_id,
            revision=_sha([projection, version.lifecycle, version.answer_acceptance,
                           version.is_active, version.published_at, chunk.searchable]),
            published=True, revoked=False,
            r1_period_kind=period_kind, r1_period_label=period_label,
            r1_report_type=row.report_type, r1_statement_type=row.table_family,
            access_policy_key=_policy_key(self.source_policy_key, "R1", version,
                                          authority, now),
        )

    def _r2(self, obligation_id, evidence_id, version_id, item_id, authority, now,
            *, receipt=None, prior=None):
        source_tenant = self._source_tenant(authority, now)
        if source_tenant is None:
            return None
        version = self._version(version_id, authority)
        if version is None or not _current_version(version, source_tenant, self.corpus_id):
            return None
        known = _known_time(version)
        if known is None or known > now:
            return None
        chunk = _first(self.models.chunk, self.knowledge_database_alias,
                       chunk_id=item_id, version=version, searchable=True)
        if chunk is not None:
            if not is_sha256(chunk.content_sha256) \
                    or hashlib.sha256(chunk.content.encode("utf-8")).hexdigest() != chunk.content_sha256:
                return None
            if receipt is not None:
                metadata = receipt.metadata
                quote = metadata.get("quote")
                start, end = metadata.get("offset_start"), metadata.get("offset_end")
                if type(start) is not int or type(end) is not int \
                        or not isinstance(quote, str):
                    return None
            elif prior is not None:
                match = re.fullmatch(r"chunk:([^:]+):offset:(\d+):(\d+)", prior.locator)
                if match is None or match.group(1) != item_id:
                    return None
                start, end, quote = int(match.group(2)), int(match.group(3)), prior.text
            else:
                return None
            if not quote or start < 0 or end <= start or end > len(chunk.content) \
                    or chunk.content[start:end] != quote:
                return None
            stored_locator = (chunk.metadata or {}).get("source_locator")
            if receipt is not None and receipt.metadata.get("source_locator") is not None \
                    and receipt.metadata.get("source_locator") != stored_locator:
                return None
            locator = f"chunk:{chunk.chunk_id}:offset:{start}:{end}"
            source_id, digest = chunk.chunk_id, _sha([chunk.content_sha256, quote, start, end])
            text = quote
            record_kind = "document_chunk"
            period = version.document.period_end
            scope = "consolidated" if version.document.consolidated else "separate"
        else:
            # R2 typed-cell receipts are admitted only when an exact governed
            # R1 projection of that cell exists; unpersisted parser cells fail.
            row = _first(self.models.financial_fact, self.financial_database_alias,
                         tenant_key=source_tenant, corpus_id=self.corpus_id,
                         document_version_id=version_id, cell_id=item_id)
            if row is None or row.source_sha256 != version.source_sha256 \
                    or row.ticker != version.document.ticker or not row.source_locator:
                return None
            source_chunk = _first(self.models.chunk, self.knowledge_database_alias,
                                  chunk_id=row.chunk_id, version=version, searchable=True)
            if source_chunk is None:
                return None
            source_id, locator = row.cell_id, row.source_locator
            if receipt is not None and receipt.metadata.get("source_locator") != locator:
                return None
            if prior is not None and prior.locator != locator:
                return None
            digest = _sha([version.source_sha256, row.cell_id, row.chunk_id,
                           row.value, row.period_end, locator])
            text = f"{row.row_label}: {row.value}"
            record_kind = "typed_cell"
            period = row.period_end
            scope = "consolidated" if row.consolidated else "separate"
        candidate = SourceCandidate(
            evidence_id=evidence_id, obligation_id=obligation_id,
            source_kind="R2", source_id=source_id, source_version=version.version_id,
            source_sha256=version.source_sha256, evidence_sha256=digest,
            text=text, locator=locator, coverage="exact",
            entity_id=version.document.ticker, period_end=period,
            known_as_of=known, scope=scope,
        )
        return CurrentSourceRecord(
            candidate=candidate, record_kind=record_kind,
            tenant_key=source_tenant, corpus_id=self.corpus_id,
            primary_record_id=source_id, primary_record_sha256=version.source_sha256,
            document_version_id=version.version_id,
            document_source_sha256=version.source_sha256, evidence_record_id=item_id,
            revision=_sha([version.version_id, version.source_sha256, evidence_id,
                           digest, locator, version.lifecycle, version.answer_acceptance,
                           version.is_active, version.published_at]),
            published=True, revoked=False,
            access_policy_key=_policy_key(self.source_policy_key, "R2", version,
                                          authority, now),
        )

    def _r3(self, obligation_id, evidence_id, relation_id, authority, now):
        source_tenant = self._source_tenant(authority, now)
        if source_tenant is None:
            return None
        relation = _first(self.models.relation, self.knowledge_database_alias, id=relation_id)
        if relation is None or relation.tombstoned_at is not None:
            return None
        release = relation.release
        if release.status != "active" or release.tenant_key != source_tenant \
                or release.corpus_id != self.corpus_id \
                or not is_sha256(release.manifest_sha256):
            return None
        if relation.known_as_of is None or relation.known_as_of.tzinfo is None \
                or relation.known_as_of > now:
            return None
        source = relation.source_candidate
        if source.tenant_key != source_tenant or source.corpus_id != self.corpus_id \
                or source.graph_eligible is not True or source.review_status != "accepted" \
                or source.access_policy_key in {"", "rights-pending", "rights-rejected"} \
                or source.access_policy_key != relation.access_policy_key \
                or source.source_version.is_active is not True \
                or source.source_version.lifecycle != "published" \
                or source.source_version.answer_acceptance != "accepted" \
                or source.source_chunk.searchable is not True \
                or not is_sha256(source.source_chunk.content_sha256) \
                or hashlib.sha256(source.source_chunk.content.encode("utf-8")).hexdigest() \
                != source.source_chunk.content_sha256:
            return None
        evidence = _first(self.models.relation_evidence, self.knowledge_database_alias,
                          id=evidence_id, relation=relation)
        if evidence is None or evidence.revocation_ref \
                or not is_sha256(evidence.evidence_sha256):
            return None
        version = self._version(evidence.document_version.version_id, authority)
        if version is None or not _current_version(version, source_tenant, self.corpus_id) \
                or version.id != evidence.document_version.id \
                or source.source_version.id != version.id \
                or source.source_chunk.chunk_id != evidence.chunk.chunk_id \
                or evidence.chunk.version_id != version.id \
                or evidence.chunk.searchable is not True \
                or not evidence.source_locator:
            return None
        # The latest rights decision, including a rejection, controls this
        # anchor.  The graph release's old snapshot never grants current use.
        gate = (self.models.source_gate.objects.using(self.knowledge_database_alias)
                .filter(version=version, gate="rights")
                .order_by("-created_at", "-id").first())
        temporal = (self.models.source_gate.objects.using(self.knowledge_database_alias)
                    .filter(version=version, gate="temporal")
                    .order_by("-created_at", "-id").first())
        if temporal is None or temporal.decision != "accepted" \
                or temporal.official_known_as_of is None \
                or temporal.official_known_as_of > relation.known_as_of:
            return None
        anchor_key = gate.access_policy_key if gate is not None \
            and gate.decision == "accepted" else "rights-pending"
        role = (relation.attributes or {}).get("role") or None
        subject = relation.subject
        obj = relation.object
        if subject.graph_eligible is not True or subject.review_status != "accepted" \
                or obj.graph_eligible is not True or obj.review_status != "accepted" \
                or subject.tenant_key != source_tenant \
                or subject.corpus_id != self.corpus_id \
                or obj.tenant_key != source_tenant or obj.corpus_id != self.corpus_id:
            return None
        ticker = (subject.metadata or {}).get("ticker")
        if not isinstance(ticker, str) or not ticker:
            return None
        candidate = SourceCandidate(
            evidence_id=evidence_id, obligation_id=obligation_id,
            source_kind="R3", source_id=str(relation.id),
            source_version=release.release_id,
            source_sha256=release.manifest_sha256,
            evidence_sha256=evidence.evidence_sha256,
            text=f"{subject.canonical_name} {relation.predicate} {obj.canonical_name}",
            locator=evidence.source_locator, coverage="exact", entity_id=ticker,
            entity_role=role, period_end=relation.reporting_period_end,
            valid_from=relation.valid_from, valid_to=relation.valid_to,
            known_as_of=relation.known_as_of,
            scope="consolidated" if version.document.consolidated else "separate",
            release_id=release.release_id, release_sha256=release.manifest_sha256,
            graph_subject=str(relation.subject_id),
            graph_predicate=relation.predicate, graph_object=str(relation.object_id),
            anchor_source_id=str(version.document_id),
            anchor_source_version=version.version_id,
            anchor_source_sha256=version.source_sha256,
            anchor_evidence_id=str(evidence.id),
            anchor_evidence_sha256=evidence.evidence_sha256,
        )
        revision = _sha([
            release.release_id, release.manifest_sha256, release.status,
            relation.id, relation.tombstoned_at, relation.access_policy_key,
            relation.known_as_of, evidence.id, evidence.evidence_sha256,
            evidence.revocation_ref, version.version_id, version.source_sha256,
            version.lifecycle, version.answer_acceptance, version.is_active,
            evidence.chunk.searchable, gate.id if gate else None,
            gate.decision if gate else None, anchor_key,
            temporal.id, temporal.official_known_as_of,
        ])
        return CurrentSourceRecord(
            candidate=candidate, record_kind="graph_relation",
            tenant_key=source_tenant, corpus_id=self.corpus_id,
            primary_record_id=str(relation.id),
            primary_record_sha256=release.manifest_sha256,
            document_version_id=version.version_id,
            document_source_sha256=version.source_sha256,
            evidence_record_id=str(evidence.id), revision=revision,
            published=True, revoked=False, access_policy_key=relation.access_policy_key,
            release_record_id=release.release_id,
            release_manifest_sha256=release.manifest_sha256,
            anchor_document_id=str(version.document_id), release_active=True,
            anchor_published=True, anchor_revoked=False,
            anchor_access_policy_key=anchor_key,
        )
