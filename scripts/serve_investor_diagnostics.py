"""Local-only instrumented Chat server; capture adapter inputs/outputs per turn.

Uses the existing E2E profile. Wrappers do not change returned values or errors.
No credentials, request headers or authorization objects are serialized.
"""
import argparse
from contextlib import ExitStack
from contextvars import ContextVar
from dataclasses import fields, is_dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from enum import Enum
from functools import wraps
import inspect
import hashlib
import json
import os
from pathlib import Path
import sys
import time
import uuid

TRACE = ContextVar('investor_trace', default=None)
TRACE_STACK = ContextVar('investor_trace_stack', default=())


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
        parents = TRACE_STACK.get()
        bound = signature.bind(*args, **kwargs)
        arguments = {k: serial(v) for k, v in bound.arguments.items() if k not in {'self', 'auth'}}
        def emit(data):
            stream.write(json.dumps({'call_id': call_id, 'parent_call_id': parents[-1] if parents else None,
                'depth': len(parents), 'at_utc': datetime.now(timezone.utc).isoformat(),
                'method': f'{cls.__name__}.{method}', **data}, ensure_ascii=False) + '\n')
            stream.flush()
        started = time.monotonic()
        emit({'event': 'call', 'arguments': arguments})
        stack_token = TRACE_STACK.set((*parents, call_id))
        try:
            result = original(*args, **kwargs)
        except Exception as exc:
            # Exception text may contain URLs/credentials; retain only types/codes.
            emit({'event': 'exception', 'type': type(exc).__name__,
                  'cause_type': type(exc.__cause__).__name__ if exc.__cause__ else None})
            raise
        finally:
            TRACE_STACK.reset(stack_token)
        emit({'event': 'return', 'result': serial(result), 'elapsed_ms': round((time.monotonic()-started)*1000)})
        return result
    setattr(cls, method, observed)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--trace-dir', type=Path, required=True)
    parser.add_argument('--port', type=int, default=8002)
    parser.add_argument('--deep', action='store_true', help='Trace request contracts, execution, publication and SQL templates (no SQL parameters or credentials).')
    parser.add_argument('--observe-function', action='append', default=[], metavar='MODULE:NAME',
        help='Additionally observe a module-level function without enabling the full deep profile; repeat for multiple functions.')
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
    from ai_chat.infrastructure.hybrid_retrieval import ChatHybridSearchRepository
    from ai_chat.runtime import runtime_status
    readiness = runtime_status(probe_broker=False)
    if not readiness["ready"]:
        raise RuntimeError(f"Chat diagnostics dependencies are not ready: {readiness}")
    args.trace_dir.mkdir(parents=True, exist_ok=True)
    targets = [(ChatTurnRepository, ['conversation_context']),
        (ChatHybridSearchRepository, ['search_text', 'search_typed_tables']),
        (LocalStructuredFinancialRepository, ['fetch_facts', 'probe_coverage']),
        (DjangoFinancialNoteKnowledgeRepositoryV2, ['answer', 'probe_coverage']),
        (DjangoRelationshipKnowledgeRepository, ['answer', 'probe_coverage']),
        (OpenAICompatibleSemanticPlanner, ['plan']),
        (DjangoKnowledgeSearchRepository, ['iter_typed_tables', 'search']),
        (FinancialQueryPlannerV2, ['plan']), (FinancialCoordinateResolver, ['resolve']),
        (FinancialTableExecutor, ['execute', 'execute_resolved'])]
    captured = []
    if args.deep:
        from ai_chat.application.routing import EntityResolver, InputNormalizer, ObligationCompiler, CoverageResolver, AutomaticRoutePlanner
        from ai_chat.application.executor import DeterministicExecutor
        from ai_chat.infrastructure.hybrid_retrieval import LocalQueryEncoder
        from ai_chat.application.qualitative_documents import ExtractiveDocumentAdapter
        from ai_knowledge.application.hybrid import HybridKnowledgeSearchService
        from ai_knowledge.infrastructure.repository import DjangoKnowledgeVectorSearchRepository
        targets += [(EntityResolver, ['resolve_tickers']), (InputNormalizer, ['text', 'tickers']),
            (ObligationCompiler, ['compile']), (CoverageResolver, ['candidates']), (AutomaticRoutePlanner, ['plan']),
            (DeterministicExecutor, ['execute', '_execute_canonical', '_execute_document', '_answer_from_financial_payload']),
            (ChatTurnRepository, ['mark_running', 'save_intent_context', 'publish', 'fail']),
            (ChatApplicationService, ['_document_fallback']),
            (DjangoFinancialNoteKnowledgeRepositoryV2, [
                '_tables',
                '_canonical_plan_and_filter',
                'probe_coverage_result',
            ]),
            (ChatHybridSearchRepository, ['active_index', 'source_publications']),
            (LocalQueryEncoder, ['encode']),
            (ExtractiveDocumentAdapter, [
                'answer',
                '_candidates_for_intent',
                '_financial_topic_candidates',
                '_answer_financial_topic',
                'probe_coverage_result',
            ]),
            (HybridKnowledgeSearchService, ['search']),
            (DjangoKnowledgeSearchRepository, ['search_text']),
            (DjangoKnowledgeVectorSearchRepository, ['search_vector'])]
    elif args.observe_function:
        # A focused observer still needs the publication boundary so the
        # runtime verifier can establish that a passing guard ran before the
        # final repository publish, without enabling SQL/deep instrumentation.
        targets += [(ChatTurnRepository, ['publish'])]
    for cls, methods in targets:
        for method in methods:
            if hasattr(cls, method):
                wrap(cls, method)
                captured.append(f'{cls.__name__}.{method}')
    if args.deep or args.observe_function:
        # Imported function aliases must all point at the same observer. Do
        # not alter source files or instrument providers/Trading Agent code.
        import importlib
        function_targets = {
            'ai_chat.application.intent_state': ['resolve_conversation_request', 'build_intent_context'],
            'ai_chat.application.request_normalization': ['normalize_obligations'],
            'ai_chat.application.semantic_planning': ['validate_semantic_plan'],
            'ai_chat.application.verification': ['bind_verified_claims'],
            'ai_chat.application.answer_validation': ['validate_answer_obligations', 'reconcile_answer_obligations'],
            'ai_chat.application.planned_execution': ['execute_resolved_plan', '_execute_step', '_execute_financial', '_validate_sources', '_calculate', '_convert_units', '_merge'],
            'ai_chat.application.qualitative_documents': ['answer_qualitative_document'],
            'ai_chat.application.financial_document_discovery': [
                'classify_financial_document_topics',
                'classify_financial_document_request',
                'extract_financial_document_observation',
            ],
            'ai_chat.application.answer_composition': ['compose_answer', 'guard_presentation'],
            'ai_chat.application.presenter': ['format_claim_value'],
            'ai_chat.application.financial_arithmetic': ['convert_value'],
        } if args.deep else {}
        observer_errors = []
        for target in args.observe_function:
            module_name, separator, function_name = str(target).partition(':')
            if not separator or not module_name or not function_name:
                parser.error(f'--observe-function must use MODULE:NAME, got {target!r}')
            names = function_targets.setdefault(module_name, [])
            if function_name not in names:
                names.append(function_name)
        for module_name, names in function_targets.items():
            try:
                module = importlib.import_module(module_name)
            except (ImportError, ModuleNotFoundError) as exc:
                observer_errors.append({'target': f'{module_name}:*', 'error_type': type(exc).__name__})
                continue
            for name in names:
                if not hasattr(module, name):
                    if module_name in {str(target).partition(':')[0] for target in args.observe_function}:
                        observer_errors.append({'target': f'{module_name}:{name}', 'error_type': 'missing_function'})
                    continue
                original_function = getattr(module, name)
                wrap(module, name)
                observed_function = getattr(module, name)
                for loaded_name, loaded in tuple(sys.modules.items()):
                    if loaded_name.startswith(('ai_chat.', 'ai_knowledge.')):
                        for alias, value in tuple(vars(loaded).items()):
                            if value is original_function:
                                setattr(loaded, alias, observed_function)
                captured.append(f'{module_name}.{name}')
    original = ChatApplicationService.run
    @wraps(original)
    def run(self, auth, turn):
        with (args.trace_dir / f'{turn.pk}.jsonl').open('a', encoding='utf-8') as stream:
            token = TRACE.set(stream)
            def observe_sql(execute, sql, params, many, context):
                started = time.monotonic()
                try:
                    return execute(sql, params, many, context)
                finally:
                    stream.write(json.dumps({'event': 'sql', 'parent_call_id': TRACE_STACK.get()[-1] if TRACE_STACK.get() else None,
                        'alias': context['connection'].alias, 'sql_template': sql, 'many': many,
                        'parameters': 'not recorded', 'elapsed_ms': round((time.monotonic()-started)*1000)}, ensure_ascii=False) + '\n')
                    stream.flush()
            try:
                with ExitStack() as stack:
                    if args.deep:
                        from django.db import connections
                        for connection in connections.all():
                            stack.enter_context(connection.execute_wrapper(observe_sql))
                    return original(self, auth, turn)
            finally: TRACE.reset(token)
    ChatApplicationService.run = run
    keys = ['AI_CHAT_V2_ASYNC_EXECUTION', 'AI_CHAT_LOCAL_FIXTURES', 'AI_CHAT_LOCAL_STRUCTURED_R1',
        'AI_CHAT_R2_DOCUMENT_ENABLED', 'AI_CHAT_R2_HYBRID_ENABLED', 'AI_CHAT_EMBEDDING_URL', 'AI_CHAT_R3_RELATIONSHIP_ENABLED', 'AI_KNOWLEDGE_CORPUS_ID',
        'AI_CHAT_SEMANTIC_PLANNER_ENABLED', 'AI_CHAT_SEMANTIC_PLANNER_MODE', 'AI_CHAT_SEMANTIC_PLANNER_MODEL']
    (args.trace_dir / 'profile.json').write_text(json.dumps({'settings_module': os.environ['DJANGO_SETTINGS_MODULE'],
        'settings': {k: getattr(settings, k, None) for k in keys}, 'captured_methods': captured,
        'loaded_source_sha256': {name: hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest()
            for name, module in tuple(sys.modules.items())
            if name.startswith(('ai_chat.', 'ai_knowledge.', 'clawdata.financial_facts', 'config.settings_chat'))
            and getattr(module, '__file__', None) and str(module.__file__).endswith('.py')},
        'deep_trace': args.deep,
        'observe_functions': list(args.observe_function),
        'observer_errors': observer_errors if args.deep or args.observe_function else [],
        'limitations': 'Trace starts at service.run, not HTTP admission. SQL templates only when deep; no SQL parameters, credentials, provider HTTP headers, model hidden reasoning, or independent PDF gold. Browser and HTTP observations recorded separately.'}, indent=2), encoding='utf-8')
    import uvicorn
    uvicorn.run('config.asgi:application', host='127.0.0.1', port=args.port)


if __name__ == '__main__': main()
