from __future__ import annotations

import asyncio
import json
import logging
import secrets
from typing import Any

from asgiref.sync import sync_to_async
from django.conf import settings
from django.db import connection
from django.http import HttpRequest, JsonResponse, StreamingHttpResponse
from django.middleware.csrf import get_token

from ai_chat.application.catalog import get_capability, public_catalog, public_skill_catalog
from ai_chat.application.authorization import authenticated_context
from ai_chat.application.executor import (
    DeterministicExecutor,
)
from ai_chat.application.factory import build_chat_service
from ai_chat.application.localization import normalize_locale
from ai_chat.application.routing import automatic_route_planner, EntityResolver
from ai_chat.application.service import ChatApplicationService
from ai_chat.domain.contracts import AuthorizationContext, TurnRequest
from ai_chat.infrastructure.admission import DjangoCacheAdmission
from ai_chat.infrastructure.repository import ChatTurnRepository, ConversationNotFound, IdempotencyConflict
from ai_chat.logging_utils import log_chat_event, scope_digest
from ai_chat.models import ChatConversation, ChatEvent, ChatTurn
from ai_chat.runtime import runtime_status


_CHAT_BINDING_COOKIE = "tw_chat_session"
_CHAT_BINDING_SALT = "ai-chat-v2"
LOGGER = logging.getLogger("ai_chat.runtime")


def _scope_digest(auth: AuthorizationContext) -> str:
    return scope_digest(auth.tenant_key, auth.principal_id)


def _log_turn_event(event: str, turn: ChatTurn, auth: AuthorizationContext, **fields: object) -> None:
    log_chat_event(
        LOGGER,
        event,
        turn_id=str(turn.id),
        tenant_key=auth.tenant_key,
        principal_id=auth.principal_id,
        capability=turn.capability,
        status=turn.status,
        **fields,
    )


def _private_response(response):
    """Prevent browser/proxy caching of tenant- or guest-bound Chat data."""

    response["Cache-Control"] = "private, no-store"
    response["Vary"] = "Cookie, Authorization"
    return response


async def _auth_context(request: HttpRequest) -> AuthorizationContext:
    # AuthenticationMiddleware exposes ``request.user`` as a lazy object.  In
    # an ASGI view, resolving that object can perform a synchronous session DB
    # read and Django correctly raises SynchronousOnlyOperation.  Prefer the
    # middleware's async accessor; keep the fallback for request factories and
    # older middleware implementations used by focused tests.
    async_user = getattr(request, "auser", None)
    if callable(async_user):
        user = await async_user()
    else:
        user = await sync_to_async(lambda: getattr(request, "user", None), thread_sensitive=True)()
    is_authenticated = user is not None and getattr(user, "is_authenticated", False)
    # The main API uses SimpleJWT, while Django's AuthenticationMiddleware
    # only resolves session cookies.  Chat is an ASGI process and must honor
    # the same Bearer contract; an invalid Bearer token fails closed rather
    # than silently becoming a guest/free request.
    authorization = request.headers.get("Authorization", "")
    if authorization and not authorization.lower().startswith("bearer "):
        raise PermissionError("UNAUTHENTICATED")
    if authorization.lower().startswith("bearer "):
        try:
            bearer_user = await sync_to_async(_jwt_user, thread_sensitive=True)(request)
        except Exception:
            bearer_user = None
        if bearer_user is None:
            raise PermissionError("UNAUTHENTICATED")
        user = bearer_user
        is_authenticated = True
    if not is_authenticated:
        session_key = getattr(getattr(request, "session", None), "session_key", None) or "anonymous"
        binding = request.get_signed_cookie(_CHAT_BINDING_COOKIE, salt=_CHAT_BINDING_SALT, default=None)
        if not binding:
            raise PermissionError("UNAUTHENTICATED")
    locale = normalize_locale(request.headers.get("X-Chat-Locale") or request.headers.get("Accept-Language"))
    if is_authenticated:
        # Entitlement resolution touches Django ORM; keep the ASGI boundary
        # free of synchronous database work.
        return await sync_to_async(
            authenticated_context,
            thread_sensitive=True,
        )(user, locale=locale)
    return AuthorizationContext(
        tenant_key="public",
        principal_id=f"guest:{session_key}:{binding[:96]}",
        service_plan="free",
        locale=locale,
    )


def _jwt_user(request: HttpRequest):
    """Resolve the existing project JWT without adding DRF to the Chat URL surface."""

    from rest_framework_simplejwt.authentication import JWTAuthentication

    result = JWTAuthentication().authenticate(request)
    return result[0] if result else None


def _json_body(request: HttpRequest) -> dict[str, Any]:
    try:
        raw = request.body
        payload = json.loads(raw.decode("utf-8") if isinstance(raw, bytes) else raw)
    except (ValueError, UnicodeDecodeError):
        raise ValueError("INVALID_REQUEST")
    if not isinstance(payload, dict):
        raise ValueError("INVALID_REQUEST")
    return payload


