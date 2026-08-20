from __future__ import annotations

import argparse
import json
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate fail-closed R2 retrieval review packets.")
    parser.add_argument("--review-dir", required=True, type=Path)
    parser.add_argument("--audit-dir", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args()


def load(path: Path) -> dict:
    return json.loads(path.resolve().read_text(encoding="utf-8"))


def main() -> int:
    args = parse_args()
    plan = load(args.review_dir / "retrieval_judgment_review_plan.json")
    failures: list[str] = []
    development = set(plan["split_policy"]["development_tickers"])
    holdout = set(plan["split_policy"]["holdout_tickers"])
    if development & holdout:
        failures.append("development_holdout_ticker_overlap")

    documents = {}
    for path in sorted(args.audit_dir.resolve().glob("batch-*_audit.json")):
        payload = load(path)
        for row in payload.get("documents", []):
            documents[row["document_version_id"]] = row

    rows = []
    packet_paths = sorted(args.review_dir.resolve().glob("batch-*_retrieval_judgment_review.json"))
    for path in packet_paths:
        packet = load(path)
        if packet.get("acceptance_promoted") is not False:
            failures.append(f"acceptance_promoted:{path.name}")
        if packet.get("status") != "independent_review_required":
            failures.append(f"invalid_packet_status:{path.name}")
        for row in packet.get("judgments", []):
            rows.append(row)
            ticker = row["filters"]["ticker"]
            expected_split = "holdout" if ticker in holdout else "development" if ticker in development else None
            if row.get("benchmark_split") != expected_split:
                failures.append(f"split_mismatch:{row['query_id']}")
            if row.get("review", {}).get("decision") != "pending":
                failures.append(f"review_not_pending:{row['query_id']}")
            if row.get("adjudication", {}).get("status") != "pending":
                failures.append(f"adjudication_not_pending:{row['query_id']}")
            document = documents.get(row["relevant_document_version_id"])
            if document is None:
                failures.append(f"unknown_document_version:{row['query_id']}")
                continue
            if any(page < 1 or page > document["page_count"] for page in row["relevant_pages"]):
                failures.append(f"page_out_of_range:{row['query_id']}")
            if row["source_pdf_sha256"] != document["source_check"]["pdf_sha256"]:
                failures.append(f"source_hash_mismatch:{row['query_id']}")
            if row["filters"]["ticker"] != document["ticker"]:
                failures.append(f"ticker_mismatch:{row['query_id']}")

    query_ids = [row["query_id"] for row in rows]
    if len(query_ids) != len(set(query_ids)):
        failures.append("duplicate_query_id")
    expected = plan["summary"]
    if len(packet_paths) != expected["batch_count"]:
        failures.append("batch_count_mismatch")
    if len(rows) != expected["candidate_count"]:
        failures.append("candidate_count_mismatch")
    if len(documents) != 293:
        failures.append("audit_document_count_mismatch")

    result = {
        "schema": "ai-knowledge-retrieval-judgment-review-validation/v1",
        "corpus_id": plan["corpus_id"],
        "summary": {
            "packet_count": len(packet_paths),
            "candidate_count": len(rows),
            "audit_document_count": len(documents),
            "development_ticker_count": len(development),
            "holdout_ticker_count": len(holdout),
            "failure_count": len(failures),
            "artifact_gate_passed": not failures,
            "acceptance_promoted": False,
        },
        "failures": failures,
    }
    args.output.resolve().parent.mkdir(parents=True, exist_ok=True)
    args.output.resolve().write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result["summary"], ensure_ascii=False))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
