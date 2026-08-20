from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from typing import Any, Iterable

from django.db import connection, transaction

from .utils import json_default


@dataclass(frozen=True)
class CorporateActionWriteSummary:
    batch_id: str
    raw_rows: int
    normalized_rows: int
    task_rows: int


def start_crawl_batch(
    *,
    batch_id: str,
    source: str,
    purpose: str,
    symbol_scope: str,
    date_from: date,
    date_to: date,
    metadata: dict[str, Any] | None = None,
) -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO tradingweb_events.crawl_batch
                (batch_id, source, purpose, symbol_scope, date_from, date_to, status, metadata)
            VALUES (%s, %s, %s, %s, %s, %s, 'running', %s::jsonb)
            ON CONFLICT (batch_id)
            DO UPDATE SET
                source = EXCLUDED.source,
                purpose = EXCLUDED.purpose,
                symbol_scope = EXCLUDED.symbol_scope,
                date_from = EXCLUDED.date_from,
                date_to = EXCLUDED.date_to,
                status = 'running',
                completed_at = NULL,
                metadata = tradingweb_events.crawl_batch.metadata || EXCLUDED.metadata
            """,
            [batch_id, source, purpose, symbol_scope, date_from, date_to, _jsonb(metadata or {})],
        )


def complete_crawl_batch(batch_id: str, *, status: str, metadata: dict[str, Any] | None = None) -> None:
    if status not in {"completed", "failed", "cancelled"}:
        raise ValueError("batch status must be completed, failed, or cancelled")
    with connection.cursor() as cursor:
        cursor.execute(
            """
            UPDATE tradingweb_events.crawl_batch
            SET status = %s,
                completed_at = now(),
                metadata = metadata || %s::jsonb
            WHERE batch_id = %s
            """,
            [status, _jsonb(metadata or {}), batch_id],
        )


def write_corporate_action_records(
    *,
    batch_id: str,
    raw_records: Iterable[dict[str, Any]],
    normalized_records: Iterable[dict[str, Any]],
    task_records: Iterable[dict[str, Any]],
) -> CorporateActionWriteSummary:
    raw_list = list(raw_records)
    normalized_list = list(normalized_records)
    task_list = list(task_records)

    with transaction.atomic():
        raw_id_by_key = _upsert_raw_records(batch_id, raw_list)
        _upsert_normalized_records(raw_id_by_key, normalized_list)
        _upsert_task_records(batch_id, task_list)

    return CorporateActionWriteSummary(
        batch_id=batch_id,
        raw_rows=len(raw_list),
        normalized_rows=len(normalized_list),
        task_rows=len(task_list),
    )


def _upsert_raw_records(batch_id: str, records: list[dict[str, Any]]) -> dict[tuple[str, str, str], int]:
    raw_id_by_key: dict[tuple[str, str, str], int] = {}
    with connection.cursor() as cursor:
        for record in records:
            source = record["source"]
            symbol = record["symbol"]
            payload_hash = record["payload_hash"]
            params = _raw_params(batch_id, record)
            if record.get("provider_event_id"):
                cursor.execute(_UPSERT_RAW_BY_PROVIDER_ID_SQL, params)
            else:
                cursor.execute(_UPSERT_RAW_BY_PAYLOAD_HASH_SQL, params)
            raw_id = cursor.fetchone()[0]
            raw_id_by_key[(source, symbol, payload_hash)] = raw_id
    return raw_id_by_key


def _upsert_normalized_records(
    raw_id_by_key: dict[tuple[str, str, str], int],
    records: list[dict[str, Any]],
) -> None:
    with connection.cursor() as cursor:
        for record in records:
            raw_key = (record["source"], record["symbol"], record["raw_payload_hash"])
            raw_id = raw_id_by_key.get(raw_key)
            if raw_id is None:
                raise ValueError(f"Missing raw_id for normalized corporate action {record['canonical_event_key']}")
            cursor.execute(_UPSERT_NORMALIZED_SQL, _normalized_params(raw_id, record))


def _upsert_task_records(batch_id: str, records: list[dict[str, Any]]) -> None:
    with connection.cursor() as cursor:
        for record in records:
            cursor.execute(
                """
                INSERT INTO tradingweb_events.crawl_task
                    (batch_id, symbol, endpoint, window_start, window_end, page, status,
                     rows_written, error_kind, error_message, retry_count, started_at, completed_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 0, now(), now())
                ON CONFLICT (batch_id, symbol, endpoint, window_start, window_end, page)
                DO UPDATE SET
                    status = EXCLUDED.status,
                    rows_written = EXCLUDED.rows_written,
                    error_kind = EXCLUDED.error_kind,
                    error_message = EXCLUDED.error_message,
                    completed_at = now()
                """,
                [
                    batch_id,
                    record["symbol"],
                    record["endpoint"],
                    record.get("window_start"),
                    record.get("window_end"),
                    record.get("page") or 0,
                    record["status"],
                    record.get("rows_written") or 0,
                    record.get("error_kind"),
                    record.get("error_message"),
                ],
            )


def _raw_params(batch_id: str, record: dict[str, Any]) -> list[Any]:
    return [
        batch_id,
        record["source"],
        record.get("provider_event_id"),
        record.get("provider_symbol"),
        record["symbol"],
        record.get("exchange"),
        record.get("provider_event_code"),
        record.get("event_list_code"),
        record.get("event_name"),
        record.get("event_title"),
        record.get("public_date"),
        record.get("issue_date"),
        record.get("exright_date"),
        record.get("record_date"),
        record.get("value_text"),
        record.get("ratio_text"),
        record.get("raw_event_description"),
        _jsonb(record.get("raw_payload") or {}),
        record["payload_hash"],
        record["adapter_version"],
    ]


def _normalized_params(raw_id: int, record: dict[str, Any]) -> list[Any]:
    return [
        raw_id,
        record["canonical_event_key"],
        record["symbol"],
        record["action_type"],
        record.get("event_code"),
        record.get("event_name"),
        record.get("event_title"),
        record.get("exright_date"),
        record.get("record_date"),
        record.get("payment_or_issue_date"),
        record.get("public_date"),
        record.get("cash_amount_vnd"),
        record.get("stock_ratio"),
        record.get("rights_ratio"),
        record.get("rights_issue_price_vnd"),
        record.get("share_quantity"),
        record.get("is_price_adjusting"),
        record.get("is_timeline_event"),
        record["source"],
        record.get("source_priority") or 0,
        record["parser_version"],
        record.get("parse_confidence"),
        record["parse_status"],
    ]


def _jsonb(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=json_default)


_RAW_INSERT_COLUMNS = """
    batch_id,
    source,
    provider_event_id,
    provider_symbol,
    symbol,
    exchange,
    provider_event_code,
    event_list_code,
    event_name,
    event_title,
    public_date,
    issue_date,
    exright_date,
    record_date,
    value_text,
    ratio_text,
    raw_event_description,
    raw_payload,
    payload_hash,
    adapter_version
