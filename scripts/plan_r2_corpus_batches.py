from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings_knowledge_local")

import django  # noqa: E402

django.setup()

from ai_knowledge.application.batch_ingestion import prepare_corpus_batch  # noqa: E402


def parse_args():
    parser = argparse.ArgumentParser(description="Create deterministic company-level audit batches for R2.")
    parser.add_argument("--corpus-root", required=True, type=Path)
    parser.add_argument("--corpus-id", required=True)
    parser.add_argument("--companies-per-batch", type=int, default=10)
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.companies_per_batch < 1:
        raise ValueError("companies-per-batch must be positive")
    plan = prepare_corpus_batch(args.corpus_root, allow_review_required=True)
    by_ticker = defaultdict(list)
    for entry in plan.entries:
        by_ticker[entry.ticker].append(entry)
    tickers = sorted(by_ticker)
    batches = []
    for start in range(0, len(tickers), args.companies_per_batch):
        batch_tickers = tickers[start : start + args.companies_per_batch]
        entries = sorted(
            (entry for ticker in batch_tickers for entry in by_ticker[ticker]),
            key=lambda row: (row.ticker, row.output_file),
        )
        batches.append(
            {
                "batch_id": f"batch-{len(batches) + 1:02d}",
                "status": "audit_pending",
                "tickers": batch_tickers,
                "company_count": len(batch_tickers),
                "document_count": len(entries),
                "page_count": sum(entry.page_count for entry in entries),
                "documents": [
                    {
                        "output_file": entry.output_file,
                        "document_version_id": entry.document_version_id,
                        "page_count": entry.page_count,
                        "source_status": entry.manifest_status,
                        "retrieval_acceptance_target": "pending_review",
                        "answer_acceptance_target": "pending",
                    }
                    for entry in entries
                ],
            }
        )
    payload = {
        "schema": "ai-knowledge-corpus-audit-batches/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "corpus_id": args.corpus_id,
        "corpus_fingerprint": plan.corpus_fingerprint,
        "ordering": "ticker_ascending_keep_company_periods_together",
        "companies_per_batch": args.companies_per_batch,
        "summary": {
            "batch_count": len(batches),
            "company_count": len(tickers),
            "document_count": len(plan.entries),
            "page_count": sum(entry.page_count for entry in plan.entries),
            "accepted_batch_count": 0,
        },
        "batch_acceptance_required": [
            "source/provenance review",
            "metadata and page-anchor review",
            "financial table/unit/sign sampling",
            "retrieval judgment coverage",
            "retrieval/citation regression",
            "rights state remains independent",
        ],
        "batches": batches,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload["summary"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