def _tc02_explicit_requested_tickers_conflict(payload: dict[str, Any], text: str) -> bool:
    """Keep the exact tickerless TC02 caller from losing a ticker-list field.

    The general turn request currently has no ``requested_tickers`` slot.  For
    the one Source-bound TC02 template, reject that unsupported field before
    the view admits a turn instead of silently dropping it during DTO
    construction.  Other questions and disabled G2 test routing keep their
    existing behavior.
    """

    if not getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False):
        return False
    requested_tickers = payload.get("requested_tickers")
    if requested_tickers is None or requested_tickers == [] or requested_tickers == ():
        return False
    try:
        from ai_chat.infrastructure.tc02_bank_branch_chat_adapter import _load_registered_packet
        from ai_chat.infrastructure.tc02_bank_branch_chat_contract import validate_caller_request

        _rule, packet = _load_registered_packet()
        validate_caller_request(
            packet,
            {
                "text": text,
                # create_turn_view currently consumes only `text`, `ticker`,
                # `known_as_of`, and `capability_id`; query_text/context and
                # other extras are discarded. Match the primary text alone
                # here so a contradictory ignored field cannot bypass the
                # refusal. Explicit payload fields remain subject to the
                # ordinary request path when the ticker list is absent.
                "ticker": None,
                "requested_tickers": [],
                "knowledge_as_of": None,
            },
        )
    except (ImportError, OSError, KeyError, TypeError, ValueError):
        return False
    return True


def _tc03_explicit_requested_tickers_conflict(payload: dict[str, Any], text: str) -> bool:
    """Reject a ticker-list field only for the exact approved TC03 caller.

    The view intentionally consumes the primary ``text`` field and does not
    carry ``requested_tickers`` into ``TurnRequest``. Check this unsupported
    selector before that lossy DTO conversion, using the registered TC03
    caller contract rather than request-controlled capability or ticker hints.
    """

    if not getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False):
        return False
    requested_tickers = payload.get("requested_tickers")
    if requested_tickers is None or requested_tickers == [] or requested_tickers == ():
        return False
    try:
        from ai_chat.infrastructure.tc03_debt_holding_chat_adapter import _load_registered_profile
        from ai_chat.infrastructure.tc03_debt_holding_chat_contract import validate_original_caller

        _rule, profile = _load_registered_profile()
        validate_original_caller({"text": text}, profile)
    except (ImportError, OSError, KeyError, TypeError, ValueError):
        return False
    return True


def _tc08_explicit_selector_conflict(payload: dict[str, Any], text: str) -> bool:
    """Reject lossy selectors for the one exact Source-local TC08 question."""
    if not getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False):
        return False
    try:
        from ai_chat.infrastructure.tc08_distribution_agency_chat_adapter import _load_registered_profile
        from ai_chat.infrastructure.tc08_distribution_agency_chat_contract import validate_original_caller

        _rule, profile = _load_registered_profile()
        validate_original_caller({"text": text}, profile)
    except (ImportError, OSError, KeyError, TypeError, ValueError):
        return False
    allowed = {
        "text", "query_text", "ticker", "known_as_of", "requested_tickers", "tickers",
        "capability_id", "locale", "idempotency_key", "conversation_id",
    }
    if set(payload) - allowed:
        return True
    if payload.get("query_text") not in (None, "", text):
        return True
    if payload.get("ticker") not in (None, ""):
        return True
    if payload.get("known_as_of") not in (None, ""):
        return True
    if payload.get("capability_id") not in (None, ""):
        return True
    for key in ("requested_tickers", "tickers"):
        if payload.get(key) not in (None, [], ()):
            return True
    return False


def _medco_tc04_explicit_selector_conflict(payload: dict[str, Any], text: str) -> bool:
    """Reject extra caller selectors for the one pinned Medco question."""
    if not getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False):
        return False
    try:
        from ai_chat.infrastructure.medco_tc04_guarantee_chat_adapter import _load_registered_profile
        from ai_chat.infrastructure.medco_tc04_guarantee_chat_contract import validate_original_caller

        _rule, profile = _load_registered_profile()
        validate_original_caller({"text": text}, profile)
    except (ImportError, OSError, KeyError, TypeError, ValueError):
        return False
    allowed = {
        "text", "query_text", "ticker", "known_as_of", "requested_tickers", "tickers",
        "capability_id", "locale", "idempotency_key", "conversation_id",
    }
    if set(payload) - allowed:
        return True
    if payload.get("query_text") not in (None, "", text):
        return True
    if payload.get("ticker") not in (None, ""):
        return True
    if payload.get("known_as_of") not in (None, ""):
        return True
    if payload.get("capability_id") not in (None, ""):
        return True
    return any(payload.get(key) not in (None, [], ()) for key in ("requested_tickers", "tickers"))


def _vsh8_explicit_selector_conflict(payload: dict[str, Any], text: str) -> bool:
    """Reject unsupported selectors before the view drops request fields."""
    if not getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False):
        return False
    try:
        from ai_chat.infrastructure.vsh8_current_chat_contract import matches_locked_text

        if not matches_locked_text(text):
            return False
    except Exception:
        return False
    allowed = {
        "text", "query_text", "ticker", "known_as_of", "requested_tickers", "tickers",
        "capability_id", "locale", "idempotency_key", "conversation_id",
    }
    if set(payload) - allowed:
        return True
    if payload.get("text") not in (None, "") and str(payload.get("text")) != text:
        # The primary text is already NFKC/case/whitespace-normalized by the
        # view; retaining a second conflicting text field is never valid.
        from ai_chat.infrastructure.vsh8_current_chat_contract import _norm
        if _norm(payload.get("text")) != _norm(text):
            return True
    if payload.get("query_text") not in (None, ""):
        from ai_chat.infrastructure.vsh8_current_chat_contract import _norm
        if _norm(payload.get("query_text")) != _norm(text):
            return True
    if payload.get("ticker") not in (None, ""):
        return True
    if payload.get("known_as_of") not in (None, "") or payload.get("capability_id") not in (None, ""):
        return True
    return any(payload.get(key) not in (None, [], ()) for key in ("requested_tickers", "tickers"))


