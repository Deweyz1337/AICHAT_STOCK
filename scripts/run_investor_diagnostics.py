"""Capture independent investor questions through the real Chat v2 HTTP API.

No answer gold is inferred: completion and evidence presence are diagnostics only.
Each admitted turn is checkpointed before polling, so resume never resubmits it.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time
import uuid
from collections import Counter
from datetime import datetime, timezone
from http.cookiejar import LWPCookieJar
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPCookieProcessor, Request, build_opener
import subprocess


def save(path, data):
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    for attempt in range(5):
        try:
            temporary.replace(path)
            return
        except PermissionError:
            # Windows readers/indexers can briefly hold the destination open.
            # Retry the same atomic checkpoint, never the admitted chat turn.
            if attempt == 4:
                raise
            time.sleep(0.05 * (2 ** attempt))


def request(opener, base, method, path, payload=None, headers=None, timeout=30):
    started = time.monotonic()
    body = json.dumps(payload, ensure_ascii=False).encode() if payload is not None else None
    try:
        response = opener.open(Request(base + path, data=body, method=method,
            headers={'Accept': 'application/json', 'Content-Type': 'application/json', **(headers or {})}), timeout=timeout)
    except HTTPError as exc:
        response = exc
    except (URLError, OSError, TimeoutError) as exc:
        return {'http_status': 0, 'error': str(exc), 'elapsed_ms': round((time.monotonic()-started)*1000)}
    with response:
        raw = response.read().decode('utf-8', errors='replace')
        result = {'http_status': response.code, 'raw_body': raw,
                  'elapsed_ms': round((time.monotonic()-started)*1000)}
        try:
            result['body'] = json.loads(raw)
        except ValueError:
            pass
        return result


def body(response):
    value = response.get('body')
    return value if isinstance(value, dict) else {}


def report(directory, manifest):
    rows = [json.loads(p.read_text(encoding='utf-8')) for p in sorted(directory.glob('Q*.json'))]
    states, statuses, degradations, planner_errors, route_sets = (Counter() for _ in range(5))
    latencies = []
    lines = ['# Kết quả kiểm thử câu hỏi nhà đầu tư', '',
        f"Mốc thông tin: {manifest['known_as_of']}. Tổng câu hỏi: {manifest['case_count']}.", '',
        'Đây là chẩn đoán vận hành; chưa chấm tính đúng của số liệu. Cần đối chiếu tài liệu gốc, kỳ báo cáo, đơn vị, phạm vi hợp nhất và độ đầy đủ.', '']
    review = []
    for row in rows:
        snapshot = body(row.get('snapshot', {}))
        answer = snapshot.get('answer') or {}
        state = answer.get('state')
        evidence = snapshot.get('evidence') or []
        routing = answer.get('routing') or {}
        planner = routing.get('semantic_planner') or {}
        if planner.get('error_type'): planner_errors[planner['error_type']] += 1
        route_sets['+'.join(routing.get('attempted_routes') or []) or 'none'] += 1
        if row.get('elapsed_ms') is not None: latencies.append(row['elapsed_ms'])
        statuses[row.get('execution', 'unknown')] += 1
        states[str(state)] += 1
        degradations[str(answer.get('degradation'))] += 1
        flags = []
        if row.get('execution') != 'completed': flags.append('execution_failure_or_pending')
        if state in {'full', 'partial', 'conditional'} and not evidence: flags.append('answer_without_evidence')
        if state != 'full': flags.append('inspect_coverage_or_clarification')
        if planner.get('error_type'): flags.append('semantic_planner_error')
        if state == 'full' and not routing.get('coverage_qualified_routes'):
            flags.append('full_without_qualified_route')
        review.append({'id': row['id'], 'question': row['question'], 'flags': flags,
            'financial_correctness': 'unreviewed', 'source_period_units_scope': 'unreviewed',
            'completeness': 'unreviewed', 'root_cause': '', 'review_notes': ''})
        lines.extend([f"## {row['id']}", '', row['question'], '',
            f"- Thực thi: {row.get('execution')}; trạng thái trả lời: {state}; số bằng chứng: {len(evidence)}",
            f"- Turn: {snapshot.get('turn_id') or row.get('turn_id')}; thời gian: {row.get('elapsed_ms')} ms",
            f"- Degradation: {answer.get('degradation')}", '', answer.get('text') or '(Không có câu trả lời)', '',
            '```json', json.dumps({'routing': answer.get('routing'), 'error': snapshot.get('error'),
                'evidence': evidence}, ensure_ascii=False, indent=2), '```', ''])
    summary = {'total_questions': manifest['case_count'], 'recorded': len(rows),
        'execution': dict(statuses), 'answer_states': dict(states), 'degradations': dict(degradations),
        'semantic_planner_errors': dict(planner_errors), 'attempted_route_sets': dict(route_sets),
        'latency_ms': {'min': min(latencies, default=0), 'max': max(latencies, default=0),
            'mean': round(sum(latencies)/len(latencies)) if latencies else 0},
        'review_flags': dict(Counter(flag for row in review for flag in row['flags'])),
        'financial_truth': 'not_graded'}
    save(directory / 'summary.json', summary)
    # Reviewer-owned annotations are deliberately never overwritten.
    save(directory / 'review_queue.generated.json', review)
    (directory / 'answers.md').write_text('\n'.join(lines), encoding='utf-8')
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('catalog', type=Path, help='UTF-8 text; one question per nonempty line')
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--base-url', default='http://127.0.0.1:8001')
    parser.add_argument('--origin', help='Browser origin to reproduce proxy/CSRF checks, e.g. http://127.0.0.1:5177')
    parser.add_argument('--known-as-of', default='2026-09-12')
    parser.add_argument('--turn-timeout', type=float, default=180)
    parser.add_argument('--limit', type=int)
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--allow-lexical', action='store_true', help='Explicit lexical baseline only; normal runs require live hybrid readiness')
    args = parser.parse_args()
    if args.turn_timeout <= 0 or (args.limit is not None and args.limit < 1):
        parser.error('timeouts and limits must be positive')
    datetime.strptime(args.known_as_of, '%Y-%m-%d')
    source_lines = [line.strip() for line in args.catalog.read_text(encoding='utf-8-sig').splitlines() if line.strip()]
    structured = args.catalog.suffix == '.jsonl'
    cases = [json.loads(line) for line in source_lines] if structured else [
        {'id': f'Q{i:03}', 'question': q} for i, q in enumerate(source_lines, 1)]
    if args.limit: cases = cases[:args.limit]
    if not cases: parser.error('empty catalog')
    import re
    if len({c['id'] for c in cases}) != len(cases) or any(not re.fullmatch(r'Q[0-9]+(?:_[0-9]+)?', c['id']) for c in cases):
        parser.error('case IDs must be unique Q-number IDs')
    digest_input = json.dumps(cases, ensure_ascii=False, sort_keys=True) if structured else '\n'.join(c['question'] for c in cases)
    digest = hashlib.sha256(digest_input.encode()).hexdigest()
    directory = args.output_dir
    directory.mkdir(parents=True, exist_ok=True)
    (directory / '.gitignore').write_text('session.cookies.local\n', encoding='utf-8')
    manifest_path = directory / 'manifest.json'
    if manifest_path.exists():
        if not args.resume: parser.error('output exists: choose a new directory or --resume')
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        if (manifest['catalog_sha256'], manifest['known_as_of'], manifest['base_url']) != (digest, args.known_as_of, args.base_url):
            parser.error('resume configuration differs from original run')
        if manifest.get('origin') != args.origin:
            parser.error('resume Origin differs from original run')
    else:
        manifest = {'schema': 'investor-diagnostics/v1', 'run_id': uuid.uuid4().hex,
            'started_at': datetime.now(timezone.utc).isoformat(), 'catalog_sha256': digest,
            'case_count': len(cases), 'known_as_of': args.known_as_of, 'base_url': args.base_url,
            'origin': args.origin,
            'conversation_policy': 'catalog_groups' if structured else 'independent_single_turn',
            'git_sha': subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip(),
            'git_status': subprocess.check_output(['git', 'status', '--short'], text=True),
            'tracked_diff_sha256': hashlib.sha256(subprocess.check_output(['git', 'diff', 'HEAD'])).hexdigest(),
            'runner_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            'runtime_profile': 'Record server configuration separately; HTTP does not prove deployment profile.'}
        save(manifest_path, manifest)
        save(directory / 'catalog.json', cases)
    jar = LWPCookieJar(str(directory / 'session.cookies.local'))
    if args.resume and Path(jar.filename).exists(): jar.load(ignore_discard=True, ignore_expires=True)
    opener = build_opener(HTTPCookieProcessor(jar))
    readiness = request(opener, args.base_url, 'GET', '/ready/')
    save(directory / 'retrieval_readiness.json', readiness)
    retrieval = body(readiness).get('retrieval') or {}
    if readiness['http_status'] != 200 or (not args.allow_lexical and (retrieval.get('mode') != 'hybrid' or not retrieval.get('ok'))):
        print(json.dumps({'hybrid_preflight_failed': readiness}, ensure_ascii=False))
        return 2
    bootstrap = request(opener, args.base_url, 'GET', '/api/v2/ai/chat/capabilities')
    save(directory / 'preflight.json', bootstrap)
    csrf = next((c.value for c in jar if c.name == 'csrftoken'), None)
    if bootstrap['http_status'] != 200 or not csrf:
        print(json.dumps({'preflight_failed': bootstrap, 'output': str(directory)}, ensure_ascii=False))
        return 2
    jar.save(ignore_discard=True, ignore_expires=True)
    conversations = {}
    for index, case in enumerate(cases, 1):
        question = case['question']
        group = case.get('conversation_group')
        path = directory / (case['id'] + '.json')
        row = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {
            **case,
            'idempotency_key': f"investor-{manifest['run_id']}-{index}", 'polls': []}
        prior_conversation = body(row.get('admission', {})).get('conversation_id')
        if group and prior_conversation: conversations[group] = prior_conversation
        if row.get('execution') in {'completed', 'failed', 'cancelled', 'admission_error'}:
            if group and row.get('execution') != 'completed':
                raise SystemExit(f"Cannot continue conversation after failed case {case['id']}")
            continue
        started = time.monotonic()
        if not row.get('turn_id'):
            row['request'] = {'text': question, 'known_as_of': case.get('known_as_of', args.known_as_of),
                'locale': 'vi', 'idempotency_key': row['idempotency_key']}
            if group and group in conversations:
                row['request']['conversation_id'] = conversations[group]
            save(path, row)
            row['admission'] = request(opener, args.base_url, 'POST', '/api/v2/ai/chat/turns', row['request'],
                {'X-CSRFToken': csrf, 'Idempotency-Key': row['idempotency_key'],
                 'Origin': args.origin or args.base_url.rstrip('/')})
            row['turn_id'] = body(row['admission']).get('turn_id')
            if group and body(row['admission']).get('conversation_id'):
                conversations[group] = body(row['admission'])['conversation_id']
            if not row['turn_id']:
                row['execution'] = 'admission_error' if row['admission']['http_status'] else 'admission_unknown'
            save(path, row)
            jar.save(ignore_discard=True, ignore_expires=True)
        if row.get('turn_id'):
            # Local inline execution starts on SSE subscription; production also
            # exposes events here. Persist the untruncated stream before polling.
            row['events'] = request(opener, args.base_url, 'GET',
                f"/api/v2/ai/chat/turns/{row['turn_id']}/events", timeout=args.turn_timeout)
            save(path, row)
            while True:
                snapshot = request(opener, args.base_url, 'GET', f"/api/v2/ai/chat/turns/{row['turn_id']}")
                row['snapshot'] = snapshot
                status = body(snapshot).get('status')
                row['polls'].append({'http_status': snapshot['http_status'], 'status': status,
                    'at': datetime.now(timezone.utc).isoformat()})
                row['execution'] = status if status in {'completed', 'failed', 'cancelled'} else 'pending'
                row['elapsed_ms'] = round((time.monotonic()-started)*1000)
                save(path, row)
                if row['execution'] != 'pending': break
                if time.monotonic()-started >= args.turn_timeout:
                    row['execution'] = 'timeout_pending'
                    save(path, row)
                    break
                time.sleep(1)
        summary = report(directory, manifest)
        print(json.dumps({'progress': f'{index}/{len(cases)}', 'id': row['id'],
            'execution': row.get('execution'), 'state': (body(row.get('snapshot', {})).get('answer') or {}).get('state')}, ensure_ascii=False), flush=True)
        # Do not flood an unavailable backend or leave many unfinished turns.
        if row.get('execution') in {'timeout_pending', 'admission_unknown', 'admission_error'}: return 2
        if group and row.get('execution') != 'completed': return 2
        time.sleep(2.5)
    print(json.dumps(report(directory, manifest), ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
