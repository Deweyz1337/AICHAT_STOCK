"""Server-owned objective catalog and bounded compiler for preparation v2."""

from dataclasses import dataclass

from ...domain.research_evidence import ResearchEvidenceRequirement, require
from ...domain.research_preparation_request import (
    PREPARATION_OBJECTIVE_LABELS,
    PREPARATION_OBJECTIVE_ORDER,
    ResearchPreparationRequest,
)


@dataclass(frozen=True)
class PreparationObjective:
    objective_id: str
    label: str
    period_kind: str
    legacy_question: str


_DETAILS = {
    "dividends_paid": ("year", "Tóm tắt cổ tức đã trả và trích đoạn nguồn."),
    "repayments_of_borrowings": ("year", "Tóm tắt tiền trả nợ vay và trích đoạn nguồn."),
    "margin_lending": ("instant", "Tóm tắt dư nợ cho vay ký quỹ và trích đoạn nguồn."),
    "net_revenue": ("year", "Tóm tắt doanh thu thuần và trích đoạn nguồn."),
    "total_assets": ("instant", "Tóm tắt tổng tài sản và trích đoạn nguồn."),
}

if set(_DETAILS) != set(PREPARATION_OBJECTIVE_LABELS) or set(PREPARATION_OBJECTIVE_ORDER) != set(PREPARATION_OBJECTIVE_LABELS):
    raise RuntimeError("Preparation objective catalog definitions must have identical IDs")

OBJECTIVE_ORDER = PREPARATION_OBJECTIVE_ORDER
OBJECTIVE_CATALOG = {
    objective_id: PreparationObjective(
        objective_id=objective_id,
        label=PREPARATION_OBJECTIVE_LABELS[objective_id],
        period_kind=_DETAILS[objective_id][0],
        legacy_question=_DETAILS[objective_id][1],
    )
    for objective_id in OBJECTIVE_ORDER
}


def objective_options():
    return tuple({
        "objective_id": item.objective_id,
        "label": item.label,
        "period_kind": item.period_kind,
        "period_label": "Số dư cuối năm" if item.period_kind == "instant" else "Theo kỳ năm",
        "legacy_question": item.legacy_question,
    } for item in OBJECTIVE_CATALOG.values())


def legacy_objective_id(question):
    for item in OBJECTIVE_CATALOG.values():
        if question == item.legacy_question:
            return item.objective_id
    return None


def requirements_for_preparation(request):
    require(type(request) is ResearchPreparationRequest, "invalid_request",
            "Preparation objective compiler requires a v2 request")
    require(1 <= len(request.objective_ids) <= 3 and 1 <= len(request.entity_ids) <= 2,
            "unsupported_scope", "Preparation request exceeds objective or entity limits")
    requirements = []
    for entity in request.entity_ids:
        for objective_id in request.objective_ids:
            objective = OBJECTIVE_CATALOG.get(objective_id)
            require(objective is not None, "unsupported_scope", "Objective is not in the server catalog")
            start = request.period_end if objective.period_kind == "instant" else request.period_start
            for prefix in ("metric", "excerpt"):
                requirements.append(ResearchEvidenceRequirement(
                    f"{prefix}:{entity}:{objective_id}", entity, start, request.period_end,
                    objective.period_kind, "consolidated", "VND"))
    require(1 <= len(requirements) <= 12, "unsupported_scope", "Preparation request exceeds its evidence bound")
    return tuple(requirements)