def _tc07_explicit_selector_conflict(request: HttpRequest, payload: dict[str, Any]) -> bool:
    """Validate the raw TC07 browser body before TurnRequest drops selectors."""
    if not getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False):
        return False
    try:
        from ai_chat.infrastructure.tc07_mml_underwriter_current_chat_contract import (
            is_tc07_candidate_text,
            validate_http_payload,
        )

        if not is_tc07_candidate_text(payload.get("text")):
            return False
        if _tc07_raw_payload_has_duplicate_keys(request):
            return True
        locale_header = request.headers.get("X-Chat-Locale") or request.headers.get("Accept-Language")
        return validate_http_payload(
            payload,
            header_idempotency_key=request.headers.get("Idempotency-Key"),
            header_locale=locale_header,
        ) is not True
    except Exception:
        # Once the exact locked question is recognized, a broken verifier must
        # refuse it rather than admit a lossy request through the generic path.
        try:
            from ai_chat.infrastructure.tc07_mml_underwriter_current_chat_contract import is_tc07_candidate_text
            return is_tc07_candidate_text(payload.get("text"))
        except Exception:
            return False


def _tc07_raw_payload_has_duplicate_keys(request: HttpRequest) -> bool:
    """Detect JSON members discarded by json.loads before the TC07 guard."""
    class _DuplicateKey(ValueError):
        pass

    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise _DuplicateKey("duplicate JSON member")
            result[key] = value
        return result

    try:
        raw = request.body
        text = raw.decode("utf-8") if isinstance(raw, bytes) else raw
        json.loads(text, object_pairs_hook=unique_object)
        return False
    except _DuplicateKey:
        return True
    except Exception:
        # _json_body has already validated the request. Treat a later parsing
        # inconsistency as a conflict for this exact Source question.
        return True


def _sh09_explicit_selector_conflict(request: HttpRequest, payload: dict[str, Any]) -> bool:
    """Reject selectors that the SH09 turn DTO would otherwise discard."""
    if not getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False):
        return False
    text = payload.get("text")
    if not isinstance(text, str):
        return False
    try:
        from ai_chat.infrastructure.sh09_hcs_acquisition_chat_adapter import load_profile
        from ai_chat.infrastructure.sh09_hcs_acquisition_chat_adapter import _norm as _sh09_norm

        _rule, profile = load_profile()
        approved = str(profile["manifest"]["caller_contract"]["approved_text"])
        if _sh09_norm(text) != _sh09_norm(approved):
            return False
        if _tc07_raw_payload_has_duplicate_keys(request):
            return True
        allowed = {
            "text", "query_text", "ticker", "known_as_of", "requested_tickers", "tickers",
            "capability_id", "locale", "idempotency_key", "conversation_id",
        }
        if set(payload) - allowed:
            return True
        if payload.get("query_text") not in (None, "") and _sh09_norm(payload["query_text"]) != _sh09_norm(text):
            return True
        if payload.get("ticker") not in (None, ""):
            return True
        if payload.get("known_as_of") not in (None, "") or payload.get("capability_id") not in (None, ""):
            return True
        if any(payload.get(key) not in (None, "", [], ()) for key in ("requested_tickers", "tickers")):
            return True
        def _explicit_vietnamese_locale(value: Any) -> bool:
            if value in (None, ""):
                return True
            language = str(value).split(",", 1)[0].split(";", 1)[0].strip().replace("_", "-").casefold()
            return language in {"vi", "vi-vn"}

        locale = payload.get("locale")
        locale_header = request.headers.get("X-Chat-Locale") or request.headers.get("Accept-Language")
        if not _explicit_vietnamese_locale(locale) or not _explicit_vietnamese_locale(locale_header):
            return True
        return False
    except Exception:
        # If the exact SH09 question was recognized but its scope contract
        # cannot be loaded, do not let this request continue through the
        # lossy generic DTO path.
        try:
            from ai_chat.infrastructure.sh09_hcs_acquisition_chat_adapter import load_profile
            from ai_chat.infrastructure.sh09_hcs_acquisition_chat_adapter import _norm as _sh09_norm

            _rule, profile = load_profile()
            approved = str(profile["manifest"]["caller_contract"]["approved_text"])
            return _sh09_norm(text) == _sh09_norm(approved)
        except Exception:
            return False


def _hpa_tc06_explicit_selector_conflict(request: HttpRequest, payload: dict[str, Any]) -> bool:
    """Validate the original HPA body before the turn DTO drops selectors."""
    if not getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False):
        return False
    text = payload.get("text")
    if not isinstance(text, str):
        return False
    try:
        from ai_chat.infrastructure.hpa_tc06_ipo_adviser_chat_product_contract import (
            is_hpa_candidate_text,
            validate_http_payload,
        )

        if not is_hpa_candidate_text(text):
            return False
        if _tc07_raw_payload_has_duplicate_keys(request):
            return True
        if validate_http_payload(payload) is not True:
            return True

        # Match the actual auth/view locale precedence: X-Chat-Locale wins
        # when present; otherwise use the browser's Accept-Language. The body
        # contract independently validates an explicit Vietnamese body locale.
        def _is_vietnamese(value: Any) -> bool:
            if value in (None, ""):
                return True
            language = (
                str(value)
                .split(",", 1)[0]
                .split(";", 1)[0]
                .strip()
                .replace("_", "-")
                .casefold()
            )
            return language in {"vi", "vi-vn"}

        locale_header = request.headers.get("X-Chat-Locale") or request.headers.get("Accept-Language")
        return not _is_vietnamese(locale_header)
    except Exception:
        # If the sealed HPA verifier cannot be loaded for a recognized
        # question, fail closed before the generic DTO can discard fields.
        try:
            from ai_chat.infrastructure.hpa_tc06_ipo_adviser_chat_product_contract import is_hpa_candidate_text

            return is_hpa_candidate_text(text)
        except Exception:
            return False


