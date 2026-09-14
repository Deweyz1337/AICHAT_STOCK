"""Read-only inventory of explicit quarter/date contradictions in R1 projection.

Does not repair records or certify the source numbers. Review source cells before
using the proposed quarter date in a separate repair batch.
"""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings_chat_r2_e2e')
    import django
    django.setup()
    from ai_chat.models import LocalStructuredFinancialFact
    from ai_knowledge.application.source_temporal import explicit_quarter_period, column_period_conflicts
    rows, total, explicit = [], 0, 0
    for row in LocalStructuredFinancialFact.objects.all().values(
        'tenant_key', 'corpus_id', 'ticker', 'metric_key', 'period_end', 'column_label',
        'value', 'document_version_id', 'chunk_id', 'cell_id',
    ).iterator():
        total += 1
        stated = explicit_quarter_period((row['column_label'],))
        explicit += stated is not None
        if column_period_conflicts((row['column_label'],), row['period_end']):
            rows.append({**row, 'candidate_period_from_column': stated})
    result = dict(total_rows=total, explicit_quarter_rows=explicit, conflicting_rows=len(rows),
                  ticker_count=len({row['ticker'] for row in rows}),
                  by_metric=dict(Counter(row['metric_key'] for row in rows)), rows=rows,
                  policy='Read-only candidates; not source-reviewed repairs. Ambiguous or implicit column periods are outside this check.')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k != 'rows'}, ensure_ascii=False))


if __name__ == '__main__':
    main()
