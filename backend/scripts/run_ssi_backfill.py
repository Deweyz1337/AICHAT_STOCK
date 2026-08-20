from __future__ import annotations

import argparse
import asyncio
import csv
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from clawdata.ssi_backfill import DEFAULT_ADAPTER_VERSION, DEFAULT_FORMULA_VERSION
from clawdata.ssi_backfill.client import SSIBackfillClient, SSIRequestError
from clawdata.ssi_backfill.parsers import adapt_ssi_corporate_action, parse_ssi_history_window
from clawdata.ssi_backfill.psycopg_writers import (
    apply_adjustments_to_price_history,
    clear_adjustment_artifacts,
    complete_batch,
    compute_and_write_factors,
    connect,
    fetch_completed_task_keys,
    fetch_task_progress,
    renormalize_ssi_corporate_actions_from_raw,
    start_batch,
    update_batch_metadata,
    write_manual_overrides,
    write_corporate_actions,
    write_ohlcv,
)
from clawdata.ssi_backfill.utils import stable_payload_hash


def main() -> None:
    parser = argparse.ArgumentParser(description="Standalone SSI backfill runner for VPS use.")
    parser.add_argument("--dsn", default=None)
    subparsers = parser.add_subparsers(dest="command", required=True)

    ca = subparsers.add_parser("corporate-actions")
    _add_common_window_args(ca)
    ca.add_argument("--batch-id", required=True)
    ca.add_argument("--confirm-production-write", action="store_true")
    ca.add_argument("--concurrency", type=int, default=3)
    ca.add_argument("--page-size", type=int, default=100)
    ca.add_argument("--max-pages", type=int, default=100)

    ohlcv = subparsers.add_parser("ohlcv")
    _add_common_window_args(ohlcv)
    ohlcv.add_argument("--batch-id", required=True)
    ohlcv.add_argument("--confirm-production-write", action="store_true")
    ohlcv.add_argument("--concurrency", type=int, default=5)
    ohlcv.add_argument("--wave-delay", type=float, default=0.5)
    ohlcv.add_argument("--error-cooldown", type=float, default=60.0)

    factors = subparsers.add_parser("factors")
    _add_common_window_args(factors)
    factors.add_argument("--formula-version", default=DEFAULT_FORMULA_VERSION)
    factors.add_argument("--confirm-production-write", action="store_true")

    apply_adjustments = subparsers.add_parser("apply-adjustments")
    _add_common_window_args(apply_adjustments)
    apply_adjustments.add_argument("--formula-version", default=DEFAULT_FORMULA_VERSION)
    apply_adjustments.add_argument("--confirm-production-write", action="store_true")

    repair = subparsers.add_parser("repair-adjustments")
    _add_common_window_args(repair)
    repair.add_argument("--batch-id", required=True)
    repair.add_argument("--adapter-version", default=DEFAULT_ADAPTER_VERSION)
    repair.add_argument("--formula-version", default=DEFAULT_FORMULA_VERSION)
    repair.add_argument("--confirm-production-write", action="store_true")

    manual = subparsers.add_parser("manual-overrides")
    manual.add_argument("--input", required=True, type=Path)
    manual.add_argument("--batch-id", required=True)
    manual.add_argument("--confirm-production-write", action="store_true")

    args = parser.parse_args()
    if args.command in {"corporate-actions", "ohlcv", "factors", "apply-adjustments", "repair-adjustments", "manual-overrides"} and not args.confirm_production_write:
        raise SystemExit("--confirm-production-write is required.")

    if args.command == "corporate-actions":
        result = asyncio.run(_crawl_corporate_actions(args))
        with connect(args.dsn) as conn:
            start_batch(
                conn,
                batch_id=args.batch_id,
                source="ssi",
                purpose="corporate_actions",
                symbol_scope=",".join(result["symbols"]),
                date_from=args.from_date,
                date_to=args.to_date,
                metadata={"runner": "run_ssi_backfill.py", "concurrency": args.concurrency},
            )
            status = "failed" if result["errors"] else "completed"
            try:
                summary = write_corporate_actions(
                    conn,
                    batch_id=args.batch_id,
                    raw_records=result["raw_records"],
                    normalized_records=result["normalized_records"],
                    task_records=result["task_records"],
                )
                complete_batch(conn, batch_id=args.batch_id, status=status, metadata=result["metadata"])
            except Exception as exc:
                complete_batch(conn, batch_id=args.batch_id, status="failed", metadata={"error": type(exc).__name__, "message": str(exc)})
                raise
        print(
            "corporate-actions write complete: "
            f"batch={args.batch_id} tasks={summary.task_rows} raw={summary.raw_rows} "
            f"normalized={summary.normalized_rows} errors={result['errors']}"
        )
        return

    if args.command == "manual-overrides":
        records = _read_manual_overrides(args.input)
        if not records:
            raise SystemExit("No manual override records found.")
        symbols = sorted({record["symbol"] for record in records})
        dates = [record["exright_date"] for record in records if record.get("exright_date")]
        with connect(args.dsn) as conn:
            start_batch(
                conn,
                batch_id=args.batch_id,
                source="manual",
                purpose="manual_corporate_action_overrides",
                symbol_scope=",".join(symbols),
                date_from=min(dates),
                date_to=max(dates),
                metadata={"runner": "run_ssi_backfill.py", "input": str(args.input), "records": len(records)},
            )
            try:
                summary = write_manual_overrides(conn, batch_id=args.batch_id, override_records=records)
                complete_batch(
                    conn,
                    batch_id=args.batch_id,
                    status="completed",
                    metadata={
                        "raw_rows": summary.raw_rows,
                        "normalized_rows": summary.normalized_rows,
                        "superseded_rows": summary.parse_issue_rows,
                    },
                )
                conn.commit()
            except Exception as exc:
                conn.rollback()
                complete_batch(conn, batch_id=args.batch_id, status="failed", metadata={"error": type(exc).__name__, "message": str(exc)})
                conn.commit()
                raise
        print(
            "manual-overrides complete: "
            f"batch={args.batch_id} raw={summary.raw_rows} normalized={summary.normalized_rows} "
            f"superseded={summary.parse_issue_rows}"
        )
        return

    if args.command == "ohlcv":
        with connect(args.dsn) as conn:
            symbols = _symbols(args.symbols, dsn=args.dsn, all_limit=args.all_limit)
            start_batch(
                conn,
                batch_id=args.batch_id,
                source="ssi",
                purpose="ohlcv",
                symbol_scope=",".join(symbols),
                date_from=args.from_date,
                date_to=args.to_date,
                metadata={
                    "runner": "run_ssi_backfill.py",
                    "concurrency": args.concurrency,
                    "write_mode": "streaming_wave",
                },
            )
            try:
                result = asyncio.run(_crawl_and_write_ohlcv(args, conn=conn, symbols=symbols))
                status = "failed" if result["errors"] else "completed"
                complete_batch(conn, batch_id=args.batch_id, status=status, metadata=result["metadata"])
            except Exception as exc:
                complete_batch(conn, batch_id=args.batch_id, status="failed", metadata={"error": type(exc).__name__, "message": str(exc)})
                raise
        print(
            "ohlcv write complete: "
            f"batch={args.batch_id} tasks={result['tasks']} prices={result['price_rows']} "
            f"raw_audit={result['raw_audit_rows']} errors={result['errors']} skipped={result['skipped']}"
        )
        return

    if args.command == "factors":
        symbols = _symbols(args.symbols, dsn=args.dsn, all_limit=args.all_limit)
        with connect(args.dsn) as conn:
            summary = compute_and_write_factors(
                conn,
                symbols=symbols,
                date_from=args.from_date,
                date_to=args.to_date,
                formula_version=args.formula_version,
            )
        print(
            "factor write complete: "
            f"groups={summary.group_rows} factors={summary.factor_rows} "
            f"yields={summary.yield_rows} timeline={summary.timeline_rows}"
        )
        return

    if args.command == "apply-adjustments":
        symbols = _symbols(args.symbols, dsn=args.dsn, all_limit=args.all_limit)
        with connect(args.dsn) as conn:
            updated_rows = apply_adjustments_to_price_history(
                conn,
                symbols=symbols,
                date_from=args.from_date,
                date_to=args.to_date,
                formula_version=args.formula_version,
            )
        print(f"adjustment apply complete: updated_price_rows={updated_rows}")
        return

    if args.command == "repair-adjustments":
        symbols = _symbols(args.symbols, dsn=args.dsn, all_limit=args.all_limit)
        with connect(args.dsn) as conn:
            start_batch(
                conn,
                batch_id=args.batch_id,
                source="ssi",
                purpose="repair_adjustments",
                symbol_scope=",".join(symbols),
                date_from=args.from_date,
                date_to=args.to_date,
                metadata={
                    "runner": "run_ssi_backfill.py",
                    "adapter_version": args.adapter_version,
                    "formula_version": args.formula_version,
                    "write_order": [
                        "renormalize_from_raw",
                        "clear_adjustment_artifacts",
                        "compute_factors",
                        "apply_adjustments",
                    ],
                },
            )
            conn.commit()
            try:
                renormalized = renormalize_ssi_corporate_actions_from_raw(
                    conn,
                    symbols=symbols,
                    date_from=args.from_date,
                    date_to=args.to_date,
                    adapter_version=args.adapter_version,
                )
                conn.commit()
                cleared = clear_adjustment_artifacts(
                    conn,
                    symbols=symbols,
                    date_from=args.from_date,
                    date_to=args.to_date,
                    formula_version=args.formula_version,
                )
                conn.commit()
                factors_summary = compute_and_write_factors(
                    conn,
                    symbols=symbols,
                    date_from=args.from_date,
                    date_to=args.to_date,
                    formula_version=args.formula_version,
                )
                conn.commit()
                updated_rows = apply_adjustments_to_price_history(
                    conn,
                    symbols=symbols,
                    date_from=args.from_date,
                    date_to=args.to_date,
                    formula_version=args.formula_version,
                )
                conn.commit()
                metadata = {
                    "renormalized_raw_rows": renormalized.raw_rows,
                    "renormalized_rows": renormalized.normalized_rows,
                    "parse_issue_rows": renormalized.parse_issue_rows,
                    "parse_issue_deleted_rows": renormalized.parse_issue_deleted_rows,
                    "artifact_rows_deleted": cleared.artifact_rows_deleted,
                    "groups": factors_summary.group_rows,
                    "factors": factors_summary.factor_rows,
                    "yields": factors_summary.yield_rows,
                    "timeline": factors_summary.timeline_rows,
                    "updated_price_rows": updated_rows,
                }
                complete_batch(conn, batch_id=args.batch_id, status="completed", metadata=metadata)
                conn.commit()
            except Exception as exc:
                conn.rollback()
                complete_batch(
                    conn,
                    batch_id=args.batch_id,
                    status="failed",
                    metadata={"error": type(exc).__name__, "message": str(exc)},
                )
                conn.commit()
                raise
        print(
            "repair-adjustments complete: "
            f"batch={args.batch_id} raw={renormalized.raw_rows} normalized={renormalized.normalized_rows} "
            f"parse_issues={renormalized.parse_issue_rows} parse_issues_deleted={renormalized.parse_issue_deleted_rows} "
            f"artifacts_deleted={cleared.artifact_rows_deleted} groups={factors_summary.group_rows} "
            f"factors={factors_summary.factor_rows} yields={factors_summary.yield_rows} "
            f"timeline={factors_summary.timeline_rows} updated_price_rows={updated_rows}"
        )
        return


