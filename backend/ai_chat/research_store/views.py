"""Opt-in authenticated fixture API; server derives owner, limits and source ports."""
import json
from functools import wraps

from django.conf import settings
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_http_methods
from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from ..application.research.local_fixture import compile_fixture, fixture_services
from ..domain.research_contracts import (
    REQUEST_SCHEMA_VERSION,
    ResearchContractError,
    ResearchRequest,
)
from ..domain.research_execution import ResearchAuthority
from ..domain.research_prepared_job import (
    JOB_REQUEST_SCHEMA_VERSION,
    ResearchPreparedJobRequest,
    loads_strict_research_json,
)
from ..domain.research_preparation_request import (PREPARATION_REQUEST_SCHEMA_VERSION,
                                                   ResearchPreparationRequest)
from ..infrastructure.research_repository import ResearchRepository
from .models import ResearchOwner
from ..research_chat_integration import research_chat_workspace_enabled
from .authentication import SharedAuthenticationError, shared_user

ERROR_STATUS = {"not_found": 404, "research_gated": 403, "authorization_changed": 403,
                "source_forbidden": 403, "request_conflict": 409, "pending_quota": 429,
                "directional_gated": 403, "unsupported_scope": 422, "provider_quota_exhausted": 503,
                "provider_not_configured": 503, "provider_deferred": 503, "preparation_quota": 429,
                "source_changed": 409, "source_expired": 410, "dependency_error": 503, "deadline_exceeded": 504}


class _DuplicateAwareObject(dict):
    def __init__(self, pairs):
        super().__init__()
        self.duplicate_keys = set()
        self.values_by_key = {}
        for key, value in pairs:
            if key in self:
                self.duplicate_keys.add(key)
            self.values_by_key.setdefault(key, []).append(value)
            self[key] = value


@ensure_csrf_cookie
@login_required(login_url="/admin/login/")
def research_page(request):
    from ..application.research.preparation_catalog import objective_options
    from ..application.research.live import QUESTIONS
    return render(request, "research/local.html", {"principal_key": request.user.pk,
        "live_mode": bool(getattr(settings, "RESEARCH_LIVE_MODE", False)),
        "source_only_mode": bool(getattr(settings, "RESEARCH_SOURCE_ONLY_MODE", False)),
        "questions": tuple(QUESTIONS), "objectives": objective_options(),
        "default_as_of": timezone.localdate().isoformat()})


def research_endpoint(function):
    @wraps(function)
    def wrapped(request, *args, **kwargs):
        bridge_request = getattr(request, "_research_chat_bridge", False) is True
        if bridge_request and not research_chat_workspace_enabled():
            response = JsonResponse({"error_code": "research_gated"}, status=403)
            response["Cache-Control"] = "private, no-store"
            response["Vary"] = "Cookie, Authorization"
            return response
        if bridge_request or research_chat_workspace_enabled():
            try:
                user = shared_user(request)
            except SharedAuthenticationError:
                return JsonResponse({"error_code": "authentication_required"}, status=401)
        else:
            user = getattr(request, "user", None)
            if not user or not user.is_authenticated:
                return JsonResponse({"error_code": "authentication_required"}, status=401)
        live = bool(getattr(settings, "RESEARCH_LIVE_MODE", False))
        if not settings.RESEARCH_ENABLED or live == bool(settings.RESEARCH_FIXTURE_MODE):
            return JsonResponse({"error_code": "research_gated"}, status=403)
        try:
            # Never accept tenant/principal/epochs/accepted evidence from JSON.
            using = getattr(settings, "RESEARCH_DATABASE_ALIAS", "default")
            owner = ResearchOwner.objects.using(using).filter(tenant_id=f"user:{user.pk}", principal_id=str(user.pk)).first()
            if owner is None or not owner.allowed:
                return JsonResponse({"error_code": "authorization_changed"}, status=403)
            authority = ResearchAuthority(owner.tenant_id, owner.principal_id, owner.authorization_epoch, owner.policy_epoch, owner.allowed)
            response = function(request, ResearchRepository(using=using), authority, *args, **kwargs)
        except ResearchContractError as exc:
            response = JsonResponse({"error_code": exc.code}, status=ERROR_STATUS.get(exc.code, 400))
        response["Cache-Control"] = "private, no-store"
        return response
    return wrapped


