from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

from django.db import DatabaseError, connection


REGISTRY_FALLBACK_PATH = Path(__file__).with_name("verified_field_registry.json")


def normalize_field_code(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip().lower()


def build_registry_from_rows(rows: Iterable[dict[str, Any]]) -> dict[str, dict[str, str]]:
    registry: dict[str, dict[str, str]] = {}
    for row in rows:
        if row.get("is_active") is False:
            continue

        code = normalize_field_code(row.get("field_code"))
        if not code:
            continue

        entry = {
            "vi": row.get("label_vi"),
            "en": row.get("label_en"),
            "zh_cn": row.get("label_zh_cn"),
            "zh_tw": row.get("label_zh_tw"),
            "verification_status": row.get("verification_status"),
        }
        registry[code] = {
            key: value
            for key, value in entry.items()
            if value is not None and str(value).strip() != ""
        }

    return registry


def _load_registry_from_file() -> dict[str, dict[str, str]]:
    raw = json.loads(REGISTRY_FALLBACK_PATH.read_text(encoding="utf-8"))
    return {normalize_field_code(code): labels for code, labels in raw.items()}


def _load_translation_rows_from_db() -> list[dict[str, Any]]:
    sql = """
        SELECT
            stmt_type,
            field_code,
            label_vi,
            label_en,
            label_zh_cn,
            label_zh_tw,
            verification_status,
            is_active
        FROM tradingweb_ref.financial_field_translations
        WHERE is_active = true
    """
    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '10s'")
        cursor.execute(sql)
        columns = [col[0] for col in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]


@lru_cache(maxsize=1)
def get_financial_field_registry() -> dict[str, dict[str, str]]:
    try:
        rows = _load_translation_rows_from_db()
    except DatabaseError:
        return _load_registry_from_file()
    except Exception as exc:
        if exc.__class__.__name__ == "DatabaseOperationForbidden":
            return _load_registry_from_file()
        raise

    registry = build_registry_from_rows(rows)
    if registry:
        return registry
    return _load_registry_from_file()


def clear_financial_field_registry_cache() -> None:
    get_financial_field_registry.cache_clear()
