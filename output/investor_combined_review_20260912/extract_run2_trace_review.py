import json
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent / 'investor_precision_50_20260912'
def short(v):
    if isinstance(v, list):
        if len(v) > 8:
            return {'length':len(v),'first':short(v[0])}
        return [short(i) for i in v]
    if isinstance(v, dict):
        return {k:short(x) for k,x in v.items() if k not in ('raw_text','markdown','table','tables','cells','text','quote','query_text','query','idempotency_key','source_lines','evidence','operands','trace','schema_version','planner_version','confidence','reasons','required_fields','clarification_prompt','object_type')}
    if isinstance(v, str) and len(v)>150:
        return v[:150]+'…'
    return v

def records(case):
    d=json.loads((BASE/(case+'.json')).read_text(encoding='utf-8'))
    tf=BASE/'traces'/(d['turn_id']+'.jsonl')
    return d, [(i,json.loads(l)) for i,l in enumerate(tf.read_text(encoding='utf-8').splitlines(),1)]

if __name__=='__main__':
    import sys
    low=int(sys.argv[1]); high=int(sys.argv[2])
    for f in sorted(BASE.glob('Q*.json')):
        if not low <= int(f.stem[1:].split('_')[0]) <= high:continue
        d,rs=records(f.stem)
        print('\n###',f.stem)
        for ln,r in rs:
            method=r['method']; event=r['event']
            if method=='ChatTurnRepository.conversation_context' and event=='return':
                print(ln,method,event,json.dumps(r['result'],ensure_ascii=False))
            elif method=='OpenAICompatibleSemanticPlanner.plan' and event=='call':
                print(ln,'semantic request',json.dumps({k:v for k,v in r['arguments'].items() if k!='request'}),json.dumps({k:v for k,v in r['arguments']['request'].items() if k in ('ticker','known_as_of','context')},ensure_ascii=False))
            elif event=='call' and any(method.endswith(x) for x in ('probe_coverage','fetch_facts','answer','iter_typed_tables')):
                print(ln,method,event,json.dumps(short(r['arguments']),ensure_ascii=False))
            elif event=='return' and any(method.endswith(x) for x in ('plan','resolve','execute_resolved','probe_coverage','fetch_facts')):
                print(ln,method,event,json.dumps(short(r.get('result')),ensure_ascii=False))
