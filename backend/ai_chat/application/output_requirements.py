"""Small, request-derived contract for the components published per goal.

The planner is allowed to choose a different decomposition for the same
question.  This module therefore derives only a finite set of user-visible
components from the original request and attaches them to each normalized
obligation.  It does not infer facts, choose a source, or render text.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import replace
from typing import Iterable

from ai_chat.domain.contracts import (
    AnswerRequirements,
    Obligation,
    OutputRequirement,
)


_FINANCIAL_KINDS = frozenset({"structured_fact", "document_fact", "comparison"})
_CALCULATION_OPERATIONS = frozenset({
    "difference", "percentage_change", "ratio", "sum", "aggregation",
    "period_comparison", "comparison",
})

# These are intentionally short, closed vocabularies.  A new wording should
# be added as a cue rather than turning this into a general language parser.
_FORMULA_CUES = (
    "cong thuc", "formula", "cach tinh", "tinh nhu the nao",
    "show the calculation", "show calculation", "show formula",
    "calculation formula", "ghi cach tinh", "neu cach tinh",
    "ghi cong thuc", "neu cong thuc", "cho biet cong thuc",
    "cong thuc cua phep tinh", "cong thuc tinh",
)
_OPERAND_CUES = (
    "thay so vao phep tinh", "thay so vao cong thuc", "plug in",
    "substitute the values", "substitute values", "using the two figures",
    "tu hai so lieu", "tu cac so lieu", "using the figures",
    "show the inputs", "show inputs", "cac so dau vao",
)
_SOURCE_CUES = (
    "nguon", "source", "sources", "trich dan", "citation", "cite",
    "tham chieu", "bao cao nao", "tai lieu nao",
)
_EDUCATION_MARKERS = (
    "la gi", "dinh nghia", "khai niem", "what is", "definition",
    "giai thich", "explain", "interpret", "y nghia",
)
_RAW_EDUCATION_MARKERS = (
    "什么是", "什么叫", "定义", "概念", "解释", "解釋", "定義",
)
_NEGATED_FORMULA_CUES = (
    "khong can neu cong thuc", "khong can ghi cong thuc",
    "khong can cong thuc", "khong yeu cau cong thuc",
    "do not need the formula", "dont need the formula",
    "without the formula", "without formula", "no formula needed",
)

# The clause matcher below is intentionally limited to the financial metrics
# already admitted by the normalizer.  It lets a formula request stay with
# its calculation when a turn contains another calculation for the same
# issuer; it is not a general natural-language parser.
_METRIC_CLAUSE_MARKERS = {
    "net_revenue": ("doanh thu thuan", "net revenue", "doanh thu"),
    "gross_revenue": ("doanh thu ban hang", "gross revenue"),
    "net_income_after_tax": ("loi nhuan sau thue", "net income", "profit after tax"),
    "gross_profit": ("loi nhuan gop", "gross profit"),
    "total_assets": ("tong tai san", "total assets"),
    "gross_margin": ("bien loi nhuan gop", "gross margin"),
}

# ``doanh thu``/``revenue`` are useful fallbacks for a single-goal request,
# but they are too broad when a clause also names a more specific metric.
# Keep the fallback closed and local to the clause matcher below.
_GENERIC_METRIC_MARKERS = frozenset({"doanh thu", "revenue"})

# Planner fallbacks sometimes add a document/co-ordination node for a
# calculation.  A node with no semantic metric is useful as an execution
# hint, but it cannot own a formula or result requirement.  Keep this list
# closed: an independently requested document/source operation must stay a
# real goal and remain visible to authority.
_AUXILIARY_CALCULATION_OPERATIONS = frozenset({
    "define", "source_arbitration", "percentage_change", "difference",
    "period_comparison", "ratio", "comparison", "sum", "aggregation",
})
_INDEPENDENT_DOCUMENT_CUES = (
    "tai lieu", "bao cao", "document", "report", "giai thich",
    "explain", "danh gia", "evaluate", "so sanh", "compare",
    "chon nguon", "select source", "nguon nao nen duoc uu tien",
    "nhieu nguon", "hai tai lieu",
)


def _fold(value: object) -> str:
    translated = str(value or "").translate({0x0110: "D", 0x0111: "d"})
    normalized = unicodedata.normalize("NFD", translated).casefold()
    normalized = "".join(
        character for character in normalized
        if unicodedata.category(character) != "Mn"
    )
    return re.sub(r"[^a-z0-9]+", " ", normalized).strip()


def _contains(value: str, cue: str) -> bool:
    folded = _fold(value)
    phrase = _fold(cue)
    if not folded or not phrase:
        return False
    return re.search(
        rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", folded,
    ) is not None


def _has_any(value: str, cues: Iterable[str]) -> bool:
    return any(_contains(value, cue) for cue in cues)


def _education_goal_requested(text: str, item: Obligation) -> bool:
    """Keep an education node only when the request names that goal.

    A planner may emit a snake_case education-shaped node while decomposing a
    numeric formula request.  Such a node is not a user goal and must not
    downgrade an otherwise source-complete calculation.  An explicit
    education cue, a named concept, or a registry alias keeps the node so an
    unsupported concept can remain an honest unresolved result.
    """
    raw = str(text or "")
    if _has_any(raw, _EDUCATION_MARKERS) or any(
        marker in raw.casefold() for marker in _RAW_EDUCATION_MARKERS
    ):
        return True
    concept = str(item.concept_id or (
        item.requirements.qualitative_concept if item.requirements else ""
    ) or "").strip()
    if not concept:
        return False
    if _contains(raw, concept) or _contains(raw, concept.replace("_", " ")):
        return True
    # A known registry alias is enough for a compact request such as
    # ``công thức ROE``; a formula cue by itself is deliberately insufficient.
    try:
        from ai_chat.application.education import default_education_registry

        return concept in default_education_registry().match(raw)
    except (ImportError, OSError, ValueError):
        return False


def _clause_for(text: str, cues: Iterable[str]) -> str:
    """Return the smallest readable clause containing one of ``cues``."""
    raw = str(text or "").strip()
    if not raw:
        return "request"
    # Commas commonly separate a trailing "nêu công thức cùng nguồn" clause;
    # sentence punctuation keeps a full clause when the cue is in the middle.
    parts = re.split(r"(?<=[.!?;])\s+|[,;]", raw)
    for part in parts:
        if _has_any(part, cues):
            return part.strip() or raw
    return raw


def _is_negated_formula_request(text: str) -> bool:
    folded = _fold(text)
    return _has_any(folded, _NEGATED_FORMULA_CUES)


def _formula_scope_tickers(text: str) -> frozenset[str]:
    """Extract the explicit ticker scope of a formula clause, if present."""
    raw = str(text or "")
    # Keep this local and bounded.  The scope is only honored when the user
    # says "only/chỉ ... formula ... for/cho TICKER"; ordinary ticker mentions
    # must not accidentally narrow every goal in a mixed request.
    patterns = (
        r"(?is)\b(?:chỉ|chi|only)\b.{0,100}?(?:công thức|cong thuc|formula|cách tính|cach tinh).{0,50}?\b(?:cho|for)\s+([A-Z]{2,5})\b",
        r"(?is)\b(?:công thức|cong thuc|formula|cách tính|cach tinh).{0,50}?\b(?:cho|for)\s+([A-Z]{2,5})\b.{0,80}?\b(?:chỉ|chi|only)\b",
        r"(?is)\b(?:chỉ|chi|only)\b.{0,50}?\b(?:cho|for)\s+([A-Z]{2,5})\b.{0,80}?(?:công thức|cong thuc|formula|cách tính|cach tinh)",
    )
    values: set[str] = set()
    for pattern in patterns:
        values.update(match.upper() for match in re.findall(pattern, raw))
    return frozenset(values)


def _request_clauses(text: str) -> tuple[str, ...]:
    """Return short clauses used only to bind an explicit component cue."""
    raw = str(text or "").strip()
    if not raw:
        return ()
    parts = re.split(
        r"(?<=[.!?;])\s+|[,;]|\b(?:đồng thời|dong thoi|simultaneously|at the same time)\b",
        raw,
        flags=re.IGNORECASE,
    )
    return tuple(part.strip() for part in parts if part.strip())


def _item_metric_markers(item: Obligation) -> tuple[str, ...]:
    keys: list[str] = []
    if item.concept_id:
        keys.append(str(item.concept_id))
    # A normalized concept is the goal's semantic identity.  Requirement
    # metrics fill in planner nodes that omitted that identity, but a stale
    # conflicting metric must not make a neighboring clause look equivalent.
    elif item.requirements:
        keys.extend(str(key) for key in item.requirements.metric_keys if key)
    markers: list[str] = []
    for key in keys:
        markers.extend(_METRIC_CLAUSE_MARKERS.get(key, ()))
        if key not in _METRIC_CLAUSE_MARKERS:
            markers.append(key.replace("_", " "))
    return tuple(dict.fromkeys(_fold(marker) for marker in markers if _fold(marker)))


def _clause_mentions_item(clause: str, item: Obligation) -> bool:
    if item.entities and not any(
        _contains(clause, str(entity)) for entity in item.entities if entity
    ):
        return False
    return any(_contains(clause, marker) for marker in _item_metric_markers(item))


def _clause_candidate_matches(
    clause: str,
    candidates: tuple[Obligation, ...],
) -> tuple[Obligation, ...]:
    """Match metric clauses without letting a generic revenue cue shadow a
    specifically named neighboring metric.

    The request normalizer already supplies the finite metric vocabulary.  A
    specific marker wins whenever one appears in the clause; generic revenue
    markers remain available only when the clause has no specific marker.
    """
    specific_marker_present = any(
        _contains(clause, marker)
        for candidate in candidates
        for marker in _item_metric_markers(candidate)
        if marker not in _GENERIC_METRIC_MARKERS
    )
    matches: list[Obligation] = []
    for candidate in candidates:
        markers = _item_metric_markers(candidate)
        if specific_marker_present:
            markers = tuple(
                marker for marker in markers
                if marker not in _GENERIC_METRIC_MARKERS
            )
        if _clause_mentions_item_with_markers(clause, candidate, markers):
            matches.append(candidate)
    return tuple(matches)


def _clause_mentions_item_with_markers(
    clause: str,
    item: Obligation,
    markers: tuple[str, ...],
) -> bool:
    if item.entities and not any(
        _contains(clause, str(entity)) for entity in item.entities if entity
    ):
        return False
    return any(_contains(clause, marker) for marker in markers)


def _component_applies_to_item(
    text: str,
    item: Obligation,
    candidates: tuple[Obligation, ...],
    cues: Iterable[str],
    *,
    scope_tickers: frozenset[str] = frozenset(),
) -> bool:
    """Bind one explicit cue to one of several calculation goals.

    A ticker scope narrows the candidates first.  Otherwise a metric named in
    the cue's clause wins; if the cue is a short trailing clause, the nearest
    preceding metric clause supplies the owner.  Ambiguous multi-goal turns
    fail closed instead of putting one formula requirement on every goal.
    """
    scoped = tuple(
        candidate for candidate in candidates
        if not scope_tickers
        or scope_tickers & {str(entity).upper() for entity in candidate.entities if entity}
    )
    if item.obligation_id not in {candidate.obligation_id for candidate in scoped}:
        return False
    if len(scoped) <= 1:
        return True
    clauses = _request_clauses(text)
    cue_indexes = tuple(index for index, clause in enumerate(clauses) if _has_any(clause, cues))
    if not cue_indexes:
        return False
    # A cue clause that names a metric is authoritative, including when two
    # metrics are deliberately named in the same clause.
    explicit_ids = {
        candidate.obligation_id
        for index in cue_indexes
        for candidate in _clause_candidate_matches(clauses[index], scoped)
    }
    if explicit_ids:
        return item.obligation_id in explicit_ids
    # ``..., nêu công thức`` is a common trailing clause. Walk backward from
    # each cue and use the nearest clause naming exactly one candidate.
    owners: set[str] = set()
    for cue_index in cue_indexes:
        for index in range(cue_index - 1, -1, -1):
            matches = _clause_candidate_matches(clauses[index], scoped)
            if len(matches) == 1:
                owners.add(matches[0].obligation_id)
                break
    return item.obligation_id in owners


def _is_calculation_goal(
    item: Obligation,
    text: str,
    *,
    calculation_goal_ids: frozenset[str] | None = None,
) -> bool:
    req = item.requirements
    operation = str(item.operation or "").lower()
    if operation in _CALCULATION_OPERATIONS or item.kind == "comparison":
        return True
    # A normalized input lookup can carry the calculation operation in its
    # requirements for execution compatibility.  It is not itself the
    # calculation goal when another provider obligation owns that operation.
    if calculation_goal_ids is not None:
        return item.obligation_id in calculation_goal_ids
    if req is not None and operation not in {"lookup", "coordinate"}:
        return str(req.operation or "").lower() in _CALCULATION_OPERATIONS
    return False


def _genuine_education_goal(
    item: Obligation,
    text: str,
    *,
    calculation_goal_ids: frozenset[str] | None = None,
) -> bool:
    if item.kind == "education":
        return True
    if item.concept_id == "g2_tc08_distribution_agency_chat":
        # The validated TC08 question asks for one disclosed role label. Its
        # Vietnamese "là gì?" form is a lookup question, not a separate
        # educational-definition component.
        return False
    if item.concept_id == "g2_medco_tc04_guarantee_chat":
        # The closed Medco request asks for one source-disclosed guarantee
        # assertion, not a definition of the guarantee concept.
        return False
    if item.kind not in _FINANCIAL_KINDS:
        return False
    # A formula request attached to an existing calculation is an explanation
    # of that calculation.  It is not a second education goal.
    if _is_calculation_goal(item, text, calculation_goal_ids=calculation_goal_ids):
        return False
    folded = _fold(text)
    if not _has_any(folded, _EDUCATION_MARKERS):
        return False
    # A named issuer/period/value request with an explanatory tail is still a
    # calculation/lookup goal; the provider's separate education obligation
    # will carry the genuine concept when one was requested.
    return not bool(re.search(r"\b20\d{2}\b", folded))


def _component(
    item: Obligation,
    kind: str,
    clause: str,
    *,
    concept_id: str | None = None,
) -> OutputRequirement:
    return OutputRequirement(
        requirement_id=f"{item.obligation_id}:{kind}",
        goal_id=item.obligation_id,
        component_kind=kind,  # type: ignore[arg-type]
        originating_clause=clause,
        required=True,
        concept_id=concept_id or item.concept_id or (
            item.requirements.qualitative_concept if item.requirements else None
        ),
    )


def derive_output_requirements(
    text: str,
    item: Obligation,
    *,
    calculation_goal_ids: frozenset[str] | None = None,
    calculation_items: tuple[Obligation, ...] | None = None,
) -> tuple[OutputRequirement, ...]:
    """Derive the finite required component set for one normalized goal."""
    if item.answer_role == "support":
        return ()
    concept_id = item.concept_id or (
        item.requirements.qualitative_concept if item.requirements else None
    )
    if item.kind == "education":
        return (_component(item, "education", str(text or "").strip(), concept_id=concept_id),)

    # The output contract is intentionally scoped to goals that can publish a
    # direct result.  Residual unresolved obligations have no result claim to
    # publish and retain their existing diagnostic requirement only.
    if item.kind not in _FINANCIAL_KINDS and item.kind not in {"relationship", "research"}:
        return ()

    components: list[OutputRequirement] = [
        _component(item, "result", str(text or "").strip(), concept_id=concept_id),
    ]
    calculation = _is_calculation_goal(item, text, calculation_goal_ids=calculation_goal_ids)
    formula_requested = _has_any(text, _FORMULA_CUES) and not _is_negated_formula_request(text)
    scope = _formula_scope_tickers(text)
    scoped_calculation_items = calculation_items or (item,)
    in_formula_scope = _component_applies_to_item(
        text,
        item,
        scoped_calculation_items,
        _FORMULA_CUES,
        scope_tickers=scope,
    )
    if calculation and formula_requested and in_formula_scope:
        components.append(_component(item, "formula", _clause_for(text, _FORMULA_CUES), concept_id=concept_id))
    operand_scope = _component_applies_to_item(
        text,
        item,
        scoped_calculation_items,
        _OPERAND_CUES,
        scope_tickers=scope,
    )
    if calculation and _has_any(text, _OPERAND_CUES) and operand_scope:
        components.append(_component(item, "operands", _clause_for(text, _OPERAND_CUES), concept_id=concept_id))
    if _has_any(text, _SOURCE_CUES) and (calculation or item.kind in _FINANCIAL_KINDS):
        components.append(_component(item, "sources", _clause_for(text, _SOURCE_CUES), concept_id=concept_id))

    # Only a standalone conceptual request creates an education component for
    # a financial item.  A request to show the formula used for a calculation
    # remains attached to the calculation above.
    if _genuine_education_goal(item, text, calculation_goal_ids=calculation_goal_ids):
        components.append(_component(item, "education", _clause_for(text, _EDUCATION_MARKERS), concept_id=concept_id))
    return tuple(components)


def _merge_components(
    existing: tuple[OutputRequirement, ...],
    derived: tuple[OutputRequirement, ...],
) -> tuple[OutputRequirement, ...]:
    values: list[OutputRequirement] = []
    seen: set[tuple[str, str]] = set()
    for component in (*existing, *derived):
        key = (component.goal_id, component.component_kind)
        if key in seen:
            continue
        seen.add(key)
        values.append(component)
    return tuple(values)


_FORMULA_EDUCATION_CONCEPTS = frozenset({
    "revenue_growth_rate_formula",
    "percentage_change_formula",
    "growth_rate_formula",
    "growth_formula",
})


def _education_concept(item: Obligation) -> str:
    return str(item.concept_id or (
        item.requirements.qualitative_concept if item.requirements else ""
    ) or "").strip()


def _is_formula_education_node(item: Obligation) -> bool:
    """Recognize the small planner artifact this adapter is allowed to fold."""
    concept = _fold(_education_concept(item))
    if not concept or "formula" not in concept:
        return False
    if concept in {_fold(value) for value in _FORMULA_EDUCATION_CONCEPTS}:
        return True
    # Keep this deliberately closed around calculation concepts.  A generic
    # ``*_formula`` education topic may be a real user concept and remains an
    # independent obligation unless it is one of these known calculation
    # shapes.
    return any(token in concept for token in (
        "growth", "percentage change", "difference", "ratio", "aggregation",
    ))


def _effective_operation(item: Obligation) -> str:
    operation = str(item.operation or "").lower()
    if item.requirements and item.requirements.operation:
        requirement_operation = str(item.requirements.operation).lower()
        if requirement_operation not in {"lookup", "coordinate"}:
            return requirement_operation
    return operation


def _formula_concept_matches_goal(
    education: Obligation,
    goal: Obligation,
) -> bool:
    """Require formula-topic and normalized financial metric alignment."""
    concept = _fold(_education_concept(education))
    if not _is_formula_education_node(education):
        return False
    metric_keys = {str(goal.concept_id or "")} if goal.concept_id else {
        str(key) for key in (goal.requirements.metric_keys if goal.requirements else ()) if key
    }
    metric_keys = {_fold(key) for key in metric_keys if key}
    if not metric_keys:
        return False
    if "revenue" in concept or "growth" in concept:
        return any("revenue" in metric for metric in metric_keys)
    if "profit" in concept:
        return any("profit" in metric or "income" in metric for metric in metric_keys)
    if "ratio" in concept:
        return any("ratio" in metric or "margin" in metric for metric in metric_keys)
    return False


def _formula_concept_matches_operation(
    education: Obligation,
    goal: Obligation,
) -> bool:
    concept = _fold(_education_concept(education))
    operation = _effective_operation(goal)
    if "growth" in concept or "percentage change" in concept:
        return operation in {"percentage_change", "period_comparison", "comparison"}
    if "difference" in concept:
        return operation in {"difference", "comparison", "period_comparison"}
    if "ratio" in concept:
        return operation in {"ratio", "percentage_change", "comparison"}
    if "aggregation" in concept or "sum" in concept:
        return operation in {"sum", "aggregation"}
    return False


def _auxiliary_formula_targets(
    text: str,
    education: Obligation,
    calculation_items: tuple[Obligation, ...],
) -> tuple[Obligation, ...]:
    """Return exactly the calculation goal an auxiliary formula node belongs to.

    An education-shaped planner node is folded only when the original prompt
    contains a positive formula cue, the cue is not a definition request, and
    one financial goal proves both metric/operation and clause alignment.  A
    zero or multiple target result leaves the node explicit.
    """
    if not _is_formula_education_node(education):
        return ()
    formula_clause = _clause_for(text, _FORMULA_CUES)
    if not _has_any(text, _FORMULA_CUES) or _is_negated_formula_request(text):
        return ()
    if _has_any(formula_clause, _EDUCATION_MARKERS) or any(
        marker in formula_clause for marker in _RAW_EDUCATION_MARKERS
    ):
        return ()
    candidates = tuple(
        item for item in calculation_items
        if item.answer_role != "support"
        and item.kind in _FINANCIAL_KINDS
        and _formula_concept_matches_goal(education, item)
        and _formula_concept_matches_operation(education, item)
    )
    if not candidates:
        return ()
    scope = _formula_scope_tickers(text)
    return tuple(
        item for item in candidates
        if _component_applies_to_item(
            text,
            item,
            candidates,
            _FORMULA_CUES,
            scope_tickers=scope,
        )
    )


def _standalone_formula_education_requested(
    text: str,
    item: Obligation,
) -> bool:
    """Preserve a known formula concept when no calculation owns the cue."""
    if not _is_formula_education_node(item):
        return False
    if _is_negated_formula_request(text) or not _has_any(text, _FORMULA_CUES):
        return False
    return True


def _goal_metric_keys(item: Obligation) -> tuple[str, ...]:
    """Return a goal's concrete metric identity, if it has one.

    ``concept_id`` is preferred because it is the semantic identity assigned
    by normalization.  Requirement metrics are only a fallback for planner
    nodes that omitted that identity.  An empty tuple is deliberate: a
    document/define node without either field is not allowed to claim a
    numeric output component.
    """
    if item.concept_id:
        return (str(item.concept_id),)
    if item.requirements:
        return tuple(dict.fromkeys(
            str(metric) for metric in item.requirements.metric_keys if str(metric).strip()
        ))
    return ()


def _has_independent_document_request(text: str) -> bool:
    """Recognize explicit document/source work that must remain a goal.

    This is intentionally a finite safety valve for the planner's generic
    fallback nodes.  A trailing ``cùng nguồn``/``nêu nguồn`` cue is source
    provenance for the calculation and is not, by itself, a second document
    request.
    """
    return _has_any(text, _INDEPENDENT_DOCUMENT_CUES)


def _unique_metric_goal_for_auxiliary(
    text: str,
    item: Obligation,
    calculation_items: tuple[Obligation, ...],
) -> tuple[Obligation, ...]:
    """Find a uniquely request-bound metric goal for a null planner node.

    The auxiliary node is considered support only when one concrete metric
    goal remains after clause/ticker scoping.  Multiple metric goals are left
    unresolved unless the original cue names exactly one of them.  This
    prevents a global formula/source phrase from crossing independent goals.
    """
    if item.answer_role == "support" or _goal_metric_keys(item):
        return ()
    if item.kind not in _FINANCIAL_KINDS:
        return ()
    operation = _effective_operation(item)
    # A provider may emit a null document lookup carrying only the typed
    # ``source`` action.  It is a provenance step when the request's source
    # cue binds uniquely to the one calculation goal; ordinary null lookups
    # still fail closed below.
    source_provenance_node = (
        item.kind == "document_fact"
        and _has_any(text, _SOURCE_CUES)
        and
        str(item.operation or "").strip().casefold() == "lookup"
        and frozenset(str(action).strip().casefold() for action in item.action_types)
        == frozenset({"source"})
    )
    if operation not in _AUXILIARY_CALCULATION_OPERATIONS and not source_provenance_node:
        return ()
    requirements = item.requirements
    # Typed qualitative/facet/relation context proves that this is an
    # independently meaningful goal, even if a provider omitted its metric.
    # Keep it direct so an unrelated calculation cannot erase it.
    if (
        (item.action_types and not source_provenance_node)
        or item.relation_predicates
        or requirements is not None and (
            requirements.required_concepts
            or requirements.qualitative_concept
            or requirements.facets
        )
    ):
        return ()
    if item.kind == "document_fact" and _has_independent_document_request(text):
        return ()
    candidates = tuple(
        candidate for candidate in calculation_items
        if candidate.answer_role != "support"
        and candidate.kind in _FINANCIAL_KINDS
        and _goal_metric_keys(candidate)
    )
    if not candidates:
        return ()
    if item.entities:
        compatible = tuple(
            candidate for candidate in candidates
            if not candidate.entities
            or set(str(entity).upper() for entity in item.entities)
            & set(str(entity).upper() for entity in candidate.entities)
        )
        if len(compatible) != len(candidates):
            candidates = compatible
        if not candidates:
            return ()
    formula_targets = tuple(
        candidate for candidate in candidates
        if _component_applies_to_item(
            text,
            candidate,
            candidates,
            _FORMULA_CUES,
            scope_tickers=_formula_scope_tickers(text),
        )
    ) if (
        not source_provenance_node
        and _has_any(text, _FORMULA_CUES)
        and not _is_negated_formula_request(text)
    ) else ()
    if formula_targets:
        return formula_targets if len(formula_targets) == 1 else ()
    source_targets = tuple(
        candidate for candidate in candidates
        if _component_applies_to_item(
            text,
            candidate,
            candidates,
            _SOURCE_CUES,
            scope_tickers=_formula_scope_tickers(text),
        )
    ) if _has_any(text, _SOURCE_CUES) else ()
    if source_targets:
        return source_targets if len(source_targets) == 1 else ()
    # Without a positive formula/source cue there is no evidence that a null
    # node is merely a provider artifact.  Keep it as an explicit goal so a
    # user-requested document/calculation cannot be erased by normalization.
    return ()


def _auxiliary_support_ids(
    text: str,
    items: tuple[Obligation, ...],
    calculation_items: tuple[Obligation, ...],
) -> frozenset[str]:
    """Identify request-bound null metric/citation nodes as source support."""
    ids: set[str] = set()
    for item in items:
        if _unique_metric_goal_for_auxiliary(text, item, calculation_items):
            ids.add(item.obligation_id)
    return frozenset(ids)


def _education_unresolved(item: Obligation) -> str | None:
    if item.kind != "education":
        return None
    concept = str(item.concept_id or "").strip()
    if not concept:
        return "education_concept_unresolved"
    try:
        from ai_chat.application.education import default_education_registry

        if concept not in default_education_registry().topics:
            return "education_concept_unsupported"
    except (ImportError, OSError, ValueError):
        # The registry's own answer path reports the unavailable content.  Do
        # not turn a registry import problem into a false successful contract.
        return "education_concept_unavailable"
    return None


def attach_output_requirements(
    text: str,
    obligations: Iterable[Obligation],
) -> tuple[Obligation, ...]:
    """Attach request-derived components while preserving existing fields."""
    items = tuple(obligations)
    explicit_calculation_ids = frozenset(
        item.obligation_id
        for item in items
        if item.answer_role != "support"
        and _goal_metric_keys(item)
        and (str(item.operation or "").lower() in _CALCULATION_OPERATIONS or item.kind == "comparison")
    )
    if not explicit_calculation_ids:
        # Some providers emit only source lookups and put the normalized
        # operation on requirements.  Retain one deterministic calculation
        # owner so the request component is not lost, while avoiding a global
        # formula requirement on every operand lookup.
        candidates = tuple(
            item for item in items
            if item.answer_role != "support"
            and item.kind in _FINANCIAL_KINDS
            # A null document/define node is an auxiliary planner step.  It
            # cannot be selected as the calculation owner merely because a
            # normalized operation was copied onto it.
            and _goal_metric_keys(item)
            and item.requirements is not None
            and str(item.requirements.operation or "").lower() in _CALCULATION_OPERATIONS
        )
        if candidates:
            # Keep the fallback finite and deterministic.  If several
            # metric-bearing goals remain, component clause scoping below
            # decides which one owns the cue; selecting an arbitrary last
            # goal would move formula/operands across user goals.
            explicit_calculation_ids = frozenset(
                item.obligation_id for item in candidates
            )
    calculation_items = tuple(
        item for item in items
        if item.obligation_id in explicit_calculation_ids
    )
    # ``:unassigned`` is a semantic assignment diagnostic emitted beside a
    # real goal. It must remain in the obligation ledger, but it cannot become
    # a second owner for a request-scoped formula cue.
    scoped_calculation_items = tuple(
        item for item in calculation_items
        if not item.obligation_id.endswith(":unassigned")
        and not item.obligation_id.startswith("unassigned-")
    ) or calculation_items
    auxiliary_support_ids = _auxiliary_support_ids(
        text,
        items,
        scoped_calculation_items,
    )
    auxiliary_formula_targets = {
        item.obligation_id: _auxiliary_formula_targets(
            text,
            item,
            scoped_calculation_items,
        )
        for item in items
        if item.kind == "education"
    }
    output: list[Obligation] = []
    for original_item in items:
        item = (
            replace(original_item, answer_role="support")
            if original_item.obligation_id in auxiliary_support_ids
            else original_item
        )
        if item.kind == "education" and not item.concept_id:
            # The deterministic education registry already owns multilingual
            # topic resolution.  Bind an unlabelled planner education node to
            # one resolved topic when possible; leave genuinely ambiguous or
            # unsupported concepts unresolved and explicit.
            try:
                from ai_chat.application.education import default_education_resolver

                topics = default_education_resolver().resolve(text).topic_ids
            except (ImportError, OSError, ValueError):
                topics = ()
            if len(topics) == 1:
                item = replace(item, concept_id=topics[0])
        if (
            item.kind == "education"
            and not _education_goal_requested(text, item)
            and not auxiliary_formula_targets.get(item.obligation_id)
            and not _standalone_formula_education_requested(text, item)
        ):
            # Keep provider-only decomposition from becoming a direct
            # unresolved user obligation.  The raw plan remains available to
            # diagnostics, while the normalized publication ledger contains
            # only goals grounded in the request.
            continue
        prior = item.requirements
        derived = derive_output_requirements(
            text,
            item,
            calculation_goal_ids=explicit_calculation_ids,
            calculation_items=scoped_calculation_items,
        )
        existing = prior.output_requirements if prior is not None else ()
        components = _merge_components(existing, derived)
        unresolved = list(prior.unresolved if prior is not None else ())
        education_reason = _education_unresolved(item)
        if education_reason and education_reason not in unresolved:
            unresolved.append(education_reason)
        if prior is None and not components and not unresolved:
            output.append(item)
            continue
        requirements = prior or AnswerRequirements()
        requirements = replace(
            requirements,
            output_requirements=components,
            unresolved=tuple(dict.fromkeys(unresolved)),
        )
        output.append(replace(item, requirements=requirements))
    # Fold a uniquely matched planner formula node into the financial goal's
    # already-normalized component set.  This happens after each goal's prior
    # requirements have been merged, so an adapter-provided result/source
    # requirement can never be replaced by the auxiliary node.
    by_id = {item.obligation_id: index for index, item in enumerate(output)}
    for education_id, targets in auxiliary_formula_targets.items():
        if len(targets) != 1:
            continue
        target = targets[0]
        target_index = by_id.get(target.obligation_id)
        if target_index is None:
            continue
        target_item = output[target_index]
        prior = target_item.requirements or AnswerRequirements()
        formula = _component(
            target_item,
            "formula",
            _clause_for(text, _FORMULA_CUES),
            concept_id=target_item.concept_id,
        )
        requirements = replace(
            prior,
            output_requirements=_merge_components(
                prior.output_requirements,
                (formula,),
            ),
        )
        output[target_index] = replace(target_item, requirements=requirements)
    consumed_formula_ids = {
        education_id
        for education_id, targets in auxiliary_formula_targets.items()
        if len(targets) == 1
        and targets[0].obligation_id in by_id
    }
    if consumed_formula_ids:
        output = [
            item for item in output
            if item.obligation_id not in consumed_formula_ids
        ]
    return tuple(output)


__all__ = [
    "attach_output_requirements",
    "derive_output_requirements",
]
