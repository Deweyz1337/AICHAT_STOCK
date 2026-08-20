from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Iterable

import psycopg
from psycopg.types.json import Jsonb

from . import DEFAULT_ADAPTER_VERSION
from .adjustments import aggregate_price_adjusting_terms, cash_dividend_yield, compute_group_adjustment
from .models import NormalizedCorporateAction, PriceHistoryRow
from .parsers import adapt_ssi_corporate_action
from .utils import SOURCE_PRIORITIES, canonical_event_key, json_default, stable_payload_hash


ADJUSTMENT_POLICY = "forward_adjusted_ssi_v1"
MIN_AUTOMATIC_FACTOR = Decimal("0.05")
MIN_CASH_ONLY_AUTOMATIC_FACTOR = Decimal("0.001")
MAX_AUTOMATIC_FACTOR = Decimal("2")


@dataclass(frozen=True)
class WriteSummary:
    raw_rows: int = 0
    normalized_rows: int = 0
    task_rows: int = 0
    price_rows: int = 0
    raw_audit_rows: int = 0
    group_rows: int = 0
    factor_rows: int = 0
    yield_rows: int = 0
    timeline_rows: int = 0
    parse_issue_rows: int = 0
    parse_issue_deleted_rows: int = 0
    artifact_rows_deleted: int = 0


def connect(dsn: str | None = None) -> psycopg.Connection:
    return psycopg.connect(dsn or "dbname=openclaw user=ubuntu")


