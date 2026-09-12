"""Verify the precision catalog's execution protocol and index adapter traces."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('directory', type=Path)
    args = parser.parse_args()
    p = args.directory
    catalog = json.loads((p / 'catalog.json').read_text(encoding='utf-8'))
    rows = [json.loads((p / (c['id'] + '.json')).read_text(encoding='utf-8')) for c in catalog]
    groups = defaultdict(list)
    index, call_counts, exceptions = [], Counter(), Counter()
    lines = ['# Tham số truy xuất và dữ liệu trả về', '',
        'Trace thu tại adapter của backend đang chạy. Không phải kết quả đối chiếu độc lập PDF.', '']
    for c, r in zip(catalog, rows):
        conversation = r['admission']['body'].get('conversation_id')
        group = c.get('conversation_group') or c['id']
        groups[group].append({'id': r['id'], 'conversation_id': conversation,
            'sent_conversation_id': r['request'].get('conversation_id')})
        trace = p / 'traces' / (r['turn_id'] + '.jsonl')
        events = [json.loads(l) for l in trace.read_text(encoding='utf-8').splitlines()]
        calls = [e for e in events if e['event'] == 'call']
        errors = [e for e in events if e['event'] == 'exception']
        call_counts.update(e['method'] for e in calls)
        exceptions.update((e.get('cause_type') or e['type']) for e in errors)
        idx = {'id': r['id'], 'turn_id': r['turn_id'], 'trace': str(trace.relative_to(p)),
            'adapter_call_count': len(calls), 'exceptions': errors}
        index.append(idx)
        lines += [f"## {r['id']}", '', r['question'], '', f"[Trace đầy đủ]({idx['trace']})", '']
        for e in calls:
            if any(name in e['method'] for name in ('conversation_context', 'fetch_facts', 'iter_typed_tables', 'SemanticPlanner.plan', 'FinancialQueryPlannerV2.plan')):
                lines += ['```json', json.dumps({'method': e['method'], 'arguments': e['arguments']}, ensure_ascii=False, indent=2), '```', '']
    grouped_checks = {}
    for name, turns in groups.items():
        grouped_checks[name] = bool(turns[0]['conversation_id']) and turns[0]['sent_conversation_id'] is None and all(
            t['conversation_id'] == turns[0]['conversation_id'] and t['sent_conversation_id'] == turns[0]['conversation_id']
            for t in turns[1:])
    summary = {'turn_count': len(rows), 'unique_cases': len({c.get('case_id', c['id']) for c in catalog}),
        'all_completed': all(r['execution'] == 'completed' for r in rows),
        'unique_turn_ids': len({r['turn_id'] for r in rows}), 'conversation_checks': grouped_checks,
        'unique_conversations': len({r['admission']['body'].get('conversation_id') for r in rows}),
        'groups_are_isolated': len({ts[0]['conversation_id'] for ts in groups.values()}) == len(groups),
        'adapter_calls': dict(call_counts), 'exception_causes': dict(exceptions),
        'Q22_known_as_of': next(r['request']['known_as_of'] for r in rows if r['id'] == 'Q22'),
        'trace_count': len(index)}
    for name, data in [('trace_index.json', index), ('protocol_validation.json', summary)]:
        (p / name).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    (p / 'tool_parameters.md').write_text('\n'.join(lines), encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False))
    assert len(rows) == 53 and summary['unique_cases'] == 50
    assert summary['all_completed'] and summary['unique_turn_ids'] == 53
    assert all(grouped_checks.values()) and summary['groups_are_isolated']
    assert summary['Q22_known_as_of'] == '2026-03-31'


if __name__ == '__main__': main()