def _tc05_explicit_selector_conflict(
    payload: dict[str, Any], text: str, *, enabled: bool,
) -> bool:
    """Validate only the exact TC05 caller before the view drops selectors."""
    if not enabled:
        return False
    try:
        from ai_chat.infrastructure.tc05_msn_arrangers_chat_product_contract import (
            is_tc05_candidate_text,
            validate_http_payload,
        )

        return is_tc05_candidate_text(text) and validate_http_payload(payload) is not True
    except Exception:
        # Fail closed only for the recognizable TC05 question family.
        try:
            from ai_chat.infrastructure.tc05_msn_arrangers_chat_product_contract import is_tc05_candidate_text

            return is_tc05_candidate_text(text)
        except Exception:
            return False


def _service() -> ChatApplicationService:
    return build_chat_service()


async def health_view(request: HttpRequest) -> JsonResponse:
    if request.method != "GET":
        return JsonResponse({"error": {"code": "METHOD_NOT_ALLOWED"}}, status=405)
    return JsonResponse({"status": "ok", "service": "ai-chat-v2", "runtime": "asgi"})


async def readiness_view(request: HttpRequest) -> JsonResponse:
    if request.method != "GET":
        return JsonResponse({"error": {"code": "METHOD_NOT_ALLOWED"}}, status=405)
    runtime = await sync_to_async(runtime_status, thread_sensitive=True)()
    status = 200 if runtime["ready"] else 503
    return JsonResponse({"status": "ready" if runtime["ready"] else "not_ready", **runtime}, status=status)


async def capabilities_view(request: HttpRequest) -> JsonResponse:
    if request.method != "GET":
        return JsonResponse({"error": {"code": "METHOD_NOT_ALLOWED"}}, status=405)
    get_token(request)
    try:
        auth = await _auth_context(request)
    except PermissionError:
        # An explicitly supplied credential must never silently become the
        # anonymous catalog. This also covers malformed/non-Bearer auth
        # headers; guest fallback is reserved for requests without credentials.
        if request.headers.get("Authorization"):
            return JsonResponse({"error": {"code": "UNAUTHENTICATED"}}, status=401)
        auth = None
    response = JsonResponse(
        {
            "version": "capability_catalog.v1",
            "capabilities": _runtime_catalog(
                auth.service_plan
                if auth
                else getattr(settings, "AI_CHAT_G2_PUBLIC_GUEST_PLAN", None),
                principal_id=auth.principal_id if auth else None,
            ),
        }
    )
    if not request.get_signed_cookie(_CHAT_BINDING_COOKIE, salt=_CHAT_BINDING_SALT, default=None):
        response.set_signed_cookie(
            _CHAT_BINDING_COOKIE,
            secrets.token_urlsafe(24),
            salt=_CHAT_BINDING_SALT,
            max_age=3600,
            httponly=True,
            secure=not settings.DEBUG,
            samesite="Lax",
        )
    return response


async def skills_view(request: HttpRequest) -> JsonResponse:
    if request.method != "GET":
        return JsonResponse({"error": {"code": "METHOD_NOT_ALLOWED"}}, status=405)
    return JsonResponse({"version": "skill_catalog.v1", "skills": public_skill_catalog()})


async def conversations_view(request: HttpRequest) -> JsonResponse:
    if request.method not in {"GET", "POST"}:
        return JsonResponse({"error": {"code": "METHOD_NOT_ALLOWED"}}, status=405)
    try:
        auth = await _auth_context(request)
    except PermissionError:
        return JsonResponse({"error": {"code": "UNAUTHENTICATED"}}, status=401)
    repository = ChatTurnRepository()
    if request.method == "POST":
        try:
            payload = await sync_to_async(_json_body, thread_sensitive=True)(request)
        except ValueError:
            return _private_response(JsonResponse({"error": {"code": "INVALID_REQUEST"}}, status=400))
        conversation = await sync_to_async(repository.create_conversation, thread_sensitive=True)(auth, str(payload.get("title") or ""))
        return _private_response(JsonResponse(_conversation_payload(conversation), status=201))
    try:
        limit, offset = _page_params(
            request,
            default_limit=50,
            max_limit=int(getattr(settings, "AI_CHAT_CONVERSATION_PAGE_MAX", 100)),
        )
    except ValueError:
        return _private_response(JsonResponse({"error": {"code": "INVALID_REQUEST"}}, status=400))
    conversations = await sync_to_async(list, thread_sensitive=True)(repository.list_conversations(auth, limit, offset))
    has_more = len(conversations) > limit
    page = conversations[:limit]
    payload = await sync_to_async(lambda: [_conversation_payload(item) for item in page], thread_sensitive=True)()
    return _private_response(JsonResponse(
        {
            "conversations": payload,
            "pagination": {
                "limit": limit,
                "offset": offset,
                "next_offset": offset + limit if has_more else None,
                "has_more": has_more,
            },
        }
    ))