def _add_common_window_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--symbols", required=True)
    parser.add_argument("--all-limit", type=int)
    parser.add_argument("--from", dest="from_date", required=True, type=date.fromisoformat)
    parser.add_argument("--to", dest="to_date", required=True, type=date.fromisoformat)


def _symbols(value: str, *, dsn: str | None = None, all_limit: int | None = None) -> list[str]:
    if value.strip().lower() == "all":
        with connect(dsn) as conn:
            sql = """
                SELECT symbol
                FROM equity_core.stock_profile
                WHERE symbol IS NOT NULL
                  AND btrim(symbol) <> ''
                ORDER BY symbol
            """
            params: list[Any] = []
            if all_limit:
                sql += " LIMIT %s"
                params.append(all_limit)
            symbols = [row[0].upper() for row in conn.execute(sql, params).fetchall()]
            if not symbols:
                raise SystemExit("No symbols resolved from equity_core.stock_profile.")
            return symbols
    symbols = sorted({item.strip().upper() for item in value.split(",") if item.strip()})
    if not symbols:
        raise SystemExit("No symbols supplied.")
    return symbols


def _read_manual_overrides(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for index, row in enumerate(reader, start=1):
            symbol = (row.get("symbol") or "").strip().upper()
            action_type = (row.get("action_type") or "").strip()
            exright_date = _csv_date(row.get("exright_date"))
            if not symbol or not action_type or not exright_date:
                raise SystemExit(f"Invalid manual override row {index}: symbol, action_type, and exright_date are required.")
            evidence_url = (row.get("evidence_url") or "").strip()
            evidence_snippet = (row.get("evidence_snippet") or "").strip()
            if not evidence_url or not evidence_snippet:
                raise SystemExit(f"Invalid manual override row {index}: evidence_url and evidence_snippet are required.")
            manual_event_id = (row.get("manual_event_id") or f"manual:{symbol}:{exright_date}:{action_type}:{index}").strip()
            records.append(
                {
                    "manual_event_id": manual_event_id,
                    "symbol": symbol,
                    "action_type": action_type,
                    "event_code": (row.get("event_code") or "MANUAL").strip() or "MANUAL",
                    "event_name": (row.get("event_name") or "Manual override").strip() or "Manual override",
                    "event_title": (row.get("event_title") or evidence_snippet).strip(),
                    "exright_date": exright_date,
                    "record_date": _csv_date(row.get("record_date")),
                    "payment_or_issue_date": _csv_date(row.get("payment_or_issue_date")),
                    "public_date": _csv_date(row.get("public_date")),
                    "cash_amount_vnd": _csv_decimal(row.get("cash_amount_vnd")),
                    "stock_ratio": _csv_decimal(row.get("stock_ratio")),
                    "rights_ratio": _csv_decimal(row.get("rights_ratio")),
                    "rights_issue_price_vnd": _csv_decimal(row.get("rights_issue_price_vnd")),
                    "share_quantity": _csv_decimal(row.get("share_quantity")),
                    "parse_confidence": _csv_decimal(row.get("parse_confidence")),
                    "confidence": _csv_decimal(row.get("confidence")),
                    "parse_status": (row.get("parse_status") or "parsed").strip() or "parsed",
                    "exchange": (row.get("exchange") or "").strip() or None,
                    "value_text": (row.get("value_text") or "").strip() or None,
                    "ratio_text": (row.get("ratio_text") or "").strip() or None,
                    "evidence_url": evidence_url,
                    "evidence_snippet": evidence_snippet,
                    "reviewer_note": (row.get("reviewer_note") or "").strip() or None,
                    "adapter_version": (row.get("adapter_version") or "manual_ca_v1").strip() or "manual_ca_v1",
                    "supersede_action_ids": _csv_int_list(row.get("supersede_action_ids")),
                    "supersede_same_day_lower_priority": _csv_bool(row.get("supersede_same_day_lower_priority")),
                }
            )
    return records


def _csv_date(value: str | None) -> date | None:
    text = (value or "").strip()
    if not text:
        return None
    return date.fromisoformat(text)


def _csv_decimal(value: str | None) -> Decimal | None:
    text = (value or "").strip()
    if not text:
        return None
    return Decimal(text.replace(",", ""))


def _csv_bool(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "y"}


def _csv_int_list(value: str | None) -> list[int]:
    text = (value or "").strip()
    if not text:
        return []
    return [int(part.strip()) for part in text.replace(";", ",").split(",") if part.strip()]


def _yearly_windows(from_date: date, to_date: date):
    year = from_date.year
    while year <= to_date.year:
        start = max(from_date, date(year, 1, 1))
        end = min(to_date, date(year, 12, 31))
        if start <= end:
            yield start, end
        year += 1


async def _crawl_corporate_actions(args: argparse.Namespace) -> dict[str, Any]:
    symbols = _symbols(args.symbols, dsn=args.dsn, all_limit=args.all_limit)
    raw_records: list[dict[str, Any]] = []
    normalized_records: list[dict[str, Any]] = []
    task_records: list[dict[str, Any]] = []
    errors = 0
    async with SSIBackfillClient(concurrency=args.concurrency) as client:
        for offset in range(0, len(symbols), max(args.concurrency, 1)):
            wave = symbols[offset : offset + max(args.concurrency, 1)]
            results = await asyncio.gather(
                *[_fetch_corporate_symbol(client, symbol, args) for symbol in wave],
                return_exceptions=True,
            )
            for symbol, result in zip(wave, results):
                if isinstance(result, Exception):
                    errors += 1
                    task_records.append(_failed_task(symbol, "ssi_corporate_actions", args.from_date, args.to_date, result, page=1))
                    continue
                symbol_raw, symbol_normalized, symbol_tasks = result
                raw_records.extend(symbol_raw)
                normalized_records.extend(symbol_normalized)
                task_records.extend(symbol_tasks)
    return {
        "symbols": symbols,
        "raw_records": raw_records,
        "normalized_records": normalized_records,
        "task_records": task_records,
        "errors": errors,
        "metadata": {
            "tasks": len(task_records),
            "raw_rows": len(raw_records),
            "normalized_rows": len(normalized_records),
            "errors": errors,
        },
    }


async def _fetch_corporate_symbol(client: SSIBackfillClient, symbol: str, args: argparse.Namespace):
    raw_records: list[dict[str, Any]] = []
    normalized_records: list[dict[str, Any]] = []
    task_records: list[dict[str, Any]] = []
    for page in range(1, args.max_pages + 1):
        response = await client.get_corporate_actions(symbol, args.from_date, args.to_date, page=page, page_size=args.page_size)
        rows = response.payload.get("data") if isinstance(response.payload, dict) else []
        if rows is None:
            rows = []
        if not isinstance(rows, list):
            raise ValueError("SSI corporate-actions data is not a list")
        for row in rows:
            if not isinstance(row, dict):
                continue
            raw, normalized = adapt_ssi_corporate_action(row)
            raw_records.append(raw.to_dict())
            normalized_records.append(normalized.to_dict())
        task_records.append(
            {
                "symbol": symbol,
                "endpoint": "ssi_corporate_actions",
                "window_start": args.from_date,
                "window_end": args.to_date,
                "page": page,
                "status": "completed",
                "rows_written": len(rows),
                "elapsed_ms": response.elapsed_ms,
            }
        )
        if len(rows) < args.page_size:
            break
    return raw_records, normalized_records, task_records


async def _crawl_ohlcv(args: argparse.Namespace) -> dict[str, Any]:
    symbols = _symbols(args.symbols, dsn=args.dsn, all_limit=args.all_limit)
    task_specs = [
        (symbol, start, end)
        for symbol in symbols
        for start, end in _yearly_windows(args.from_date, args.to_date)
    ]
    price_rows = []
    raw_audit_records: list[dict[str, Any]] = []
    task_records: list[dict[str, Any]] = []
    errors = 0
    async with SSIBackfillClient(concurrency=args.concurrency, timeout_sock_read=20) as client:
        for offset in range(0, len(task_specs), max(args.concurrency * 2, 1)):
            wave = task_specs[offset : offset + max(args.concurrency * 2, 1)]
            results = await asyncio.gather(
                *[_fetch_ohlcv_window(client, symbol, start, end) for symbol, start, end in wave],
                return_exceptions=True,
            )
            for spec, result in zip(wave, results):
                symbol, start, end = spec
                if isinstance(result, Exception):
                    errors += 1
                    task_records.append(_failed_task(symbol, "ssi_ohlcv_history", start, end, result))
                    continue
                rows, raw_record = result
                price_rows.extend(rows)
                raw_audit_records.append(raw_record)
                task_records.append(
                    {
                        "symbol": symbol,
                        "endpoint": "ssi_ohlcv_history",
                        "window_start": start,
                        "window_end": end,
                        "status": "completed",
                        "rows_written": len(rows),
                    }
                )
    return {
        "symbols": symbols,
        "price_rows": price_rows,
        "raw_audit_records": raw_audit_records,
        "task_records": task_records,
        "errors": errors,
        "metadata": {
            "tasks": len(task_records),
            "price_rows": len(price_rows),
            "raw_audit_rows": len(raw_audit_records),
            "errors": errors,
        },
    }


async def _crawl_and_write_ohlcv(args: argparse.Namespace, *, conn, symbols: list[str]) -> dict[str, Any]:
    task_specs = [
        (symbol, start, end)
        for symbol in symbols
        for start, end in _yearly_windows(args.from_date, args.to_date)
    ]
    completed_keys = fetch_completed_task_keys(conn, batch_id=args.batch_id, endpoint="ssi_ohlcv_history")
    completed_task_count, completed_row_count = fetch_task_progress(conn, batch_id=args.batch_id, endpoint="ssi_ohlcv_history")
    pending_specs = [
        spec for spec in task_specs
        if (spec[0], spec[1], spec[2], 0) not in completed_keys
    ]
    total_tasks = len(task_specs)
    skipped = total_tasks - len(pending_specs)
    processed_tasks = skipped
    completed_tasks = completed_task_count
    errors = 0
    price_rows = completed_row_count
    raw_audit_rows = completed_task_count
    task_rows = completed_task_count
    wave_size = max(args.concurrency * 2, 1)

    update_batch_metadata(
        conn,
        batch_id=args.batch_id,
        metadata={
            "total_tasks": total_tasks,
            "processed_tasks": processed_tasks,
            "completed_tasks": completed_tasks,
            "failed_tasks": errors,
            "skipped_completed_tasks": skipped,
            "errors": errors,
            "price_rows": price_rows,
            "raw_audit_rows": raw_audit_rows,
        },
    )
    conn.commit()
    print(f"ohlcv progress: total={total_tasks} pending={len(pending_specs)} skipped={skipped}", flush=True)

    async with SSIBackfillClient(concurrency=args.concurrency, timeout_sock_read=20) as client:
        for offset in range(0, len(pending_specs), wave_size):
            wave = pending_specs[offset : offset + wave_size]
            results = await asyncio.gather(
                *[_fetch_ohlcv_window(client, symbol, start, end) for symbol, start, end in wave],
                return_exceptions=True,
            )
            wave_price_rows = []
            wave_raw_audit_records: list[dict[str, Any]] = []
            wave_task_records: list[dict[str, Any]] = []
            wave_errors = 0
            for spec, result in zip(wave, results):
                symbol, start, end = spec
                if isinstance(result, Exception):
                    wave_errors += 1
                    wave_task_records.append(_failed_task(symbol, "ssi_ohlcv_history", start, end, result))
                    continue
                rows, raw_record = result
                wave_price_rows.extend(rows)
                wave_raw_audit_records.append(raw_record)
                wave_task_records.append(
                    {
                        "symbol": symbol,
                        "endpoint": "ssi_ohlcv_history",
                        "window_start": start,
                        "window_end": end,
                        "status": "completed",
                        "rows_written": len(rows),
                    }
                )

            summary = write_ohlcv(
                conn,
                batch_id=args.batch_id,
                price_rows=wave_price_rows,
                raw_audit_records=wave_raw_audit_records,
                task_records=wave_task_records,
            )
            errors += wave_errors
            processed_tasks += len(wave_task_records)
            completed_tasks += summary.task_rows - wave_errors
            price_rows += summary.price_rows
            raw_audit_rows += summary.raw_audit_rows
            task_rows += summary.task_rows
            update_batch_metadata(
                conn,
                batch_id=args.batch_id,
                metadata={
                    "total_tasks": total_tasks,
                    "processed_tasks": processed_tasks,
                    "completed_tasks": completed_tasks,
                    "failed_tasks": errors,
                    "skipped_completed_tasks": skipped,
                    "errors": errors,
                    "price_rows": price_rows,
                    "raw_audit_rows": raw_audit_rows,
                    "last_wave_size": len(wave),
                },
            )
            conn.commit()
            print(
                "ohlcv progress: "
                f"processed={processed_tasks}/{total_tasks} completed={completed_tasks} wave_tasks={summary.task_rows} "
                f"wave_prices={summary.price_rows} errors={errors}",
                flush=True,
            )
            if wave_errors:
                print(f"ohlcv cooldown: wave_errors={wave_errors} sleeping={args.error_cooldown}s", flush=True)
                await asyncio.sleep(args.error_cooldown)
            elif args.wave_delay > 0:
                await asyncio.sleep(args.wave_delay)

    return {
        "symbols": symbols,
        "tasks": task_rows,
        "price_rows": price_rows,
        "raw_audit_rows": raw_audit_rows,
        "errors": errors,
        "skipped": skipped,
        "metadata": {
            "tasks": task_rows,
            "total_tasks": total_tasks,
            "processed_tasks": processed_tasks,
            "completed_tasks": completed_tasks,
            "failed_tasks": errors,
            "skipped_completed_tasks": skipped,
            "price_rows": price_rows,
            "raw_audit_rows": raw_audit_rows,
            "errors": errors,
            "write_mode": "streaming_wave",
        },
    }


async def _fetch_ohlcv_window(client: SSIBackfillClient, symbol: str, start: date, end: date):
    response = await client.get_history(symbol, start, end)
    rows = parse_ssi_history_window(symbol, response.payload)
    raw_record = {
        "symbol": symbol,
        "window_start": start,
        "window_end": end,
        "status_code": response.status_code,
        "payload_hash": stable_payload_hash(response.payload),
        "raw_payload": response.payload,
        "row_count": len(rows),
        "elapsed_ms": response.elapsed_ms,
    }
    return rows, raw_record


def _failed_task(symbol: str, endpoint: str, start: date, end: date, exc: Exception, page: int | None = None) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "endpoint": endpoint,
        "window_start": start,
        "window_end": end,
        "page": page,
        "status": "failed",
        "rows_written": 0,
        "error_kind": getattr(exc, "kind", type(exc).__name__),
        "error_message": str(exc),
    }


if __name__ == "__main__":
    try:
        main()
    except SSIRequestError as exc:
        raise SystemExit(f"{exc.kind}: {exc}") from exc
