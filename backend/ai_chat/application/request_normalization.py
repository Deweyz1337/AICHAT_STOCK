"""Normalize business requirements once, before routing and execution.

The route obligation and a source adapter's coordinate plan remain separate
contracts. This boundary assigns the user's constraints to route obligations;
publication consumes the result instead of parsing the question again.
"""

from __future__ import annotations

import re
import calendar
from dataclasses import replace
from datetime import date

from ai_chat.application.answer_validation import (
    _METRICS_BY_KEY, _contains_phrase, _fold, compile_answer_obligation,
)
from ai_chat.domain.contracts import AnswerRequirements, Obligation, TurnRequest
from ai_chat.domain.intent import observation_text, reporting_scopes, source_knowledge_cutoff
from ai_chat.application.qualitative_documents import QUALITATIVE_INTENTS
from ai_chat.application.business_semantics import BUSINESS_CONCEPT_POLICIES


_FINANCIAL_KINDS = {"structured_fact", "document_fact", "comparison"}
_OPERATIONS = {
    "lookup", "multi_lookup", "comparison", "period_comparison", "aggregation",
    "ranking", "breakdown", "list", "set_intersection", "set_difference",
    "source_arbitration", "difference", "percentage_change", "sum", "ratio",
}
_CONCEPT_METRICS = {
    "revenue_net": ("net_revenue",),
    "cash": ("cash_and_equivalents",),
    "receivables": ("trade_receivables", "short_term_receivables"),
    "inventory": ("net_inventories", "inventory_at_cost", "inventory_allowance"),
    "margin_lending_balance": ("margin_lending",),
}
_CONCEPT_FACETS = {
    "gross_revenue": "gross_revenue", "revenue_gross": "gross_revenue",
    "revenue_deductions": "revenue_deductions", "sales_deductions": "revenue_deductions",
}
_GOVERNED_CONCEPTS = (
    set(_METRICS_BY_KEY) | set(_CONCEPT_METRICS) | set(_CONCEPT_FACETS)
    | {item.concept_id for item in QUALITATIVE_INTENTS}
    | {item.concept_id for item in BUSINESS_CONCEPT_POLICIES}
)


def _explicit_periods(text: str) -> tuple[date, ...]:
    """Keep discrete requested dates; a year range is not a set of cells."""
    text = observation_text(text)
    located: list[tuple[int, date]] = []
    consumed: list[tuple[int, int]] = []
    for pattern, order in (
        (r"(?<!\d)(\d{1,2})[/-](\d{1,2})[/-](20\d{2})(?!\d)", (3, 2, 1)),
        (r"(?<!\d)(20\d{2})-(\d{2})-(\d{2})(?!\d)", (1, 2, 3)),
    ):
        for match in re.finditer(pattern, text):
            try:
                located.append((match.start(), date(*(int(match.group(index)) for index in order))))
                consumed.append(match.span())
            except ValueError:
                continue
    for match in re.finditer(r"\b(?:quý|quy|q|quarter)\s*(IV|III|II|I|[1-4])\s*(?:[/.-]\s*|(?:năm|nam|year)\s*)?(20\d{2})\b", text, re.IGNORECASE):
        number = match.group(1).lower()
        month = int({"i": "1", "ii": "2", "iii": "3", "iv": "4"}.get(number, number)) * 3
        located.append((match.start(), date(int(match.group(2)), month, {3: 31, 6: 30, 9: 30, 12: 31}[month])))
        consumed.append(match.span())
    for match in re.finditer(r"\b(?:lũy\s+kế|luỹ\s+kế|luy\s+ke)\s*(\d{1,2})\s*(?:tháng|thang)\s*(?:năm|nam)?\s*(20\d{2})\b", text, re.IGNORECASE):
        month, year = map(int, match.groups())
        if 1 <= month <= 12:
            located.append((match.start(), date(year, month, calendar.monthrange(year, month)[1])))
            consumed.append(match.span())
    # A bare year beside a quarter is still a separate annual observation.
    # Do not reinterpret the year *inside* a date/quarter as another cell.
    for match in re.finditer(r"\b20\d{2}\b", text):
        if not any(start <= match.start() < end for start, end in consumed):
            located.append((match.start(), date(int(match.group()), 12, 31)))
    if located:
        return tuple(dict.fromkeys(value for _, value in sorted(located, key=lambda item: item[0])))
    folded = _fold(text)
    # Roman quarters are normalized upstream. Do not reinterpret an unresolved
    # quarter as an annual observation merely because a year is present.
    if re.search(r"\b(?:quy|quarter|q)\b", folded):
        return ()
    return tuple(dict.fromkeys(date(int(year), 12, 31) for year in re.findall(r"\b20\d{2}\b", folded)))


def _unit(text: str) -> str | None:
    folded = _fold(text)
    if any(term in folded for term in ("ty dong", "billion vnd")):
        return "billion VND"
    if any(term in folded for term in ("trieu dong", "million vnd")):
        return "million VND"
    return None


