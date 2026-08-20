"""Redis-backed LLM capacity isolation for Chatbot and Trading Agents."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from django.conf import settings

logger = logging.getLogger("aiagents.provider_capacity")

GLOBAL_KEY = "ai:llm:global_inflight"
CONSUMER_PREFIX = "ai:llm:consumer:"
SUPPORTED_CONSUMERS = frozenset({"chatbot", "tradingagents"})


class ProviderCapacityError(RuntimeError):
    pass


class ProviderCapacityBusy(ProviderCapacityError):
    pass


class ProviderCapacityUnavailable(ProviderCapacityError):
    pass


@dataclass
class ProviderCapacityLease:
    consumer: str
    global_held: bool = False
    consumer_held: bool = False
    released: bool = False


def consumer_key(consumer: str) -> str:
    normalized = str(consumer or "").strip().lower()
    if normalized not in SUPPORTED_CONSUMERS:
        raise ValueError("INVALID_AI_CONSUMER")
    return f"{CONSUMER_PREFIX}{normalized}:inflight"


def _limits(consumer: str) -> tuple[int, int]:
    normalized = str(consumer or "").strip().lower()
    global_limit = int(getattr(settings, "AI_LLM_GLOBAL_INFLIGHT", 0))
    setting_name = "AI_LLM_CHAT_INFLIGHT" if normalized == "chatbot" else "AI_LLM_TRADINGAGENTS_INFLIGHT"
    return global_limit, int(getattr(settings, setting_name, 0))


def get_provider_redis_client():
    try:
        from django_redis import get_redis_connection

        return get_redis_connection("default")
    except Exception as exc:
        logger.warning("event=ai.llm.capacity.redis_unavailable error_type=%s", type(exc).__name__)
        return None


def _incr(client, key: str, ttl_sec: int) -> int:
    value = int(client.incr(key))
    client.expire(key, ttl_sec)
    return value


_DECR_FLOOR_SCRIPT = """
local value = redis.call('DECR', KEYS[1])
if value < 0 then
  redis.call('SET', KEYS[1], 0)
  return 0
end
return value
"""


def _decr_floor(client, key: str) -> int:
    try:
        return int(client.eval(_DECR_FLOOR_SCRIPT, 1, key))
    except Exception:
        value = int(client.decr(key))
        if value < 0:
            client.set(key, 0)
            return 0
        return value


def acquire_provider_capacity(consumer: str, *, redis_client: Any | None = None) -> ProviderCapacityLease:
    normalized = str(consumer or "").strip().lower()
    key = consumer_key(normalized)
    global_limit, consumer_limit = _limits(normalized)
    lease = ProviderCapacityLease(consumer=normalized)
    if global_limit <= 0 and consumer_limit <= 0:
        return lease

    client = redis_client if redis_client is not None else get_provider_redis_client()
    if client is None:
        raise ProviderCapacityUnavailable("LLM_CAPACITY_REDIS_UNAVAILABLE")
    ttl = max(60, int(getattr(settings, "AI_LLM_CAPACITY_LEASE_TTL_SEC", 1200)))

    if global_limit > 0:
        global_count = _incr(client, GLOBAL_KEY, ttl)
        if global_count > global_limit:
            _decr_floor(client, GLOBAL_KEY)
            logger.info("event=ai.llm.capacity.busy consumer=%s scope=global", normalized)
            raise ProviderCapacityBusy("LLM_GLOBAL_CAPACITY_BUSY")
        lease.global_held = True

    if consumer_limit > 0:
        consumer_count = _incr(client, key, ttl)
        if consumer_count > consumer_limit:
            _decr_floor(client, key)
            if lease.global_held:
                _decr_floor(client, GLOBAL_KEY)
                lease.global_held = False
            logger.info("event=ai.llm.capacity.busy consumer=%s scope=consumer", normalized)
            raise ProviderCapacityBusy("LLM_CONSUMER_CAPACITY_BUSY")
        lease.consumer_held = True

    logger.info("event=ai.llm.capacity.acquired consumer=%s", normalized)
    return lease


def release_provider_capacity(lease: ProviderCapacityLease | None, *, redis_client: Any | None = None) -> None:
    if lease is None or lease.released:
        return
    if not lease.global_held and not lease.consumer_held:
        lease.released = True
        return
    client = redis_client if redis_client is not None else get_provider_redis_client()
    if client is None:
        logger.warning("event=ai.llm.capacity.release_failed consumer=%s reason=redis", lease.consumer)
        return
    try:
        if lease.consumer_held:
            _decr_floor(client, consumer_key(lease.consumer))
        if lease.global_held:
            _decr_floor(client, GLOBAL_KEY)
        lease.released = True
        logger.info("event=ai.llm.capacity.released consumer=%s", lease.consumer)
    except Exception as exc:
        logger.warning(
            "event=ai.llm.capacity.release_failed consumer=%s error_type=%s",
            lease.consumer,
            type(exc).__name__,
        )