def start_batch(
    conn: psycopg.Connection,
    *,
    batch_id: str,
    source: str,
    purpose: str,
    symbol_scope: str,
    date_from: date,
    date_to: date,
    metadata: dict[str, Any] | None = None,
) -> None:
    conn.execute(
        """
        INSERT INTO tradingweb_events.crawl_batch
            (batch_id, source, purpose, symbol_scope, date_from, date_to, status, metadata)
        VALUES (%s, %s, %s, %s, %s, %s, 'running', %s)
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


def complete_batch(conn: psycopg.Connection, *, batch_id: str, status: str, metadata: dict[str, Any] | None = None) -> None:
    conn.execute(
        """
        UPDATE tradingweb_events.crawl_batch
        SET status = %s,
            completed_at = now(),
            metadata = metadata || %s
        WHERE batch_id = %s
        """,
        [status, _jsonb(metadata or {}), batch_id],
    )


def update_batch_metadata(conn: psycopg.Connection, *, batch_id: str, metadata: dict[str, Any]) -> None:
    conn.execute(
        """
        UPDATE tradingweb_events.crawl_batch
        SET metadata = metadata || %s
        WHERE batch_id = %s
        """,
        [_jsonb(metadata), batch_id],
    )


def fetch_completed_task_keys(conn: psycopg.Connection, *, batch_id: str, endpoint: str) -> set[tuple[str, date, date, int]]:
    rows = conn.execute(
        """
        SELECT symbol, window_start, window_end, COALESCE(page, 0)
        FROM tradingweb_events.crawl_task
        WHERE batch_id = %s
          AND endpoint = %s
          AND status = 'completed'
        """,
        [batch_id, endpoint],
    ).fetchall()
    return {(row[0], row[1], row[2], row[3]) for row in rows}


def fetch_task_progress(conn: psycopg.Connection, *, batch_id: str, endpoint: str) -> tuple[int, int]:
    row = conn.execute(
        """
        SELECT COUNT(*), COALESCE(SUM(rows_written), 0)
        FROM tradingweb_events.crawl_task
        WHERE batch_id = %s
          AND endpoint = %s
          AND status = 'completed'
        """,
        [batch_id, endpoint],
    ).fetchone()
    return int(row[0]), int(row[1])


def write_corporate_actions(
    conn: psycopg.Connection,
    *,
    batch_id: str,
    raw_records: Iterable[dict[str, Any]],
    normalized_records: Iterable[dict[str, Any]],
    task_records: Iterable[dict[str, Any]],
) -> WriteSummary:
    raw_list = list(raw_records)
    normalized_list = list(normalized_records)
    task_list = list(task_records)
    raw_id_by_key: dict[tuple[str, str, str], int] = {}
    with conn.transaction():
        for record in raw_list:
            cursor = conn.execute(
                _UPSERT_RAW_SQL,
                [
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
                ],
            )
            raw_id = cursor.fetchone()[0]
            raw_id_by_key[(record["source"], record["symbol"], record["payload_hash"])] = raw_id

        for record in normalized_list:
            raw_id = raw_id_by_key[(record["source"], record["symbol"], record["raw_payload_hash"])]
            cursor = conn.execute(_UPSERT_NORMALIZED_SQL, _normalized_params(raw_id, record))
            action_id = cursor.fetchone()[0]
            if record["parse_status"] != "parsed":
                _upsert_parse_issue(conn, raw_id=raw_id, action_id=action_id, record=record)
            else:
                _delete_stale_parse_issues(conn, raw_id=raw_id, action_id=action_id)

        _write_tasks(conn, batch_id=batch_id, task_records=task_list)

    return WriteSummary(raw_rows=len(raw_list), normalized_rows=len(normalized_list), task_rows=len(task_list))


def renormalize_ssi_corporate_actions_from_raw(
    conn: psycopg.Connection,
    *,
    symbols: list[str],
    date_from: date,
    date_to: date,
    adapter_version: str = DEFAULT_ADAPTER_VERSION,
) -> WriteSummary:
    """Replay normalized SSI corporate actions from stored raw payloads.

    This is intentionally provider-specific at the adapter boundary, but writes
    only to the provider-neutral normalized/action issue tables.
    """
    rows = conn.execute(
        """
        SELECT raw_id, raw_payload
        FROM tradingweb_events.corporate_action_raw
        WHERE source = 'ssi'
          AND symbol = ANY(%s::text[])
          AND (
              exright_date BETWEEN %s AND %s
              OR record_date BETWEEN %s AND %s
              OR issue_date BETWEEN %s AND %s
              OR public_date BETWEEN %s AND %s
          )
        ORDER BY symbol, COALESCE(exright_date, record_date, issue_date, public_date), raw_id
        """,
        [symbols, date_from, date_to, date_from, date_to, date_from, date_to, date_from, date_to],
    ).fetchall()

    normalized_rows = 0
    parse_issue_rows = 0
    parse_issue_deleted_rows = 0
    with conn.transaction():
        for raw_id, raw_payload in rows:
            payload = _dict_payload(raw_payload)
            _raw, normalized = adapt_ssi_corporate_action(payload, adapter_version=adapter_version)
            record = normalized.to_dict()
            cursor = conn.execute(_UPSERT_NORMALIZED_SQL, _normalized_params(raw_id, record))
            action_id = cursor.fetchone()[0]
            normalized_rows += 1
            if record["parse_status"] != "parsed":
                _upsert_parse_issue(conn, raw_id=raw_id, action_id=action_id, record=record)
                parse_issue_rows += 1
            else:
                parse_issue_deleted_rows += _delete_stale_parse_issues(conn, raw_id=raw_id, action_id=action_id)

    return WriteSummary(
        raw_rows=len(rows),
        normalized_rows=normalized_rows,
        parse_issue_rows=parse_issue_rows,
        parse_issue_deleted_rows=parse_issue_deleted_rows,
    )


def clear_adjustment_artifacts(
    conn: psycopg.Connection,
    *,
    symbols: list[str],
    date_from: date,
    date_to: date,
    formula_version: str,
) -> WriteSummary:
    deleted = 0
    with conn.transaction():
        deleted += _delete_factor_parse_issues(conn, symbols=symbols, date_from=date_from, date_to=date_to)
        deleted += _delete_timeline_rows(conn, symbols=symbols, date_from=date_from, date_to=date_to)
        deleted += _delete_yield_rows(conn, symbols=symbols, date_from=date_from, date_to=date_to)
        deleted += _delete_factor_rows(conn, symbols=symbols, date_from=date_from, date_to=date_to, formula_version=formula_version)
        deleted += _delete_group_rows(conn, symbols=symbols, date_from=date_from, date_to=date_to, formula_version=formula_version)
    return WriteSummary(artifact_rows_deleted=deleted)


def write_manual_overrides(
    conn: psycopg.Connection,
    *,
    batch_id: str,
    override_records: Iterable[dict[str, Any]],
) -> WriteSummary:
    raw_rows = 0
    normalized_rows = 0
    superseded_rows = 0
    with conn.transaction():
        for record in override_records:
            raw_payload = _manual_raw_payload(record)
            payload_hash = stable_payload_hash(raw_payload)
            cursor = conn.execute(
                _UPSERT_RAW_SQL,
                [
                    batch_id,
                    "manual",
                    raw_payload["manual_event_id"],
                    record["symbol"],
                    record["symbol"],
                    record.get("exchange"),
                    record.get("event_code") or "MANUAL",
                    record.get("event_code") or "MANUAL",
                    record.get("event_name") or "Manual override",
                    record["event_title"],
                    record.get("public_date"),
                    record.get("payment_or_issue_date"),
                    record.get("exright_date"),
                    record.get("record_date"),
                    record.get("value_text"),
                    record.get("ratio_text"),
                    record.get("evidence_snippet"),
                    _jsonb(raw_payload),
                    payload_hash,
                    record.get("adapter_version") or "manual_ca_v1",
                ],
            )
            raw_id = cursor.fetchone()[0]
            raw_rows += 1
            normalized = _manual_normalized_record(record, payload_hash)
            cursor = conn.execute(_UPSERT_NORMALIZED_SQL, _normalized_params(raw_id, normalized))
            action_id = cursor.fetchone()[0]
            normalized_rows += 1
            superseded_rows += _supersede_manual_targets(conn, action_id=action_id, record=record)
            _delete_stale_parse_issues(conn, raw_id=raw_id, action_id=action_id)
    return WriteSummary(raw_rows=raw_rows, normalized_rows=normalized_rows, parse_issue_rows=superseded_rows)


def write_ohlcv(
    conn: psycopg.Connection,
    *,
    batch_id: str,
    price_rows: Iterable[PriceHistoryRow],
    raw_audit_records: Iterable[dict[str, Any]],
    task_records: Iterable[dict[str, Any]],
) -> WriteSummary:
    price_list = list(price_rows)
    audit_list = list(raw_audit_records)
    task_list = list(task_records)
    with conn.transaction():
        for record in audit_list:
            conn.execute(
                """
                INSERT INTO tradingweb_events.ssi_ohlcv_raw_audit
                    (batch_id, symbol, window_start, window_end, status_code, payload_hash, raw_payload, row_count)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (symbol, window_start, window_end, payload_hash)
                DO UPDATE SET
                    batch_id = EXCLUDED.batch_id,
                    status_code = EXCLUDED.status_code,
                    raw_payload = EXCLUDED.raw_payload,
                    row_count = EXCLUDED.row_count
                """,
                [
                    batch_id,
                    record["symbol"],
                    record["window_start"],
                    record["window_end"],
                    record.get("status_code"),
                    record["payload_hash"],
                    _jsonb(record["raw_payload"]),
                    record.get("row_count") or 0,
                ],
            )

        for row in price_list:
            conn.execute(
                """
                INSERT INTO market_daily.price_history
                    (symbol, instrument_type, organ_code, trading_date, open_price, high_price, low_price,
                     close_price, volume, com_group_code, source, observed_at, data_status, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now(), %s, now())
                ON CONFLICT (symbol, trading_date, instrument_type)
                DO UPDATE SET
                    open_price = EXCLUDED.open_price,
                    high_price = EXCLUDED.high_price,
                    low_price = EXCLUDED.low_price,
                    close_price = EXCLUDED.close_price,
                    volume = EXCLUDED.volume,
                    source = EXCLUDED.source,
                    data_status = EXCLUDED.data_status,
                    updated_at = now()
                """,
                [
                    row.symbol,
                    row.instrument_type,
                    row.organ_code,
                    row.trading_date,
                    row.open_price,
                    row.high_price,
                    row.low_price,
                    row.close_price,
                    row.volume,
                    row.com_group_code,
                    row.source,
                    row.data_status,
                ],
            )

        _write_tasks(conn, batch_id=batch_id, task_records=task_list)

    return WriteSummary(price_rows=len(price_list), raw_audit_rows=len(audit_list), task_rows=len(task_list))


def compute_and_write_factors(
    conn: psycopg.Connection,
    *,
    symbols: list[str],
    date_from: date,
    date_to: date,
    formula_version: str,
) -> WriteSummary:
    group_rows = 0
    factor_rows = 0
    yield_rows = 0
    timeline_rows = 0
    failed_factor_rows = 0
    for symbol in symbols:
        grouped = _fetch_grouped_actions(conn, symbol=symbol, date_from=date_from, date_to=date_to)
        future_cumulative_factor = Decimal("1")
        symbol_factor_blocked = False
        for exright_date in sorted(grouped.keys(), reverse=True):
            actions = grouped[exright_date]
            terms = aggregate_price_adjusting_terms(actions)
            action_ids = [action.action_id for action in actions if hasattr(action, "action_id")]
            formula_key = _formula_event_key(symbol, exright_date, terms)
            group_id = _upsert_group(conn, symbol, exright_date, formula_key, terms, action_ids, len(actions), formula_version)
            group_rows += 1
            price_ref = _previous_price_ref(conn, symbol=symbol, exright_date=exright_date)
            if price_ref and any(terms.get(key) for key in ("cash_amount_vnd", "stock_ratio", "rights_ratio")):
                prev_date, close_price, exchange = price_ref
                if symbol_factor_blocked:
                    _upsert_factor_review(
                        conn,
                        group_id=group_id,
                        symbol=symbol,
                        exright_date=exright_date,
                        prev_date=prev_date,
                        prev_adjusted_close_vnd=_price_to_vnd(close_price),
                        future_cumulative_factor=future_cumulative_factor,
                        terms=terms,
                        formula_version=formula_version,
                        audit_status="needs_review",
                        audit_notes="Blocked because a later price-adjusting event for this symbol failed factor computation.",
                    )
                    _mark_group_parse_status(conn, group_id=group_id, status="needs_review")
                    failed_factor_rows += 1
                    for action in actions:
                        _upsert_factor_parse_issue(
                            conn,
                            action_id=action.action_id,
                            symbol=symbol,
                            issue_type="factor_blocked_by_later_failed_event",
                            severity="warning",
                            message="Factor computation skipped because a later event in the same symbol chain needs review.",
                            sample_payload={
                                "symbol": symbol,
                                "exright_date": exright_date,
                                "terms": _json_ready_terms(terms),
                                "formula_version": formula_version,
                            },
                        )
                    for action in actions:
                        _upsert_timeline(conn, action)
                        timeline_rows += 1
                    continue
                prev_adjusted_vnd = _price_to_vnd(close_price)
                try:
                    computation = compute_group_adjustment(
                        prev_adjusted_close_vnd=prev_adjusted_vnd,
                        cash_amount_vnd=terms.get("cash_amount_vnd"),
                        stock_ratio=terms.get("stock_ratio"),
                        rights_ratio=terms.get("rights_ratio"),
                        rights_issue_price_vnd=terms.get("rights_issue_price_vnd"),
                        future_cumulative_factor=future_cumulative_factor,
                    )
                except Exception as exc:
                    audit_notes = (
                        f"Factor computation failed: {type(exc).__name__}: {exc}. "
                        "This event and older events for the same symbol require manual review."
                    )
                    _upsert_factor_review(
                        conn,
                        group_id=group_id,
                        symbol=symbol,
                        exright_date=exright_date,
                        prev_date=prev_date,
                        prev_adjusted_close_vnd=prev_adjusted_vnd,
                        future_cumulative_factor=future_cumulative_factor,
                        terms=terms,
                        formula_version=formula_version,
                        audit_status="failed",
                        audit_notes=audit_notes,
                    )
                    _mark_group_parse_status(conn, group_id=group_id, status="needs_review")
                    failed_factor_rows += 1
                    symbol_factor_blocked = True
                    for action in actions:
                        _upsert_factor_parse_issue(
                            conn,
                            action_id=action.action_id,
                            symbol=symbol,
                            issue_type="factor_computation_failed",
                            severity="error",
                            message=audit_notes,
                            sample_payload={
                                "symbol": symbol,
                                "exright_date": exright_date,
                                "prev_trading_date": prev_date,
                                "prev_adjusted_close_vnd": str(prev_adjusted_vnd),
                                "future_cumulative_factor": str(future_cumulative_factor),
                                "terms": _json_ready_terms(terms),
                                "formula_version": formula_version,
                            },
                        )
                    for action in actions:
                        _upsert_timeline(conn, action)
                        timeline_rows += 1
                    continue
                outlier_reason = _factor_outlier_reason(computation.single_event_factor, terms)
                if outlier_reason:
                    audit_notes = (
                        f"Factor computation produced an outlier: {outlier_reason}. "
                        "This event and older events for the same symbol require manual review."
                    )
                    _upsert_factor_review(
                        conn,
                        group_id=group_id,
                        symbol=symbol,
                        exright_date=exright_date,
                        prev_date=prev_date,
                        prev_adjusted_close_vnd=prev_adjusted_vnd,
                        future_cumulative_factor=future_cumulative_factor,
                        terms=terms,
                        formula_version=formula_version,
                        audit_status="failed",
                        audit_notes=audit_notes,
                    )
                    _mark_group_parse_status(conn, group_id=group_id, status="needs_review")
                    failed_factor_rows += 1
                    symbol_factor_blocked = True
                    for action in actions:
                        _upsert_factor_parse_issue(
                            conn,
                            action_id=action.action_id,
                            symbol=symbol,
                            issue_type="factor_outlier",
                            severity="error",
                            message=audit_notes,
                            sample_payload={
                                "symbol": symbol,
                                "exright_date": exright_date,
                                "prev_trading_date": prev_date,
                                "prev_adjusted_close_vnd": str(prev_adjusted_vnd),
                                "future_cumulative_factor": str(future_cumulative_factor),
                                "single_event_factor": str(computation.single_event_factor),
                                "terms": _json_ready_terms(terms),
                                "formula_version": formula_version,
                            },
                        )
                    for action in actions:
                        _upsert_timeline(conn, action)
                        timeline_rows += 1
                    continue
                _upsert_factor(conn, group_id, symbol, exright_date, prev_date, computation, formula_version)
                future_cumulative_factor = computation.cumulative_factor_after_event
                factor_rows += 1
                for action in actions:
                    if action.action_type == "cash_dividend" and action.cash_amount_vnd:
                        _upsert_yield(
                            conn,
                            action.action_id,
                            symbol,
                            exright_date,
                            prev_date,
                            action.cash_amount_vnd,
                            computation.prev_unadjusted_close_vnd,
                            exchange,
                        )
                        yield_rows += 1
            for action in actions:
                _upsert_timeline(conn, action)
                timeline_rows += 1
    return WriteSummary(group_rows=group_rows, factor_rows=factor_rows + failed_factor_rows, yield_rows=yield_rows, timeline_rows=timeline_rows)


def apply_adjustments_to_price_history(
    conn: psycopg.Connection,
    *,
    symbols: list[str],
    date_from: date,
    date_to: date,
    formula_version: str,
) -> int:
    """Apply price adjustments using incremental self-compute algorithm.

    For each price row:
    1. Compute new cumulative_factor from ALL adjustment factors after trading_date
    2. Read old adjustment_factor from DB (what was previously applied)
    3. Compute ratio = new_cumulative / old_cumulative
    4. Update: close = old_close × ratio  (new 前复权)
              unadjusted = new_close / new_cumulative  (不复权 = actual)

    When ratio = 1 (no new CAs), close_price stays unchanged.
    """
    updated_rows = 0
    for symbol in symbols:
        factors = conn.execute(
            """
            SELECT exright_date, single_event_factor
            FROM tradingweb_events.price_adjustment_factor
            WHERE symbol = %s
              AND exright_date <= %s
              AND formula_version = %s
              AND audit_status IN ('inferred', 'sample_verified', 'verified')
            ORDER BY exright_date
            """,
            [symbol, date_to, formula_version],
        ).fetchall()

        price_rows = conn.execute(
            """
            SELECT symbol, instrument_type, trading_date,
                   open_price, high_price, low_price, close_price,
                   com_group_code, adjustment_factor
            FROM market_daily.price_history
            WHERE symbol = %s
              AND instrument_type = 'equity'
              AND trading_date BETWEEN %s AND %s
            ORDER BY trading_date
            """,
            [symbol, date_from, date_to],
        ).fetchall()

        with conn.transaction():
            for row in price_rows:
                trading_date = row[2]
                old_open, old_high, old_low, old_close = row[3], row[4], row[5], row[6]
                old_factor = Decimal(str(row[8])) if row[8] is not None else None

                # Compute new cumulative factor from ALL CAs after this date
                new_cumulative = Decimal("1")
                for exright_date, single_event_factor in factors:
                    if exright_date > trading_date:
                        new_cumulative *= Decimal(str(single_event_factor))

                if new_cumulative == Decimal("1"):
                    factor_source = "identity_adjustment"
                    adjustment_quality = "verified"
                else:
                    factor_source = "tradingweb_events.price_adjustment_factor"
                    adjustment_quality = "inferred"

                # Compute adjustment ratio: how much has the factor changed?
                if old_factor is not None and old_factor != Decimal("0"):
                    ratio = new_cumulative / old_factor
                else:
                    # First time application: treat close as-is (SSI 前复权)
                    ratio = Decimal("1")

                # Apply ratio to OHLCV: new_close = old_close × ratio
                if ratio != Decimal("1"):
                    new_open = _multiply_price(old_open, ratio)
                    new_high = _multiply_price(old_high, ratio)
                    new_low = _multiply_price(old_low, ratio)
                    new_close = _multiply_price(old_close, ratio)
                else:
                    new_open = old_open
                    new_high = old_high
                    new_low = old_low
                    new_close = old_close

                # Compute unadjusted (不复权) = actual market price
                # Round to tick because unadjusted represents real traded prices
                exchange = row[7]  # com_group_code
                unadj_open = _divide_price(new_open, new_cumulative, exchange)
                unadj_high = _divide_price(new_high, new_cumulative, exchange)
                unadj_low = _divide_price(new_low, new_cumulative, exchange)
                unadj_close = _divide_price(new_close, new_cumulative, exchange)

                result = conn.execute(
                    """
                    UPDATE market_daily.price_history
                    SET open_price = %s,
                        high_price = %s,
                        low_price = %s,
                        close_price = %s,
                        unadjusted_open_price = %s,
                        unadjusted_high_price = %s,
                        unadjusted_low_price = %s,
                        unadjusted_close_price = %s,
                        adjustment_factor = %s,
                        adjustment_factor_source = %s,
                        adjustment_policy = %s,
                        adjustment_quality = %s,
                        adjustment_computed_at = now(),
                        adjustment_version = %s,
                        updated_at = now()
                    WHERE symbol = %s
                      AND instrument_type = %s
                      AND trading_date = %s
                    """,
                    [
                        new_open,
                        new_high,
                        new_low,
                        new_close,
                        unadj_open,
                        unadj_high,
                        unadj_low,
                        unadj_close,
                        float(new_cumulative),
                        factor_source,
                        ADJUSTMENT_POLICY,
                        adjustment_quality,
                        formula_version,
                        row[0],
                        row[1],
                        trading_date,
                    ],
                )
                updated_rows += result.rowcount or 0
    return updated_rows


def _multiply_price(value: Any, factor: Decimal) -> float | None:
    """Multiply a price by a factor (for computing new 前复权 from old)."""
    if value is None:
        return None
    return float(Decimal(str(value)) * factor)


def _clear_adjustments_for_symbol(
    conn: psycopg.Connection,
    *,
    symbol: str,
    date_from: date,
    date_to: date,
    formula_version: str,
) -> None:
    conn.execute(
        """
        UPDATE market_daily.price_history
        SET unadjusted_open_price = NULL,
            unadjusted_high_price = NULL,
            unadjusted_low_price = NULL,
            unadjusted_close_price = NULL,
            adjustment_factor = NULL,
            adjustment_factor_source = NULL,
            adjustment_policy = NULL,
            adjustment_quality = NULL,
            adjustment_computed_at = NULL,
            adjustment_version = NULL,
            updated_at = now()
        WHERE symbol = %s
          AND instrument_type = 'equity'
          AND trading_date BETWEEN %s AND %s
          AND adjustment_policy = %s
          AND adjustment_version = %s
        """,
        [symbol, date_from, date_to, ADJUSTMENT_POLICY, formula_version],
    )


def _write_tasks(conn: psycopg.Connection, *, batch_id: str, task_records: list[dict[str, Any]]) -> None:
    for record in task_records:
        conn.execute(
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


def _upsert_parse_issue(conn: psycopg.Connection, *, raw_id: int, action_id: int, record: dict[str, Any]) -> None:
    conn.execute(
        """
        INSERT INTO tradingweb_events.parse_issue
            (raw_id, action_id, symbol, issue_type, severity, message, sample_payload)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (action_id, issue_type) WHERE action_id IS NOT NULL
        DO UPDATE SET
            raw_id = EXCLUDED.raw_id,
            symbol = EXCLUDED.symbol,
            severity = EXCLUDED.severity,
            message = EXCLUDED.message,
            sample_payload = EXCLUDED.sample_payload,
            created_at = now()
        """,
        [
            raw_id,
            action_id,
            record["symbol"],
            f"parse_{record['parse_status']}",
            "warning",
            f"Corporate action parser marked {record['action_type']} as {record['parse_status']}",
            _jsonb(record),
        ],
    )


def _delete_stale_parse_issues(conn: psycopg.Connection, *, raw_id: int, action_id: int) -> int:
    result = conn.execute(
        """
        DELETE FROM tradingweb_events.parse_issue
        WHERE issue_type LIKE 'parse_%%'
          AND (raw_id = %s OR action_id = %s)
        """,
        [raw_id, action_id],
    )
    return _rowcount(result.rowcount)


def _delete_factor_parse_issues(
    conn: psycopg.Connection,
    *,
    symbols: list[str],
    date_from: date,
    date_to: date,
) -> int:
    result = conn.execute(
        """
        WITH action_scope AS (
            SELECT action_id
            FROM tradingweb_events.corporate_action_normalized
            WHERE symbol = ANY(%s::text[])
              AND (
                  exright_date BETWEEN %s AND %s
                  OR record_date BETWEEN %s AND %s
                  OR payment_or_issue_date BETWEEN %s AND %s
                  OR public_date BETWEEN %s AND %s
              )
        )
        DELETE FROM tradingweb_events.parse_issue issue
        USING action_scope scoped
        WHERE issue.action_id = scoped.action_id
          AND issue.issue_type IN (
              'factor_blocked_by_later_failed_event',
              'factor_computation_failed',
              'factor_outlier'
          )
        """,
        [symbols, date_from, date_to, date_from, date_to, date_from, date_to, date_from, date_to],
    )
    return _rowcount(result.rowcount)


def _delete_timeline_rows(
    conn: psycopg.Connection,
    *,
    symbols: list[str],
    date_from: date,
    date_to: date,
) -> int:
    result = conn.execute(
        """
        WITH action_scope AS (
            SELECT action_id
            FROM tradingweb_events.corporate_action_normalized
            WHERE symbol = ANY(%s::text[])
              AND (
                  exright_date BETWEEN %s AND %s
                  OR record_date BETWEEN %s AND %s
                  OR payment_or_issue_date BETWEEN %s AND %s
                  OR public_date BETWEEN %s AND %s
              )
        )
        DELETE FROM tradingweb_events.company_event_timeline timeline
        USING action_scope scoped
        WHERE timeline.action_id = scoped.action_id
        """,
        [symbols, date_from, date_to, date_from, date_to, date_from, date_to, date_from, date_to],
    )
    return _rowcount(result.rowcount)


def _delete_yield_rows(
    conn: psycopg.Connection,
    *,
    symbols: list[str],
    date_from: date,
    date_to: date,
) -> int:
    result = conn.execute(
        """
        WITH action_scope AS (
            SELECT action_id
            FROM tradingweb_events.corporate_action_normalized
            WHERE symbol = ANY(%s::text[])
              AND exright_date BETWEEN %s AND %s
        )
        DELETE FROM tradingweb_events.cash_dividend_yield yield_row
        USING action_scope scoped
        WHERE yield_row.action_id = scoped.action_id
        """,
        [symbols, date_from, date_to],
    )
    return _rowcount(result.rowcount)


def _delete_factor_rows(
    conn: psycopg.Connection,
    *,
    symbols: list[str],
    date_from: date,
    date_to: date,
    formula_version: str,
) -> int:
    result = conn.execute(
        """
        WITH group_scope AS (
            SELECT group_id
            FROM tradingweb_events.corporate_action_group
            WHERE symbol = ANY(%s::text[])
              AND exright_date BETWEEN %s AND %s
        )
        DELETE FROM tradingweb_events.price_adjustment_factor factor
        USING group_scope scoped
        WHERE factor.group_id = scoped.group_id
          AND factor.formula_version = %s
        """,
        [symbols, date_from, date_to, formula_version],
    )
    return _rowcount(result.rowcount)


def _delete_group_rows(
    conn: psycopg.Connection,
    *,
    symbols: list[str],
    date_from: date,
    date_to: date,
    formula_version: str,
) -> int:
    result = conn.execute(
        """
        DELETE FROM tradingweb_events.corporate_action_group group_row
        WHERE group_row.symbol = ANY(%s::text[])
          AND group_row.exright_date BETWEEN %s AND %s
          AND group_row.parser_version = %s
          AND NOT EXISTS (
              SELECT 1
              FROM tradingweb_events.price_adjustment_factor factor
              WHERE factor.group_id = group_row.group_id
          )
        """,
        [symbols, date_from, date_to, formula_version],
    )
    return _rowcount(result.rowcount)


def _manual_raw_payload(record: dict[str, Any]) -> dict[str, Any]:
    return {
        "manual_event_id": record["manual_event_id"],
        "symbol": record["symbol"],
        "action_type": record["action_type"],
        "event_title": record["event_title"],
        "exright_date": record.get("exright_date"),
        "record_date": record.get("record_date"),
        "payment_or_issue_date": record.get("payment_or_issue_date"),
        "public_date": record.get("public_date"),
        "cash_amount_vnd": record.get("cash_amount_vnd"),
        "stock_ratio": record.get("stock_ratio"),
        "rights_ratio": record.get("rights_ratio"),
        "rights_issue_price_vnd": record.get("rights_issue_price_vnd"),
        "evidence_url": record["evidence_url"],
        "evidence_snippet": record["evidence_snippet"],
        "reviewer_note": record.get("reviewer_note"),
        "confidence": record.get("confidence"),
        "supersede_action_ids": record.get("supersede_action_ids") or [],
        "supersede_same_day_lower_priority": bool(record.get("supersede_same_day_lower_priority")),
    }


def _manual_normalized_record(record: dict[str, Any], payload_hash: str) -> dict[str, Any]:
    action_type = record["action_type"]
    symbol = record["symbol"]
    exright_date = record.get("exright_date")
    return {
        "canonical_event_key": canonical_event_key(
            symbol=symbol,
            action_type=action_type,
            exright_date=exright_date,
            record_date=record.get("record_date"),
            payment_or_issue_date=record.get("payment_or_issue_date"),
            cash_amount_vnd=record.get("cash_amount_vnd"),
            stock_ratio=record.get("stock_ratio"),
            rights_ratio=record.get("rights_ratio"),
            rights_issue_price_vnd=record.get("rights_issue_price_vnd"),
            event_code=record.get("event_code") or "MANUAL",
            provider_event_id=record["manual_event_id"],
        ),
        "symbol": symbol,
        "action_type": action_type,
        "event_code": record.get("event_code") or "MANUAL",
        "event_name": record.get("event_name") or "Manual override",
        "event_title": record["event_title"],
        "exright_date": exright_date,
        "record_date": record.get("record_date"),
        "payment_or_issue_date": record.get("payment_or_issue_date"),
        "public_date": record.get("public_date"),
        "cash_amount_vnd": record.get("cash_amount_vnd"),
        "stock_ratio": record.get("stock_ratio"),
        "rights_ratio": record.get("rights_ratio"),
        "rights_issue_price_vnd": record.get("rights_issue_price_vnd"),
        "share_quantity": record.get("share_quantity"),
        "is_price_adjusting": action_type in {"cash_dividend", "stock_dividend", "bonus_issue", "rights_issue"},
        "is_timeline_event": True,
        "source": "manual",
        "source_priority": SOURCE_PRIORITIES["manual"],
        "parser_version": record.get("adapter_version") or "manual_ca_v1",
        "parse_confidence": record.get("parse_confidence") or record.get("confidence") or Decimal("1"),
        "parse_status": record.get("parse_status") or "parsed",
        "raw_payload_hash": payload_hash,
    }


def _supersede_manual_targets(conn: psycopg.Connection, *, action_id: int, record: dict[str, Any]) -> int:
    target_ids = [int(value) for value in record.get("supersede_action_ids") or [] if value not in (None, "")]
    if record.get("supersede_same_day_lower_priority"):
        rows = conn.execute(
            """
            SELECT action_id
            FROM tradingweb_events.corporate_action_normalized
            WHERE symbol = %s
              AND exright_date = %s
              AND source_priority < %s
              AND action_id <> %s
            """,
            [record["symbol"], record.get("exright_date"), SOURCE_PRIORITIES["manual"], action_id],
        ).fetchall()
        target_ids.extend(int(row[0]) for row in rows)
    if not target_ids:
        return 0

    unique_ids = sorted(set(target_ids))
    result = conn.execute(
        """
        UPDATE tradingweb_events.corporate_action_normalized
        SET parse_status = 'needs_review',
            updated_at = now()
        WHERE action_id = ANY(%s::bigint[])
          AND source_priority < %s
          AND source <> 'manual'
          AND parse_status = 'parsed'
        """,
        [unique_ids, SOURCE_PRIORITIES["manual"]],
    )
    superseded_count = _rowcount(result.rowcount)
    for target_id in unique_ids:
        _upsert_factor_parse_issue(
            conn,
            action_id=target_id,
            symbol=record["symbol"],
            issue_type="manual_superseded",
            severity="info",
            message=f"Superseded by manual override action_id={action_id}.",
            sample_payload={
                "manual_action_id": action_id,
                "manual_event_id": record["manual_event_id"],
                "evidence_url": record["evidence_url"],
                "evidence_snippet": record["evidence_snippet"],
                "reviewer_note": record.get("reviewer_note"),
            },
        )
    return superseded_count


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


def _fetch_grouped_actions(conn: psycopg.Connection, *, symbol: str, date_from: date, date_to: date) -> dict[date, list[NormalizedCorporateAction]]:
    rows = conn.execute(
        """
        SELECT action_id, canonical_event_key, symbol, action_type, source, parser_version, event_code,
               event_name, event_title, exright_date, record_date, payment_or_issue_date, public_date,
               cash_amount_vnd, stock_ratio, rights_ratio, rights_issue_price_vnd, share_quantity,
               is_price_adjusting, is_timeline_event, source_priority, parse_confidence, parse_status
        FROM tradingweb_events.corporate_action_normalized
        WHERE symbol = %s
          AND exright_date BETWEEN %s AND %s
          AND parse_status = 'parsed'
          AND is_timeline_event = true
        ORDER BY exright_date, action_id
        """,
        [symbol, date_from, date_to],
    ).fetchall()
    grouped: dict[date, list[NormalizedCorporateAction]] = {}
    for row in rows:
        action = NormalizedCorporateAction(
            canonical_event_key=row[1],
            symbol=row[2],
            action_type=row[3],
            source=row[4],
            parser_version=row[5],
            event_code=row[6],
            event_name=row[7],
            event_title=row[8],
            exright_date=row[9],
            record_date=row[10],
            payment_or_issue_date=row[11],
            public_date=row[12],
            cash_amount_vnd=row[13],
            stock_ratio=row[14],
            rights_ratio=row[15],
            rights_issue_price_vnd=row[16],
            share_quantity=row[17],
            is_price_adjusting=row[18],
            is_timeline_event=row[19],
            source_priority=row[20],
            parse_confidence=row[21],
            parse_status=row[22],
        )
        object.__setattr__(action, "action_id", row[0])
        grouped.setdefault(row[9], []).append(action)
    return grouped


def _formula_event_key(symbol: str, exright_date: date, terms: dict[str, Decimal | None]) -> str:
    payload = json.dumps(
        {
            "symbol": symbol,
            "exright_date": exright_date.isoformat(),
            "cash_amount_vnd": str(terms.get("cash_amount_vnd") or 0),
            "stock_ratio": str(terms.get("stock_ratio") or 0),
            "rights_ratio": str(terms.get("rights_ratio") or 0),
            "rights_issue_price_vnd": str(terms.get("rights_issue_price_vnd") or ""),
        },
        sort_keys=True,
        default=json_default,
    )
    return payload


def _upsert_group(
    conn: psycopg.Connection,
    symbol: str,
    exright_date: date,
    formula_key: str,
    terms: dict[str, Decimal | None],
    action_ids: list[int],
    event_count: int,
    parser_version: str,
) -> int:
    row = conn.execute(
        """
        INSERT INTO tradingweb_events.corporate_action_group
            (symbol, exright_date, formula_event_key, cash_amount_vnd_total, stock_ratio_total,
             rights_ratio_total, rights_issue_price_vnd_weighted, event_count, action_ids,
             source_summary, group_parse_status, parser_version)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'parsed', %s)
        ON CONFLICT (symbol, exright_date, formula_event_key)
        DO UPDATE SET
            cash_amount_vnd_total = EXCLUDED.cash_amount_vnd_total,
            stock_ratio_total = EXCLUDED.stock_ratio_total,
            rights_ratio_total = EXCLUDED.rights_ratio_total,
            rights_issue_price_vnd_weighted = EXCLUDED.rights_issue_price_vnd_weighted,
            event_count = EXCLUDED.event_count,
            action_ids = EXCLUDED.action_ids,
            source_summary = EXCLUDED.source_summary,
            group_parse_status = EXCLUDED.group_parse_status,
            parser_version = EXCLUDED.parser_version,
            updated_at = now()
        RETURNING group_id
        """,
        [
            symbol,
            exright_date,
            formula_key,
            terms.get("cash_amount_vnd") or 0,
            terms.get("stock_ratio") or 0,
            terms.get("rights_ratio") or 0,
            terms.get("rights_issue_price_vnd"),
            event_count,
            action_ids,
            _jsonb({"sources": ["ssi"]}),
            parser_version,
        ],
    ).fetchone()
    return row[0]


def _factor_outlier_reason(single_event_factor: Decimal, terms: dict[str, Decimal | None]) -> str | None:
    min_factor = MIN_CASH_ONLY_AUTOMATIC_FACTOR if _is_cash_only_adjustment(terms) else MIN_AUTOMATIC_FACTOR
    if single_event_factor < min_factor:
        return f"single_event_factor {single_event_factor} < {min_factor}"
    if single_event_factor > MAX_AUTOMATIC_FACTOR:
        return f"single_event_factor {single_event_factor} > {MAX_AUTOMATIC_FACTOR}"
    return None


def _is_cash_only_adjustment(terms: dict[str, Decimal | None]) -> bool:
    cash = terms.get("cash_amount_vnd") or Decimal("0")
    stock = terms.get("stock_ratio") or Decimal("0")
    rights = terms.get("rights_ratio") or Decimal("0")
    return cash > Decimal("0") and stock == Decimal("0") and rights == Decimal("0")


def _previous_price_ref(conn: psycopg.Connection, *, symbol: str, exright_date: date) -> tuple[date, Decimal, str | None] | None:
    row = conn.execute(
        """
        SELECT trading_date, close_price, com_group_code
        FROM market_daily.price_history
        WHERE symbol = %s
          AND instrument_type = 'equity'
          AND trading_date < %s
          AND close_price IS NOT NULL
        ORDER BY trading_date DESC
        LIMIT 1
        """,
        [symbol, exright_date],
    ).fetchone()
    return (row[0], Decimal(str(row[1])), row[2]) if row else None


def _price_to_vnd(close_price: Decimal) -> Decimal:
    return close_price * Decimal("1000") if close_price < Decimal("1000") else close_price


def _divide_price(value: Any, factor: Decimal, exchange: str | None = None) -> float | None:
    """Recover actual (不复权) price from SSI 前复权 by dividing by cumulative factor.

    Rounds to exchange tick size because unadjusted prices represent actual
    traded prices that must conform to HOSE/HNX/UPCOM tick boundaries.

    Note: ~90 VND residual error from SSI's own 前复权 rounding is inherent
    and cannot be eliminated — the information is lost at source.
    """
    if value is None:
        return None
    if factor == Decimal("1"):
        return float(value)
    unadjusted_thousand_vnd = Decimal(str(value)) / factor
    unadjusted_vnd = unadjusted_thousand_vnd * Decimal("1000")
    return float(round_vietnam_equity_price_vnd(unadjusted_vnd, exchange) / Decimal("1000"))


def round_vietnam_equity_price_vnd(price_vnd: Decimal | int | float | str, exchange: str | None = None) -> Decimal:
    price = Decimal(str(price_vnd))
    if price <= Decimal("0"):
        return price
    tick = _vietnam_equity_tick_size_vnd(price, exchange)
    return (price / tick).quantize(Decimal("1"), rounding=ROUND_HALF_UP) * tick


def _vietnam_equity_tick_size_vnd(price_vnd: Decimal, exchange: str | None = None) -> Decimal:
    normalized_exchange = (exchange or "").strip().upper()
    if normalized_exchange in {"HNX", "HNXINDEX", "UPCOM", "UPCOMINDEX"}:
        return Decimal("100")
    if price_vnd < Decimal("10000"):
        return Decimal("10")
    if price_vnd < Decimal("50000"):
        return Decimal("50")
    return Decimal("100")


def _upsert_factor(conn: psycopg.Connection, group_id: int, symbol: str, exright_date: date, prev_date: date, computation, formula_version: str) -> None:
    conn.execute(
        """
        INSERT INTO tradingweb_events.price_adjustment_factor
            (group_id, symbol, exright_date, prev_trading_date, prev_adjusted_close_vnd,
             future_cumulative_factor, prev_adjusted_reference_vnd, prev_unadjusted_close_vnd,
             cash_amount_vnd, stock_ratio, rights_ratio, rights_issue_price_vnd,
             single_event_factor, cumulative_factor_after_event, formula_version, audit_status)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'sample_verified')
        ON CONFLICT (group_id, formula_version)
        DO UPDATE SET
            prev_trading_date = EXCLUDED.prev_trading_date,
            prev_adjusted_close_vnd = EXCLUDED.prev_adjusted_close_vnd,
            future_cumulative_factor = EXCLUDED.future_cumulative_factor,
            prev_adjusted_reference_vnd = EXCLUDED.prev_adjusted_reference_vnd,
            prev_unadjusted_close_vnd = EXCLUDED.prev_unadjusted_close_vnd,
            cash_amount_vnd = EXCLUDED.cash_amount_vnd,
            stock_ratio = EXCLUDED.stock_ratio,
            rights_ratio = EXCLUDED.rights_ratio,
            rights_issue_price_vnd = EXCLUDED.rights_issue_price_vnd,
            single_event_factor = EXCLUDED.single_event_factor,
            cumulative_factor_after_event = EXCLUDED.cumulative_factor_after_event,
            computed_at = now(),
            audit_status = EXCLUDED.audit_status,
            audit_notes = NULL
        """,
        [
            group_id,
            symbol,
            exright_date,
            prev_date,
            computation.prev_adjusted_close_vnd,
            computation.future_cumulative_factor,
            computation.prev_adjusted_reference_vnd,
            computation.prev_unadjusted_close_vnd,
            computation.cash_amount_vnd,
            computation.stock_ratio,
            computation.rights_ratio,
            computation.rights_issue_price_vnd,
            computation.single_event_factor,
            computation.cumulative_factor_after_event,
            formula_version,
        ],
    )


def _upsert_factor_review(
    conn: psycopg.Connection,
    *,
    group_id: int,
    symbol: str,
    exright_date: date,
    prev_date: date,
    prev_adjusted_close_vnd: Decimal,
    future_cumulative_factor: Decimal,
    terms: dict[str, Decimal | None],
    formula_version: str,
    audit_status: str,
    audit_notes: str,
) -> None:
    conn.execute(
        """
        INSERT INTO tradingweb_events.price_adjustment_factor
            (group_id, symbol, exright_date, prev_trading_date, prev_adjusted_close_vnd,
             future_cumulative_factor, prev_adjusted_reference_vnd, prev_unadjusted_close_vnd,
             cash_amount_vnd, stock_ratio, rights_ratio, rights_issue_price_vnd,
             single_event_factor, cumulative_factor_after_event, formula_version, audit_status, audit_notes)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 1, 1, %s, %s, %s)
        ON CONFLICT (group_id, formula_version)
        DO UPDATE SET
            prev_trading_date = EXCLUDED.prev_trading_date,
            prev_adjusted_close_vnd = EXCLUDED.prev_adjusted_close_vnd,
            future_cumulative_factor = EXCLUDED.future_cumulative_factor,
            prev_adjusted_reference_vnd = EXCLUDED.prev_adjusted_reference_vnd,
            prev_unadjusted_close_vnd = EXCLUDED.prev_unadjusted_close_vnd,
            cash_amount_vnd = EXCLUDED.cash_amount_vnd,
            stock_ratio = EXCLUDED.stock_ratio,
            rights_ratio = EXCLUDED.rights_ratio,
            rights_issue_price_vnd = EXCLUDED.rights_issue_price_vnd,
            single_event_factor = EXCLUDED.single_event_factor,
            cumulative_factor_after_event = EXCLUDED.cumulative_factor_after_event,
            computed_at = now(),
            audit_status = EXCLUDED.audit_status,
            audit_notes = EXCLUDED.audit_notes
        """,
        [
            group_id,
            symbol,
            exright_date,
            prev_date,
            prev_adjusted_close_vnd,
            future_cumulative_factor,
            prev_adjusted_close_vnd,
            prev_adjusted_close_vnd,
            terms.get("cash_amount_vnd") or 0,
            terms.get("stock_ratio") or 0,
            terms.get("rights_ratio") or 0,
            terms.get("rights_issue_price_vnd"),
            formula_version,
            audit_status,
            audit_notes,
        ],
    )


def _mark_group_parse_status(conn: psycopg.Connection, *, group_id: int, status: str) -> None:
    conn.execute(
        """
        UPDATE tradingweb_events.corporate_action_group
        SET group_parse_status = %s,
            updated_at = now()
        WHERE group_id = %s
        """,
        [status, group_id],
    )


def _upsert_factor_parse_issue(
    conn: psycopg.Connection,
    *,
    action_id: int,
    symbol: str,
    issue_type: str,
    severity: str,
    message: str,
    sample_payload: dict[str, Any],
) -> None:
    conn.execute(
        """
        INSERT INTO tradingweb_events.parse_issue
            (action_id, symbol, issue_type, severity, message, sample_payload)
        VALUES (%s, %s, %s, %s, %s, %s)
        ON CONFLICT (action_id, issue_type) WHERE action_id IS NOT NULL
        DO UPDATE SET
            symbol = EXCLUDED.symbol,
            severity = EXCLUDED.severity,
            message = EXCLUDED.message,
            sample_payload = EXCLUDED.sample_payload,
            created_at = now()
        """,
        [action_id, symbol, issue_type, severity, message, _jsonb(sample_payload)],
    )


def _json_ready_terms(terms: dict[str, Decimal | None]) -> dict[str, str | None]:
    return {key: str(value) if value is not None else None for key, value in terms.items()}


def _upsert_yield(
    conn: psycopg.Connection,
    action_id: int,
    symbol: str,
    exright_date: date,
    prev_date: date,
    cash_amount: Decimal,
    prev_unadjusted: Decimal,
    exchange: str | None = None,
) -> None:
    rounded_prev_unadjusted = round_vietnam_equity_price_vnd(prev_unadjusted, exchange)
    conn.execute(
        """
        INSERT INTO tradingweb_events.cash_dividend_yield
            (action_id, symbol, exright_date, prev_trading_date, cash_amount_vnd, prev_unadjusted_close_vnd, yield_pct, audit_status)
        VALUES (%s, %s, %s, %s, %s, %s, %s, 'sample_verified')
        ON CONFLICT (symbol, exright_date, action_id)
        DO UPDATE SET
            prev_trading_date = EXCLUDED.prev_trading_date,
            cash_amount_vnd = EXCLUDED.cash_amount_vnd,
            prev_unadjusted_close_vnd = EXCLUDED.prev_unadjusted_close_vnd,
            yield_pct = EXCLUDED.yield_pct,
            computed_at = now(),
            audit_status = EXCLUDED.audit_status
        """,
        [
            action_id,
            symbol,
            exright_date,
            prev_date,
            cash_amount,
            rounded_prev_unadjusted,
            cash_dividend_yield(cash_amount, rounded_prev_unadjusted),
        ],
    )


def _upsert_timeline(conn: psycopg.Connection, action: NormalizedCorporateAction) -> None:
    event_date = action.exright_date or action.record_date or action.payment_or_issue_date or action.public_date
    if event_date is None:
        return
    conn.execute(
        """
        INSERT INTO tradingweb_events.company_event_timeline
            (action_id, symbol, event_date, event_type, event_code, event_title, marker_label,
             marker_color, marker_priority, tooltip_payload, source)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (action_id, event_date, event_type, source)
        DO UPDATE SET
            event_code = EXCLUDED.event_code,
            event_title = EXCLUDED.event_title,
            marker_label = EXCLUDED.marker_label,
            marker_color = EXCLUDED.marker_color,
            marker_priority = EXCLUDED.marker_priority,
            tooltip_payload = EXCLUDED.tooltip_payload
        """,
        [
            getattr(action, "action_id"),
            action.symbol,
            event_date,
            action.action_type,
            action.event_code,
            action.event_title,
            action.action_type,
            _marker_color(action.action_type),
            _marker_priority(action.action_type),
            _jsonb(action.to_dict()),
            action.source,
        ],
    )


def _marker_color(action_type: str) -> str:
    if action_type in {"cash_dividend", "stock_dividend", "bonus_issue", "rights_issue"}:
        return "#2563eb"
    if action_type in {"agm", "egm", "board_resolution"}:
        return "#7c3aed"
    return "#64748b"


def _marker_priority(action_type: str) -> int:
    if action_type in {"cash_dividend", "stock_dividend", "bonus_issue", "rights_issue"}:
        return 90
    if action_type in {"agm", "egm"}:
        return 70
    return 50


def _jsonb(value: Any) -> Jsonb:
    return Jsonb(value, dumps=lambda obj: json.dumps(obj, ensure_ascii=False, default=json_default))


def _dict_payload(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        parsed = json.loads(value)
        if isinstance(parsed, dict):
            return parsed
    raise TypeError(f"raw_payload must be a JSON object, got {type(value).__name__}")


def _rowcount(value: int | None) -> int:
    if value is None or value < 0:
        return 0
    return value


_UPSERT_RAW_SQL = """
    INSERT INTO tradingweb_events.corporate_action_raw (
        batch_id, source, provider_event_id, provider_symbol, symbol, exchange,
        provider_event_code, event_list_code, event_name, event_title,
        public_date, issue_date, exright_date, record_date, value_text,
        ratio_text, raw_event_description, raw_payload, payload_hash, adapter_version
    )
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
    ON CONFLICT (source, symbol, payload_hash)
    DO UPDATE SET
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
        adapter_version = EXCLUDED.adapter_version
    RETURNING raw_id
"""


_UPSERT_NORMALIZED_SQL = """
    INSERT INTO tradingweb_events.corporate_action_normalized (
        raw_id, canonical_event_key, symbol, action_type, event_code, event_name, event_title,
        exright_date, record_date, payment_or_issue_date, public_date, cash_amount_vnd,
        stock_ratio, rights_ratio, rights_issue_price_vnd, share_quantity, is_price_adjusting,
        is_timeline_event, source, source_priority, parser_version, parse_confidence, parse_status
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
    RETURNING action_id
"""
