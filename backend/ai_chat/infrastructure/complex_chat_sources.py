"""Source-only R1/R2/R3 bridge for one bounded complex Chat obligation.

Direct source ports produce candidates, never authority. A separately injected,
server-owned identity resolver pins source bytes and a current grant port checks
rights. Without either port the bridge returns a gap before any source call.
"""

from __future__ import annotations

from calendar import monthrange
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation

from ai_chat.application.complex_chat.evidence import (
    EvidenceAdmissionError,
    validate_grant,
)
from ai_chat.application.routing import ObligationCompiler
from ai_chat.domain.complex_chat import (
    MAX_EVIDENCE,
    ComplexObligation,
    SourceBatch,
    SourceCandidate,
)
from ai_chat.domain.contracts import (
    Answer,
    AnswerRequirements,
    AuthorizationContext,
    EvidenceReceipt,
    Obligation,
    TurnRequest,
)

_SOURCE_KIND = {"metric": "R1", "document": "R2", "relationship": "R3"}


def _period(obligation: ComplexObligation) -> date | None:
    if len(obligation.periods) != 1:
        return None
    raw = obligation.periods[0]
    if type(raw) is not str:
        return None
    try:
        if len(raw) == 4 and raw.isdigit():
            return date(int(raw), 12, 31)
        if len(raw) == 7 and raw[4:6] == "-Q" and raw[:4].isdigit() and raw[6] in "1234":
            year, month = int(raw[:4]), int(raw[6]) * 3
            return date(year, month, monthrange(year, month)[1])
        return date.fromisoformat(raw)
    except ValueError:
        return None


def _period_basis(obligation: ComplexObligation) -> tuple[str, date | None]:
    """A calendar end alone cannot identify a flow's reporting duration."""
    raw = obligation.periods[0]
    end = _period(obligation)
    if end is None:
        return "unsupported", None
    if len(raw) == 4 and raw.isdigit():
        return "annual", date(end.year, 1, 1)
    if len(raw) == 7 and raw[4:6] == "-Q" and raw[6] in "1234":
        return "quarter", date(end.year, end.month - 2, 1)
    return "instant", None


def _gap(obligation: ComplexObligation, code: str) -> SourceBatch:
    return SourceBatch(obligation_id=obligation.obligation_id, coverage="unknown",
                       candidates=(), complete_set=False, reason_code=code)


def _knowledge_cutoff(request: TurnRequest) -> date | None:
    raw = request.known_as_of
    if not raw and isinstance(request.context, dict):
        raw = request.context.get("known_as_of")
    if not raw:
        return None
    if type(raw) is not str or len(raw) != 10 or raw[4] != "-" or raw[7] != "-":
        raise ValueError("Knowledge cutoff must be a calendar date")
    parsed = date.fromisoformat(raw)
    if parsed.isoformat() != raw:
        raise ValueError("Knowledge cutoff must be canonical")
    return parsed


def _granted(candidate: SourceCandidate, authority: AuthorizationContext, source_authority, now: datetime) -> bool:
    grant = source_authority.current_grant(candidate, authority, now=now)
    validate_grant(candidate, grant, authority, now=now)
    return True


def _same_decimal(left, right) -> bool:
    if type(left) is not str or type(right) is not str:
        return False
    try:
        a, b = Decimal(left), Decimal(right)
        return a.is_finite() and b.is_finite() and a == b
    except (InvalidOperation, ValueError, TypeError):
        return False


