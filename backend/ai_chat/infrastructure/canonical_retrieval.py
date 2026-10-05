"""Map accepted request requirements to the existing typed-table query plan."""

from dataclasses import replace

from ai_knowledge.application.typed_query import (
    AnswerShape, FinancialOperandSpec, FinancialOperation, QueryConstraint,
    QueryPlanningContext,
)
from clawdata.financial_facts import METRICS


def canonical_table_plan(planner, text, *, ticker, locale, requirements, periods):
    scope = requirements.requested_scope
    context = QueryPlanningContext(
        ticker=ticker, consolidated=(scope == "consolidated" if scope else None),
        locale=locale,
    )
    plan = planner.plan(text, context)
    operations = {
        "lookup": (FinancialOperation.POINT_LOOKUP, AnswerShape.SCALAR),
        "multi_lookup": (FinancialOperation.MULTI_TABLE_COMPOSITION, AnswerShape.COMPOSITION),
        # A comparison request needs each observation, not an implicit
        # subtraction of the first and last row in a multi-metric table.
        "comparison": (FinancialOperation.MULTI_TABLE_COMPOSITION, AnswerShape.COMPOSITION),
        "period_comparison": (FinancialOperation.MULTI_TABLE_COMPOSITION, AnswerShape.COMPOSITION),
        # Source arbitration collects same-period observations from separate
        # publications. Keep the accepted relation on the obligation; this
        # bridge only asks the typed-table adapter for source operands.
        "source_arbitration": (FinancialOperation.MULTI_TABLE_COMPOSITION, AnswerShape.COMPOSITION),
        "aggregation": (FinancialOperation.AGGREGATION, AnswerShape.AGGREGATE),
        # Return verified source operands. The accepted operation remains on
        # Obligation and is calculated once by planned_execution's kernel.
        "difference": (FinancialOperation.MULTI_TABLE_COMPOSITION, AnswerShape.COMPOSITION),
        "percentage_change": (FinancialOperation.MULTI_TABLE_COMPOSITION, AnswerShape.COMPOSITION),
        "ratio": (FinancialOperation.MULTI_TABLE_COMPOSITION, AnswerShape.COMPOSITION),
    }
    if requirements.metric_keys or requirements.facets:
        operations['list'] = (FinancialOperation.MULTI_TABLE_COMPOSITION, AnswerShape.COMPOSITION)
    if requirements.operation not in operations:
        raise ValueError("canonical_operation_unsupported")
    if requirements.unresolved:
        raise ValueError("canonical_requirements_unresolved")
    operation, shape = operations[requirements.operation]
    specs = {metric.key: metric for metric in METRICS}
    if set(requirements.metric_keys) - set(specs):
        raise ValueError("canonical_metric_unsupported")
    operands = []
    for key in requirements.metric_keys:
        spec = specs[key]
        # The table parser supplies vocabulary, never the accepted entity,
        # periods, scope, operation, or count of requested metrics.
        metric_plan = planner.plan(spec.label, context)
        family = {"balance_sheet": "balance_sheet", "income_statement": "income_statement", "cash_flow": "cash_flow"}.get(spec.statement_type)
        families = metric_plan.table_families or ((family,) if family else ())
        # Some issuers publish the income-statement revenue row in a typed
        # explanatory ``revenue`` table (for example, HDC's Q1 comparison
        # table).  Keep this compatibility boundary metric-specific: only the
        # canonical net-revenue row may use that family.  Row, period, unit,
        # and consolidation matching remain governed by the candidate builder.
        if key == "net_revenue" and family == "income_statement":
            families = tuple(dict.fromkeys((*families, "revenue")))
        rows = tuple(
            QueryConstraint("canonical_metric", alias, True)
            for alias in dict.fromkeys((spec.label, *spec.aliases))
        )
        period_constraints = (
            (QueryConstraint("period_kind", requirements.period_kind, True),)
            if requirements.period_kind in {"quarter", "year_to_date", "annual"}
            and spec.statement_type in {"income_statement", "cash_flow"}
            else ()
        )
        if len(requirements.metric_keys) == 1:
            rows += tuple(c for c in plan.row_dimensions if c.dimension not in {"query_row", "movement"})
        split_periods = requirements.operation in {"comparison", "period_comparison", "difference", "percentage_change", "ratio"}
        operand_periods = tuple((period,) for period in periods) if split_periods and len(periods) > 1 else (periods,)
        for index, values in enumerate(operand_periods):
            operands.append(FinancialOperandSpec(
                operand_id=key if len(operand_periods) == 1 else f"{key}:{index + 1}",
                table_families=families, table_title_terms=metric_plan.table_title_terms,
                row_dimensions=rows,
                column_dimensions=tuple(c for c in metric_plan.column_dimensions if c.dimension != "position") + period_constraints,
                # The governed margin metric is carrying amount, as in R1.
                # Dropping its basis makes the same note ambiguous against the
                # adjacent fair-value column even when the user names it.
                measure="carrying_amount" if key == "margin_lending" else metric_plan.measure,
                position="", periods=values,
                unit_preference=metric_plan.unit_preference,
            ))
    for facet in requirements.facets:
        if not facet.aliases:
            raise ValueError("canonical_facet_unsupported")
        facet_plan = planner.plan(facet.aliases[0], context)
        families = ({"gross_revenue": ("income_statement",), "revenue_deductions": ("income_statement",)}.get(facet.facet_id)
                    or facet_plan.table_families or tuple(dict.fromkeys(
            family for operand in operands for family in operand.table_families
        )))
        facet_operand = FinancialOperandSpec(
            operand_id=facet.facet_id, table_families=families,
            table_title_terms=facet_plan.table_title_terms,
            row_dimensions=tuple(QueryConstraint("canonical_metric", alias, True) for alias in facet.aliases),
            column_dimensions=tuple(c for c in facet_plan.column_dimensions if c.dimension not in {"position", "movement"}) + (
                (QueryConstraint("period_kind", requirements.period_kind, True),)
                if requirements.period_kind in {"quarter", "year_to_date", "annual"}
                and any(family in {"income_statement", "cash_flow"} for family in families)
                else ()
            ),
            measure=facet_plan.measure, position="", periods=periods,
            unit_preference=facet_plan.unit_preference,
        )
        if len(periods) > 1:
            operands.extend(replace(facet_operand, operand_id=f'{facet.facet_id}:{index + 1}',periods=(period,))
                for index,period in enumerate(periods))
        else:
            operands.append(facet_operand)
    if not operands:
        operands = [replace(operand, periods=periods) for operand in plan.effective_operands]
    if len(operands) > 1 and operation == FinancialOperation.POINT_LOOKUP:
        operation, shape = FinancialOperation.MULTI_TABLE_COMPOSITION, AnswerShape.COMPOSITION
    families = tuple(dict.fromkeys(family for operand in operands for family in operand.table_families))
    missing = tuple(value for value in plan.missing_dimensions if value not in {"ticker", "table_family"})
    if requirements.metric_keys or requirements.facets:
        missing = ()
    return replace(
        plan, ticker=ticker, periods=periods, consolidated=context.consolidated,
        operation=operation, answer_shape=shape, table_families=families,
        operands=tuple(operands), row_dimensions=operands[0].row_dimensions,
        column_dimensions=operands[0].column_dimensions,
        measure=operands[0].measure, position=operands[0].position,
        # Report type is not in the canonical contract. Raw text must not
        # override a canonical period with a contradictory annual filing lock.
        report_type="", missing_dimensions=missing,
        clarification_required=bool(missing),
        clarification_prompt=plan.clarification_prompt if missing else "",
        reasons=plan.reasons + ("canonical_obligation_applied",),
    )