@ensure_csrf_cookie
@require_http_methods(["GET"])
def capabilities(request):
    live = bool(getattr(settings, "RESEARCH_LIVE_MODE", False))
    enabled = bool(settings.RESEARCH_ENABLED and live != bool(settings.RESEARCH_FIXTURE_MODE))
    preparation_enabled = enabled and live
    unavailable_reason = None
    if live and getattr(settings, "RESEARCH_SOURCE_ONLY_MODE", False):
        enabled = False
        unavailable_reason = "provider_deferred"
    elif live:
        enabled = enabled and bool(getattr(settings, "RESEARCH_MODEL_CONFIG", {}))
        if not enabled:
            unavailable_reason = "provider_not_configured"
        if enabled:
            from ..infrastructure.research_model import provider_key
            blocked = ResearchRepository(using=getattr(settings, "RESEARCH_DATABASE_ALIAS", "default")).provider_blocked(
                provider_key(settings.RESEARCH_MODEL_CONFIG))
            enabled = not blocked
            unavailable_reason = "provider_quota_exhausted" if blocked else None
    return JsonResponse({"schema_version": "research-capabilities/v1", "enabled": bool(
        enabled), "fixture_only": not live, "live_enabled": live and enabled,
        "preparation_enabled": preparation_enabled, "unavailable_reason": unavailable_reason})


def parsed_payload(request):
    if request.content_type != "application/json" or len(request.body) > 32768:
        raise ResearchContractError("invalid_request", "Expected bounded JSON")
    try:
        return json.loads(request.body)
    except (ValueError, UnicodeDecodeError) as exc:
        raise ResearchContractError("invalid_shape", "Invalid JSON") from exc


def parsed_request(request):
    raw = parsed_payload(request)
    return ResearchRequest.from_dict(raw)


def parsed_job_request(request):
    """Dispatch only the two known job-request versions without JSON ambiguity."""
    if request.content_type != "application/json" or len(request.body) > 32768:
        raise ResearchContractError("invalid_request", "Expected bounded JSON")
    raw = loads_strict_research_json(request.body)
    if type(raw) is not dict:
        raise ResearchContractError("invalid_shape", "Research job request must be a JSON object")
    version = raw.get("schema_version")
    if version == JOB_REQUEST_SCHEMA_VERSION:
        return ResearchPreparedJobRequest.from_dict(raw)
    if version == REQUEST_SCHEMA_VERSION:
        return ResearchRequest.from_dict(raw)
    # Keep the v1 contract's typed error for missing/unknown versions, without
    # ever trying to interpret a native v2 request as a v1 request.
    return ResearchRequest.from_dict(raw)


def parsed_preparation_request(request):
    if request.content_type != "application/json" or len(request.body) > 32768:
        raise ResearchContractError("invalid_request", "Expected bounded JSON")
    try:
        raw = json.loads(request.body, object_pairs_hook=_DuplicateAwareObject)
    except (ValueError, UnicodeDecodeError) as exc:
        raise ResearchContractError("invalid_shape", "Invalid JSON") from exc
    if isinstance(raw, _DuplicateAwareObject):
        versions = raw.values_by_key.get("schema_version", ())
        is_v2 = PREPARATION_REQUEST_SCHEMA_VERSION in versions or raw.get("schema_version") == PREPARATION_REQUEST_SCHEMA_VERSION
        if is_v2:
            if raw.duplicate_keys:
                raise ResearchContractError("invalid_shape", "Duplicate fields are not allowed in preparation v2")
            return ResearchPreparationRequest.from_dict(dict(raw))
        raw = dict(raw)
    return ResearchRequest.from_dict(raw)


def history_parameters(request):
    limit = request.GET.get("limit", "20")
    if not limit.isascii() or not limit.isdigit() or not 1 <= len(limit) <= 2:
        raise ResearchContractError("invalid_request", "Invalid page size")
    return {"before": request.GET.get("before"), "limit": int(limit)}


@require_http_methods(["GET", "POST"])
def jobs(request):
    return list_jobs(request) if request.method == "GET" else create_job(request)


@require_http_methods(["GET"])
@research_endpoint
def list_jobs(request, repository, authority):
    return JsonResponse(repository.history(authority, **history_parameters(request)))


