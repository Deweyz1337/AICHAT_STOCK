"""Repair only periods demonstrably contradicted by their admitted source cell."""
import argparse
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import sys
from decimal import Decimal

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'backend'))
os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings_chat_r2_e2e')
import django
django.setup()
from django.conf import settings
from django.db import transaction
from ai_chat.models import LocalStructuredFinancialFact as Fact
from ai_chat.infrastructure.local_structured import _period_from_cell, _cell_is_primary_value, PROJECTION_VERSION
from ai_knowledge.models import KnowledgeChunk


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--execute',action='store_true')
    args = parser.parse_args()
    out = ROOT/'output/general_refinement_20260913'
    path = out/('period_repair.applied.json' if args.execute else 'period_repair.plan.json')
    if args.execute and path.exists():
        raise SystemExit('Applied backup exists; inspect it before another mutation.')
    candidates = defaultdict(list)
    facts = Fact.objects.filter(tenant_key='public',corpus_id=settings.AI_KNOWLEDGE_CORPUS_ID)
    for row in facts.iterator(chunk_size=2000):
        stated = _period_from_cell({'column_path':[row.column_label]})
        if stated and stated != row.period_end and stated <= row.document_period_end:
            candidates[row.chunk_id].append((row,stated))
    changes, rejected = [], Counter()
    chunks = KnowledgeChunk.objects.filter(chunk_id__in=candidates,searchable=True,
        version__is_active=True,version__lifecycle='published',version__mechanical_acceptance='accepted',
        version__retrieval_acceptance='accepted',version__answer_acceptance='accepted').select_related('version')
    for chunk in chunks.iterator(chunk_size=50):
        contract = chunk.metadata.get('typed_table_contract_v2') or {}
        if not contract.get('searchable') or contract.get('validation_issues'):
            rejected['ineligible_contract'] += 1
            continue
        cells = {c.get('cell_id'):c for c in contract.get('cells') or []}
        for row,stated in candidates[chunk.chunk_id]:
            cell = cells.get(row.cell_id)
            if not cell or chunk.version.version_id != row.document_version_id or not _cell_is_primary_value(cell):
                rejected['cell_or_version_mismatch'] += 1
                continue
            if _period_from_cell(cell) != stated or Decimal(cell['normalized_value']) != row.value:
                rejected['source_disagrees'] += 1
                continue
            changes.append({'before':{f.attname:getattr(row,f.attname) for f in row._meta.fields},
                'after_period':stated,'source_column':cell.get('column_path')})
    def save(applied):
        path.write_text(json.dumps({'applied':applied,'changes':changes,'rejected':dict(rejected)},
            ensure_ascii=False,default=str,indent=2),encoding='utf-8')
    save(False)
    if args.execute:
        with transaction.atomic():
            for start in range(0,len(changes),500):
                group = changes[start:start+500]
                locked = {r.pk:r for r in facts.select_for_update().filter(pk__in=[c['before']['id'] for c in group])}
                updates = []
                for change in group:
                    old = change['before']
                    row = locked[old['id']]
                    if (row.period_end,row.value,row.cell_id) != (old['period_end'],old['value'],old['cell_id']):
                        raise RuntimeError('Projection changed during audit')
                    row.period_end = change['after_period']
                    row.projection_version = PROJECTION_VERSION
                    updates.append(row)
                Fact.objects.bulk_update(updates,['period_end','projection_version'],batch_size=500)
        save(True)
    print(json.dumps({'applied':args.execute,'candidate_rows':sum(map(len,candidates.values())),
        'verified_changes':len(changes),'tickers':len({c['before']['ticker'] for c in changes}),
        'period_pairs':dict(Counter(str(c['before']['period_end'])+' -> '+str(c['after_period']) for c in changes)),
        'rejected':dict(rejected)},ensure_ascii=False))


if __name__ == '__main__': main()
