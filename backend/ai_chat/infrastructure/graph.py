from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from datetime import date
from typing import Iterable

from django.conf import settings

from ai_chat.domain.contracts import Answer, AuthorizationContext, EvidenceReceipt, Obligation
from ai_knowledge.application.graph_staging import fold_text
from ai_chat.application.relationship_roles import (
    is_role_lookup_query,
    resolve_relationship_role,
)
from ai_knowledge.infrastructure.graph_repository import ActiveGraphRepository, PublishedGraphEdge


_PREDICATE_LABELS = {
    "HAS_BOARD_MEMBER": "Hội đồng quản trị",
    "HAS_EXECUTIVE": "Ban điều hành",
    "HAS_SUBSIDIARY": "Công ty con",
    "HAS_ASSOCIATE": "Công ty liên kết/liên doanh",
    "HAS_CHIEF_ACCOUNTANT": "Kế toán trưởng",
}
_PREDICATE_CONCEPTS = {
    "HAS_BOARD_MEMBER": "board_of_directors",
    "HAS_EXECUTIVE": "executive_management",
    "HAS_SUBSIDIARY": "subsidiaries",
    "HAS_ASSOCIATE": "associates",
    "HAS_CHIEF_ACCOUNTANT": "chief_accountant",
}
_EXHAUSTIVE_OPERATIONS = {
    "complete_set",
    "set_intersection",
    "set_difference",
    "count",
    "count_compare",
    "temporal_diff",
}


def _period(value: str | None) -> date | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    if len(raw) == 4 and raw.isdigit():
        return date(int(raw), 12, 31)
    for separator in ("/", "-"):
        parts = raw.split(separator)
        if len(parts) == 3:
            try:
                return date(int(parts[2]), int(parts[1]), int(parts[0]))
            except ValueError:
                return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return None


