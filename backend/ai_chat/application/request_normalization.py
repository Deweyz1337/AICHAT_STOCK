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
from typing import Iterable

from ai_chat.application.answer_validation import (
    EXPLANATION_METRIC_FACET_ID,
    EXPLANATION_METRIC_UNRESOLVED_REASON,
    MARGIN_LENDING_INCOME_MEASURE_REASON, _METRICS_BY_KEY, _contains_phrase,
    _fold, _has_margin_lending_income_request, _requested_explanation_metric,
    compile_answer_obligation,
)
from ai_chat.domain.contracts import AnswerRequirements, Obligation, RequiredFacet, TurnRequest
from ai_chat.domain.intent import observation_text, reporting_scopes, source_knowledge_cutoff
from ai_chat.application.qualitative_documents import EXPLANATION_CONCEPT_ID, QUALITATIVE_INTENTS
from ai_chat.application.financial_document_discovery import (
    DEPOSIT_AT_BANK_UNSUPPORTED_REASON,
    DEPOSIT_REQUEST_ASSET_AT_BANK,
    classify_deposit_request,
)
from ai_chat.application.business_semantics import BUSINESS_CONCEPT_POLICIES
from ai_chat.application.operation_contract import ALLOWED_OPERATIONS, FINANCIAL_OPERATIONS, canonical_operation
from ai_chat.application.output_requirements import attach_output_requirements
from ai_chat.application.source_comparison import source_comparison_requested
from ai_chat.application.relationship_roles import is_role_lookup_query


_FINANCIAL_KINDS = {"structured_fact", "document_fact", "comparison"}
_OPERATIONS = FINANCIAL_OPERATIONS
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
    | {
        "loan_industry_breakdown",
        "borrower_companies",
        "lender_debt_ranking",
        "collateral_assets",
    }
)
_FINANCIAL_DOCUMENT_TOPIC_IDS = frozenset({
    "loan_industry_breakdown", "borrower_companies",
    "lender_debt_ranking", "collateral_assets",
})
_QUALITATIVE_BY_ID = {item.concept_id: item for item in QUALITATIVE_INTENTS}
_RELATION_CONCEPTS = {
    'HAS_SUBSIDIARY': 'subsidiaries', 'HAS_ASSOCIATE': 'associates',
    'HAS_BOARD_MEMBER': 'board_of_directors', 'HAS_EXECUTIVE': 'executive_management',
    # The G2 test profile gates generation of this predicate in the compiler.
    # Mapping it here lets a singleton QT05 obligation keep its own concept
    # instead of inheriting executive_management from a mixed user sentence.
    'HAS_CHIEF_ACCOUNTANT': 'chief_accountants',
}
_CAUSAL_CUES = (
    'chu yeu do', 'nguyen nhan tang', 'nguyen nhan giam',
    'nguyen nhan', 'vi sao', 'why did', 'why',
)
_EXPLANATION_REQUEST_CUES = (
    "giai trinh", "issuer performance explanation",
    "company published explanation",
)


def _has_explanation_request_cue(value: object) -> bool:
    folded = _fold(value)
    return any(_contains_phrase(folded, cue) for cue in _EXPLANATION_REQUEST_CUES)


def _isolate_obligations(request, obligations, text):
    """Resolve domain/split independent lists; shared temporal constraints stay shared."""
    from ai_chat.application.education import resolve_education, looks_like_education_request
    education = resolve_education(text, request.locale)
    folded = _fold(text)
    explicit_entities = any(re.search(rf'(?<!\w){re.escape(entity)}(?!\w)', text, re.I)
        for item in obligations for entity in item.entities
        if entity.casefold() not in education.topic_ids)
    numeric = bool(_explicit_periods(text) or explicit_entities or re.search(
        r'\b(bao nhieu|chenh|gia tri|how much|how many|value|cua ma)\b', folded))
    if (education.topic_ids and looks_like_education_request(text) and not numeric
            and all(item.kind in {'education', 'comparison', 'structured_fact'} for item in obligations)):
        # Concept comparisons need no inherited issuer. One registry request
        # covers both definitions and their comparison without duplicate work.
        return (Obligation(obligations[0].obligation_id, 'education', operation='comparison' if education.comparison else 'define',
            query_text=text),)
    isolated = []
    for item in obligations:
        if (_fold(item.period or '') in {'latest', 'current', 'moi nhat', 'hien tai'}
                and not _has_latest_cue(folded)):
            # A model default is not an explicit demand for publication freshness.
            # An undated query may use the adapter's dated corpus observation.
            item = replace(item, period=None)
        # Recorded planners sometimes put list targets in action_types. Repair
        # only registered targets independently confirmed in the user's text.
        action_targets = tuple(dict.fromkeys(c for c in item.action_types
            if c in {'subsidiaries', 'associates'}
            and any(_contains_phrase(folded, _fold(alias)) for alias in _QUALITATIVE_BY_ID[c].aliases)))
        if (item.kind == 'document_fact' and item.concept_id is None and action_targets
                and item.operation in {'list', 'lookup', 'complete_set'}):
            for concept in action_targets:
                isolated.append(replace(item, obligation_id=f'{item.obligation_id}:{concept}',
                    concept_id=concept, action_types=()))
            remaining_actions = set(item.action_types) - set(action_targets)
            contribution_in_text = ('dong gop' in folded or 'contribution' in folded) and any(
                cue in folded for cue in ('ket qua kinh doanh', 'loi nhuan', 'business results', 'earnings', 'profit'))
            if contribution_in_text:
                remaining_actions.discard('contribution_analysis')  # Preserved by the residual obligation below.
            if remaining_actions:
                isolated.append(item)
            continue
        concepts = tuple(dict.fromkeys(_RELATION_CONCEPTS[p] for p in item.relation_predicates if p in _RELATION_CONCEPTS))
        if item.kind == 'relationship' and len(concepts) > 1 and item.operation in {'list', 'lookup', 'coordinate', 'complete_set'}:
            for concept in concepts:
                isolated.append(replace(item, obligation_id=f'{item.obligation_id}:{concept}', concept_id=concept,
                    relation_predicates=tuple(p for p in item.relation_predicates if _RELATION_CONCEPTS.get(p) == concept)))
        else:
            isolated.append(item)
    return tuple(isolated)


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