def _assigned_metrics(obligation: Obligation, compiled: AnswerRequirements, *, single: bool, text: str) -> tuple[str, ...]:
    if obligation.kind not in _FINANCIAL_KINDS:
        return ()
    concept = str(obligation.concept_id or "")
    governed = tuple(metric for metric in _CONCEPT_METRICS.get(concept, (concept,)) if metric in _METRICS_BY_KEY)
    if single:
        # A validated semantic planner can recognize wording outside the
        # deterministic parser's aliases. The registry, not that parser's
        # recall, defines which metric ids can cross this boundary.
        return compiled.metric_keys or governed
    candidates = set(_CONCEPT_METRICS.get(concept, (concept,)))
    if obligation.requirements:
        candidates.update(obligation.requirements.metric_keys)
    scoped = _fold(obligation.query_text)
    if scoped and scoped != _fold(text):
        for metric in compiled.metric_keys:
            spec = _METRICS_BY_KEY.get(metric)
            if spec and any(_contains_phrase(scoped, alias) for alias in (spec.label, *spec.aliases)):
                candidates.add(metric)
    return tuple(metric for metric in compiled.metric_keys if metric in candidates) if compiled.metric_keys else governed


def normalize_obligations(request: TurnRequest, obligations: tuple[Obligation, ...]) -> tuple[Obligation, ...]:
    context = request.context if isinstance(request.context, dict) else {}
    text = str(context.get("resolved_query_text") or request.text)
    compiled = compile_answer_obligation(replace(request, text=text))
    folded = _fold(text)
    folded = re.sub(r"\b(quy|quarter)\s+(iv|iii|ii|i)\b", lambda match: f"{match.group(1)} {dict(i=1, ii=2, iii=3, iv=4)[match.group(2)]}", folded)
    periods = _explicit_periods(text)
    scopes = reporting_scopes(text)
    financial = tuple(item for item in obligations if item.kind in _FINANCIAL_KINDS)
    facet_owners = {}
    for item in financial:
        facet_id = _CONCEPT_FACETS.get(item.concept_id)
        if facet_id:
            facet_owners.setdefault(facet_id, item.obligation_id)
    assigned: set[str] = set()
    output: list[Obligation] = []
    for item in obligations:
        if item.kind == "education":
            output.append(replace(item, requirements=None))
            continue
        metrics = _assigned_metrics(item, compiled, single=len(financial) == 1, text=text)
        assigned.update(metrics)
        prior = item.requirements or AnswerRequirements()
        unresolved = list(prior.unresolved)
        if item.kind in _FINANCIAL_KINDS and item.concept_id and item.concept_id not in _GOVERNED_CONCEPTS:
            unresolved.append("unsupported_concept")
        if item.kind in _FINANCIAL_KINDS and any(cue in folded for cue in ("chu yeu do", "nguyen nhan tang", "nguyen nhan giam")):
            unresolved.append("causal_analysis_unsupported")
        # Existing graph predicates describe single ownership/governance
        # relations. A path request must not degrade to one related-party table.
        if item.kind != "research" and len(re.findall(r"→|->", text)) >= 2:
            unresolved.append("relationship_path_unsupported")
        if item.concept_id in _METRICS_BY_KEY and compiled.metric_keys and item.concept_id not in compiled.metric_keys:
            unresolved.append("semantic_metric_conflict")
        if prior.metric_keys and metrics and set(prior.metric_keys) != set(metrics):
            unresolved.append("metric_requirement_conflict")
        if "margin_lending" in metrics and any(cue in folded for cue in ("gia tri hop ly", "fair value")):
            # The governed margin metric is carrying amount. A fair-value
            # request needs its own operand contract before it can execute.
            unresolved.append("margin_fair_value_measure_unsupported")
        # Explicit semantic facets own their accepted source requirement.
        # Only unmatched facets fall back to the first financial obligation.
        facets = tuple(facet for facet in compiled.facets if financial and
                       facet_owners.get(facet.facet_id, financial[0].obligation_id) == item.obligation_id)
        concepts = compiled.required_concepts if item.kind == "relationship" or not financial else ()
        if item.kind == "document_fact" and compiled.qualitative_concept and not metrics:
            concepts = compiled.required_concepts
        op = item.operation if item.operation in _OPERATIONS and item.operation != "lookup" else compiled.operation
        if item.operation not in _OPERATIONS | {"coordinate", "define", "history", "lookup", "complete_set", "count", "count_compare", "temporal_diff", "role_lookup"}:
            unresolved.append("operation_unrecognized")
        if item.kind not in _FINANCIAL_KINDS:
            op = prior.operation if item.requirements else compiled.operation
        local_periods = _explicit_periods(item.period) if item.period else ()
        if periods and local_periods and not set(local_periods).issubset(periods):
            # Legacy compiler periods may be a bare-year approximation or a
            # publication cutoff. Only assign a local date that is actually
            # one of the requested observation dates.
            local_periods = ()
        calculation = op in {"difference", "percentage_change", "ratio", "period_comparison", "comparison", "source_arbitration"}
        # Input lookups own their period; a calculation owns all its operands.
        item_periods = periods if calculation else local_periods or periods
        latest = _fold(item.period or "") in {"latest", "current", "moi nhat", "hien tai"}
        latest_in_query = any(cue in folded for cue in ("moi nhat", "hien tai", "latest", "current"))
        explicit_latest = any(_fold(ob.period or "") in {"latest", "current", "moi nhat", "hien tai"} for ob in obligations)
        if latest or latest_in_query and periods and not explicit_latest:
            # No adapter currently proves that an observation is the newest
            # available publication. Do not silently substitute a named year.
            unresolved.append("latest_period_unverified")
        if latest:
            item_periods = ()
        local_kind = None
        if local_periods and not calculation:
            local_kind = "annual" if re.fullmatch(r"20\d{2}", item.period or "") else (
                "quarter" if local_periods[0].month != 12 else prior.period_kind)
        explicit_subtraction = bool(re.search(r"\btru\b", folded) and not re.search(r"\bgiam tru\b", folded))
        temporal_change = any(cue in folded for cue in ("bien dong", "thay doi", "tang truong", "tang hay giam", "percentage change"))
        operand_order = (
            "as_requested" if explicit_subtraction or op == "ratio"
            else "latest_first" if op == "percentage_change" or op == "difference" and temporal_change
            else prior.operand_order
        )
        if any(term in folded for term in ("luy ke", "year to date", "ytd")) and re.search(r"\b(?:quy|q)\s*[1-4]\b", folded):
            unresolved.append("quarter_and_ytd_semantics_unresolved")
        req = replace(
            prior,
            metric_keys=metrics or prior.metric_keys,
            facets=tuple(dict.fromkeys((*prior.facets, *facets))),
            required_concepts=tuple(dict.fromkeys((*prior.required_concepts, *concepts))),
            operation=op,
            operand_order=operand_order,
            requested_period=(None if latest else item_periods[0] if len(item_periods) == 1 else None if len(item_periods) > 1 else prior.requested_period or compiled.requested_period),
            requested_period_from=None if item_periods or latest else prior.requested_period_from or compiled.requested_period_from,
            requested_period_to=None if item_periods or latest else prior.requested_period_to or compiled.requested_period_to,
            requested_periods=item_periods or (() if latest else prior.requested_periods),
            period_kind=local_kind or prior.period_kind or ("year_to_date" if "luy ke" in folded or "ytd" in folded else "quarter" if re.search(r"\b(?:quy|q)\s*[1-4]\b", folded) else "annual" if re.search(r"\b(?:nam|year)\s+20\d{2}\b", folded) else None),
            requested_scope=scopes[0] if len(scopes) == 1 else prior.requested_scope,
            qualitative_concept=compiled.qualitative_concept if concepts else prior.qualitative_concept,
            completeness_required=prior.completeness_required or (compiled.completeness_required if concepts else False),
            knowledge_as_of=source_knowledge_cutoff(text, request.known_as_of or prior.knowledge_as_of),
            requested_unit=_unit(text) or prior.requested_unit,
            unresolved=tuple(dict.fromkeys(unresolved)),
        )
        if item.kind in _FINANCIAL_KINDS and not req.applicable:
            req = replace(req, unresolved=tuple(dict.fromkeys((*req.unresolved, "financial_requirement_unresolved"))))
        if len(scopes) == 2 and item.kind in _FINANCIAL_KINDS and not (item.requirements and item.requirements.requested_scope in scopes):
            for scope in scopes:
                output.append(replace(item, obligation_id=f"{item.obligation_id}:{scope}", query_text=item.query_text or text, requirements=replace(req, requested_scope=scope)))
        else:
            output.append(replace(item, query_text=item.query_text or text, requirements=req))
    remaining = tuple(metric for metric in compiled.metric_keys if metric not in assigned)
    if remaining and len(financial) > 1:
        owner = financial[0]
        output.append(replace(owner, obligation_id=f"{owner.obligation_id}:unassigned", requirements=replace(compiled, metric_keys=remaining, facets=(), unresolved=("requirement_assignment_uncertain",), knowledge_as_of=request.known_as_of)))
    requested_entities = tuple(context.get("requested_tickers") or ())
    represented = {entity for item in output for entity in item.entities}
    missing_entities = tuple(entity for entity in requested_entities if entity not in represented)
    if missing_entities and financial:
        output.append(Obligation("unassigned-entities", "structured_fact", missing_entities,
            query_text=text, requirements=AnswerRequirements(unresolved=("entity_requirement_unassigned",))))
    # A planner may emit two input lookups plus the calculation, while each
    # normalizes to the same complete two-period requirement. Execute that
    # accepted requirement once; repeated planner wording is not extra data.
    unique = []
    seen = set()
    for item in output:
        req = item.requirements
        if item.kind in _FINANCIAL_KINDS and req and req.metric_keys and not req.unresolved:
            key = (item.kind, item.entities, req, item.evidence_requirement, item.action_types, item.fetch_all, item.relation_predicates)
            if key in seen:
                continue
            seen.add(key)
        unique.append(item)
    return tuple(unique)
