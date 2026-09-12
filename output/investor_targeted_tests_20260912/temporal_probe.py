"""Two executor calls with a recording port: tests horizon propagation, not financial truth."""
from dataclasses import asdict
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))
os.environ['DJANGO_SETTINGS_MODULE']='config.settings_chat_r2_e2e'
import django
django.setup()
from ai_chat.application.executor import DeterministicExecutor
from ai_chat.domain.contracts import TurnRequest, AuthorizationContext
from ai_chat.domain.intent import resolve_temporal_intent
from clawdata.financial_facts import resolve_metric_keys


class Recorder:
    def __init__(self): self.calls=[]
    def ticker_universe(self): return {'FPT'}
    def resolve_metric_keys(self,text): return resolve_metric_keys(None,user_message=text)
    def fetch_facts(self,ticker,metric_keys,as_of):
        self.calls.append({'ticker':ticker,'metric_keys':metric_keys,'as_of':as_of})
        return {'facts':[], 'missing_metrics':metric_keys}


def main():
    rows=[]
    text='Doanh thu thuần năm 2025 của FPT là bao nhiêu?'
    for horizon in ['2026-03-31','2026-09-12']:
        repository=Recorder()
        result=DeterministicExecutor(repository).execute(
            TurnRequest(text=text,idempotency_key='horizon-probe',ticker='FPT',capability_id='financial_fact',known_as_of=horizon),
            AuthorizationContext(tenant_key='public',principal_id='offline-test'))
        rows.append({'known_as_of':horizon,'temporal_intent':asdict(resolve_temporal_intent(text,horizon)),
            'financial_port_calls':repository.calls,'answer_state':result.state})
    assert all(len(r['financial_port_calls'])==1 for r in rows)
    out={'experiment':'same observation period, two knowledge horizons', 'calls':rows,
        'financial_port_inputs_identical':rows[0]['financial_port_calls']==rows[1]['financial_port_calls'],
        'conclusion':'Horizon parsed but not supplied to financial port; no actual future-source leak tested.',
        'scope':'Real executor; recording repository with no facts; no database writes or provider calls.'}
    (Path(__file__).parent/'temporal_probe.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(out,ensure_ascii=False))


if __name__=='__main__':main()
