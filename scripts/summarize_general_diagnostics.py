"""Summarize every saved diagnostic turn, including failures and empty answers."""
import json
import shutil
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'output/general_refinement_20260913'


def summarize(label, source):
    results = []
    for path in sorted((OUT / ('api_' + label)).glob('Q*.json')):
        saved = json.loads(path.read_text(encoding='utf-8'))
        snapshot = saved.get('snapshot', {}).get('body', {})
        answer = snapshot.get('answer') or {}
        turn = saved.get('turn_id')
        trace = source / f'{turn}.jsonl'
        events = [json.loads(l) for l in trace.read_text(encoding='utf-8').splitlines()] if trace.exists() else []
        if label == 'before' and trace.exists():
            target = OUT / 'traces_before' / trace.name
            target.parent.mkdir(exist_ok=True)
            shutil.copy2(trace, target)
        calls = Counter(e.get('method') for e in events if e.get('event') == 'call')
        planner = next((e for e in events if e.get('event') == 'return' and e.get('method') == 'OpenAICompatibleSemanticPlanner.plan'), {})
        normalized = next((e.get('result',[]) for e in events if e.get('event') == 'return' and e.get('method','').endswith('normalize_obligations')), [])
        results.append(dict(id=saved['id'], turn=turn, question=saved['question'], state=answer.get('state'),
            execution=saved.get('execution'),elapsed_ms=saved.get('elapsed_ms'),
            planner_ms=planner.get('elapsed_ms'),planner=planner.get('result'),
            obligations=normalized,hybrid_calls=calls['HybridKnowledgeSearchService.search'],
            structured_fetches=calls['LocalStructuredFinancialRepository.fetch_facts'],
            unresolved=sorted({reason for i in normalized for reason in (i.get('requirements') or {}).get('unresolved',[])}),
            answer=answer, evidence=snapshot.get('evidence', [])))
    return results


def main():
    before = summarize('before', ROOT/'output/obligation_integrity_20260913/traces_acceptance')
    after = summarize('after', OUT/'traces_after')
    rows = {'before':before,'after':after}
    for label in ('final','guard'):
        if (OUT/('api_'+label)).exists():
            rows[label] = summarize(label,OUT/('traces_'+label))
    (OUT/'turn_analysis.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
    text = ['# So sánh output các lượt kiểm thử', '', 'Các nhãn full/partial/insufficient do sản phẩm trả về, chưa phải điểm chính xác tài chính độc lập.', '', '| Câu | Trước | Sau | Hybrid trước/sau | Yêu cầu |', '|---|---|---|---|---|']
    indexed = {r['id']:r for r in before}
    for r in after:
        old = indexed.get(r['id'], {})
        text.append(f"| {r['id']} | {old.get('state','Chưa chạy')} | {r['state']} | {old.get('hybrid_calls','—')}/{r['hybrid_calls']} | {r['question']} |")
    for label, values in rows.items():
        text += ['', f'## Output đầy đủ: {label}', '']
        for r in values:
            text += [f"### {r['id']}: {r['question']}", '', f"Trạng thái: {r['state']}. Thời gian: {r['elapsed_ms']} ms. Turn: `{r['turn']}`." if 'turn' in r else f"Trạng thái: {r['state']}. Thời gian: {r['elapsed_ms']} ms.", '', r['answer'].get('text','Chưa có output.'), '']
    (OUT/'SO_SANH_OUTPUT.md').write_text('\n'.join(text),encoding='utf-8')
    print(json.dumps({label:{'count':len(v),'states':dict(Counter(r['state'] for r in v))} for label,v in rows.items()}))


if __name__ == '__main__': main()