async def conversation_turns_view(request: HttpRequest, conversation_id: str) -> JsonResponse:
    if request.method != "GET":
        return JsonResponse({"error": {"code": "METHOD_NOT_ALLOWED"}}, status=405)
    try:
        auth = await _auth_context(request)
    except PermissionError:
        return JsonResponse({"error": {"code": "UNAUTHENTICATED"}}, status=401)
    exists = await sync_to_async(_owns_conversation, thread_sensitive=True)(conversation_id, auth)
    if not exists:
        return _private_response(JsonResponse({"error": {"code": "NOT_FOUND"}}, status=404))
    try:
        limit, offset = _page_params(
            request,
            default_limit=100,
            max_limit=int(getattr(settings, "AI_CHAT_HISTORY_PAGE_MAX", 200)),
        )
    except ValueError:
        return _private_response(JsonResponse({"error": {"code": "INVALID_REQUEST"}}, status=400))
    turns, has_more = await sync_to_async(_conversation_turns, thread_sensitive=True)(conversation_id, auth, limit, offset)
    payload = await sync_to_async(lambda: [_turn_payload(item) for item in turns], thread_sensitive=True)()
    return _private_response(JsonResponse(
        {
            "turns": payload,
            "pagination": {
                "limit": limit,
                "offset": offset,
                "next_offset": offset + limit if has_more else None,
                "has_more": has_more,
            },
        }
    ))