def _has_latest_cue(folded: str) -> bool:
    # "Current assets/ratio" is a metric name, not an observation date.
    # Remove registered names before interpreting a remaining current cue.
    temporal_text = folded
    aliases = sorted({_fold(alias) for spec in _METRICS_BY_KEY.values()
                      for alias in (spec.label, *spec.aliases)
                      if "current" in _fold(alias).split()}, key=len, reverse=True)
    for alias in aliases:
        temporal_text = re.sub(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", " ", temporal_text)
    # Include natural Vietnamese progressive/current forms used for source
    # observations.  Metric aliases were removed above, so ``tài sản hiện
    # hành`` and ``current ratio`` remain metric wording rather than a latest
    # publication request.
    return any(_contains_phrase(temporal_text, cue) for cue in (
        "moi nhat", "hien tai", "hien co", "hien dang", "dang co",
        "dang duoc", "dang vay", "dang cho vay", "dang nam giu",
        "dang the chap", "latest", "current",
    ))


def _financial_document_topics(text: str) -> tuple[str, ...]:
    """Return every closed document topic in a request."""
    try:
        from ai_chat.application.financial_document_discovery import (
            classify_financial_document_topics,
        )
        raw_topics = classify_financial_document_topics(str(text or ""))
    except (ImportError, AttributeError, TypeError, ValueError):
        try:
            from ai_chat.application.financial_document_discovery import (
                classify_financial_document_request,
            )
            raw_topics = (classify_financial_document_request(str(text or "")),)
        except (ImportError, AttributeError, TypeError, ValueError):
            return ()
    if raw_topics is None or isinstance(raw_topics, (str, bytes)):
        raw_topics = (raw_topics,)
    values: list[str] = []
    for topic in raw_topics:
        value = getattr(topic, "value", topic)
        value = str(value or "").strip().casefold()
        if value in _FINANCIAL_DOCUMENT_TOPIC_IDS and value not in values:
            values.append(value)
    return tuple(values)


def _financial_document_topic(text: str) -> str | None:
    """Return one topic only; mixed clauses must stay independently typed."""

    topics = _financial_document_topics(text)
    return topics[0] if len(topics) == 1 else None


def _financial_document_operation(topic: str | None) -> str:
    if not topic:
        return "coordinate"
    try:
        from ai_chat.application.financial_document_discovery import topic_spec
        spec = topic_spec(topic)
        if spec is not None:
            return str(spec.operation)
    except (ImportError, AttributeError, TypeError, ValueError):
        pass
    return {
        "loan_industry_breakdown": "breakdown",
        "borrower_companies": "list",
        "lender_debt_ranking": "ranking",
        "collateral_assets": "list",
    }.get(topic, "coordinate")


_DEPOSIT_LIABILITY_METRICS = frozenset({
    "customer_deposits",
    "change_customer_deposits",
})
_DEPOSIT_OWNERSHIP_CONCEPTS = frozenset({
    "subsidiaries",
    "associates",
    "ownership_shareholders",
    "shareholders",
})
def _deposit_request_has_explicit_concept(text: str, concept: str) -> bool:
    intent = _QUALITATIVE_BY_ID.get(concept)
    if intent is None:
        return False
    folded = _fold(text)
    return any(_contains_phrase(folded, _fold(alias)) for alias in intent.aliases)


def _deposit_obligation_concepts(item: Obligation) -> set[str]:
    requirements = item.requirements
    return {
        str(value).casefold()
        for value in (
            item.concept_id,
            *(requirements.required_concepts if requirements else ()),
            requirements.qualitative_concept if requirements else None,
        )
        if value
    }


def _deposit_obligation_is_explicitly_supported(
    item: Obligation,
    text: str,
    document_topics: tuple[str, ...],
) -> bool:
    """Keep a separately requested goal while replacing a deposit surrogate.

    The provider may return one broad node for a mixed request.  This helper
    only keeps a node whose identity is also visible in the user's wording;
    a plan-only associates/cash/deposit node therefore cannot survive as an
    accidental answer to the bank-deposit clause.
    """

    concepts = _deposit_obligation_concepts(item)
    if concepts & _DEPOSIT_LIABILITY_METRICS:
        # ``deposits`` is a broad metric alias.  It must not authorize the
        # customer-liability metric for an issuer asset-at-bank question.
        return False
    if concepts & _DEPOSIT_OWNERSHIP_CONCEPTS:
        return any(
            _deposit_request_has_explicit_concept(text, concept)
            for concept in concepts & _DEPOSIT_OWNERSHIP_CONCEPTS
        )
    if any(concept in document_topics for concept in concepts):
        return True
    for metric in concepts & set(_METRICS_BY_KEY):
        spec = _METRICS_BY_KEY[metric]
        folded = _fold(text)
        if any(
            _contains_phrase(folded, _fold(alias))
            for alias in (spec.label, *spec.aliases)
        ):
            return True
    predicate_concepts = {
        _RELATION_CONCEPTS[predicate]
        for predicate in item.relation_predicates
        if predicate in _RELATION_CONCEPTS
    }
    return any(
        _deposit_request_has_explicit_concept(text, concept)
        for concept in predicate_concepts
        if concept not in _DEPOSIT_OWNERSHIP_CONCEPTS
    )


def _deposit_limitation_obligation(
    obligations: tuple[Obligation, ...],
    text: str,
    *,
    obligation_id: str,
) -> Obligation:
    entities = tuple(dict.fromkeys(
        entity
        for item in obligations
        for entity in item.entities
        if str(entity).strip()
    ))
    period = next((item.period for item in obligations if item.period), None)
    return Obligation(
        obligation_id,
        "document_fact",
        entities,
        concept_id=None,
        period=period,
        operation="lookup",
        evidence_requirement="document",
        query_text=text,
        requirements=AnswerRequirements(
            # Keep the blocked goal applicable so the route/authority ledger
            # retains only the deposit-specific reason instead of adding the
            # generic ``financial_requirement_unresolved`` umbrella.
            required_concepts=(DEPOSIT_REQUEST_ASSET_AT_BANK,),
            unresolved=(DEPOSIT_AT_BANK_UNSUPPORTED_REASON,),
        ),
    )


def _guard_deposit_obligations(
    text: str,
    obligations: tuple[Obligation, ...],
    document_topics: tuple[str, ...],
) -> tuple[Obligation, ...]:
    """Stop unsupported issuer-deposit relations before route execution."""

    if any(
        item.requirements
        and DEPOSIT_AT_BANK_UNSUPPORTED_REASON in item.requirements.unresolved
        for item in obligations
    ):
        return obligations

    retained = tuple(
        item
        for item in obligations
        if _deposit_obligation_is_explicitly_supported(item, text, document_topics)
    )
    # Preserve an explicit associates/borrower/etc. goal in a mixed turn, but
    # always add a distinct unresolved deposit goal.  If no independent goal
    # is visible, replace the whole provider plan so an associates, cash, or
    # customer-deposits surrogate cannot reach retrieval.
    if retained:
        base_id = next(
            (item.obligation_id for item in obligations if item not in retained),
            "deposit",
        )
        return (*retained, _deposit_limitation_obligation(
            obligations, text, obligation_id=f"{base_id}:deposit_at_bank",
        ))
    base_id = obligations[0].obligation_id if obligations else "deposit"
    return (_deposit_limitation_obligation(
        obligations, text, obligation_id=base_id,
    ),)


def _topic_applies_to_item(item: Obligation, topic_id: str | None) -> bool:
    if not topic_id:
        return False
    # Keep typed qualitative/explanation requests separate when a broad
    # sentence happens to mention a company or an asset.
    if item.concept_id in _QUALITATIVE_BY_ID or item.concept_id == EXPLANATION_CONCEPT_ID:
        return False
    concept = str(item.concept_id or "").casefold()
    if concept in _FINANCIAL_DOCUMENT_TOPIC_IDS:
        return concept == topic_id
    # A document route may be generic or use a broad loan alias. Preserve an
    # explicitly typed receivable/cash/relationship goal even when another
    # clause happens to mention collateral or borrowing.
    if item.kind == "document_fact":
        return not concept or concept in {
            "loans", "customer_loans", "customer_loan", "debt", "borrowings",
        }
    if item.kind not in {"structured_fact", "comparison"}:
        return False
    return not concept or concept in {
        "loans", "customer_loans", "customer_loan", "debt", "borrowings",
    }


def _split_document_topic_obligations(
    obligations: tuple[Obligation, ...],
    topics: tuple[str, ...],
) -> tuple[Obligation, ...]:
    """Give each mixed document clause its own typed source goal.

    A planner may emit one generic document node for a sentence containing
    multiple independent topics.  Splitting that node here prevents the
    first lexical match from silently becoming the identity for every part.
    Already typed nodes and unrelated numeric metrics are preserved.
    """

    if len(topics) <= 1:
        return obligations
    result: list[Obligation] = []
    for item in obligations:
        concept = str(item.concept_id or "").casefold()
        should_split = (
            item.kind == "document_fact"
            and (
                not concept
                or concept in {
                    "loans", "customer_loans", "customer_loan", "debt", "borrowings",
                }
            )
        ) or (
            item.kind in {"structured_fact", "comparison"}
            and not concept
        )
        if not should_split:
            result.append(item)
            continue
        for index, topic in enumerate(topics, 1):
            result.append(replace(
                item,
                obligation_id=f"{item.obligation_id}:{topic or index}",
                kind="document_fact",
                concept_id=topic,
                operation=_financial_document_operation(topic),
                evidence_requirement="document",
            ))
    return tuple(result)


def _assigned_metrics(obligation: Obligation, compiled: AnswerRequirements, *, single: bool, text: str) -> tuple[str, ...]:
    if obligation.kind not in _FINANCIAL_KINDS:
        return ()
    concept = str(obligation.concept_id or "")
    if concept == EXPLANATION_CONCEPT_ID or (
        obligation.requirements
        and obligation.requirements.qualitative_concept == EXPLANATION_CONCEPT_ID
    ):
        # An issuer explanation is a document claim whose metric is carried
        # by a facet. Letting the statement metric enter ``metric_keys`` would
        # route the obligation through R1 and make the R2 qualitative path
        # unreachable.
        return ()
    governed = tuple(metric for metric in _CONCEPT_METRICS.get(concept, (concept,)) if metric in _METRICS_BY_KEY)
    if single:
        # A validated semantic planner can recognize wording outside the
        # deterministic parser's aliases. The registry, not that parser's
        # recall, defines which metric ids can cross this boundary.
        assigned = compiled.metric_keys or governed
        education_only = _education_only_metrics(text, assigned)
        if concept in education_only and len(assigned) > 1:
            assigned = tuple(metric for metric in assigned if metric != concept)
        return assigned
    candidates = set(_CONCEPT_METRICS.get(concept, (concept,)))
    if obligation.requirements:
        candidates.update(obligation.requirements.metric_keys)
    scoped = _fold(obligation.query_text)
    if scoped and scoped != _fold(text):
        for metric in compiled.metric_keys:
            spec = _METRICS_BY_KEY.get(metric)
            if spec and any(_contains_phrase(scoped, alias) for alias in (spec.label, *spec.aliases)):
                candidates.add(metric)
    assigned = tuple(metric for metric in compiled.metric_keys if metric in candidates) if compiled.metric_keys else governed
    education_only = _education_only_metrics(text, assigned)
    if concept in education_only and len(assigned) > 1:
        assigned = tuple(metric for metric in assigned if metric != concept)
    return assigned


def _is_residual_analysis(item: Obligation) -> bool:
    if item.obligation_id == 'unassigned-latest' and item.requirements and item.requirements.unresolved == ('latest_period_unverified',):
        return True
    return bool(item.obligation_id == 'unexecuted-analysis' and item.requirements
        and set(item.requirements.unresolved) & {
        'entity_contribution_analysis_unsupported', 'cross_metric_growth_analysis_unsupported', 'causal_analysis_unsupported'})


def _has_explicit_relation_list_goal(folded: str) -> bool:
    """Recognize an independently requested roster deliverable once."""
    return any(term in folded for term in (
        'danh sach', 'liet ke', 'gom nhung ai', 'list ', 'which subsidiaries',
        'which associates', 'what subsidiaries', 'what associates',
    ))


_ROSTER_QUALITATIVE_CONCEPTS = frozenset({
    'board_of_directors', 'executive_management', 'supervisory_board',
    'subsidiaries', 'associates', 'ownership_shareholders',
})


_CONTRIBUTION_CUES = (
    'dong gop', 'contribution', 'contribute',
    'tao ra phan lon loi nhuan', 'phan lon loi nhuan',
)


def _has_implicit_relation_list_goal(folded: str, concept: str | None) -> bool:
    """Recognize a roster-shaped question when a planner emits a lookup.

    The question's typed qualitative concept is the authority for this small
    repair.  Operation labels from a planner or source adapter are deliberately
    ignored, since the same user request can arrive as ``coordinate``,
    ``lookup``, or ``list``.  Contribution wording remains an analysis
    purpose; a related roster in that case is source support unless the user
    explicitly asks to list it.
    """
    if concept not in _ROSTER_QUALITATIVE_CONCEPTS:
        return False
    # A named executive role is a single-position lookup, not a request for
    # the complete executive roster. Explicit list language is handled
    # separately by _has_explicit_relation_list_goal.
    if concept == "executive_management" and is_role_lookup_query(folded):
        return False
    if any(cue in folded for cue in (
        'khi nao', 'when', 'vi sao', 'tai sao', 'why', 'the nao', 'how',
        'thay doi', 'bien dong', 'nguyen nhan', 'chu yeu',
    )):
        return False
    if any(cue in folded for cue in _CONTRIBUTION_CUES) and not _has_explicit_relation_list_goal(folded):
        return False
    return bool(re.search(r'(?<![a-z0-9])(?:ai|nao|nhung|who|which|what)(?![a-z0-9])', folded))


def _has_explicit_amount_goal(folded: str) -> bool:
    """Recognize a scalar deliverable stated alongside a change request.

    ``tăng bao nhiêu phần trăm`` asks for a derived result only.  Wording such
    as ``là bao nhiêu và tăng ...`` adds an independently requested source
    amount, which must retain a direct obligation when the calculation is
    incomplete.
    """
    explicit_scalar = bool(
        re.search(r"\b(?:la|what|how much)\s+(?:bao nhieu|is|was|much)\b", folded)
        or any(term in folded for term in (
            "gia tri", "so tien", "amount of", "value of",
        ))
    )
    if explicit_scalar:
        return True
    # A bare ``bao nhieu`` in a change clause asks for the derived result,
    # not a second amount lookup.
    return bool(re.search(r"\bbao nhieu\b", folded) and not _has_explicit_calculation_goal(folded))


def _has_explicit_calculation_goal(folded: str) -> bool:
    """Recognize a requested change result, including ``tăng bao nhiêu``."""
    return bool(
        re.search(r"\b(?:tang|giam|thay doi|bien dong)\s+bao nhieu\b", folded)
        or re.search(r"\bhow much\b.{0,48}\b(?:grow|grew|increase|decrease|change)\b", folded)
        or any(term in folded for term in (
            "phan tram thay doi", "ty le tang truong", "percentage change",
        ))
    )


_EDUCATION_CLAUSE_CUES = (
    "la gi", "dinh nghia", "khai niem", "giai thich", "what is",
    "definition", "explain", "interpret", "y nghia",
)
_NUMERIC_CLAUSE_CUES = (
    "bao nhieu", "gia tri", "so lieu", "tinh", "tang", "giam",
    "thay doi", "bien dong", "value", "how much", "calculate",
)
_METRIC_CLAUSE_BREAK = re.compile(
    r"(?<=[.!?;])\s+|[,;]|\b(?:dong thoi|simultaneously|at the same time)\b",
    re.IGNORECASE,
)


def _metric_clauses(text: str) -> tuple[str, ...]:
    return tuple(
        clause.strip()
        for clause in _METRIC_CLAUSE_BREAK.split(str(text or ""))
        if clause.strip()
    )


def _metric_aliases(metric: str) -> tuple[str, ...]:
    spec = _METRICS_BY_KEY.get(metric)
    if spec is None:
        return (metric.replace("_", " "),)
    return tuple(dict.fromkeys((metric, spec.label, *spec.aliases)))


def _education_only_metrics(text: str, metrics: Iterable[str]) -> frozenset[str]:
    """Return metrics named only by a conceptual/definition clause.

    A fallback planner can copy an education metric into a generic numeric
    document node.  That copied key is removable only when the original
    request gives no numeric clause for the same metric.  Thus ``ROE là gì``
    beside a net-revenue calculation is isolated, while ``ROE ... bao nhiêu``
    remains a genuine numeric goal.
    """
    output: set[str] = set()
    clauses = _metric_clauses(text)
    for metric in dict.fromkeys(str(value) for value in metrics if str(value).strip()):
        mentions = tuple(
            clause for clause in clauses
            if any(_contains_phrase(_fold(clause), _fold(alias)) for alias in _metric_aliases(metric))
        )
        if not mentions:
            continue
        conceptual = any(
            any(_contains_phrase(_fold(clause), cue) for cue in _EDUCATION_CLAUSE_CUES)
            for clause in mentions
        )
        numeric = any(
            any(_contains_phrase(_fold(clause), cue) for cue in _NUMERIC_CLAUSE_CUES)
            or bool(re.search(r"\b20\d{2}\b", _fold(clause)))
            for clause in mentions
        )
        if conceptual and not numeric:
            output.add(metric)
    return frozenset(output)


def _explicit_calculation_operation(folded: str, requested: str = "lookup") -> str:
    if requested in {"difference", "percentage_change", "period_comparison", "comparison", "ratio", "aggregation"}:
        return requested
    if not _has_explicit_calculation_goal(folded):
        return requested
    return (
        "percentage_change"
        if any(term in folded for term in ("phan tram", "ty le", "percentage", "growth"))
        else "difference"
    )


_PERCENTAGE_CLAUSE_CUES = (
    "phan tram thay doi", "ty le tang truong", "tang truong",
    "thay doi bao nhieu phan tram", "tang bao nhieu phan tram", "percentage change",
    "change by percent", "growth",
)
_OPERATION_CLAUSE_BREAK = re.compile(
    r"(?<=[.!?;])\s+|[,;]|\b(?:dong thoi|dong thoi la|simultaneously|at the same time)\b",
    re.IGNORECASE,
)


def _operation_clauses(text: str) -> tuple[str, ...]:
    return tuple(
        clause.strip()
        for clause in _OPERATION_CLAUSE_BREAK.split(str(text or ""))
        if clause.strip()
    )


def _metric_aliases(metric: str) -> tuple[str, ...]:
    spec = _METRICS_BY_KEY.get(metric)
    if spec is None:
        return (metric.replace("_", " "),)
    return tuple(dict.fromkeys((metric, spec.label, *spec.aliases)))


def _clause_mentions_metric(clause: str, metric: str, entities: tuple[str, ...]) -> bool:
    # The operation owner is identified by its metric clause.  Ticker scope
    # is handled by the output-component matcher; a following clause often
    # omits the ticker after it has already been introduced.
    return any(
        _contains_phrase(_fold(clause), _fold(alias))
        for alias in _metric_aliases(metric)
        if str(alias).strip()
    )


def _operation_from_metric_clause(clause: str) -> str | None:
    folded = _fold(clause)
    if any(_contains_phrase(folded, cue) for cue in _PERCENTAGE_CLAUSE_CUES):
        return "percentage_change"
    return None


def _operation_for_metric_clause(
    text: str,
    item: Obligation,
    metrics: tuple[str, ...],
    current: str,
) -> str:
    """Apply an operation cue only to the metric clause that names a goal.

    The semantic planner can use one operation for a whole multi-goal turn.
    A finite clause check lets ``tăng trưởng doanh thu`` and ``chênh lệch
    lợi nhuận gộp`` retain their distinct operations without re-parsing the
    prompt globally or inventing a new planning graph.
    """
    # This repair addresses the observed planner shape where a growth goal is
    # labelled ``period_comparison``. Existing explicit lookup, amount,
    # ranking, and difference operations remain authoritative; changing them
    # from broad text cues would break normalization idempotence.
    if current != "period_comparison":
        return current
    if not metrics:
        return current
    clauses = _operation_clauses(text)
    matches: list[str] = []
    for clause in clauses:
        if not any(_clause_mentions_metric(clause, metric, item.entities) for metric in metrics):
            continue
        operation = _operation_from_metric_clause(clause)
        if operation:
            matches.append(operation)
    if len(set(matches)) == 1 and matches[0] == "percentage_change":
        return matches[0]
    # A goal carrying several metrics is intentionally ambiguous when the
    # request gives different operations in different clauses.  Preserve the
    # planner's operation and let source/authority report that ambiguity.
    return current


def _explicit_amount_period(text: str, requested_periods: tuple[date, ...]) -> date | None:
    """Return the observation period attached to a scalar amount clause.

    A calculation requirement often contains both the result period and its
    comparison period.  Selecting the latest requested period therefore
    changes the meaning of a separately requested amount.  The amount clause
    is allowed to select a period only when a nearby year/date identifies one
    unambiguously; otherwise the caller keeps the direct obligation
    unresolved rather than guessing.
    """
    periods = tuple(dict.fromkeys(period for period in requested_periods if isinstance(period, date)))
    if not periods:
        return None
    folded = _fold(observation_text(text))
    amount_cue = re.compile(
        r"\b(?:la\s+bao\s+nhieu|gia\s+tri|so\s+tien|amount\s+of|value\s+of|"
        r"what\s+is|what\s+was|how\s+much)\b"
    )
    # Look on either side of the cue, but stop at a clause connector. This
    # covers Vietnamese "nam 2024 la bao nhieu" and English
    # "what is ... for 2024" without borrowing the comparison year from a
    # later "and ... compared with 2024" clause.
    period_token = re.compile(
        r"\b(?:nam|year)\s+(20\d{2})\b|(?<!\d)(20\d{2})-(?:\d{2})-(?:\d{2})(?!\d)"
    )
    clause_break = re.compile(
        r"\b(?:va|and|nhung|but|so\s+voi|compared\s+with|versus)\b|[,;?]"
    )
    saw_period_reference = False
    for cue in amount_cue.finditer(folded):
        prefix = folded[max(0, cue.start() - 96):cue.start()]
        prefix = clause_break.split(prefix)[-1]
        tokens = tuple(period_token.finditer(prefix))
        # If the period follows the amount cue (common in English), only use
        # the text before the next clause connector.
        if not tokens:
            suffix = folded[cue.end():cue.end() + 96]
            suffix = clause_break.split(suffix, maxsplit=1)[0]
            tokens = tuple(period_token.finditer(suffix))
        if not tokens:
            continue
        saw_period_reference = True
        nearest = tokens[-1]
        year_text = nearest.group(1) or nearest.group(2)
        matching = tuple(period for period in periods if period.year == int(year_text))
        if len(matching) == 1:
            return matching[0]
    if len(periods) == 1 and not saw_period_reference:
        return periods[0]
    return None


def _is_explanation_obligation(
    item: Obligation,
    compiled: AnswerRequirements,
) -> bool:
    if item.concept_id == EXPLANATION_CONCEPT_ID:
        return compiled.qualitative_concept == EXPLANATION_CONCEPT_ID
    if item.requirements and item.requirements.qualitative_concept == EXPLANATION_CONCEPT_ID:
        return compiled.qualitative_concept == EXPLANATION_CONCEPT_ID
    # A provider can emit a generic document/research step for a closed
    # explanation intent. The deterministic intent resolver supplies the
    # missing concept; structured numeric steps remain separate.
    return bool(
        compiled.qualitative_concept == EXPLANATION_CONCEPT_ID
        and item.kind in {"document_fact", "research"}
        and item.concept_id is None
    )


def _prepare_explanation_obligations(
    request: TurnRequest,
    text: str,
    obligations: tuple[Obligation, ...],
    compiled: AnswerRequirements,
) -> tuple[tuple[Obligation, ...], str | None, bool]:
    """Give the closed issuer-explanation intent its own R2 obligation.

    This is a small planner-recall repair. It preserves an existing numeric
    obligation and creates one only when a provider omitted it; the source
    explanation itself is always a document obligation with a metric facet.
    """
    folded = _fold(text)
    intent_requested = compiled.qualitative_concept == EXPLANATION_CONCEPT_ID
    metric = _requested_explanation_metric(text)
    cue_requested = bool(metric and _has_explanation_request_cue(text))
    typed_requested = any(
        item.concept_id == EXPLANATION_CONCEPT_ID
        or item.requirements and item.requirements.qualitative_concept == EXPLANATION_CONCEPT_ID
        for item in obligations
    ) and (intent_requested or cue_requested)
    # A statement metric by itself is an ordinary R1 lookup. An explicit
    # explanation cue is required before the metric can enter the R2 path.
    if not (intent_requested or typed_requested or cue_requested):
        # A planner can hallucinate a typed explanation step for an ordinary
        # metric lookup. Do not let that provider label create an unrequested
        # document obligation. If it was the only step, retain the ordinary
        # metric lookup through the deterministic contract instead.
        filtered = tuple(
            item for item in obligations
            if not (
                item.concept_id == EXPLANATION_CONCEPT_ID
                or item.requirements
                and item.requirements.qualitative_concept == EXPLANATION_CONCEPT_ID
            )
        )
        if filtered:
            return filtered, None, False
        if compiled.metric_keys:
            context = request.context if isinstance(request.context, dict) else {}
            entities = tuple(dict.fromkeys(
                str(entity).upper()
                for entity in (
                    *(context.get("requested_tickers") or ()),
                    request.ticker or "",
                )
                if str(entity).strip()
            ))
            concept = compiled.metric_keys[0] if len(compiled.metric_keys) == 1 else None
            return (
                Obligation(
                    "deterministic-metric",
                    "structured_fact",
                    entities,
                    concept_id=concept,
                    operation=compiled.operation,
                    evidence_requirement="structured",
                    query_text=text,
                ),
            ), None, False
        return filtered, None, False

    entities = tuple(dict.fromkeys(
        entity
        for item in obligations
        for entity in item.entities
    ))
    if not entities:
        context = request.context if isinstance(request.context, dict) else {}
        entities = tuple(dict.fromkeys(
            str(entity).upper()
            for entity in (
                *(context.get("requested_tickers") or ()),
                request.ticker or "",
            )
            if str(entity).strip()
        ))

    transformed: list[Obligation] = []
    explanation_seen = False
    for item in obligations:
        if _is_explanation_obligation(item, compiled) and not explanation_seen:
            explanation_seen = True
            transformed.append(replace(
                item,
                kind="document_fact",
                entities=item.entities or entities,
                concept_id=EXPLANATION_CONCEPT_ID,
                operation="lookup",
                evidence_requirement="document",
                action_types=(),
                query_text=item.query_text or text,
            ))
        else:
            transformed.append(item)

    # If the provider emitted only a numeric/research step, retain its
    # request and add the source-scoped explanation step beside it.
    if not explanation_seen:
        transformed.append(Obligation(
            "explanation-source",
            "document_fact",
            entities,
            concept_id=EXPLANATION_CONCEPT_ID,
            operation="lookup",
            evidence_requirement="document",
            query_text=text,
        ))

    numeric_items = [
        item for item in transformed
        if item.kind in _FINANCIAL_KINDS
        and not _is_explanation_obligation(item, compiled)
        and not _is_residual_analysis(item)
    ]
    change_goal = _has_explicit_calculation_goal(folded)
    scalar_goal = _has_explicit_amount_goal(folded)
    numeric_operation = _explicit_calculation_operation(folded, compiled.operation)
    numeric_goal = bool(
        metric
        and compiled.metric_keys
        and (
            numeric_operation in {
                "difference", "percentage_change", "period_comparison",
                "comparison", "ratio", "aggregation",
            }
            or scalar_goal
        )
    )
    if numeric_goal and not numeric_items:
        concept = metric if metric in _METRICS_BY_KEY else (
            compiled.metric_keys[0] if compiled.metric_keys else metric
        )
        numeric_kind = "comparison" if compiled.operation == "comparison" else "structured_fact"
        transformed.insert(0, Obligation(
            "explanation-numeric",
            numeric_kind,
            entities,
            concept_id=concept,
            operation=numeric_operation,
            evidence_requirement="structured",
            query_text=text,
        ))
    return tuple(transformed), metric, True


def normalize_obligations(request: TurnRequest, obligations: tuple[Obligation, ...]) -> tuple[Obligation, ...]:
    context = request.context if isinstance(request.context, dict) else {}
    text = str(context.get("resolved_query_text") or request.text)
    obligations = _isolate_obligations(request, obligations, text)
    document_topics = _financial_document_topics(text)
    deposit_request = classify_deposit_request(text)
    if deposit_request == DEPOSIT_REQUEST_ASSET_AT_BANK:
        obligations = _guard_deposit_obligations(text, obligations, document_topics)
    obligations = _split_document_topic_obligations(obligations, document_topics)
    compiled = compile_answer_obligation(replace(request, text=text))
    if deposit_request == DEPOSIT_REQUEST_ASSET_AT_BANK:
        # ``deposits`` is a broad alias for the customer-deposits liability
        # metric.  Do not let that alias become a numeric requirement on an
        # issuer's bank-location question, including in a mixed turn.
        compiled = replace(
            compiled,
            metric_keys=tuple(
                metric for metric in compiled.metric_keys
                if metric not in _DEPOSIT_LIABILITY_METRICS
            ),
        )
    obligations, explanation_metric, explanation_requested = _prepare_explanation_obligations(
        request, text, obligations, compiled,
    )
    if any(f.facet_id.startswith('debt_group_') for f in compiled.facets):
        obligations = tuple(replace(i, kind='document_fact', concept_id=None)
            if i.kind in _FINANCIAL_KINDS and i.concept_id in {'npl_ratio', 'customer_loans'} else i for i in obligations)
    numeric_items = [item for item in obligations if item.kind in _FINANCIAL_KINDS and not _is_residual_analysis(item)]
    if numeric_items and all(item.concept_id in _METRICS_BY_KEY for item in numeric_items):
        education_only = {item.concept_id for item in obligations if item.kind == 'education'} - {item.concept_id for item in numeric_items}
        compiled = replace(compiled, metric_keys=tuple(key for key in compiled.metric_keys if key not in education_only))
    folded = _fold(text)
    folded = re.sub(r"\b(quy|quarter)\s+(iv|iii|ii|i)\b", lambda match: f"{match.group(1)} {dict(i=1, ii=2, iii=3, iv=4)[match.group(2)]}", folded)
    periods = _explicit_periods(text)
    scopes = reporting_scopes(text)
    financial = tuple(item for item in obligations if item.kind in _FINANCIAL_KINDS and not _is_residual_analysis(item))
    facet_owners = {}
    for item in financial:
        facet_id = _CONCEPT_FACETS.get(item.concept_id)
        if facet_id:
            facet_owners.setdefault(facet_id, item.obligation_id)
    assigned: set[str] = set()
    output: list[Obligation] = []
    document_topic = document_topics[0] if len(document_topics) == 1 else None
    for item in obligations:
        if _is_residual_analysis(item):
            # This is a residual gap produced below, not another source lookup.
            output.append(item)
            continue
        if item.kind == "education":
            # Keep education as an independent goal.  Its output component
            # is attached below so a mixed numeric + education request cannot
            # become full merely because the numeric goal passed.
            output.append(replace(item, requirements=None))
            continue
        item_topic = (
            str(item.concept_id).casefold()
            if str(item.concept_id or "").casefold() in _FINANCIAL_DOCUMENT_TOPIC_IDS
            else document_topic
        )
        topic_item = _topic_applies_to_item(item, item_topic)
        if topic_item:
            # Providers commonly emit a generic ``loans``/null document node
            # for these requests. Rebind it to the finite topic contract so a
            # broad loan balance cannot satisfy a borrower, lender, industry,
            # or collateral question by accident.
            item = replace(
                item,
                kind="document_fact",
                concept_id=item_topic,
                operation=_financial_document_operation(item_topic),
                evidence_requirement="document",
            )
        explanation_item = _is_explanation_obligation(item, compiled)
        guarded_deposit = bool(
            item.requirements
            and DEPOSIT_AT_BANK_UNSUPPORTED_REASON in item.requirements.unresolved
        )
        metrics = () if topic_item or guarded_deposit else _assigned_metrics(
            item, compiled, single=len(financial) == 1, text=text,
        )
        assigned.update(metrics)
        prior = item.requirements or AnswerRequirements()
        if topic_item and prior.metric_keys:
            # The topic owns document fields; a planner's broad customer-loan
            # metric is supporting context and must not become a validator
            # requirement that rejects the typed topic claims.
            prior = replace(prior, metric_keys=())
        # A provider's generic fallback may copy an education-only metric
        # into the numeric requirement (for example ROE next to a revenue
        # calculation).  Narrow that stale copy before conflict checks; a
        # metric that also appears in a numeric clause remains untouched.
        prior_education_only = _education_only_metrics(text, prior.metric_keys)
        if (
            item.concept_id in prior_education_only
            and len(prior.metric_keys) > 1
        ):
            prior = replace(
                prior,
                metric_keys=tuple(
                    metric for metric in prior.metric_keys
                    if metric != item.concept_id
                ),
            )
        if explanation_item:
            # A provider may have copied the statement metric into a generic
            # document requirement. Keep the explanation on R2; its metric is
            # represented by a typed facet below.
            prior = replace(prior, metric_keys=())
        unresolved = list(prior.unresolved)
        if explanation_item and explanation_metric is None:
            unresolved.append(EXPLANATION_METRIC_UNRESOLVED_REASON)
        if item.kind == "relationship" and (
            item.concept_id in {"shareholders", "ownership_shareholders"}
            or "nam giu co phieu" in folded
        ):
            # HAS_ASSOCIATE is an investee relation, not a complete inverse
            # register of corporate shareholders of the requested issuer.
            unresolved.append("shareholder_relation_unsupported")
        if item.kind in _FINANCIAL_KINDS and item.concept_id and item.concept_id not in _GOVERNED_CONCEPTS:
            unresolved.append("unsupported_concept")
        if item.kind in _FINANCIAL_KINDS and _has_margin_lending_income_request(folded):
            # ``margin_lending`` is a point-in-time carrying amount.  Keep an
            # explicit margin-income request unresolved until a source-backed
            # margin-only flow measure exists; a generic revenue or interest
            # row cannot be used as that surrogate.
            unresolved.append(MARGIN_LENDING_INCOME_MEASURE_REASON)
        causal_request = any(cue in folded for cue in _CAUSAL_CUES)
        if (
            item.kind == "research" and causal_request
            and not (explanation_requested and explanation_metric)
        ) or (
            item.kind in _FINANCIAL_KINDS
            and causal_request
            and not (explanation_requested and explanation_metric)
            and not any(cue in folded for cue in ('bao nhieu', 'cho biet so', 'so du'))
        ):
            # Pure attribution cannot be satisfied by incidental input metrics.
            unresolved.append('causal_analysis_unsupported')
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
        if item.kind in _FINANCIAL_KINDS and any(cue in folded for cue in (
            "ung truoc tien ban", "sale proceeds advance", "sales proceeds advance",
        )):
            # This is a separate row in a broker's lending note. A planner's
            # confident margin_lending label cannot authorize that substitution.
            # Until its own operand is governed, fail closed (also for mixed
            # requests, which must not silently omit the advances operand).
            unresolved.append("sale_proceeds_advances_operand_unsupported")
        # Explicit semantic facets own their accepted source requirement.
        # Only unmatched facets fall back to the first financial obligation.
        shared_document_target = bool(financial and compiled.facets and all(i.concept_id is None for i in financial))
        facets = tuple(facet for facet in compiled.facets if financial and
                       (shared_document_target or facet_owners.get(facet.facet_id, financial[0].obligation_id) == item.obligation_id))
        if explanation_item and explanation_metric:
            explanation_facets = tuple(
                facet for facet in compiled.facets
                if facet.facet_id in {
                    EXPLANATION_METRIC_FACET_ID,
                    "issuer_performance_basis",
                }
            )
            facets = tuple(dict.fromkeys((
                *explanation_facets,
                RequiredFacet(EXPLANATION_METRIC_FACET_ID, (explanation_metric,)),
                *facets,
            )))
        elif not explanation_item:
            facets = tuple(
                facet for facet in facets
                if facet.facet_id not in {
                    EXPLANATION_METRIC_FACET_ID,
                    "issuer_performance_basis",
                }
            )
        concepts = compiled.required_concepts if item.kind == "relationship" or not financial else ()
        if topic_item:
            concepts = (item_topic,)
        if explanation_item:
            concepts = (EXPLANATION_CONCEPT_ID,)
        elif topic_item:
            concepts = (item_topic,)
        elif (
            item.kind == "document_fact"
            and compiled.qualitative_concept
            and not metrics
            and not guarded_deposit
        ):
            concepts = compiled.required_concepts
        local_concept = None
        if (
            not topic_item
            and item.kind in {'relationship', 'document_fact'}
            and not metrics
            and not guarded_deposit
        ):
            explicit_relations = {c for c in ('subsidiaries', 'associates')
                if any(_contains_phrase(folded, _fold(alias)) for alias in _QUALITATIVE_BY_ID[c].aliases)}
            predicate_concepts = {_RELATION_CONCEPTS[p] for p in item.relation_predicates if p in _RELATION_CONCEPTS}
            local_concept = item.concept_id if item.concept_id in _QUALITATIVE_BY_ID else (
                next(iter(predicate_concepts)) if len(predicate_concepts) == 1
                and item.concept_id in {None, 'relationship_graph'} else None)
            if (
                local_concept is None
                and item.concept_id in {None, 'relationship_graph'}
                and not (item.kind == 'document_fact' and len(explicit_relations) > 1)
            ):
                # A fallback document/coordinate step may omit its concept
                # even though the closed qualitative registry identified it.
                # Carry that typed intent forward so final authority can apply
                # the same roster contract across planner variants.
                inferred = compiled.qualitative_concept
                if inferred in _QUALITATIVE_BY_ID:
                    local_concept = inferred
            if local_concept:
                if (predicate_concepts and local_concept not in predicate_concepts
                        or local_concept in {'subsidiaries', 'associates'} and explicit_relations and local_concept not in explicit_relations
                        or prior.qualitative_concept and prior.qualitative_concept != local_concept
                        or prior.required_concepts and set(prior.required_concepts) != {local_concept}):
                    unresolved.append('semantic_concept_conflict')
                concepts = (local_concept,)
            elif item.concept_id:
                # An unknown analysis must not inherit an unrelated document concept.
                concepts = ()
            elif len(explicit_relations) > 1 and item.kind == 'document_fact':
                # A generic document step has no authority to choose one of
                # several targets merely because that alias matched first.
                concepts = ()
                unresolved.append('semantic_concept_unassigned')
        accepted_operation = canonical_operation(item.kind, item.operation, compiled.operation)
        op = "lookup" if explanation_item else (
            accepted_operation if accepted_operation in _OPERATIONS and accepted_operation != "lookup" else compiled.operation
        )
        if guarded_deposit:
            # The unsupported request is a typed lookup limitation.  Do not
            # inherit a mixed turn's associates/list operation.
            op = "lookup"
        if not explanation_item and metrics:
            # Preserve a numeric change deliverable even when a provider
            # labels its source step as a plain lookup. The source operands
            # remain under this calculation obligation for execution.
            if item.obligation_id.endswith(":amount") and prior.operation == "lookup":
                # This lookup was created as an independent scalar deliverable
                # beside a calculation. Keep it a lookup when the normalized
                # obligations are normalized again; otherwise a broad
                # comparison cue can reclassify the amount and break
                # normalization idempotence.
                op = "lookup"
            else:
                op = _explicit_calculation_operation(folded, op)
            # A semantic planner may emit one broad operation for a turn with
            # several named metrics.  Rebind only when this goal's own metric
            # clause gives one unambiguous operation (for example growth for
            # net revenue beside a difference for gross profit).
            op = _operation_for_metric_clause(text, item, tuple(metrics), op)
        # A source relation is distinct from a numeric comparison. Only
        # explicit two-source/cross-source wording can create it; reference
        # wording such as "tham khảo" remains an ordinary lookup. A request
        # with multiple explicit periods keeps its numeric-period semantics.
        if (
            not explanation_item
            and metrics
            and source_comparison_requested(text)
            and op in {"lookup", "coordinate", "multi_lookup"}
            and len(periods) <= 1
            and not _has_explicit_calculation_goal(folded)
        ):
            op = "source_arbitration"
        roster_concept = local_concept or (compiled.qualitative_concept if concepts else None)
        implicit_roster = _has_implicit_relation_list_goal(folded, roster_concept)
        explicit_roster = bool(
            roster_concept in _ROSTER_QUALITATIVE_CONCEPTS
            and _has_explicit_relation_list_goal(folded)
        )
        roster_goal = implicit_roster or explicit_roster
        if roster_goal and not guarded_deposit:
            # "which/who/những ... nào" is an independent roster request even
            # when a provider supplied a generic coordinate/lookup operation.
            # A contribution-shaped question is excluded by the helper above;
            # its relation rows remain evidence for the analysis obligation.
            op = "list"
        if metrics and item.kind in _FINANCIAL_KINDS and accepted_operation not in _OPERATIONS | {"lookup", "coordinate"}:
            # Never turn an accepted count/set/history operation over numeric
            # metrics into a point lookup merely because it is unsupported.
            op = item.operation
            unresolved.append("operation_not_supported_for_financial_request")
        if item.operation not in ALLOWED_OPERATIONS | {'sum', 'role_lookup'}:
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
        item_periods = periods if calculation or len(financial) == 1 else local_periods or periods
        if explanation_item:
            # The issuer explanation adapter binds one published narrative to
            # the current report period. A comparison question can still have
            # two numeric operands, but that prior period must not become an
            # extra explanation requirement the one source excerpt cannot
            # discharge.
            item_periods = (
                local_periods
                or periods[:1]
                or tuple(prior.requested_periods[:1])
                or ((prior.requested_period,) if prior.requested_period else ())
            )
        latest = _fold(item.period or "") in {"latest", "current", "moi nhat", "hien tai"}
        latest_in_query = _has_latest_cue(folded)
        explicit_latest = any(_fold(ob.period or "") in {"latest", "current", "moi nhat", "hien tai"} for ob in obligations)
        if latest or latest_in_query and not explicit_latest and not periods:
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
            required_concepts=concepts if local_concept else tuple(dict.fromkeys((*prior.required_concepts, *concepts))),
            operation=op,
            operand_order=operand_order,
            requested_period=(None if latest else item_periods[0] if len(item_periods) == 1 else None if len(item_periods) > 1 else prior.requested_period or compiled.requested_period),
            requested_period_from=None if item_periods or latest else prior.requested_period_from or compiled.requested_period_from,
            requested_period_to=None if item_periods or latest else prior.requested_period_to or compiled.requested_period_to,
            requested_periods=item_periods or (() if latest else prior.requested_periods),
            period_kind=local_kind or prior.period_kind or ("year_to_date" if "luy ke" in folded or "ytd" in folded else "quarter" if re.search(r"\b(?:quy|q)\s*[1-4]\b", folded) else "annual" if re.search(r"\b(?:nam|year)\s+20\d{2}\b", folded) else None),
            requested_scope=scopes[0] if len(scopes) == 1 else prior.requested_scope,
            qualitative_concept=(
                prior.qualitative_concept
                if guarded_deposit
                else local_concept or (compiled.qualitative_concept if concepts else prior.qualitative_concept)
            ),
            completeness_required=(
                prior.completeness_required
                or item.fetch_all
                or item.operation == 'complete_set'
                or roster_goal
                or (topic_item and op in {'list', 'ranking', 'breakdown'})
                or (compiled.completeness_required if concepts and not guarded_deposit else False)
            ),
            knowledge_as_of=source_knowledge_cutoff(text, request.known_as_of or prior.knowledge_as_of),
            requested_unit=_unit(text) or prior.requested_unit,
            unresolved=tuple(dict.fromkeys(unresolved)),
        )
        if item.kind in _FINANCIAL_KINDS and not req.applicable:
            req = replace(req, unresolved=tuple(dict.fromkeys((*req.unresolved, "financial_requirement_unresolved"))))
        # A bounded dated observation can be useful evidence for a latest
        # request, but it cannot discharge the freshness obligation. Mark the
        # source item as support so final authority exposes the observation as
        # a reference while retaining ``latest_period_unverified`` as an
        # unresolved direct goal.
        latest_support = bool(
            item.kind == "document_fact"
            and req.applicable
            and set(req.unresolved) == {"latest_period_unverified"}
            and (
                item.concept_id
                or req.required_concepts
                or req.qualitative_concept
                or topic_item
            )
        )
        normalized_role = "support" if latest_support else item.answer_role
        if len(scopes) == 2 and item.kind in _FINANCIAL_KINDS and not (item.requirements and item.requirements.requested_scope in scopes):
            for scope in scopes:
                output.append(replace(
                    item,
                    obligation_id=f"{item.obligation_id}:{scope}",
                    operation=(
                        op if str(item.operation or "").lower() in {
                            "difference", "percentage_change", "period_comparison",
                            "ratio", "sum", "aggregation", "comparison",
                            "source_arbitration",
                        } or op == "source_arbitration"
                        else item.operation
                    ),
                    query_text=item.query_text or text,
                    requirements=replace(req, requested_scope=scope),
                    answer_role=normalized_role,
                ))
        else:
            output.append(replace(
                item,
                # Preserve lookup/coordinate as the source-step operation;
                # only an existing calculation operation is rewritten when
                # the clause repair changes its exact calculation semantics.
                operation=(
                    op if item.kind in _FINANCIAL_KINDS
                    and str(item.operation or "").lower() in {
                        "difference", "percentage_change", "period_comparison",
                        "ratio", "sum", "aggregation", "comparison",
                        "source_arbitration",
                    } or op == "source_arbitration"
                    else item.operation
                ),
                query_text=item.query_text or text,
                requirements=req,
                answer_role=normalized_role,
            ))
    # Explicit independent ownership targets may not vanish if the model omits
    # one. Keep a named unresolved obligation; never invent an answer for it.
    represented_concepts = {concept for item in output if item.requirements for concept in item.requirements.required_concepts}
    if (_has_latest_cue(folded) and periods
            and not any(i.requirements and 'latest_period_unverified' in i.requirements.unresolved for i in output)):
        # Historical periods remain executable. A separate unresolved obligation
        # prevents them from being presented as the answer to "current".
        output.append(Obligation('unassigned-latest', 'document_fact',
            tuple(dict.fromkeys(e for i in obligations for e in i.entities)), period='latest', query_text=text,
            requirements=AnswerRequirements(unresolved=('latest_period_unverified',))))
    for concept in ('subsidiaries', 'associates'):
        explicit = any(_contains_phrase(folded, _fold(alias)) for alias in _QUALITATIVE_BY_ID[concept].aliases)
        if explicit and concept not in represented_concepts and any(item.kind in {'relationship', 'document_fact'} for item in output):
            output.append(Obligation(f'unassigned-concept:{concept}', 'document_fact',
                tuple(dict.fromkeys(e for item in obligations for e in item.entities)), concept_id=concept, query_text=text,
                requirements=AnswerRequirements(required_concepts=(concept,), qualitative_concept=concept,
                    unresolved=('semantic_concept_unassigned',))))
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
    represented_periods = {period for item in output if item.kind in _FINANCIAL_KINDS and item.requirements
                          for period in (item.requirements.requested_periods or
                              ((item.requirements.requested_period,) if item.requirements.requested_period else ()))}
    missing_periods = tuple(period for period in periods if period not in represented_periods)
    if missing_periods and financial:
        output.append(Obligation("unassigned-periods", "structured_fact", financial[0].entities,
            query_text=text, requirements=AnswerRequirements(requested_periods=missing_periods,
                unresolved=("period_requirement_unassigned",))))
    # A planner may emit two input lookups plus the calculation, while each
    # normalizes to the same complete two-period requirement. Execute that
    # accepted requirement once; repeated planner wording is not extra data.
    # A lookup cannot discharge an explicitly requested analysis. Retain that
    # residual requirement even when the planner/fallback only found a metric
    # or relation. These analyses have no supported executor yet.
    analysis_gap = None
    if any(cue in folded for cue in ('tang nhanh hon', 'tang cham hon', 'grows faster than', 'grew faster than', 'grows slower than')):
        analysis_gap = 'cross_metric_growth_analysis_unsupported'
    elif any(cue in folded for cue in _CONTRIBUTION_CUES) and any(
        cue in folded for cue in ('ket qua kinh doanh', 'loi nhuan', 'business results', 'earnings', 'profit')
    ) and any(cue in folded for cue in ('cong ty con', 'cong ty lien ket', 'subsidiaries', 'associates')):
        analysis_gap = 'entity_contribution_analysis_unsupported'
    elif any(cue in folded for cue in _CAUSAL_CUES) and not (
        explanation_requested and explanation_metric
    ):
        analysis_gap = 'causal_analysis_unsupported'
    if analysis_gap:
        research_items = tuple(item for item in output if item.kind == "research")
        if research_items:
            # A planner research step is the typed owner of the analysis
            # purpose. Keep the precise gap on that step so a gated/empty
            # research result cannot degrade to a generic unanswered reason.
            output = [
                replace(
                    item,
                    requirements=replace(
                        item.requirements or AnswerRequirements(),
                        unresolved=tuple(dict.fromkeys((
                            *(item.requirements.unresolved if item.requirements else ()),
                            analysis_gap,
                        ))),
                    ),
                )
                if item.kind == "research" else item
                for item in output
            ]
        elif not any(item.obligation_id == 'unexecuted-analysis' for item in output):
            output.append(Obligation('unexecuted-analysis', 'document_fact',
                tuple(dict.fromkeys(entity for item in obligations for entity in item.entities)),
                query_text=text, requirements=AnswerRequirements(unresolved=(analysis_gap,))))

    # A calculation plan normally owns both source periods and the derived
    # result as one obligation. When the user also asks for the amount, add a
    # separate direct lookup obligation for the period named by that amount
    # clause. The calculation remains authoritative for its own result; its
    # source claims can therefore be retained as references without losing the
    # amount the user explicitly requested.
    if _has_explicit_amount_goal(folded):
        for calculation in tuple(output):
            requirements = calculation.requirements
            if (
                calculation.kind not in _FINANCIAL_KINDS
                or requirements is None
                or requirements.operation not in {"difference", "percentage_change", "period_comparison", "ratio"}
                or not requirements.metric_keys
            ):
                continue
            requested_periods = tuple(requirements.requested_periods or ())
            if not requested_periods and requirements.requested_period is not None:
                requested_periods = (requirements.requested_period,)
            amount_period = _explicit_amount_period(text, requested_periods)
            amount_id = f"{calculation.obligation_id}:amount"
            if any(item.obligation_id == amount_id for item in output):
                continue
            if amount_period is None:
                amount_requirements = replace(
                    requirements,
                    operation="lookup",
                    requested_period=None,
                    requested_period_from=None,
                    requested_period_to=None,
                    requested_periods=(),
                    unresolved=tuple(dict.fromkeys(
                        (*requirements.unresolved, "amount_period_unresolved")
                    )),
                )
            else:
                amount_requirements = replace(
                    requirements,
                    operation="lookup",
                    requested_period=amount_period,
                    requested_period_from=None,
                    requested_period_to=None,
                    requested_periods=(amount_period,),
                )
            output.append(replace(
                calculation,
                obligation_id=amount_id,
                operation="lookup",
                period=amount_period.isoformat() if amount_period else None,
                requirements=amount_requirements,
                answer_role="direct",
            ))
            break
    # A relation table can be source context for a contribution question. Keep
    # that purpose explicit after normalization so final authority does not
    # infer it from whichever operation a planner happened to emit.
    causal_only = (
        analysis_gap == 'causal_analysis_unsupported'
        and not _has_explicit_amount_goal(folded)
        and not _has_explicit_calculation_goal(folded)
    )
    if causal_only:
        # Financial lookups retrieved for a pure "why" question support the
        # causal analysis; they are not independent answers. Preserve the
        # causal residual even when the research route is unavailable.
        output = [
            replace(item, answer_role='support')
            if item.kind in _FINANCIAL_KINDS else item
            for item in output
        ]
    contribution_only = (
        analysis_gap == 'entity_contribution_analysis_unsupported'
        and not _has_explicit_amount_goal(folded)
    )
    if contribution_only:
        output = [
            replace(item, answer_role='support')
            if (
                item.kind in _FINANCIAL_KINDS
                or (
                    item.kind in {'relationship', 'document_fact'}
                    and (item.concept_id or item.requirements and item.requirements.qualitative_concept)
                        in {'subsidiaries', 'associates'}
                )
            )
            and not _is_residual_analysis(item)
            and not (
                item.kind in {'relationship', 'document_fact'}
                and _has_explicit_relation_list_goal(folded)
            )
            else item
            for item in output
        ]
    unique = []
    seen = set()
    for item in output:
        req = item.requirements
        if item.kind in _FINANCIAL_KINDS and req and req.metric_keys and not req.unresolved:
            key = (item.kind, item.entities, req, item.evidence_requirement, item.action_types, item.fetch_all, item.relation_predicates, item.answer_role)
            if key in seen:
                continue
            seen.add(key)
        unique.append(item)
    # Attach after semantic deduplication.  Output component IDs are goal
    # specific and must not accidentally make two otherwise identical source
    # obligations survive as duplicate work.
    return attach_output_requirements(text, unique)