"""

_RAW_VALUES = """
    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s
"""

_RAW_UPDATE_SET = """
    batch_id = EXCLUDED.batch_id,
    provider_event_id = EXCLUDED.provider_event_id,
    provider_symbol = EXCLUDED.provider_symbol,
    exchange = EXCLUDED.exchange,
    provider_event_code = EXCLUDED.provider_event_code,
    event_list_code = EXCLUDED.event_list_code,
    event_name = EXCLUDED.event_name,
    event_title = EXCLUDED.event_title,
    public_date = EXCLUDED.public_date,
    issue_date = EXCLUDED.issue_date,
    exright_date = EXCLUDED.exright_date,
    record_date = EXCLUDED.record_date,
    value_text = EXCLUDED.value_text,
    ratio_text = EXCLUDED.ratio_text,
    raw_event_description = EXCLUDED.raw_event_description,
    raw_payload = EXCLUDED.raw_payload,
    payload_hash = EXCLUDED.payload_hash,
    adapter_version = EXCLUDED.adapter_version
"""

_UPSERT_RAW_BY_PAYLOAD_HASH_SQL = f"""
    INSERT INTO tradingweb_events.corporate_action_raw ({_RAW_INSERT_COLUMNS})
    VALUES ({_RAW_VALUES})
    ON CONFLICT (source, symbol, payload_hash)
    DO UPDATE SET {_RAW_UPDATE_SET}
    RETURNING raw_id
"""

_UPSERT_RAW_BY_PROVIDER_ID_SQL = f"""
    INSERT INTO tradingweb_events.corporate_action_raw ({_RAW_INSERT_COLUMNS})
    VALUES ({_RAW_VALUES})
    ON CONFLICT (source, symbol, provider_event_id)
    DO UPDATE SET {_RAW_UPDATE_SET}
    RETURNING raw_id
"""

_UPSERT_NORMALIZED_SQL = """
    INSERT INTO tradingweb_events.corporate_action_normalized (
        raw_id,
        canonical_event_key,
        symbol,
        action_type,
        event_code,
        event_name,
        event_title,
        exright_date,
        record_date,
        payment_or_issue_date,
        public_date,
        cash_amount_vnd,
        stock_ratio,
        rights_ratio,
        rights_issue_price_vnd,
        share_quantity,
        is_price_adjusting,
        is_timeline_event,
        source,
        source_priority,
        parser_version,
        parse_confidence,
        parse_status
    )
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
    ON CONFLICT (source, raw_id, parser_version)
    DO UPDATE SET
        canonical_event_key = EXCLUDED.canonical_event_key,
        symbol = EXCLUDED.symbol,
        action_type = EXCLUDED.action_type,
        event_code = EXCLUDED.event_code,
        event_name = EXCLUDED.event_name,
        event_title = EXCLUDED.event_title,
        exright_date = EXCLUDED.exright_date,
        record_date = EXCLUDED.record_date,
        payment_or_issue_date = EXCLUDED.payment_or_issue_date,
        public_date = EXCLUDED.public_date,
        cash_amount_vnd = EXCLUDED.cash_amount_vnd,
        stock_ratio = EXCLUDED.stock_ratio,
        rights_ratio = EXCLUDED.rights_ratio,
        rights_issue_price_vnd = EXCLUDED.rights_issue_price_vnd,
        share_quantity = EXCLUDED.share_quantity,
        is_price_adjusting = EXCLUDED.is_price_adjusting,
        is_timeline_event = EXCLUDED.is_timeline_event,
        source_priority = EXCLUDED.source_priority,
        parse_confidence = EXCLUDED.parse_confidence,
        parse_status = EXCLUDED.parse_status,
        updated_at = now()
"""