async def create_turn_view(request: HttpRequest) -> JsonResponse:
    if request.method != "POST":
        return JsonResponse({"error": {"code": "METHOD_NOT_ALLOWED"}}, status=405)
    if not getattr(settings, "AI_CHAT_V2_ENABLED", False):
        return JsonResponse({"error": {"code": "CAPABILITY_DISABLED", "message": "R1 Chat runtime is not enabled for this cohort."}}, status=404)
    try:
        payload = await sync_to_async(_json_body, thread_sensitive=True)(request)
        text = str(payload.get("text") or "").strip()
        idem = str(request.headers.get("Idempotency-Key") or payload.get("idempotency_key") or "").strip()
        if not text or not idem or len(text) > 8000 or len(idem) > 160:
            raise ValueError("INVALID_REQUEST")
        if _tc02_explicit_requested_tickers_conflict(payload, text):
            return _private_response(JsonResponse(
                {
                    "error": {
                        "code": "TC02_REQUESTED_TICKERS_UNSUPPORTED",
                        "message": "This source-scoped balance question does not accept a ticker list.",
                    }
                },
                status=400,
            ))
        if _tc03_explicit_requested_tickers_conflict(payload, text):
            return _private_response(JsonResponse(
                {
                    "error": {
                        "code": "TC03_REQUESTED_TICKERS_UNSUPPORTED",
                        "message": "This source-scoped debt holding question does not accept a ticker list.",
                    }
                },
                status=400,
            ))
        if _tc08_explicit_selector_conflict(payload, text):
            return _private_response(JsonResponse(
                {
                    "error": {
                        "code": "TC08_REQUEST_SCOPE_UNSUPPORTED",
                        "message": "This source-local agency question does not accept extra tickers, dates, or scope selectors.",
                    }
                },
                status=400,
            ))
        if _medco_tc04_explicit_selector_conflict(payload, text):
            return _private_response(JsonResponse(
                {
                    "error": {
                        "code": "MEDCO_TC04_REQUEST_SCOPE_UNSUPPORTED",
                        "message": "This Medco guarantee question does not accept extra tickers, dates, or scope selectors.",
                    }
                },
                status=400,
            ))
        if _vsh8_explicit_selector_conflict(payload, text):
            return _private_response(JsonResponse(
                {
                    "error": {
                        "code": "VSH8_REQUEST_SCOPE_UNSUPPORTED",
                        "message": "This source-scoped bank balance question does not accept a ticker, cutoff, or extra selector.",
                    }
                },
                status=400,
            ))
        if _tc07_explicit_selector_conflict(request, payload):
            return _private_response(JsonResponse(
                {
                    "error": {
                        "code": "TC07_REQUEST_SCOPE_UNSUPPORTED",
                        "message": "This source-scoped underwriting question does not accept added selectors.",
                    }
                },
                status=400,
            ))
        if _sh09_explicit_selector_conflict(request, payload):
            return _private_response(JsonResponse(
                {
                    "error": {
                        "code": "SH09_REQUEST_SCOPE_UNSUPPORTED",
                        "message": "This source-scoped acquisition question does not accept extra selectors.",
                    }
                },
                status=400,
            ))
        if _hpa_tc06_explicit_selector_conflict(request, payload):
            return _private_response(JsonResponse(
                {
                    "error": {
                        "code": "HPA_TC06_REQUEST_SCOPE_UNSUPPORTED",
                        "message": "This source-scoped adviser question does not accept extra selectors.",
                    }
                },
                status=400,
            ))
        if _tc05_explicit_selector_conflict(
            payload, text,
            enabled=bool(getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False)),
        ):
            return _private_response(JsonResponse(
                {
                    "error": {
                        "code": "TC05_REQUEST_SCOPE_UNSUPPORTED",
                        "message": "This source-scoped arranger question does not accept extra selectors.",
                    }
                },
                status=400,
            ))
        turn_request = TurnRequest(
            text=text,
            idempotency_key=idem,
            conversation_id=str(payload.get("conversation_id")) if payload.get("conversation_id") else None,
            capability_id=str(payload.get("capability_id")) if payload.get("capability_id") else None,
            ticker=str(payload.get("ticker")).upper() if payload.get("ticker") else None,
            known_as_of=str(payload.get("known_as_of")) if payload.get("known_as_of") else None,
            locale=normalize_locale(str(payload.get("locale"))) if payload.get("locale") else None,
        )
        if turn_request.capability_id:
            descriptor = get_capability(turn_request.capability_id)
            if descriptor is None:
                return _private_response(JsonResponse({"error": {"code": "INVALID_REQUEST", "message": "Unknown capability."}}, status=400))
            gated_document_enabled = (
                descriptor.capability_id == "document_explanation"
                and descriptor.status == "gated"
                and getattr(settings, "AI_CHAT_R2_DOCUMENT_ENABLED", False)
            )
            gated_graph_enabled = (
                descriptor.capability_id == "relationship_graph"
                and descriptor.status == "gated"
                and getattr(settings, "AI_CHAT_R3_RELATIONSHIP_ENABLED", False)
            )
            from ai_chat.complex_chat_integration import complex_chat_enabled
            gated_complex_enabled = descriptor.capability_id == "complex_question_answer" and complex_chat_enabled()
            if descriptor.status != "enabled" and not gated_document_enabled and not gated_graph_enabled and not gated_complex_enabled:
                return _private_response(JsonResponse({"error": {"code": "CAPABILITY_DISABLED", "message": "Capability is not enabled for R1."}}, status=404))
    except ValueError as exc:
        return _private_response(JsonResponse({"error": {"code": str(exc) or "INVALID_REQUEST"}}, status=400))

    try:
        auth = await _auth_context(request)
    except PermissionError:
        return JsonResponse({"error": {"code": "UNAUTHENTICATED"}}, status=401)
    from ai_chat.complex_chat_integration import complex_chat_enabled, maybe_admit_complex
    if complex_chat_enabled():
        complex_response = await sync_to_async(maybe_admit_complex, thread_sensitive=True)(request, turn_request, auth)
        if complex_response is not None:
            return complex_response
    route = automatic_route_planner.plan(
        turn_request,
        has_ticker=bool(
            turn_request.ticker
            or DeterministicExecutor._extract_tickers(turn_request.text)
            or EntityResolver().resolve_tickers(turn_request.text)
        ),
    )
    document_requested = (
        getattr(settings, "AI_CHAT_R2_DOCUMENT_ENABLED", False)
        and route.route_id == "R2"
        and not route.requires_ticker
    )
    if (
        document_requested
        and auth.service_plan not in getattr(
            settings,
            "AI_CHAT_R2_ALLOWED_PLANS",
            ("premium", "enterprise", "internal"),
        )
    ):
        return _private_response(JsonResponse(
            {
                "error": {
                    "code": "ENTITLEMENT_REQUIRED",
                    "message": "Document explanation is not available for this service plan.",
                }
            },
            status=403,
        ))
    try:
        turn, created = await sync_to_async(_service().admit, thread_sensitive=True)(auth, turn_request)
    except IdempotencyConflict:
        return _private_response(JsonResponse({"error": {"code": "IDEMPOTENCY_CONFLICT", "retryable": False}}, status=409))
    except ConversationNotFound:
        return _private_response(JsonResponse({"error": {"code": "NOT_FOUND"}}, status=404))
    _log_turn_event("admitted", turn, auth, turn_created=created)
    if getattr(settings, "AI_CHAT_V2_ASYNC_EXECUTION", True) and turn.status in {
        ChatTurn.Status.ADMITTED,
        ChatTurn.Status.QUEUED,
    }:
        # A request can be retried after the web process commits the durable
        # turn but before it publishes the Celery message.  Re-publish both a
        # newly admitted turn and an existing pending turn.  Duplicate broker
        # messages are safe: the worker claims ADMITTED/QUEUED with a CAS
        # transition and acknowledges subsequent messages as no-ops.
        repository = ChatTurnRepository()
        try:
            turn = await sync_to_async(repository.mark_queued, thread_sensitive=True)(turn)
            if turn.status == ChatTurn.Status.QUEUED:
                from ai_chat.tasks import enqueue_chat_turn

                await sync_to_async(enqueue_chat_turn, thread_sensitive=True)(str(turn.id))
                _log_turn_event("queue_published", turn, auth)
        except Exception:
            _log_turn_event("queue_publish_failed", turn, auth)
            # Keep the durable turn pending.  Broker publication has an
            # ambiguous outcome (the broker may have accepted the message
            # before the client observed an exception), so marking the turn
            # terminal here could make a valid in-flight message a no-op.
            # Returning 503 lets the caller retry the same idempotency key;
            # the recovery command can republish the same QUEUED turn too.
            error_payload = await sync_to_async(
                _turn_payload,
                thread_sensitive=True,
            )(turn)
            error_payload["error"] = {
                "code": "QUEUE_UNAVAILABLE",
                "message": "Chat execution queue is unavailable.",
                "retryable": True,
            }
            return _private_response(JsonResponse(error_payload, status=503))
    status_code = 202 if created else 200
    payload = await sync_to_async(_turn_payload, thread_sensitive=True)(turn)
    return _private_response(JsonResponse(payload, status=status_code))


async def get_turn_view(request: HttpRequest, turn_id: str) -> JsonResponse:
    if request.method != "GET":
        return JsonResponse({"error": {"code": "METHOD_NOT_ALLOWED"}}, status=405)
    try:
        auth = await _auth_context(request)
    except PermissionError:
        return JsonResponse({"error": {"code": "UNAUTHENTICATED"}}, status=401)
    turn = await sync_to_async(_get_owned_turn, thread_sensitive=True)(turn_id, auth)
    if turn is None:
        return _private_response(JsonResponse({"error": {"code": "NOT_FOUND"}}, status=404))
    payload = await sync_to_async(_turn_payload, thread_sensitive=True)(turn)
    return _private_response(JsonResponse(payload))