class DjangoRelationshipKnowledgeRepository:
    """Fail-closed R3 adapter over one immutable active graph release."""

    def __init__(
        self,
        repository: ActiveGraphRepository | None = None,
        *,
        corpus_id: str | None = None,
    ) -> None:
        self.corpus_id = corpus_id or str(
            getattr(settings, "AI_KNOWLEDGE_CORPUS_ID", "vn100-r2")
        )
        if repository is None:
            allowed = frozenset(
                str(value)
                for value in getattr(
                    settings,
                    "AI_CHAT_R3_ALLOWED_ACCESS_POLICIES",
                    ("rights-approved-public",),
                )
                if str(value)
            )
            repository = ActiveGraphRepository(
                access_allowed=lambda policy_key: policy_key in allowed
            )
        self.repository = repository

    def probe_coverage(
        self,
        obligation: Obligation,
        *,
        tenant_key: str = "public",
    ) -> bool | None:
        ticker = (obligation.entities or (None,))[0]
        predicates = tuple(obligation.relation_predicates)
        if not ticker or not predicates:
            return False
        as_of = (obligation.requirements.requested_period if obligation.requirements is not None else None) or _period(obligation.period)
        subject_id = self.repository.resolve_subject_id(
            tenant_key=tenant_key,
            corpus_id=self.corpus_id,
            ticker=ticker,
            predicates=predicates,
            as_of=as_of,
        )
        if subject_id is None or not self.repository.has_active_release(
            tenant_key=tenant_key,
            corpus_id=self.corpus_id,
        ):
            return False
        exhaustive = obligation.fetch_all or obligation.operation in _EXHAUSTIVE_OPERATIONS
        periods: list[date | None] = []
        for predicate in predicates:
            period_end = self.repository.latest_complete_period(
                tenant_key=tenant_key,
                corpus_id=self.corpus_id,
                subject_id=subject_id,
                predicate=predicate,
                as_of=as_of,
            )
            periods.append(period_end)
            edges = self.repository.find_one_hop(
                tenant_key=tenant_key,
                corpus_id=self.corpus_id,
                subject_id=subject_id,
                predicate=predicate,
                as_of=as_of,
                reporting_period_end=period_end if exhaustive else None,
            )
            if not edges:
                return False
            if exhaustive and not self.repository.complete_relation_set(
                tenant_key=tenant_key,
                corpus_id=self.corpus_id,
                subject_id=subject_id,
                predicate=predicate,
                as_of=as_of,
            ):
                return None
        if exhaustive and len(predicates) > 1 and len(set(periods)) != 1:
            return None
        return True

    def answer(
        self,
        text: str,
        *,
        ticker: str,
        auth: AuthorizationContext,
        obligation: Obligation,
    ) -> Answer | None:
        predicates = tuple(obligation.relation_predicates)
        as_of = (obligation.requirements.requested_period if obligation.requirements is not None else None) or _period(obligation.period)
        subject_id = self.repository.resolve_subject_id(
            tenant_key=auth.tenant_key,
            corpus_id=self.corpus_id,
            ticker=ticker,
            predicates=predicates,
            as_of=as_of,
        )
        if subject_id is None or not predicates:
            return None
        if obligation.operation == "temporal_diff":
            return Answer(
                state="insufficient",
                capability_id="relationship_graph",
                text="R3 cần hai mốc thời gian đã kiểm chứng để tính thay đổi quan hệ; yêu cầu hiện chưa xác định đủ hai mốc.",
                degradation="temporal_operands_required",
            )

        exhaustive = obligation.fetch_all or obligation.operation in _EXHAUSTIVE_OPERATIONS
        edges_by_predicate: dict[str, tuple[PublishedGraphEdge, ...]] = {}
        complete_by_predicate: dict[str, bool] = {}
        periods: dict[str, date | None] = {}
        for predicate in predicates:
            period_end = self.repository.latest_complete_period(
                tenant_key=auth.tenant_key,
                corpus_id=self.corpus_id,
                subject_id=subject_id,
                predicate=predicate,
                as_of=as_of,
            )
            periods[predicate] = period_end
            complete = self.repository.complete_relation_set(
                tenant_key=auth.tenant_key,
                corpus_id=self.corpus_id,
                subject_id=subject_id,
                predicate=predicate,
                as_of=as_of,
            )
            complete_by_predicate[predicate] = complete
            edges_by_predicate[predicate] = self.repository.find_one_hop(
                tenant_key=auth.tenant_key,
                corpus_id=self.corpus_id,
                subject_id=subject_id,
                predicate=predicate,
                as_of=as_of,
                reporting_period_end=period_end if complete else None,
                limit=100,
            )
        edges_by_predicate = self._filter_edges(text, ticker, edges_by_predicate)
        if not any(edges_by_predicate.values()):
            return Answer(
                state="insufficient",
                capability_id="relationship_graph",
                text="Chưa có quan hệ đã review trong graph release đang active cho yêu cầu này.",
                degradation="no_active_graph_evidence",
            )

        issuer_tickers = {edge.subject_ticker for edges in edges_by_predicate.values() for edge in edges if edge.subject_ticker}
        has_unverified_issuer = any(not edge.subject_ticker for edges in edges_by_predicate.values() for edge in edges)
        verified_ticker = next(iter(issuer_tickers)) if len(issuer_tickers) == 1 and not has_unverified_issuer else None
        if obligation.requirements is not None and (verified_ticker is None or verified_ticker != ticker.upper()):
            return Answer("insufficient", "Chưa xác minh được mã doanh nghiệp của chủ thể quan hệ trong nguồn graph đã được duyệt.", "relationship_graph", degradation="graph_issuer_unverified_or_mismatched")

        evidence = self._evidence(edges_by_predicate.values())
        if obligation.operation in {"set_intersection", "set_difference"}:
            result = self._set_answer(
                ticker,
                obligation.operation,
                predicates,
                edges_by_predicate,
                complete_by_predicate,
                periods,
                evidence,
            )
        elif obligation.operation in {"count", "count_compare"}:
            result = self._count_answer(
                ticker,
                predicates,
                edges_by_predicate,
                complete_by_predicate,
                periods,
                evidence,
            )
        else:
            result = self._list_answer(
                ticker, predicates, edges_by_predicate, complete_by_predicate,
                periods, evidence, exhaustive=exhaustive,
            )
        return replace(result, claims=tuple({**claim, "ticker": verified_ticker} for claim in result.claims)) if verified_ticker else result

    @staticmethod
    def _filter_edges(
        text: str,
        ticker: str,
        groups: dict[str, tuple[PublishedGraphEdge, ...]],
    ) -> dict[str, tuple[PublishedGraphEdge, ...]]:
        query = fold_text(text)
        all_edges = tuple(edge for edges in groups.values() for edge in edges)
        matched_object_ids: set[str] = set()
        for edge in all_edges:
            names = (edge.object_name, *edge.object_aliases)
            candidates: set[str] = set()
            for name in names:
                folded = fold_text(name)
                candidates.add(folded)
                parts = folded.split()
                if parts and parts[0] in {"ong", "ba", "mr", "mrs", "ms"}:
                    candidates.add(" ".join(parts[1:]))
            if any(
                len(candidate) >= 6
                and candidate != fold_text(ticker)
                and candidate in query
                for candidate in candidates
            ):
                matched_object_ids.add(edge.object_id)

        role_filter = (
            resolve_relationship_role(query)
            if is_role_lookup_query(query)
            else None
        )

        scope_filter = (
            "indirect" if "gian tiep" in query and "truc tiep" not in query
            else "direct" if "truc tiep" in query and "gian tiep" not in query
            else None
        )
        date_match = None
        if any(term in query for term in ("bo nhiem", "mien nhiem", "tu nhiem")):
            import re

            match = re.search(r"(?<!\d)(\d{1,2})[/-](\d{1,2})[/-](20\d{2})(?!\d)", text)
            if match:
                date_match = f"{int(match.group(3)):04d}-{int(match.group(2)):02d}-{int(match.group(1)):02d}"

        output: dict[str, tuple[PublishedGraphEdge, ...]] = {}
        for predicate, edges in groups.items():
            admitted: list[PublishedGraphEdge] = []
            for edge in edges:
                if matched_object_ids and edge.object_id not in matched_object_ids:
                    continue
                role = fold_text(edge.attributes.get("role") or "")
                if role_filter is not None:
                    if predicate not in role_filter.predicates or not role_filter.matches_evidence(role):
                        continue
                if scope_filter and edge.attributes.get("relation_scope") != scope_filter:
                    continue
                if date_match:
                    date_field = "valid_to" if any(term in query for term in ("mien nhiem", "tu nhiem")) else "valid_from"
                    if str(edge.attributes.get(date_field) or "") != date_match:
                        continue
                admitted.append(edge)
            output[predicate] = tuple(admitted)
        return output

    @staticmethod
    def _evidence(groups: Iterable[tuple[PublishedGraphEdge, ...]]) -> tuple[EvidenceReceipt, ...]:
        receipts: dict[str, EvidenceReceipt] = {}
        for edges in groups:
            for edge in edges:
                for item in edge.evidence:
                    evidence_id = str(item["evidence_id"])
                    receipts[evidence_id] = EvidenceReceipt(
                        evidence_id=evidence_id,
                        source_type="graph_relation",
                        source_ref=str(item["document_version_id"]),
                        claim_scope=edge.relation_id,
                        metadata={
                            **item,
                            "release_id": edge.release_id,
                            "relation_id": edge.relation_id,
                            "predicate": edge.predicate,
                            "ticker": edge.subject_ticker,
                            "known_as_of": edge.known_as_of.isoformat() if edge.known_as_of else None,
                            "period_end": edge.reporting_period_end.isoformat() if edge.reporting_period_end else None,
                        },
                    )
        return tuple(receipts.values())

    @staticmethod
    def _edge_claim(edge: PublishedGraphEdge, *, complete: bool) -> dict:
        role = str(edge.attributes.get("role") or "").strip()
        label = f"{edge.object_name} — {role}" if role else edge.object_name
        return {
            "subject": label,
            "predicate": edge.predicate,
            "object_id": edge.object_id,
            "object_name": edge.object_name,
            "role": role or None,
            "concept_id": _PREDICATE_CONCEPTS[edge.predicate],
            "complete": complete,
            "period": edge.reporting_period_end.isoformat() if edge.reporting_period_end else None,
            "evidence_ids": [str(item["evidence_id"]) for item in edge.evidence],
        }

    def _list_answer(
        self,
        ticker: str,
        predicates: tuple[str, ...],
        edges_by_predicate: dict[str, tuple[PublishedGraphEdge, ...]],
        complete_by_predicate: dict[str, bool],
        periods: dict[str, date | None],
        evidence: tuple[EvidenceReceipt, ...],
        *,
        exhaustive: bool,
    ) -> Answer:
        lines: list[str] = []
        claims: list[dict] = []
        all_complete = all(complete_by_predicate.values())
        for predicate in predicates:
            edges = edges_by_predicate[predicate]
            label = _PREDICATE_LABELS[predicate]
            period = periods[predicate]
            suffix = f" tại {period.isoformat()}" if period else ""
            lines.append(f"{label} của {ticker}{suffix}:")
            for edge in edges:
                role = str(edge.attributes.get("role") or "").strip()
                details = []
                if role:
                    details.append(role)
                if scope := str(edge.attributes.get("relation_scope") or "").strip():
                    details.append("sở hữu trực tiếp" if scope == "direct" else "sở hữu gián tiếp" if scope == "indirect" else scope)
                if ownership := str(edge.attributes.get("ownership_percent_text") or "").strip():
                    details.append(f"tỷ lệ {ownership}%")
                lines.append(f"- {edge.object_name}" + (f" — {', '.join(details)}" if details else ""))
                claims.append(self._edge_claim(edge, complete=all_complete))
        if exhaustive and not all_complete:
            lines.insert(0, "Danh sách dưới đây mới là các quan hệ đã xác minh; chưa có gate xác nhận danh sách đầy đủ.")
        return Answer(
            state="full" if all_complete or not exhaustive else "partial",
            capability_id="relationship_graph",
            text="\n".join(lines),
            claims=tuple(claims),
            evidence=evidence,
            degradation=None if all_complete or not exhaustive else "completeness_unverified",
            routing_metadata={
                "complete": all_complete,
                "graph_release_ids": sorted({edge.release_id for edges in edges_by_predicate.values() for edge in edges}),
            },
        )

    def _set_answer(
        self,
        ticker: str,
        operation: str,
        predicates: tuple[str, ...],
        edges_by_predicate: dict[str, tuple[PublishedGraphEdge, ...]],
        complete_by_predicate: dict[str, bool],
        periods: dict[str, date | None],
        evidence: tuple[EvidenceReceipt, ...],
    ) -> Answer:
        all_complete = all(complete_by_predicate.values()) and len(set(periods.values())) == 1
        indexed = [
            {fold_text(edge.object_name): edge for edge in edges_by_predicate[predicate]}
            for predicate in predicates
        ]
        keys = (
            set(indexed[0]).intersection(*(set(group) for group in indexed[1:]))
            if operation == "set_intersection"
            else set(indexed[0]).difference(*(set(group) for group in indexed[1:]))
        )
        label = "giao" if operation == "set_intersection" else "hiệu"
        if not keys and not all_complete:
            return Answer(
                state="insufficient",
                capability_id="relationship_graph",
                text=f"Chưa thể kết luận tập {label} rỗng vì ít nhất một tập quan hệ chưa được xác nhận đầy đủ.",
                degradation="completeness_unverified",
            )
        claims = []
        names = []
        for key in sorted(keys):
            supporting = [group[key] for group in indexed if key in group]
            names.append(supporting[0].object_name)
            evidence_ids = sorted({
                str(item["evidence_id"])
                for edge in supporting
                for item in edge.evidence
            })
            for predicate in predicates:
                claims.append({
                    "subject": supporting[0].object_name,
                    "object_name": supporting[0].object_name,
                    "predicate": predicate,
                    "concept_id": _PREDICATE_CONCEPTS[predicate],
                    "operation": operation,
                    "claim_type": "derived",
                    "complete": all_complete,
                    "evidence_ids": evidence_ids,
                })
        rendered = ", ".join(names) if names else "không có"
        return Answer(
            state="full" if all_complete else "partial",
            capability_id="relationship_graph",
            text=f"Kết quả {label} các tập quan hệ đã kiểm chứng của {ticker}: {rendered}.",
            claims=tuple(claims),
            evidence=evidence,
            degradation=None if all_complete else "completeness_unverified",
            routing_metadata={"complete": all_complete, "operation": operation},
        )

    def _count_answer(
        self,
        ticker: str,
        predicates: tuple[str, ...],
        edges_by_predicate: dict[str, tuple[PublishedGraphEdge, ...]],
        complete_by_predicate: dict[str, bool],
        periods: dict[str, date | None],
        evidence: tuple[EvidenceReceipt, ...],
    ) -> Answer:
        all_complete = all(complete_by_predicate.values()) and (
            len(predicates) == 1 or len(set(periods.values())) == 1
        )
        if not all_complete:
            return Answer(
                state="partial",
                capability_id="relationship_graph",
                text="Chưa thể đưa ra tổng số chính xác vì tập quan hệ chưa được xác nhận đầy đủ.",
                evidence=evidence,
                degradation="completeness_unverified",
            )
        counts = {predicate: len(edges_by_predicate[predicate]) for predicate in predicates}
        claims = tuple({
            "subject": _PREDICATE_LABELS[predicate],
            "predicate": predicate,
            "concept_id": _PREDICATE_CONCEPTS[predicate],
            "value": value,
            "unit": "entities",
            "complete": True,
            "evidence_ids": sorted({str(item["evidence_id"]) for edge in edges_by_predicate[predicate] for item in edge.evidence}),
        } for predicate, value in counts.items())
        rendered = "; ".join(f"{_PREDICATE_LABELS[key]}: {value}" for key, value in counts.items())
        return Answer(
            state="full",
            capability_id="relationship_graph",
            text=f"Số lượng quan hệ đã kiểm chứng của {ticker}: {rendered}.",
            claims=claims,
            evidence=evidence,
            routing_metadata={"complete": True, "operation": "count"},
        )