class ComplexChatSources:
    """Uses an existing source port once for each planned source obligation.

    The caller supplies only server-owned adapters. ``identity_resolver`` must
    independently resolve original source/version/hash and any graph release
    manifest; it must not echo unverified fields from a client or raw receipt.
    ``graph_coverage`` must independently prove an uncapped exact one-release
    query result before this bridge claims a complete R3 relation set.
    """

    def __init__(self, *, financial=None, document=None, relationship=None,
                 identity_resolver=None, source_authority=None, graph_coverage=None):
        self.financial = financial
        self.document = document
        self.relationship = relationship
        self.identity_resolver = identity_resolver
        self.source_authority = source_authority
        self.graph_coverage = graph_coverage

    def retrieve(self, obligation, request, authority, *, now, max_attempts=1) -> SourceBatch:
        if type(obligation) is not ComplexObligation or type(request) is not TurnRequest \
                or type(authority) is not AuthorizationContext or type(now) is not datetime \
                or now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("Complex source request requires typed obligation, Chat owner and aware clock")
        if type(max_attempts) is not int or max_attempts != 1:
            return _gap(obligation, "source_constraints_unsupported")
        source_kind = _SOURCE_KIND.get(obligation.kind)
        if source_kind is None:
            return _gap(obligation, "unsupported_obligation")
        if self.identity_resolver is None or not callable(getattr(self.identity_resolver, "resolve_candidate", None)):
            return _gap(obligation, "source_identity_unavailable")
        if self.source_authority is None or not callable(getattr(self.source_authority, "current_grant", None)):
            return _gap(obligation, "source_authority_unavailable")
        if len(obligation.entities) != 1 or not obligation.entities[0]:
            return _gap(obligation, "source_constraints_unsupported")
        try:
            cutoff = _knowledge_cutoff(request)
        except ValueError:
            return _gap(obligation, "source_constraints_unsupported")
        if obligation.kind == "relationship" and cutoff is not None:
            # Active R3 releases are not historical knowledge-time snapshots.
            return _gap(obligation, "graph_knowledge_cutoff_unsupported")
        if len(obligation.periods) > 1 or (obligation.periods and _period(obligation) is None):
            return _gap(obligation, "source_constraints_unsupported")
        source_context = getattr(self.source_authority, "source_context", None)
        if callable(source_context):
            try:
                scoped = source_context(authority, now=now)
            except Exception:  # noqa: BLE001 - a missing current mapping never permits source I/O
                return _gap(obligation, "source_authority_unavailable")
            if type(scoped) is not AuthorizationContext \
                    or scoped.principal_id != authority.principal_id \
                    or scoped.policy_version != authority.policy_version:
                return _gap(obligation, "source_authority_unavailable")
            if source_kind == "R1" and self.financial is not None \
                    and getattr(self.financial, "tenant_key", scoped.tenant_key) != scoped.tenant_key:
                return _gap(obligation, "source_binding_mismatch")

        try:
            if source_kind == "R1":
                return self._metric(obligation, request, authority, now, cutoff)
            if source_kind == "R2":
                return self._answer_port(obligation, request, authority, now, cutoff, "R2")
            return self._answer_port(obligation, request, authority, now, cutoff, "R3")
        except Exception:  # noqa: BLE001 - a failed dependency is a typed source gap
            # Source/identity/grant dependencies may fail. Never expose a raw
            # exception or turn a failed source read into positive evidence.
            return _gap(obligation, "source_error")

    def _resolve(self, kind, obligation, raw_item, authority, now, cutoff):
        candidate = self.identity_resolver.resolve_candidate(
            kind, obligation, raw_item, authority, now=now,
        )
        if type(candidate) is not SourceCandidate:
            return None, "source_identity_unavailable"
        if candidate.source_kind != kind or candidate.obligation_id != obligation.obligation_id \
                or candidate.entity_id not in obligation.entities:
            return None, "source_binding_mismatch"
        if candidate.known_as_of is None or candidate.known_as_of.astimezone(timezone.utc) > now.astimezone(timezone.utc):
            return None, "source_binding_mismatch"
        if cutoff is not None and candidate.known_as_of.date() > cutoff:
            return None, "source_binding_mismatch"
        if obligation.periods and (candidate.period_end is None
                                   or candidate.period_end != _period(obligation)):
            return None, "source_binding_mismatch"
        try:
            _granted(candidate, authority, self.source_authority, now)
        except EvidenceAdmissionError as exc:
            return None, exc.reason_code
        except Exception:  # noqa: BLE001 - current-rights failures cannot admit evidence
            return None, "source_rights_changed"
        return candidate, ""

    def _metric(self, obligation, request, authority, now, cutoff):
        repo = self.financial
        if repo is None or not callable(getattr(repo, "resolve_metric_keys", None)) \
                or not callable(getattr(repo, "fetch_facts", None)) or _period(obligation) is None:
            return _gap(obligation, "source_unavailable" if repo is None else "source_constraints_unsupported")
        metrics, unknown = repo.resolve_metric_keys(obligation.metric_key)
        if unknown or len(metrics) != 1 or metrics[0] != obligation.metric_key:
            return _gap(obligation, "source_constraints_unsupported")
        from clawdata.financial_facts import METRICS

        spec = next((item for item in METRICS if item.key == obligation.metric_key), None)
        basis, period_start = _period_basis(obligation)
        if spec is None or spec.source != "statement" or basis == "unsupported" \
                or (spec.statement_type in {"income_statement", "cash_flow"} and basis == "instant"):
            return _gap(obligation, "source_constraints_unsupported")
        ticker = obligation.entities[0]
        period = _period(obligation)
        if obligation.obligation_id != f"metric:{obligation.metric_key}:{ticker}:{obligation.periods[0]}":
            return _gap(obligation, "source_binding_mismatch")
        payload = repo.fetch_facts(ticker, list(metrics), period.isoformat(),
                                   knowledge_as_of=cutoff.isoformat() if cutoff else None,
                                   period_kind=basis if basis != "instant" else None)
        if type(payload) is not dict or payload.get("ok") is not True:
            code = "source_constraints_unsupported" if type(payload) is dict \
                and payload.get("error") == "source_constraints_unsupported" else "source_unavailable"
            return _gap(obligation, code)
        if payload.get("ticker") != ticker or type(payload.get("facts")) is not list:
            return _gap(obligation, "source_binding_mismatch")
        candidates = []
        rejected = ""
        for fact in payload["facts"][: MAX_EVIDENCE + 1]:
            if type(fact) is not dict or fact.get("metric") not in metrics \
                    or fact.get("period_end") != period.isoformat():
                rejected = "source_binding_mismatch"
                continue
            if fact.get("statement_type") == "derived" or fact.get("claim_type") == "derived":
                # A composite R1 projection needs every operand's source
                # identity. One candidate cannot prove those dependencies.
                rejected = "source_constraints_unsupported"
                continue
            is_flow = spec.statement_type in {"income_statement", "cash_flow"}
            expected_kind = basis if is_flow else "instant"
            expected_label = "FY" if basis == "annual" else f"Q{(period.month - 1) // 3 + 1}"
            report_type = fact.get("report_type")
            if fact.get("statement_type") != spec.statement_type \
                    or fact.get("period_kind") != expected_kind \
                    or (is_flow and (fact.get("period") != expected_label
                        or type(report_type) is not str
                        or not report_type.startswith("annual" if basis == "annual" else "quarterly"))):
                rejected = "source_binding_mismatch"
                continue
            candidate, reason = self._resolve("R1", obligation, fact, authority, now, cutoff)
            if candidate is None:
                rejected = reason
                continue
            if candidate.unit != fact.get("unit") or not _same_decimal(candidate.value, fact.get("value")) \
                    or candidate.period_start != (period_start if is_flow else None) \
                    or (fact.get("document_version_id") and candidate.source_version != fact["document_version_id"]) \
                    or (fact.get("source_locator") and candidate.locator != fact["source_locator"]):
                rejected = "source_binding_mismatch"
                continue
            if type(fact.get("consolidated")) is bool and candidate.scope != (
                "consolidated" if fact["consolidated"] else "separate"
            ):
                rejected = "source_binding_mismatch"
                continue
            candidates.append(candidate)
        if len(payload["facts"]) > MAX_EVIDENCE or len(candidates) > MAX_EVIDENCE:
            return _gap(obligation, "evidence_limit_exceeded")
        if len({item.evidence_id for item in candidates}) != len(candidates):
            return _gap(obligation, "source_binding_mismatch")
        covered = {item for item in metrics if any(fact.get("metric") == item for fact in payload["facts"])}
        complete = not rejected and len(covered) == len(metrics) and all(item.coverage == "exact" for item in candidates) \
            and len(candidates) >= len(metrics)
        reason = "" if complete else (rejected or ("source_partial" if candidates else "no_evidence"))
        return SourceBatch(obligation_id=obligation.obligation_id,
                           coverage="exact" if complete else "partial" if candidates else "unknown",
                           candidates=tuple(candidates), complete_set=False,
                           reason_code=reason)

    def _answer_port(self, obligation, request, authority, now, cutoff, kind):
        repo = self.document if kind == "R2" else self.relationship
        if repo is None or not callable(getattr(repo, "answer", None)):
            return _gap(obligation, "source_unavailable")
        source_auth = authority
        source_context = getattr(self.source_authority, "source_context", None)
        if callable(source_context):
            source_auth = source_context(authority, now=now)
            if type(source_auth) is not AuthorizationContext \
                    or source_auth.principal_id != authority.principal_id \
                    or source_auth.policy_version != authority.policy_version:
                return _gap(obligation, "source_authority_unavailable")
        ticker = obligation.entities[0]
        period = _period(obligation)
        requirements = AnswerRequirements(requested_period=period,
                                          knowledge_as_of=cutoff.isoformat() if cutoff else None)
        if kind == "R2":
            direct = Obligation(obligation.obligation_id, "document_fact", (ticker,),
                                query_text=obligation.query_text, requirements=requirements)
        else:
            compiled = tuple(item for item in ObligationCompiler().compile(
                TurnRequest(text=obligation.query_text, idempotency_key=request.idempotency_key,
                            ticker=ticker), tickers=(ticker,)) if item.kind == "relationship")
            if len(compiled) != 1 or compiled[0].entities != (ticker,) or not compiled[0].relation_predicates:
                return _gap(obligation, "source_constraints_unsupported")
            direct = compiled[0]
            if period is not None and direct.requirements is not None \
                    and direct.requirements.requested_period not in {None, period}:
                return _gap(obligation, "source_constraints_unsupported")
        answer = repo.answer(obligation.query_text, ticker=ticker, auth=source_auth, obligation=direct)
        if answer is None:
            return _gap(obligation, "no_evidence")
        if type(answer) is not Answer or answer.capability_id != (
            "document_explanation" if kind == "R2" else "relationship_graph"
        ):
            return _gap(obligation, "source_binding_mismatch")
        if answer.state not in {"full", "partial", "conditional"}:
            return _gap(obligation, "no_evidence" if answer.state == "insufficient" else "source_constraints_unsupported")
        if len(answer.evidence) > MAX_EVIDENCE or len(answer.claims) > MAX_EVIDENCE:
            return _gap(obligation, "evidence_limit_exceeded")
        receipts = {item.evidence_id: item for item in answer.evidence if type(item) is EvidenceReceipt}
        if len(receipts) != len(answer.evidence):
            return _gap(obligation, "source_binding_mismatch")
        candidates = []
        seen = set()
        rejected = ""
        for claim in answer.claims:
            if type(claim) is not dict or not isinstance(claim.get("evidence_ids"), (tuple, list)) \
                    or not claim["evidence_ids"]:
                rejected = "source_binding_mismatch"
                continue
            for evidence_id in claim["evidence_ids"]:
                receipt = receipts.get(evidence_id)
                if receipt is None:
                    rejected = "source_binding_mismatch"
                    continue
                if evidence_id in seen:
                    if kind == "R3":
                        rejected = "source_binding_mismatch"
                    continue
                seen.add(evidence_id)
                candidate, reason = self._resolve(kind, obligation,
                    {"claim": claim, "receipt": receipt}, authority, now, cutoff)
                if candidate is None:
                    rejected = reason
                    continue
                if candidate.evidence_id != evidence_id:
                    rejected = "source_binding_mismatch"
                    continue
                if kind == "R2":
                    version = (receipt.metadata or {}).get("document_version_id")
                    if not isinstance(version, str) or not version or candidate.source_version != version:
                        rejected = "source_binding_mismatch"
                        continue
                    locator = (receipt.metadata or {}).get("source_locator")
                    chunk_offset = candidate.locator.startswith(
                        f"chunk:{candidate.source_id}:offset:"
                    ) and receipt.source_type == "document_chunk"
                    if locator is not None and not chunk_offset and candidate.locator != locator:
                        rejected = "source_binding_mismatch"
                        continue
                else:
                    metadata = receipt.metadata or {}
                    if candidate.release_id != metadata.get("release_id") \
                            or candidate.source_id != metadata.get("relation_id") \
                            or candidate.anchor_source_version != receipt.source_ref \
                            or candidate.anchor_evidence_id != receipt.evidence_id \
                            or candidate.anchor_evidence_sha256 != metadata.get("evidence_sha256") \
                            or candidate.locator != metadata.get("source_locator") \
                            or candidate.entity_id != metadata.get("ticker") \
                            or candidate.entity_id != claim.get("ticker") \
                            or candidate.entity_role != claim.get("role") \
                            or candidate.known_as_of.isoformat() != metadata.get("known_as_of") \
                            or (candidate.period_end.isoformat() if candidate.period_end else None) \
                            != metadata.get("period_end") \
                            or candidate.graph_predicate != metadata.get("predicate") \
                            or candidate.graph_predicate != claim.get("predicate") \
                            or candidate.graph_object != claim.get("object_id"):
                        rejected = "source_binding_mismatch"
                        continue
                candidates.append(candidate)
        if len(seen) != len(receipts):
            rejected = "source_binding_mismatch"
        if not candidates:
            return _gap(obligation, rejected or "no_evidence")
        exact = not rejected and answer.state in {"full", "conditional"} \
            and all(item.coverage == "exact" for item in candidates)
        complete_set = False
        if kind == "R3" and exact and answer.routing_metadata.get("complete") is True \
                and len({(item.release_id, item.release_sha256) for item in candidates}) == 1 \
                and len(candidates) < MAX_EVIDENCE \
                and callable(getattr(self.graph_coverage, "prove_complete_graph_query", None)):
            try:
                complete_set = self.graph_coverage.prove_complete_graph_query(
                    obligation, answer, tuple(candidates), source_auth, now=now,
                ) is True
            except Exception:  # noqa: BLE001 - uncertain query completeness stays partial
                complete_set = False
        if kind == "R3" and (not complete_set or len(candidates) == MAX_EVIDENCE):
            exact = False
            complete_set = False
            rejected = rejected or "source_partial"
        return SourceBatch(obligation_id=obligation.obligation_id,
                           coverage="exact" if exact else "partial", candidates=tuple(candidates),
                           complete_set=complete_set,
                           reason_code="" if exact else rejected or "source_partial")
