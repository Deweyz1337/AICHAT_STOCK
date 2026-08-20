from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate a sealed R2 document-level holdout without retrieval.")
    parser.add_argument("--reservation", type=Path, required=True)
    parser.add_argument("--judgments", type=Path, required=True)
    parser.add_argument("--corpus-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def frontmatter(text: str) -> dict[str, str]:
    parts = text.split("---", 2)
    if len(parts) != 3:
        raise ValueError("missing YAML frontmatter")
    values: dict[str, str] = {}
    for line in parts[1].splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        values[key.strip()] = value.strip().strip('"')
    return values


def main() -> int:
    args = parse_args()
    reservation = json.loads(args.reservation.resolve().read_text(encoding="utf-8"))
    judgments = json.loads(args.judgments.resolve().read_text(encoding="utf-8"))
    failures: list[str] = []

    reserved = set(reservation["split_policy"]["reserved_tickers"])
    existing = set(reservation["split_policy"]["disjoint_from_existing_development"])
    consumed = set(reservation["split_policy"]["disjoint_from_consumed_holdout_v1"])
    if reserved & (existing | consumed):
        failures.append("reserved tickers overlap an existing split")
    if set(reservation["documents"]) != reserved:
        failures.append("reservation document keys do not equal reserved tickers")
    if set(judgments["documents"]) != reserved:
        failures.append("judgment document keys do not equal reserved tickers")
    if judgments.get("reservation_id") != reservation.get("reservation_id"):
        failures.append("reservation_id mismatch")
    if judgments.get("status") != "sealed_not_consumed":
        failures.append("judgment status is not sealed_not_consumed")

    seal = reservation["seal"]
    for key in ("retrieval_executed", "candidate_results_viewed"):
        if seal.get(key) is not False:
            failures.append(f"seal field {key} must remain false")
    embedding_executed = seal.get("embedding_executed")
    if embedding_executed not in (False, True):
        failures.append("seal field embedding_executed must be a boolean")
    if embedding_executed:
        embedding_index = seal.get("embedding_index") or {}
        if embedding_index.get("status") != "staged":
            failures.append("completed holdout embedding index is not staged")
        if embedding_index.get("expected_chunk_count") != embedding_index.get("embedded_chunk_count"):
            failures.append("completed holdout embedding count is incomplete")

    page_sets: dict[str, set[int]] = {}
    document_details = []
    for ticker in sorted(reserved):
        reserved_doc = reservation["documents"][ticker]
        labeled_doc = judgments["documents"][ticker]
        path = (args.corpus_root / reserved_doc["source_filename"]).resolve()
        raw = path.read_bytes()
        text = raw.decode("utf-8")
        digest = hashlib.sha256(raw).hexdigest()
        pages = [int(value) for value in re.findall(r"<!-- page:\s*(\d+)", text)]
        metadata = frontmatter(text)
        expected_pages = list(range(1, int(metadata["page_count"]) + 1))
        checks = {
            "sha256_match": reserved_doc["version_id"] == f"sha256:{digest}",
            "judgment_version_match": labeled_doc["version_id"] == reserved_doc["version_id"],
            "ticker_match": metadata.get("ticker") == ticker,
            "period_match": metadata.get("period_end") == reserved_doc["period_end"],
            "report_type_match": metadata.get("report_type") == reserved_doc["report_type"],
            "consolidation_match": metadata.get("consolidated", "").lower()
            == str(reserved_doc["consolidated"]).lower(),
            "page_count_match": len(pages) == labeled_doc["page_count"],
            "page_markers_contiguous": pages == expected_pages,
            "unicode_decode_clean": "\ufffd" not in text,
        }
        for name, passed in checks.items():
            if not passed:
                failures.append(f"{ticker}: {name}")
        page_sets[ticker] = set(pages)
        document_details.append({"ticker": ticker, "source": path.name, "checks": checks})

    query_ids: set[str] = set()
    for row in judgments["judgments"]:
        query_id = row["query_id"]
        ticker = row["ticker"]
        if query_id in query_ids:
            failures.append(f"duplicate query_id: {query_id}")
        query_ids.add(query_id)
        if ticker not in reserved:
            failures.append(f"{query_id}: ticker is not reserved")
            continue
        if not row["relevant_pages"]:
            failures.append(f"{query_id}: relevant_pages is empty")
        invalid_pages = set(row["relevant_pages"]) - page_sets[ticker]
        if invalid_pages:
            failures.append(f"{query_id}: invalid pages {sorted(invalid_pages)}")

    report = {
        "schema": "ai-knowledge-holdout-reservation-validation/v1",
        "reservation_id": reservation["reservation_id"],
        "document_count": len(reserved),
        "query_count": len(judgments["judgments"]),
        "retrieval_executed": False,
        "embedding_executed": embedding_executed,
        "failure_count": len(failures),
        "failures": failures,
        "documents": document_details,
    }
    args.output.resolve().parent.mkdir(parents=True, exist_ok=True)
    args.output.resolve().write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: report[key] for key in (
        "reservation_id", "document_count", "query_count", "failure_count"
    )}, ensure_ascii=False, indent=2))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
