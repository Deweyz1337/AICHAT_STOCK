"""One bounded real planner probe, emitting no credentials or exception text."""
import argparse
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))
os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings_chat_r2_e2e'
import django
django.setup()
from django.conf import settings
from ai_chat.infrastructure.semantic_planner import OpenAICompatibleSemanticPlanner
from ai_chat.domain.contracts import TurnRequest


def exception_tree(exc, seen=None):
    seen = seen or set()
    if id(exc) in seen: return None
    seen.add(id(exc))
    result = {'type': type(exc).__name__}
    response = getattr(exc, 'response', None)
    if response is not None:
        result['http_status'] = response.status_code
        # Record structured codes only, never provider messages/headers.
        try:
            error = response.json().get('error')
            if isinstance(error, dict):
                import re
                result['provider_error'] = {k: v for k, v in error.items()
                    if k in {'code', 'type'} and isinstance(v, str) and re.fullmatch(r'[A-Za-z0-9_.-]{1,80}', v)}
        except Exception: pass
    for attr in ['errno', 'winerror']:
        value = getattr(exc, attr, None)
        if isinstance(value, int): result[attr] = value
    children = []
    for value in [exc.__cause__, exc.__context__, getattr(exc, 'reason', None), *exc.args]:
        if isinstance(value, BaseException):
            child = exception_tree(value, seen)
            if child: children.append(child)
    if children: result['causes'] = children
    return result


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--label', required=True)
    args=parser.parse_args()
    url=urlsplit(settings.AI_CHAT_SEMANTIC_PLANNER_BASE_URL)
    data={'label': args.label, 'git_sha':subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),
        'endpoint_fingerprint':hashlib.sha256(f'{url.scheme}://{url.netloc}{url.path}'.encode()).hexdigest(),
        'model':settings.AI_CHAT_SEMANTIC_PLANNER_MODEL,
        'proxy_variables_present':[k for k in ('HTTP_PROXY','HTTPS_PROXY','ALL_PROXY') if os.getenv(k)],
        'credential_configured':bool(settings.AI_CHAT_SEMANTIC_PLANNER_API_KEY)}
    try:
        addresses=socket.getaddrinfo(url.hostname,url.port or 443,type=socket.SOCK_STREAM)
        data['dns']={'resolved':bool(addresses),'address_count':len(addresses)}
    except Exception as exc:data['dns']={'resolved':False,'exception':exception_tree(exc)}
    planner=OpenAICompatibleSemanticPlanner(base_url=settings.AI_CHAT_SEMANTIC_PLANNER_BASE_URL,
        api_key=settings.AI_CHAT_SEMANTIC_PLANNER_API_KEY, model=settings.AI_CHAT_SEMANTIC_PLANNER_MODEL,
        timeout_sec=12,max_output_tokens=512)
    start=time.monotonic()
    try:
        result=planner.plan(TurnRequest(text='Doanh thu thuần năm 2025 của FPT là bao nhiêu?',
            idempotency_key='targeted-provider-probe',known_as_of='2026-09-12',locale='vi'),tickers=('FPT',))
        data.update(status='success',result=asdict(result))
    except Exception as exc:data.update(status='error',exception=exception_tree(exc))
    data['elapsed_ms']=round((time.monotonic()-start)*1000)
    target=Path(__file__).parent/f'provider_{args.label}.json'
    target.write_text(json.dumps(data,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
    print(json.dumps(data,ensure_ascii=False,default=str))


if __name__=='__main__':main()