@require_http_methods(["POST"])
@research_endpoint
def create_job(request, repository, authority):
    parsed = parsed_job_request(request)
    if type(parsed) is ResearchPreparedJobRequest:
        # Public v2 admission remains disabled until the provider gate and
        # worker path are explicitly approved. This runs before preparation,
        # source, model configuration, reservation, or outbox access.
        raise ResearchContractError(
            "provider_deferred", "Prepared-job provider execution is deferred"
        )
    research_request = parsed
    now = timezone.now()
    live = bool(getattr(settings, "RESEARCH_LIVE_MODE", False))
    if live:
        from ..application.research.live import compile_live, live_services
        # Fail missing policy/provider configuration before reserving a job.
        live_services(repository, authority, settings=settings)
        plan = compile_live(research_request, now=now, max_output_tokens=settings.RESEARCH_MODEL_CONFIG["max_output_tokens"])
    else:
        plan = compile_fixture(research_request, now=now)
    from decimal import Decimal
    snapshot, duplicate = repository.admit(research_request, plan, authority,
        allowance=Decimal(settings.RESEARCH_MAX_ALLOWANCE), pending_limit=settings.RESEARCH_PENDING_LIMIT, now=now)
    return JsonResponse({"schema_version": "research-admission/v1", "job_id": snapshot.run_id,
        "state": snapshot.state.value, "duplicate": duplicate, "fixture": not live,
        "estimate": {"currency": "internal_credit", "reserved_allowance": settings.RESEARCH_MAX_ALLOWANCE,
                     "eta_seconds": None}}, status=202)


@require_http_methods(["GET"])
@research_endpoint
def get_job(request, repository, authority, job_id):
    cursor = request.GET.get("after", "0")
    if not cursor.isascii() or not cursor.isdigit() or len(cursor) > 16:
        return JsonResponse({"error_code": "invalid_request"}, status=400)
    return JsonResponse(repository.status(str(job_id), authority, after_sequence=int(cursor)))


@require_http_methods(["POST"])
@research_endpoint
def cancel_job(request, repository, authority, job_id):
    snapshot = repository.cancel(str(job_id), authority)
    return JsonResponse(snapshot.to_dict(), status=202)


@require_http_methods(["GET"])
@research_endpoint
def get_artifact(request, repository, authority, job_id):
    now = timezone.now()
    live = bool(getattr(settings, "RESEARCH_LIVE_MODE", False))
    if live:
        from ..application.research.live import live_source_services
        source = live_source_services(authority, settings=settings)
    else:
        _, source, _ = fixture_services(repository, authority, now=now)
    artifact = repository.read_artifact(str(job_id), authority, source, now=now, fixture_allowed=not live)
    from ..application.research.evidence import render_artifact
    return JsonResponse({"manifest": artifact.to_dict(), "content_hash": artifact.content_hash,
                         "rendered_text": render_artifact(artifact)})


def preparation_response(snapshot, *, duplicate=False, status=200):
    from ..application.research.preparation import render_preparation
    version = "v2" if type(snapshot.request) is ResearchPreparationRequest else "v1"
    return JsonResponse({"schema_version": f"research-preparation-response/{version}", "manifest": snapshot.to_dict(),
                         "content_hash": snapshot.content_hash, "source_state": snapshot.source_state,
                         "duplicate": duplicate, "model_calls": 0, "rendered_text": render_preparation(snapshot)}, status=status)


@require_http_methods(["GET", "POST"])
@research_endpoint
def preparations(request, repository, authority):
    from ..application.research.live import live_source_services
    from ..application.research.preparation import prepare_evidence
    from ..infrastructure.research_preparation_repository import ResearchPreparationRepository
    store = ResearchPreparationRepository(using=repository.using)
    if request.method == "GET":
        # Metadata remains accessible when source rights change; opening is revalidated.
        return JsonResponse(store.history(authority, now=timezone.now(), **history_parameters(request)))
    research_request = parsed_preparation_request(request)
    source = live_source_services(authority, settings=settings)
    existing = store.lookup(research_request, authority, source, now=timezone.now())
    if existing is not None:
        return preparation_response(existing, duplicate=True)
    daily_limit = getattr(settings, "RESEARCH_PREPARATION_DAILY_LIMIT", 20)
    store.preflight(authority, now=timezone.now(), daily_limit=daily_limit)
    snapshot = prepare_evidence(research_request, authority, source, clock=timezone.now)
    saved, duplicate = store.save(snapshot, authority, source, now=timezone.now(), daily_limit=daily_limit)
    return preparation_response(saved, duplicate=duplicate, status=200 if duplicate else 201)


@require_http_methods(["GET"])
@research_endpoint
def get_preparation(request, repository, authority, preparation_id):
    from ..application.research.live import live_source_services
    from ..infrastructure.research_preparation_repository import ResearchPreparationRepository
    source = live_source_services(authority, settings=settings)
    snapshot = ResearchPreparationRepository(using=repository.using).read(str(preparation_id), authority, source, now=timezone.now())
    return preparation_response(snapshot)
