"""Audit/repair mislabelled gross inventory, with an immutable source equation.

Only existing net_inventories rows whose admitted table explicitly identifies
code 141 and proves 140 = 141 + 149 are relabelled. No source/index is rebuilt.
"""
import argparse
import json
import os
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings_chat_r2_e2e')
import django
django.setup()
from django.conf import settings
from django.db import transaction
from ai_chat.models import LocalStructuredFinancialFact
from ai_chat.infrastructure.local_structured import _fold, PROJECTION_VERSION, statement_row_codes
from ai_knowledge.models import KnowledgeChunk


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args()
    facts = LocalStructuredFinancialFact.objects.filter(tenant_key='public', corpus_id=settings.AI_KNOWLEDGE_CORPUS_ID, metric_key='net_inventories')
    chunks = KnowledgeChunk.objects.filter(chunk_id__in=facts.values('chunk_id'), searchable=True,
        version__is_active=True, version__lifecycle='published', version__mechanical_acceptance='accepted',
        version__retrieval_acceptance='accepted', version__answer_acceptance='accepted').select_related('version')
    changes = []
    for chunk in chunks.iterator(chunk_size=100):
        contract = chunk.metadata.get('typed_table_contract_v2') or {}
        if contract.get('table_family') != 'balance_sheet' or not contract.get('searchable') or contract.get('validation_issues'):
            continue
        codes = statement_row_codes(contract)
        cells = contract.get('cells') or []
        for row in facts.filter(chunk_id=chunk.chunk_id, document_version_id=chunk.version.version_id):
            cell = next((c for c in cells if c.get('cell_id') == row.cell_id), None)
            if not cell or codes.get(cell['row_index']) != {'141'} or 'hang ton kho' not in _fold(row.row_label):
                continue
            values = {}
            for c in cells:
                code = codes.get(c.get('row_index'), set())
                if (len(code) == 1 and c.get('role') == 'data' and c.get('status') == 'numeric'
                        and c.get('period') == cell.get('period') and c.get('column_path') == cell.get('column_path')
                        and c.get('unit') == cell.get('unit')):
                    try: values.setdefault(next(iter(code)), set()).add(Decimal(c['normalized_value']))
                    except (KeyError, InvalidOperation): pass
            if not all(len(values.get(k,set())) == 1 for k in ('140','141','149')):
                continue
            net, gross, provision = [next(iter(values[k])) for k in ('140','141','149')]
            if net != gross + provision or provision > 0 or row.value != gross:
                continue
            changes.append({'before': {f.attname:getattr(row,f.attname) for f in row._meta.fields},
                'after_metric':'inventory_at_cost','equation':f'{net} = {gross} + ({provision})'})
    output = ROOT / 'output/general_refinement_20260913'
    output.mkdir(exist_ok=True)
    # Write the full row snapshots before any update; do not overwrite a backup
    # of applied changes on a later idempotent run.
    path = output / ('inventory_repair.applied.json' if args.execute else 'inventory_repair.plan.json')
    if args.execute and path.exists():
        raise SystemExit('Applied backup already exists; inspect it before another mutation.')
    path.write_text(json.dumps({'execute_requested':args.execute,'applied':False,'changes':changes},default=str,ensure_ascii=False,indent=2),encoding='utf-8')
    if args.execute:
        with transaction.atomic():
            for change in changes:
                old = change['before']
                row = facts.select_for_update().get(pk=old['id'])
                if row.value != old['value'] or row.cell_id != old['cell_id']:
                    raise RuntimeError('Projection changed during audit')
                row.metric_key = 'inventory_at_cost'
                row.projection_version = PROJECTION_VERSION
                row.save(update_fields=['metric_key','projection_version'])
        path.write_text(json.dumps({'execute_requested':True,'applied':True,'changes':changes},default=str,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'candidate_rows':len(changes),'tickers':sorted({x['before']['ticker'] for x in changes}),'applied':args.execute},ensure_ascii=False))


if __name__ == '__main__': main()
