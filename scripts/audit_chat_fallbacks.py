"""Audit request preservation with the provider absent; no hand-supplied concept.

Complements audit_chat_contracts.py, whose registry probes inject the correct
concept. The two suites answer different questions and must not be conflated.
"""
import argparse
from collections import Counter
from dataclasses import asdict
import json
import os
from pathlib import Path
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.test_sqlite_settings')
    import django
    django.setup()
    from ai_chat.application.routing import ObligationCompiler
    from ai_chat.application.request_normalization import normalize_obligations
    from ai_chat.domain.contracts import TurnRequest
    from clawdata.financial_facts import METRICS
    rows = []
    for spec in METRICS:
        for wording in dict.fromkeys((spec.label, *spec.aliases)):
            query = f'{wording} của DGW năm 2025 theo báo cáo hợp nhất là bao nhiêu?'
            req = TurnRequest(query, 'fallback-audit')
            items = normalize_obligations(req, ObligationCompiler().compile(req, tickers=('DGW',)))
            assigned = {m for item in items if item.requirements for m in item.requirements.metric_keys}
            gaps = sorted({r for item in items if item.requirements for r in item.requirements.unresolved})
            rows.append(dict(metric=spec.key, wording=wording, retained=spec.key in assigned,
                             unresolved=gaps, obligations=[asdict(item) for item in items]))
    scenarios = []
    patterns = [
        '{ticker} có khoản phải thu nào tăng nhanh hơn doanh thu, và thay đổi đó được giải thích thế nào?',
        'Hiện có bao nhiêu công ty đang nắm giữ cổ phiếu {ticker}?',
        'Tồn kho của {ticker} năm 2025 là bao nhiêu, thay đổi thế nào so với năm 2024?',
        '{ticker} có những công ty con và công ty liên kết nào đóng góp lớn vào kết quả kinh doanh?',
    ]
    for ticker in ('VIC', 'HPG', 'MSN', 'TCB', 'FPT', 'DGW'):
        for pattern in patterns:
            query = pattern.format(ticker=ticker)
            req = TurnRequest(query, 'fallback-complex')
            items = normalize_obligations(req, ObligationCompiler().compile(req, tickers=(ticker,)))
            scenarios.append(dict(question=query, obligations=[asdict(item) for item in items]))
    result = dict(registry_probes=len(rows), metric_lost=sum(not r['retained'] for r in rows),
                  with_unresolved=sum(bool(r['unresolved']) for r in rows),
                  reasons=dict(Counter(g for r in rows for g in r['unresolved'])),
                  complex_scenarios=len(scenarios), rows=rows, scenarios=scenarios,
                  limitation='Offline request preservation only; no retrieval, provider call or financial truth grading.')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k not in {'rows','scenarios'}}, ensure_ascii=False))


if __name__ == '__main__':
    main()
