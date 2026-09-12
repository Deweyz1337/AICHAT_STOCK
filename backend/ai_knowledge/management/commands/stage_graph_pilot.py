from __future__ import annotations

import json
from io import StringIO
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Run deterministic graph staging for every company in a versioned pilot manifest."

    def add_arguments(self, parser):
        parser.add_argument("--manifest", required=True, type=Path)
        parser.add_argument("--persist", action="store_true")
        parser.add_argument("--output", type=Path)
        parser.add_argument("--strict", action="store_true")

    def handle(self, *args, **options):
        path = options["manifest"].resolve()
        try:
            manifest = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise CommandError(f"invalid pilot manifest: {path}") from exc
        if manifest.get("schema") != "ai-knowledge-graph-pilot/v1":
            raise CommandError("unsupported pilot manifest schema")
        corpus_id = str(manifest.get("corpus_id") or "")
        companies = manifest.get("companies")
        if not corpus_id or not isinstance(companies, list) or len(companies) < 10:
            raise CommandError("pilot manifest requires corpus_id and at least 10 companies")
        results = []
        for company in companies:
            ticker = str(company.get("ticker") or "").upper().strip()
            output = StringIO()
            try:
                call_command(
                    "stage_graph_candidates",
                    corpus_id=corpus_id,
                    ticker=ticker,
                    persist=options["persist"],
                    stdout=output,
                )
                result = json.loads(output.getvalue())
            except (CommandError, json.JSONDecodeError) as exc:
                result = {
                    "schema": "ai-knowledge-graph-staging-result/v1",
                    "corpus_id": corpus_id,
                    "ticker": ticker,
                    "dry_run": not options["persist"],
                    "candidate_row_count": 0,
                    "persisted_candidate_count": 0,
                    "predicate_counts": {},
                    "extraction_error": str(exc),
                    "chat_serving_enabled": False,
                }
            result["diversification_bucket"] = company.get("diversification_bucket")
            results.append(result)
        errors = [
            {"ticker": item["ticker"], "error": item["extraction_error"]}
            for item in results
            if item.get("extraction_error")
        ]
        payload = {
            "schema": "ai-knowledge-graph-pilot-staging-result/v1",
            "pilot_id": manifest.get("pilot_id"),
            "corpus_id": corpus_id,
            "dry_run": not options["persist"],
            "company_count": len(results),
            "candidate_row_count": sum(item["candidate_row_count"] for item in results),
            "persisted_candidate_count": sum(item["persisted_candidate_count"] for item in results),
            "extraction_error_count": len(errors),
            "extraction_errors": errors,
            "companies": results,
            "chat_serving_enabled": False,
        }
        rendered = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        if options["output"]:
            output = options["output"].resolve()
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(rendered, encoding="utf-8")
            self.stdout.write(str(output))
        else:
            self.stdout.write(json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True))
        if options["strict"] and errors:
            raise CommandError("one or more pilot companies failed graph staging")
