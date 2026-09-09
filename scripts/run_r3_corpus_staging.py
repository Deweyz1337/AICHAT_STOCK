"""Run bounded, checkpointed R3 staging across active versions in one corpus."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path


EXPECTED_DB_HOST = "127.0.0.1"
EXPECTED_DB_PORT = "15434"
DEFAULT_OUTPUT_DIR = Path("output/ai_chat_eval")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus-id", required=True)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--persist", action="store_true", help="Pass --persist to staging; never approves gates.")
    return parser.parse_args()


def configure_django():
    backend_dir = Path(__file__).resolve().parents[1] / "backend"
    sys.path.insert(0, str(backend_dir))
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings_chat_r2_e2e"

    import django

    django.setup()
    from django.conf import settings

    for alias in ("default", "knowledge"):
        database = settings.DATABASES.get(alias)
        if database is None:
            raise RuntimeError(f"missing database alias: {alias}")
        if str(database.get("HOST")) != EXPECTED_DB_HOST or str(database.get("PORT")) != EXPECTED_DB_PORT:
            raise RuntimeError(
                f"refusing staging: {alias} database must be {EXPECTED_DB_HOST}:{EXPECTED_DB_PORT}"
            )
    return "knowledge"


def checkpoint_path(output_dir: Path, corpus_id: str) -> Path:
    safe_corpus = "".join(char if char.isalnum() or char in "._-" else "_" for char in corpus_id)
    return output_dir / f"r3_corpus_staging_{safe_corpus}.checkpoint.json"


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def metadata_summary(versions: list) -> dict[str, int]:
    return {
        "active_version_count": len(versions),
        "versions_with_source_metadata": sum(bool(version.source_metadata) for version in versions),
        "versions_with_company_name": sum(
            bool((version.source_metadata or {}).get("company_name")) for version in versions
        ),
        "versions_with_tax_code": sum(bool((version.source_metadata or {}).get("tax_code")) for version in versions),
        "versions_with_publication_time": sum(
            bool((version.source_metadata or {}).get("official_published_at") or (version.source_metadata or {}).get("known_as_of"))
            for version in versions
        ),
    }


def safe_result(raw: dict, *, persist: bool) -> dict:
    allowed = (
        "candidate_row_count",
        "raw_extracted_row_count",
        "duplicate_row_count",
        "predicate_counts",
        "identity_warnings",
        "persisted_candidate_count",
        "extraction_error",
    )
    result = {key: raw[key] for key in allowed if key in raw}
    result.setdefault("persisted_candidate_count", 0)
    result.setdefault("candidate_row_count", 0)
    result.setdefault("identity_warnings", [])
    result["dry_run"] = not persist
    result["chat_serving_enabled"] = False
    result["no_candidates"] = not result.get("extraction_error") and result["candidate_row_count"] == 0
    return result


def main() -> int:
    args = parse_args()
    alias = configure_django()

    from django.core.management import call_command
    from ai_knowledge.models import KnowledgeDocumentVersion

    versions = list(
        KnowledgeDocumentVersion.objects.using(alias)
        .filter(document__corpus_id=args.corpus_id, is_active=True)
        .select_related("document")
        .order_by("document__ticker", "document__period_end", "version_id")
    )
    versions_by_ticker: defaultdict[str, list] = defaultdict(list)
    for version in versions:
        versions_by_ticker[version.document.ticker].append(version)
    tickers = sorted(versions_by_ticker)
    checkpoint = checkpoint_path(args.output_dir.resolve(), args.corpus_id)
    results = []
    errors = []

    for ticker in tickers:
        output = StringIO()
        try:
            call_command(
                "stage_graph_candidates",
                corpus_id=args.corpus_id,
                ticker=ticker,
                persist=args.persist,
                stdout=output,
            )
            result = safe_result(json.loads(output.getvalue()), persist=args.persist)
        except Exception as exc:
            result = {
                "dry_run": not args.persist,
                "chat_serving_enabled": False,
                "candidate_row_count": 0,
                "persisted_candidate_count": 0,
                "extraction_error": f"{type(exc).__name__}: {str(exc)[:300]}",
            }
            errors.append({"ticker": ticker, "error": result["extraction_error"]})
        results.append({
            "ticker": ticker,
            "metadata": metadata_summary(versions_by_ticker[ticker]),
            "active_source_version_count": len(versions_by_ticker[ticker]),
            "candidate_row_count": result.get("candidate_row_count", 0),
            "persisted_candidate_count": result.get("persisted_candidate_count", 0),
            "error": result.get("extraction_error"),
            "no_candidates": result.get("no_candidates", False),
            "identity_warnings": result.get("identity_warnings", []),
            "result": result,
        })
        write_json(
            checkpoint,
            {
                "schema": "ai-knowledge-r3-corpus-staging-checkpoint/v1",
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "corpus_id": args.corpus_id,
                "dry_run": not args.persist,
                "discovered_tickers": tickers,
                "completed_tickers": [item["ticker"] for item in results],
                "last_completed_ticker": ticker,
                "results": results,
                "errors": errors,
                "chat_serving_enabled": False,
            },
        )

    output_dir = args.output_dir.resolve()
    safe_corpus = "".join(char if char.isalnum() or char in "._-" else "_" for char in args.corpus_id)
    final_output = output_dir / f"r3_corpus_staging_{safe_corpus}.json"
    payload = {
        "schema": "ai-knowledge-r3-corpus-staging-result/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "corpus_id": args.corpus_id,
        "dry_run": not args.persist,
        "ticker_count": len(tickers),
        "active_source_version_count": len(versions),
        "completed_ticker_count": len(results),
        "candidate_row_count": sum(item["candidate_row_count"] for item in results),
        "persisted_candidate_count": sum(item["persisted_candidate_count"] for item in results),
        "error_count": len(errors),
        "no_candidate_ticker_count": sum(item["no_candidates"] for item in results),
        "identity_warning_ticker_count": sum(bool(item["identity_warnings"]) for item in results),
        "companies": results,
        "errors": errors,
        "checkpoint": str(checkpoint),
        "chat_serving_enabled": False,
    }
    write_json(final_output, payload)
    print(json.dumps({
        "output": str(final_output),
        "checkpoint": str(checkpoint),
        "ticker_count": len(tickers),
        "error_count": len(errors),
        "dry_run": not args.persist,
    }, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
