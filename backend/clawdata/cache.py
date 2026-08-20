"""
Cache utilities for clawdata API views.

Provides a decorator to cache DRF Response.data at the view level.
Cache keys are built from a prefix + a hash of the relevant request parameters.
"""

import hashlib
import json
import logging
from functools import wraps
from typing import Any, Callable

from django.core.cache import cache

logger = logging.getLogger(__name__)

# TTL constants (seconds)
TTL_ICB = 24 * 60 * 60          # 24 hours — rarely changes
TTL_STOCK_OVERVIEW = 30 * 60    # 30 minutes — updates per session
TTL_COMPANY_DETAIL = 4 * 60 * 60  # 4 hours
TTL_DAILY_CANDLES = 4 * 60 * 60   # 4 hours — EOD data
TTL_HEALTH_SCORE = 6 * 60 * 60    # 6 hours — quarterly data
TTL_FINANCIALS = 6 * 60 * 60      # 6 hours — quarterly data
TTL_INTRADAY = 30 * 60            # 30 minutes
TTL_MACRO = 4 * 60 * 60           # 4 hours — monthly data
TTL_FUNDAMENTAL = 6 * 60 * 60     # 6 hours — annual/quarterly data
TTL_BIG_SNAPSHOT = 15 * 60         # 15 minutes — EOD snapshot data


def _make_hash(params: dict[str, Any]) -> str:
    """Create a short hash from query parameters for cache key."""
    raw = json.dumps(params, sort_keys=True, default=str)
    return hashlib.md5(raw.encode()).hexdigest()[:12]


def cached_view(prefix: str, ttl: int, key_args: list[str] | None = None):
    """
    Decorator for DRF APIView GET methods.

    Caches Response.data (the serialized payload before DRF renders it).

    Args:
        prefix: Cache key prefix (e.g. 'icb', 'stocks', 'candles')
        ttl: Time-to-live in seconds
        key_args: List of kwargs to include in cache key (e.g. ['ticker']).
                  Query params are always included via hash.

    Usage:
        class MyView(APIView):
            @cached_view('icb', TTL_ICB)
            def get(self, request, ...):
                return Response(data)
    """
    def decorator(view_method: Callable) -> Callable:
        @wraps(view_method)
        def wrapper(self, request, *args, **kwargs):
            # Build cache key
            parts = [prefix]

            # Add URL kwargs (like ticker)
            if key_args:
                for k in key_args:
                    val = kwargs.get(k, '')
                    if val:
                        parts.append(str(val).upper())

            # Add query params hash
            query_dict = dict(request.query_params)
            if query_dict:
                parts.append(_make_hash(query_dict))

            # KEY_PREFIX ('tw') is added by django-redis; don't duplicate it here
            cache_key = ':'.join(parts)

            # Try cache hit
            cached_data = cache.get(cache_key)
            if cached_data is not None:
                logger.debug('Cache HIT: %s', cache_key)
                from rest_framework.response import Response
                return Response(cached_data)

            # Cache miss — execute view
            logger.debug('Cache MISS: %s', cache_key)
            response = view_method(self, request, *args, **kwargs)

            # Only cache successful responses
            if response.status_code == 200:
                cache.set(cache_key, response.data, ttl)

            return response
        return wrapper
    return decorator
