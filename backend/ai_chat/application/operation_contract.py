"""Shared planner vocabulary and domain-specific normalization.

Recognition is not a promise of execution: unsupported domain operations stay
explicit so a handler cannot quietly replace them with a point lookup.
"""
ALLOWED_OPERATIONS = frozenset({
    'lookup', 'define', 'coordinate', 'history', 'complete_set', 'set_intersection',
    'set_difference', 'count', 'count_compare', 'temporal_diff', 'comparison',
    'period_comparison', 'percentage_change', 'ratio', 'difference', 'reconciliation',
    'aggregation', 'ranking', 'breakdown', 'list', 'multi_lookup', 'source_arbitration',
    'maximum', 'minimum',
})
FINANCIAL_OPERATIONS = frozenset({
    'lookup', 'multi_lookup', 'comparison', 'period_comparison', 'aggregation',
    'ranking', 'breakdown', 'list', 'set_intersection', 'set_difference',
    'source_arbitration', 'difference', 'percentage_change', 'sum', 'ratio',
})

# A source relation is collected as evidence and reconciled by the source
# comparison contract. It must never be mistaken for numeric comparison.
SOURCE_COMPARISON_OPERATIONS = frozenset({'source_arbitration'})


def canonical_operation(kind: str, operation: str, requested: str) -> str:
    if kind in {'structured_fact', 'document_fact', 'comparison'}:
        if operation == 'temporal_diff' and requested in {'difference', 'percentage_change', 'comparison', 'period_comparison'}:
            return 'percentage_change' if requested == 'percentage_change' else 'difference'
        if operation in {'maximum', 'minimum'} and requested == 'ranking':
            return 'ranking'
    return operation