async def cancel_turn_view(request: HttpRequest, turn_id: str) -> JsonResponse:
    if request.method != "POST":
        return JsonResponse({"error": {"code": "METHOD_NOT_ALLOWED"}}, status=405)
    try:
        auth = await _auth_context(request)
    except PermissionError:
        return JsonResponse({"error": {"code": "UNAUTHENTICATED"}}, status=401)
    turn = await sync_to_async(_cancel_owned_turn, thread_sensitive=True)(turn_id, auth)
    if turn is None:
        return _private_response(JsonResponse({"error": {"code": "NOT_FOUND"}}, status=404))
    payload = await sync_to_async(_turn_payload, thread_sensitive=True)(turn)
    return _private_response(JsonResponse(payload))


async def events_view(request: HttpRequest, turn_id: str) -> StreamingHttpResponse | JsonResponse:
    if request.method != "GET":
        return JsonResponse({"error": {"code": "METHOD_NOT_ALLOWED"}}, status=405)
    try:
        auth = await _auth_context(request)
    except PermissionError:
        return JsonResponse({"error": {"code": "UNAUTHENTICATED"}}, status=401)
    try:
        sequence = max(0, int(request.headers.get("Last-Event-ID") or request.GET.get("after") or 0))
    except ValueError:
        return _private_response(JsonResponse({"error": {"code": "INVALID_REQUEST"}}, status=400))
    turn = await sync_to_async(_get_owned_turn, thread_sensitive=True)(turn_id, auth)
    if turn is None:
        return _private_response(JsonResponse({"error": {"code": "NOT_FOUND"}}, status=404))
    if turn.capability == "complex_question_answer":
        from ai_chat.complex_chat_integration import complex_events_response
        return complex_events_response(turn)
    if (
        not getattr(settings, "AI_CHAT_V2_ASYNC_EXECUTION", True)
        and turn.status in {ChatTurn.Status.ADMITTED, ChatTurn.Status.QUEUED}
    ):
        admission = DjangoCacheAdmission()
        lease = await sync_to_async(admission.acquire, thread_sensitive=True)(auth)
        if lease is None:
            return _private_response(JsonResponse({"error": {"code": "QUEUE_FULL", "retryable": True}}, status=429))
        try:
            turn = await sync_to_async(_service().run, thread_sensitive=True)(auth, turn)
        finally:
            await sync_to_async(admission.release, thread_sensitive=True)(auth, lease)

    async def stream():
        cursor = sequence
        loop = asyncio.get_running_loop()
        deadline = loop.time() + max(5, int(getattr(settings, "AI_CHAT_V2_SSE_MAX_SEC", 60)))
        terminal = {
            ChatTurn.Status.COMPLETED,
            ChatTurn.Status.FAILED,
            ChatTurn.Status.CANCELLED,
        }
        heartbeat_at = loop.time()

        async def emit_events_after_cursor():
            nonlocal cursor
            events = await sync_to_async(_events_after, thread_sensitive=True)(
                turn_id,
                cursor,
            )
            for event in events:
                cursor = max(cursor, event.sequence)
                yield (
                    f"id: {event.sequence}\n"
                    f"event: {event.event_type}\n"
                    f"data: {json.dumps(event.payload, ensure_ascii=False)}\n\n"
                ).encode("utf-8")

        while True:
            async for chunk in emit_events_after_cursor():
                yield chunk

            current = await sync_to_async(_get_owned_turn, thread_sensitive=True)(turn_id, auth)
            if current is None:
                break
            if current.status in terminal:
                # The status and event ledger are committed atomically, but
                # the first event poll can race the worker's commit.  Drain
                # once after observing a terminal status so a reconnecting
                # client cannot miss the answer/error event.
                async for chunk in emit_events_after_cursor():
                    yield chunk
                break
            now = loop.time()
            if now >= deadline:
                yield b": stream-window-expired\n\n"
                break
            if now >= heartbeat_at:
                yield b": keep-alive\n\n"
                heartbeat_at = now + 10
            await asyncio.sleep(0.25)

    response = _private_response(StreamingHttpResponse(stream(), content_type="text/event-stream"))
    response["X-Accel-Buffering"] = "no"
    return response


def _get_owned_turn(turn_id: str, auth: AuthorizationContext) -> ChatTurn | None:
    return ChatTurn.objects.filter(id=turn_id, tenant_key=auth.tenant_key, principal_id=auth.principal_id).first()


def _owns_conversation(conversation_id: str, auth: AuthorizationContext) -> bool:
    return ChatConversation.objects.filter(
        id=conversation_id,
        tenant_key=auth.tenant_key,
        principal_id=auth.principal_id,
    ).exists()


def _conversation_turns(
    conversation_id: str,
    auth: AuthorizationContext,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[ChatTurn], bool]:
    rows = list(
        ChatTurn.objects.filter(
            conversation_id=conversation_id,
            tenant_key=auth.tenant_key,
            principal_id=auth.principal_id,
        )
        .prefetch_related("evidence")
        .order_by("-created_at", "-id")[offset : offset + limit + 1]
    )
    # Query newest-first so the default bounded page does not hide recent
    # turns; restore chronological order for prompt/UI rendering.
    page = list(reversed(rows[:limit]))
    return page, len(rows) > limit


