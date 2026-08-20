from __future__ import annotations

import asyncio
from datetime import date
from pathlib import Path
from typing import Any

from django.core.management.base import BaseCommand, CommandError

from clawdata.ssi_backfill.client import SSIBackfillClient, SSIRequestError
from clawdata.ssi_backfill.jsonl import append_jsonl
from clawdata.ssi_backfill.parsers import parse_ssi_history_window
from clawdata.ssi_backfill.tasks import resolve_symbols, yearly_windows
from clawdata.ssi_backfill.utils import stable_payload_hash


class Command(BaseCommand):
    help = "Dry-run crawl SSI historical OHLCV windows into JSONL artifacts."

    def add_arguments(self, parser):
        parser.add_argument("--symbols", required=True, help="Comma-separated symbols or 'all'.")
        parser.add_argument("--symbols-file")
        parser.add_argument("--from", dest="from_date", required=True)
        parser.add_argument("--to", dest="to_date", required=True)
        parser.add_argument("--dry-run-jsonl", action="store_true")
        parser.add_argument("--write-db", action="store_true")
        parser.add_argument("--output-dir", default="output/ssi_backfill")
        parser.add_argument("--concurrency", type=int, default=5)
        parser.add_argument("--all-limit", type=int)

    def handle(self, *args, **options):
        if options["write_db"]:
            raise CommandError("DB writes are gated for the first implementation pass. Use --dry-run-jsonl.")
        if not options["dry_run_jsonl"]:
            raise CommandError("Use --dry-run-jsonl for this first implementation pass.")

        from_date = date.fromisoformat(options["from_date"])
        to_date = date.fromisoformat(options["to_date"])
        if from_date > to_date:
            raise CommandError("--from must be less than or equal to --to")

        symbols = resolve_symbols(options["symbols"], options.get("symbols_file"), options.get("all_limit"))
        if not symbols:
            raise CommandError("No symbols resolved.")

        output_dir = Path(options["output_dir"])
        result = asyncio.run(
            _crawl(
                symbols=symbols,
                from_date=from_date,
                to_date=to_date,
                output_dir=output_dir,
                concurrency=options["concurrency"],
            )
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"OHLCV dry-run complete: {result['tasks']} tasks, {result['rows']} rows, "
                f"{result['errors']} errors -> {output_dir}"
            )
        )


async def _crawl(
    *,
    symbols: list[str],
    from_date: date,
    to_date: date,
    output_dir: Path,
    concurrency: int,
) -> dict[str, int]:
    task_specs = [
        (symbol, window_start, window_end)
        for symbol in symbols
        for window_start, window_end in yearly_windows(from_date, to_date)
    ]
    rows_path = output_dir / "ssi_ohlcv_rows.jsonl"
    raw_path = output_dir / "ssi_ohlcv_raw_audit.jsonl"
    task_path = output_dir / "ssi_ohlcv_tasks.jsonl"
    total_rows = 0
    total_errors = 0

    async with SSIBackfillClient(concurrency=concurrency, timeout_sock_read=20) as client:
        for offset in range(0, len(task_specs), max(concurrency * 2, 1)):
            wave = task_specs[offset : offset + max(concurrency * 2, 1)]
            results = await asyncio.gather(
                *[_fetch_one(client, symbol, start, end) for symbol, start, end in wave],
                return_exceptions=True,
            )
            row_records: list[dict[str, Any]] = []
            raw_records: list[dict[str, Any]] = []
            task_records: list[dict[str, Any]] = []
            for spec, result in zip(wave, results):
                symbol, start, end = spec
                if isinstance(result, Exception):
                    total_errors += 1
                    task_records.append({
                        "symbol": symbol,
                        "endpoint": "ssi_ohlcv_history",
                        "window_start": start,
                        "window_end": end,
                        "status": "failed",
                        "error_kind": getattr(result, "kind", type(result).__name__),
                        "error_message": str(result),
                    })
                    continue
                rows, raw_record = result
                row_records.extend(row.to_dict() for row in rows)
                raw_records.append(raw_record)
                task_records.append({
                    "symbol": symbol,
                    "endpoint": "ssi_ohlcv_history",
                    "window_start": start,
                    "window_end": end,
                    "status": "completed",
                    "rows_written": len(rows),
                })
                total_rows += len(rows)

            append_jsonl(rows_path, row_records)
            append_jsonl(raw_path, raw_records)
            append_jsonl(task_path, task_records)

    return {"tasks": len(task_specs), "rows": total_rows, "errors": total_errors}


async def _fetch_one(client: SSIBackfillClient, symbol: str, start: date, end: date):
    try:
        response = await client.get_history(symbol, start, end)
    except SSIRequestError:
        raise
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
