"""Local-only instrumented Chat server; capture adapter inputs/outputs per turn.

Uses the existing E2E profile. Wrappers do not change returned values or errors.
No credentials, request headers or authorization objects are serialized.
"""
import argparse
from contextvars import ContextVar
from dataclasses import fields, is_dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from functools import wraps
import inspect
import json
import os
from pathlib import Path
import sys
import time
import uuid

TRACE = ContextVar('investor_trace', default=None)


def serial(value):
    if value is None or isinstance(value, (str, int, float, bool)): return value
    if isinstance(value, (date, datetime, Decimal, uuid.UUID)): return str(value)
    if isinstance(value, Enum): return value.value
    if is_dataclass(value): return {f.name: serial(getattr(value, f.name)) for f in fields(value)}
    if isinstance(value, dict):
        return {str(k): serial(v) for k, v in value.items()
                if str(k).lower() not in {'auth', 'password', 'api_key', 'authorization', 'cookie', 'principal_id'}}
    if isinstance(value, (list, tuple, set)): return [serial(v) for v in value]
    # Do not introspect arbitrary objects (sessions, clients, ORM state).
    return {'object_type': type(value).__name__, 'id': str(getattr(value, 'pk', ''))}


def wrap(cls, method):
    original = getattr(cls, method)
    signature = inspect.signature(original)
    @wraps(original)
    def observed(*args, **kwargs):
        stream = TRACE.get()
        if stream is None: return original(*args, **kwargs)
        call_id = uuid.uuid4().hex
        bound = signature.bind(*args, **kwargs)
        arguments = {k: serial(v) for k, v in bound.arguments.items() if k not in {'self', 'auth'}}
        def emit(data):
            stream.write(json.dumps({'call_id': call_id, 'method': f'{cls.__name__}.{method}', **data}, ensure_ascii=False) + '\n')
            stream.flush()
        started = time.monotonic()
        emit({'event': 'call', 'arguments': arguments})
        try:
            result = original(*args, **kwargs)
        except Exception as exc:
            # Exception text may contain URLs/credentials; retain only types/codes.
            emit({'event': 'exception', 'type': type(exc).__name__,
                  'cause_type': type(exc.__cause__).__name__ if exc.__cause__ else None})
            raise
        emit({'event': 'return', 'result': serial(result), 'elapsed_ms': round((time.monotonic()-started)*1000)})
        return result
    setattr(cls, method, observed)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--trace-dir', type=Path, required=True)
    parser.add_argument('--port', type=int, default=8002)
    args = parser.parse_args()
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
    os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings_chat_r2_e2e'
    import django
    django.setup()
    from django.conf import settings
    from ai_chat.application.service import ChatApplicationService
    from ai_chat.infrastructure.repository import ChatTurnRepository
    from ai_chat.infrastructure.local_structured import LocalStructuredFinancialRepository
    from ai_chat.infrastructure.knowledge import DjangoFinancialNoteKnowledgeRepositoryV2
    from ai_chat.infrastructure.graph import DjangoRelationshipKnowledgeRepository
    from ai_chat.infrastructure.semantic_planner import OpenAICompatibleSemanticPlanner
    from ai_knowledge.infrastructure.repository import DjangoKnowledgeSearchRepository
    from ai_knowledge.application.query_planner_v2 import FinancialQueryPlannerV2
    from ai_knowledge.application.coordinate_resolver import FinancialCoordinateResolver
    from ai_knowledge.application.table_execution import FinancialTableExecutor
    args.trace_dir.mkdir(parents=True, exist_ok=True)
    targets = [(ChatTurnRepository, ['conversation_context']),
        (LocalStructuredFinancialRepository, ['fetch_facts', 'probe_coverage']),
        (DjangoFinancialNoteKnowledgeRepositoryV2, ['answer', 'probe_coverage']),
        (DjangoRelationshipKnowledgeRepository, ['answer', 'probe_coverage']),
        (OpenAICompatibleSemanticPlanner, ['plan']),
        (DjangoKnowledgeSearchRepository, ['iter_typed_tables', 'search']),
        (FinancialQueryPlannerV2, ['plan']), (FinancialCoordinateResolver, ['resolve']),
        (FinancialTableExecutor, ['execute', 'execute_resolved'])]
    captured = []
    for cls, methods in targets:
        for method in methods:
            if hasattr(cls, method):
                wrap(cls, method)
                captured.append(f'{cls.__name__}.{method}')
    original = ChatApplicationService.run
    @wraps(original)
    def run(self, auth, turn):
        with (args.trace_dir / f'{turn.pk}.jsonl').open('a', encoding='utf-8') as stream:
            token = TRACE.set(stream)
            try: return original(self, auth, turn)
            finally: TRACE.reset(token)
    ChatApplicationService.run = run
    keys = ['AI_CHAT_V2_ASYNC_EXECUTION', 'AI_CHAT_LOCAL_FIXTURES', 'AI_CHAT_LOCAL_STRUCTURED_R1',
        'AI_CHAT_R2_DOCUMENT_ENABLED', 'AI_CHAT_R3_RELATIONSHIP_ENABLED', 'AI_KNOWLEDGE_CORPUS_ID',
        'AI_CHAT_SEMANTIC_PLANNER_ENABLED', 'AI_CHAT_SEMANTIC_PLANNER_MODE', 'AI_CHAT_SEMANTIC_PLANNER_MODEL']
    (args.trace_dir / 'profile.json').write_text(json.dumps({'settings_module': os.environ['DJANGO_SETTINGS_MODULE'],
        'settings': {k: getattr(settings, k, None) for k in keys}, 'captured_methods': captured,
        'limitations': 'Adapter outputs are not independent PDF gold. No SQL wire trace, auth or browser test.'}, indent=2), encoding='utf-8')
    import uvicorn
    uvicorn.run('config.asgi:application', host='127.0.0.1', port=args.port)


if __name__ == '__main__': main()
