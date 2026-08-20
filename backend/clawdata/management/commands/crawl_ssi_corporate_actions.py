from __future__ import annotations

import asyncio
from datetime import date
from pathlib import Path
from typing import Any

from django.core.management.base import BaseCommand, CommandError

from clawdata.ssi_backfill.client import SSIBackfillClient
from clawdata.ssi_backfill.jsonl import append_jsonl
from clawdata.ssi_backfill.parsers import adapt_ssi_corporate_action
from clawdata.ssi_backfill.tasks import resolve_symbols
from clawdata.ssi_backfill.writers import (
    complete_crawl_batch,
    start_crawl_batch,
    write_corporate_action_records,
)


class Command(BaseCommand):
    help = "Dry-run crawl SSI corporate actions into provider-neutral JSONL artifacts."

    def add_arguments(self, parser):
        parser.add_argument("--symbols", required=True, help="Comma-separated symbols or 'all'.")
        parser.add_argument("--symbols-file")
        parser.add_argument("--from", dest="from_date", required=True)
        parser.add_argument("--to", dest="to_date", required=True)
        parser.add_argument("--dry-run-jsonl", action="store_true")
        parser.add_argument("--write-db", action="store_true")
        parser.add_argument("--batch-id")
        parser.add_argument("--confirm-production-write", action="store_true")
        parser.add_argument("--output-dir", default="output/ssi_backfill")
        parser.add_argument("--concurrency", type=int, default=3)
        parser.add_argument("--page-size", type=int, default=100)
        parser.add_argument("--max-pages", type=int, default=100)
        parser.add_argument("--all-limit", type=int)

    def handle(self, *args, **options):
        if options["write_db"] == options["dry_run_jsonl"]:
            raise CommandError("Choose exactly one of --dry-run-jsonl or --write-db.")
        if options["write_db"] and not options["confirm_production_write"]:
            raise CommandError("--write-db requires --confirm-production-write.")
        if options["write_db"] and not options["batch_id"]:
            raise CommandError("--write-db requires --batch-id for idempotency and audit.")

        from_date = date.fromisoformat(options["from_date"])
        to_date = date.fromisoformat(options["to_date"])
        if from_date > to_date:
            raise CommandError("--from must be less than or equal to --to")

        symbols = resolve_symbols(options["symbols"], options.get("symbols_file"), options.get("all_limit"))
        if not symbols:
            raise CommandError("No symbols resolved.")

        output_dir = Path(options["output_dir"])
        if options["write_db"]:
            start_crawl_batch(
                batch_id=options["batch_id"],
                source="ssi",
                purpose="corporate_actions",
                symbol_scope=",".join(symbols),
                date_from=from_date,
                date_to=to_date,
                metadata={
                    "command": "crawl_ssi_corporate_actions",
                    "concurrency": options["concurrency"],
                    "page_size": options["page_size"],
                    "max_pages": options["max_pages"],
                },
            )

        try:
            result = asyncio.run(
                _crawl(
                    symbols=symbols,
                    from_date=from_date,
                    to_date=to_date,
                    output_dir=output_dir,
                    concurrency=options["concurrency"],
                    page_size=options["page_size"],
                    max_pages=options["max_pages"],
                    write_jsonl=options["dry_run_jsonl"],
                )
            )
        except Exception as exc:
            if options["write_db"]:
                complete_crawl_batch(
                    options["batch_id"],
                    status="failed",
                    metadata={"error": type(exc).__name__, "message": str(exc)},
                )
            raise

        if options["write_db"]:
            try:
                write_summary = write_corporate_action_records(
                    batch_id=options["batch_id"],
                    raw_records=result["raw_records"],
                    normalized_records=result["normalized_records"],
                    task_records=result["task_records"],
                )
            except Exception as exc:
                complete_crawl_batch(
                    options["batch_id"],
                    status="failed",
                    metadata={"write_error": type(exc).__name__, "message": str(exc)},
                )
                raise
            batch_status = "failed" if result["errors"] else "completed"
            complete_crawl_batch(
                options["batch_id"],
                status=batch_status,
                metadata={
                    "tasks": result["tasks"],
                    "raw_rows": result["raw_rows"],
                    "normalized_rows": result["normalized_rows"],
                    "errors": result["errors"],
                },
            )
            self.stdout.write(
                self.style.SUCCESS(
                    f"Corporate-action DB write complete: batch={write_summary.batch_id}, "
                    f"{write_summary.task_rows} tasks, {write_summary.raw_rows} raw rows, "
                    f"{write_summary.normalized_rows} normalized rows, {result['errors']} errors"
                )
            )
            return

        self.stdout.write(
            self.style.SUCCESS(
                f"Corporate-action dry-run complete: {result['tasks']} tasks, "
                f"{result['raw_rows']} raw rows, {result['normalized_rows']} normalized rows, "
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
    page_size: int,
    max_pages: int,
    write_jsonl: bool,
) -> dict[str, Any]:
    raw_path = output_dir / "corporate_action_raw.jsonl"
    normalized_path = output_dir / "corporate_action_normalized.jsonl"
    task_path = output_dir / "ssi_corporate_action_tasks.jsonl"
    total_raw = 0
    total_normalized = 0
    total_tasks = 0
    total_errors = 0
    all_raw_records: list[dict[str, Any]] = []
    all_normalized_records: list[dict[str, Any]] = []
    all_task_records: list[dict[str, Any]] = []

    async with SSIBackfillClient(concurrency=concurrency) as client:
        for offset in range(0, len(symbols), max(concurrency, 1)):
            wave = symbols[offset : offset + max(concurrency, 1)]
            results = await asyncio.gather(
                *[_fetch_symbol(client, symbol, from_date, to_date, page_size, max_pages) for symbol in wave],
                return_exceptions=True,
            )
            raw_records: list[dict[str, Any]] = []
            normalized_records: list[dict[str, Any]] = []
            task_records: list[dict[str, Any]] = []
            for symbol, result in zip(wave, results):
                if isinstance(result, Exception):
                    total_errors += 1
                    total_tasks += 1
                    task_records.append({
                        "symbol": symbol,
                        "endpoint": "ssi_corporate_actions",
                        "window_start": from_date,
                        "window_end": to_date,
                        "status": "failed",
                        "error_kind": getattr(result, "kind", type(result).__name__),
                        "error_message": str(result),
                    })
                    continue
                symbol_raw, symbol_normalized, symbol_tasks = result
                raw_records.extend(symbol_raw)
                normalized_records.extend(symbol_normalized)
                task_records.extend(symbol_tasks)
                total_raw += len(symbol_raw)
                total_normalized += len(symbol_normalized)
                total_tasks += len(symbol_tasks)

            all_raw_records.extend(raw_records)
            all_normalized_records.extend(normalized_records)
            all_task_records.extend(task_records)

            if write_jsonl:
                append_jsonl(raw_path, raw_records)
                append_jsonl(normalized_path, normalized_records)
                append_jsonl(task_path, task_records)

    return {
        "tasks": total_tasks,
        "raw_rows": total_raw,
        "normalized_rows": total_normalized,
        "errors": total_errors,
        "raw_records": all_raw_records,
        "normalized_records": all_normalized_records,
        "task_records": all_task_records,
    }


async def _fetch_symbol(
    client: SSIBackfillClient,
    symbol: str,
    from_date: date,
    to_date: date,
    page_size: int,
    max_pages: int,
):
    raw_records: list[dict[str, Any]] = []
    normalized_records: list[dict[str, Any]] = []
    task_records: list[dict[str, Any]] = []
    for page in range(1, max_pages + 1):
        response = await client.get_corporate_actions(symbol, from_date, to_date, page=page, page_size=page_size)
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

        task_records.append({
            "symbol": symbol,
            "endpoint": "ssi_corporate_actions",
            "window_start": from_date,
            "window_end": to_date,
            "page": page,
            "status": "completed",
            "rows_written": len(rows),
            "elapsed_ms": response.elapsed_ms,
        })

        if len(rows) < page_size:
            break

    return raw_records, normalized_records, task_records
