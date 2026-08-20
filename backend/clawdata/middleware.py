import secrets
import time
from collections import defaultdict, deque

from django.conf import settings
from django.http import JsonResponse


SESSION_COOKIE = 'tw_api_session'
BOOTSTRAP_PATHS = {
    '/api/v1/core/health/',
    '/health/',
}

_requests: dict[str, deque[float]] = defaultdict(deque)


class ApiSessionGateMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not getattr(settings, 'API_SESSION_GATE_ENABLED', False) or not request.path.startswith('/api/'):
            return self.get_response(request)

        if request.path in BOOTSTRAP_PATHS:
            response = self.get_response(request)
            self._ensure_cookie(response, request)
            return response

        token = request.COOKIES.get(SESSION_COOKIE)
        if not token:
            return JsonResponse(
                {
                    'error': {
                        'code': 'api_session_required',
                        'message': 'API session is required',
                        'details': {'detail': 'Call the API bootstrap endpoint before requesting data.'},
                    }
                },
                status=403,
            )

        if self._rate_limited(request):
            return JsonResponse(
                {
                    'error': {
                        'code': 'rate_limited',
                        'message': 'Too many requests',
                        'details': {'detail': 'Request rate exceeded.'},
                    }
                },
                status=429,
            )

        response = self.get_response(request)
        self._ensure_cookie(response, request)
        return response

    def _ensure_cookie(self, response, request):
        if request.COOKIES.get(SESSION_COOKIE):
            return
        response.set_cookie(
            SESSION_COOKIE,
            secrets.token_urlsafe(24),
            max_age=getattr(settings, 'API_SESSION_COOKIE_AGE', 3600),
            httponly=True,
            secure=not settings.DEBUG,
            samesite='Lax',
        )

    def _rate_limited(self, request) -> bool:
        limit = getattr(settings, 'API_RATE_LIMIT_PER_MINUTE', 120)
        if limit <= 0:
            return False

        key = f"{request.META.get('REMOTE_ADDR', '')}:{request.COOKIES.get(SESSION_COOKIE, '')}"
        now = time.monotonic()
        bucket = _requests[key]
        while bucket and now - bucket[0] > 60:
            bucket.popleft()
        if len(bucket) >= limit:
            return True
        bucket.append(now)
        return False
