"""Offline cross-layer audit; no provider calls or corpus mutations.

The operation grid is a compatibility inventory, not a financial accuracy score.
Metric probes exercise every registered metric with scope/period variations.
"""
import argparse
from collections import Counter
from dataclasses import asdict
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.test_sqlite_settings')
    import django
    django.setup()
    from ai_chat.application.semantic_planning import ALLOWED_OPERATIONS, validate_semantic_plan
    from ai_chat.application.request_normalization import normalize_obligations
    from ai_chat.application.planned_execution import _NUMERIC_OPERATIONS, _SOURCE_OPERATIONS
    from ai_chat.domain.contracts import TurnRequest, Obligation
    from ai_chat.infrastructure.canonical_retrieval import canonical_table_plan
    from ai_knowledge.application.query_planner_v2 import FinancialQueryPlannerV2
    from clawdata.financial_facts import METRICS

    args.output_dir.mkdir(parents=True, exist_ok=True)
    grid = []
    for kind in ('structured_fact', 'document_fact', 'relationship', 'education'):
        for operation in sorted(ALLOWED_OPERATIONS):
            query = 'Doanh thu thuần của DGW năm 2025'
            raw = dict(kind=kind, concept_id='net_revenue' if kind in {'structured_fact', 'document_fact'} else 'associates',
                operation=operation, period='2025', entities=['DGW'],
                relation_predicates=['HAS_ASSOCIATE'] if kind == 'relationship' else [])
            plan = validate_semantic_plan({'confidence': 1, 'obligations': [raw]}, query_text=query, resolved_tickers=('DGW',))
            item = normalize_obligations(TurnRequest(query, 'audit'), plan.obligations)[0]
            req = item.requirements
            row = dict(kind=kind, provider_operation=operation, normalized_operation=req.operation if req else None,
                unresolved=list(req.unresolved) if req else [], metric_calculator_accepts=(req.operation in _NUMERIC_OPERATIONS | _SOURCE_OPERATIONS) if req and req.metric_keys else None)
            if kind == 'document_fact' and req:
                try:
                    typed = canonical_table_plan(FinancialQueryPlannerV2(), query, ticker='DGW', locale='vi', requirements=req, periods=('2025-12-31',))
                    row['typed_operation'] = typed.operation.value
                except ValueError as error:
                    row['typed_rejection'] = str(error)
            grid.append(row)

    metrics = []
    for spec in METRICS:
        for wording in dict.fromkeys((spec.label, *spec.aliases)):
            for period, scope in (('2025', 'hợp nhất'), ('2024', 'riêng lẻ')):
                query = f'{wording} của DGW năm {period} theo báo cáo {scope} là bao nhiêu?'
                item = normalize_obligations(TurnRequest(query, 'audit'), (
                    Obligation('metric', 'structured_fact', ('DGW',), concept_id=spec.key, period=period),))[0]
                req = item.requirements
                metrics.append(dict(metric=spec.key, wording=wording, period=period, scope=scope,
                    actual_metrics=req.metric_keys, actual_scope=req.requested_scope,
                    actual_periods=[str(d) for d in req.requested_periods], unresolved=req.unresolved,
                    retains_requested_metric=spec.key in req.metric_keys))

    summary = dict(metric_count=len(METRICS), metric_probes=len(metrics), operation_combinations=len(grid),
        metric_probe_misses=sum(not r['retains_requested_metric'] for r in metrics),
        metric_probe_unresolved=sum(bool(r['unresolved']) for r in metrics),
        unresolved_by_reason=dict(Counter(reason for r in metrics for reason in r['unresolved'])),
        interpretation='Compatibility/normalization checks, not independent financial gold; cross-kind operation rows include intentionally nonsensical combinations.')
    for name, data in (('operation_matrix', grid), ('metric_matrix', metrics), ('contract_summary', summary)):
        (args.output_dir / f'{name}.json').write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == '__main__':
    main()
