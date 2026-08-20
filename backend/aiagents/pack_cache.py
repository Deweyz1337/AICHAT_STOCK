"""Cross-user data pack cache keyed by (ticker, date, data_version).

Uses Django cache when available, with a file fallback under
``AI_RESULTS_DIR/cache/packs``. File entries include ``expires_at`` so they
respect the same TTL as Django cache (not immortal).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import tempfile
import time
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

# Bump when pack schema / indicator set changes so stale entries are ignored.
DATA_PACK_VERSION = "v2"


def pack_cache_enabled() -> bool:
    return bool(getattr(settings, "AI_DATA_PACK_CACHE_ENABLED", True))


def pack_cache_key(ticker: str, analysis_date: str, model_tier: str = "low") -> str:
    symbol = (ticker or "").strip().upper()
    tier = (model_tier or "low").lower()
    raw = f"{DATA_PACK_VERSION}:{symbol}:{analysis_date}:{tier}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]
    return f"aiagents:datapack:{digest}"


def _default_ttl() -> int:
    return int(getattr(settings, "AI_DATA_PACK_CACHE_TTL_SEC", 6 * 3600))


def _file_cache_path(key: str) -> Path:
    root = Path(getattr(settings, "AI_RESULTS_DIR", "media/aiagents")) / "cache" / "packs"
    root.mkdir(parents=True, exist_ok=True)
    safe = key.replace(":", "_")
    return root / f"{safe}.json"


def is_pack_cacheable(pack: dict[str, Any]) -> bool:
    """Only cache healthy packs so one failed prefetch cannot poison others."""
    if not isinstance(pack, dict) or not pack:
        return False
    if pack.get("error"):
        return False
    quality = pack.get("data_quality") or {}
    if not isinstance(quality, dict):
        return False
    # Any hard section error → skip (transient CLAW blips must not freeze).
    for key, value in quality.items():
        if key == "cache":
            continue
        if str(value).lower() == "error":
            return False
    ohlcv_q = str(quality.get("ohlcv") or "").lower()
    if ohlcv_q not in ("ok", "partial"):
        return False
    snap = pack.get("verified_snapshot")
    if not isinstance(snap, dict) or not snap:
        return False
    return True


def _unwrap_file_payload(data: Any, *, now: float) -> dict[str, Any] | None:
    """Accept envelope ``{pack, expires_at}`` or reject legacy bare packs."""
    if not isinstance(data, dict):
        return None
    # New envelope format
    if "pack" in data and "expires_at" in data:
        try:
            expires_at = float(data["expires_at"])
        except (TypeError, ValueError):
            return None
        if expires_at <= now:
            return None
        pack = data.get("pack")
        if isinstance(pack, dict) and pack.get("ticker"):
            pack = dict(pack)
            pack["_cache_expires_at"] = expires_at
            return pack
        return None
    # Legacy bare pack (no TTL) — do not treat as valid forever.
    return None


def get_cached_data_pack(ticker: str, analysis_date: str, model_tier: str = "low") -> dict[str, Any] | None:
    if not pack_cache_enabled():
        return None
    key = pack_cache_key(ticker, analysis_date, model_tier)
    now = time.time()

    try:
        hit = cache.get(key)
        if isinstance(hit, dict) and hit.get("ticker"):
            return hit
    except Exception as exc:
        logger.debug("Django cache get failed for pack: %s", exc)

    path = _file_cache_path(key)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.debug("File pack cache read failed: %s", exc)
        return None

    pack = _unwrap_file_payload(data, now=now)
    if pack is None:
        # Expired or legacy — delete so we do not keep serving forever.
        try:
            path.unlink(missing_ok=True)
        except Exception:
            pass
        return None

    expires_at = float(pack.pop("_cache_expires_at", now))
    remaining = max(1, int(expires_at - now))
    # Re-warm Django cache from a valid file hit.
    try:
        cache.set(key, pack, timeout=remaining)
    except Exception as exc:
        logger.debug("Django cache re-warm failed for pack: %s", exc)
    return pack


def set_cached_data_pack(
    ticker: str,
    analysis_date: str,
    pack: dict[str, Any],
    *,
    model_tier: str = "low",
    ttl_seconds: int | None = None,
) -> None:
    if not pack_cache_enabled() or not isinstance(pack, dict):
        return
    if not is_pack_cacheable(pack):
        return
    key = pack_cache_key(ticker, analysis_date, model_tier)
    ttl = _default_ttl() if ttl_seconds is None else int(ttl_seconds)
    if ttl <= 0:
        return
    try:
        cache.set(key, pack, timeout=ttl)
    except Exception as exc:
        logger.debug("Django cache set failed for pack: %s", exc)
    try:
        path = _file_cache_path(key)
        envelope = {
            "expires_at": time.time() + ttl,
            "pack": pack,
            "data_pack_version": DATA_PACK_VERSION,
        }
        # Atomic write: temp file in same dir then replace.
        fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(envelope, handle, ensure_ascii=False, default=str)
            os.replace(tmp_name, path)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
    except Exception as exc:
        logger.debug("File pack cache write failed: %s", exc)