def _page_params(request: HttpRequest, *, default_limit: int, max_limit: int) -> tuple[int, int]:
    if max_limit < 1:
        raise ValueError("invalid pagination configuration")
    default_limit = min(default_limit, max_limit)
    raw_limit = request.GET.get("limit", str(default_limit))
    raw_offset = request.GET.get("offset", "0")
    limit = int(raw_limit)
    offset = int(raw_offset)
    max_offset = int(getattr(settings, "AI_CHAT_PAGE_OFFSET_MAX", 10000))
    if max_offset < 1 or limit < 1 or limit > max_limit or offset < 0 or offset > max_offset:
        raise ValueError("invalid pagination")
    return limit, offset


def _events_after(turn_id: str, sequence: int) -> list[ChatEvent]:
    return list(ChatEvent.objects.filter(turn_id=turn_id, sequence__gt=sequence).order_by("sequence"))


def _cancel_owned_turn(turn_id: str, auth: AuthorizationContext) -> ChatTurn | None:
    turn = _get_owned_turn(turn_id, auth)
    if turn is None:
        return None
    if turn.capability == "complex_question_answer":
        from django.utils import timezone
        from ai_chat.infrastructure.complex_chat_repository import ComplexChatRepository
        return ComplexChatRepository().cancel(turn_id, auth, now=timezone.now())
    return ChatTurnRepository().request_cancel(turn)


def _turn_payload(turn: ChatTurn) -> dict[str, Any]:
    if turn.capability == "complex_question_answer":
        from dataclasses import asdict
        from django.utils import timezone
        from datetime import timedelta
        from ai_chat.complex_chat_integration import guarded_complex_answer
        visibility = []
        answer = guarded_complex_answer(turn, visibility=visibility) if turn.status == "completed" else None
        revalidate_at = timezone.now() + timedelta(seconds=20)
        if answer and answer.degradation != "source_authorization_changed" and visibility:
            revalidate_at = min(revalidate_at, *visibility)
        return {
            "turn_id": str(turn.id), "conversation_id": str(turn.conversation_id),
            "input_text": turn.input_text, "status": turn.status, "sequence": turn.sequence,
            "capability_id": turn.capability,
            "answer": {"state": answer.state, "text": answer.text, "capability_id": answer.capability_id,
                       "claims": list(answer.claims), "degradation": answer.degradation,
                       "routing": answer.routing_metadata} if answer else None,
            "evidence": [asdict(item) for item in answer.evidence] if answer else [],
            "error": {"code": turn.error_code, "message": "Complex answer unavailable."} if turn.error_code else None,
            "events_url": f"/api/v2/ai/chat/turns/{turn.id}/events",
            "complex_revalidate_at": revalidate_at.isoformat(),
        }
    evidence = [
        {"evidence_id": item.evidence_id, "source_type": item.source_type, "source_ref": item.source_ref, "claim_scope": item.claim_scope, "metadata": item.metadata}
        for item in turn.evidence.all()
    ]
    return {
        "turn_id": str(turn.id),
        "conversation_id": str(turn.conversation_id),
        "input_text": turn.input_text,
        "status": turn.status,
        "sequence": turn.sequence,
        "capability_id": turn.capability,
        "answer": {**turn.answer_payload, "text": turn.answer_text} if turn.answer_text else None,
        "error": {"code": turn.error_code, "message": "Chat turn failed."} if turn.error_code else None,
        "evidence": evidence,
        "events_url": f"/api/v2/ai/chat/turns/{turn.id}/events",
    }


def _conversation_payload(conversation) -> dict[str, Any]:
    return {
        "conversation_id": str(conversation.id),
        "status": conversation.status,
        "title": conversation.title,
        "locale": conversation.locale,
        # list_conversations annotates this count in the same query; the
        # fallback keeps create-conversation responses correct without an
        # extra query in the paginated list path.
        "turn_count": getattr(conversation, "turn_count", 0),
        "created_at": conversation.created_at.isoformat(),
        "updated_at": conversation.updated_at.isoformat(),
    }


def _runtime_catalog(service_plan: str | None, *, principal_id: str | None = None) -> list[dict[str, object]]:
    catalog = [dict(item) for item in public_catalog()]
    if not getattr(settings, "AI_CHAT_V2_ENABLED", False):
        for item in catalog:
            if item["status"] == "enabled":
                item["status"] = "disabled"
    else:
        r2_enabled = (
            getattr(settings, "AI_CHAT_R2_DOCUMENT_ENABLED", False)
            and service_plan in getattr(
                settings,
                "AI_CHAT_R2_ALLOWED_PLANS",
                ("premium", "enterprise", "internal"),
            )
        )
        r3_enabled = getattr(settings, "AI_CHAT_R3_RELATIONSHIP_ENABLED", False)
        for item in catalog:
            if r2_enabled and item["capability_id"] == "document_explanation" and item["status"] == "gated":
                item["status"] = "enabled"
            if r3_enabled and item["capability_id"] == "relationship_graph" and item["status"] == "gated":
                item["status"] = "enabled"
            if item["capability_id"] == "complex_question_answer":
                from ai_chat.complex_chat_integration import complex_chat_enabled
                allowed_plans = getattr(settings, "AI_CHAT_COMPLEX_ALLOWED_PLANS", ("premium", "enterprise", "internal"))
                if (complex_chat_enabled() and type(allowed_plans) in (list, tuple) and service_plan in allowed_plans
                        and type(principal_id) is str and principal_id.startswith("user:")):
                    item["status"] = "enabled"
    return catalog


def _database_ready() -> bool:
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            return cursor.fetchone() == (1,)
    except Exception:
        return False
