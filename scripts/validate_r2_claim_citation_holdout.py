from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate sealed claim/citation holdout without retrieval.")
    parser.add_argument("--reservation", type=Path, required=True)
    parser.add_argument("--judgments", type=Path, required=True)
    parser.add_argument("--fixtures", type=Path, required=True)
    parser.add_argument("--corpus-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def sha256(path: Path) -> str:
    return hashlib.sha256(path.resolve().read_bytes()).hexdigest()


def main() -> int:
    args = parse_args()
    reservation = json.loads(args.reservation.resolve().read_text(encoding="utf-8"))
    judgments = json.loads(args.judgments.resolve().read_text(encoding="utf-8"))
    fixtures = json.loads(args.fixtures.resolve().read_text(encoding="utf-8"))
    failures = []
    seal = reservation["seal"]
    if seal["status"] != "sealed_not_consumed" or judgments["status"] != "sealed_not_consumed":
        failures.append("holdout is not sealed_not_consumed")
    for key in ("retrieval_executed", "results_viewed"):
        if seal.get(key) is not False:
            failures.append(f"pre-open seal field {key} must remain false")
    embedding_executed = seal.get("embedding_executed")
    if embedding_executed not in (False, True):
        failures.append("embedding_executed must be a boolean")
    if embedding_executed:
        embedding_index = seal.get("embedding_index") or {}
        if embedding_index.get("status") != "staged":
            failures.append("completed embedding index is not staged")
        if embedding_index.get("expected_chunk_count") != embedding_index.get("embedded_chunk_count"):
            failures.append("completed embedding index count mismatch")
    if judgments["reservation_id"] != reservation["reservation_id"]:
        failures.append("reservation_id mismatch")
    reserved = set(reservation["split_policy"]["reserved_tickers"])
    prior = set()
    for key, values in reservation["split_policy"].items():
        if key.startswith("disjoint_from_"):
            prior.update(values)
    if reserved & prior:
        failures.append("reserved tickers overlap prior datasets")
    if reserved != set(reservation["documents"]) or reserved != set(judgments["documents"]):
        failures.append("document keys differ from reserved tickers")

    page_text: dict[str, dict[int, str]] = {}
    fixture_by_name = {row["output_file"]: row for row in fixtures["fixtures"]}
    document_results = []
    for ticker in sorted(reserved):
        document = reservation["documents"][ticker]
        path = (args.corpus_root / document["source_filename"]).resolve()
        text = path.read_text(encoding="utf-8")
        pages = {
            int(match.group(1)): match.group(2)
            for match in re.finditer(
                r"(?ms)<!-- page:\s*(\d+)[^>]*-->\s*(.*?)(?=<!-- page:|\Z)", text
            )
        }
        page_text[ticker] = pages
        fixture = fixture_by_name.get(document["source_filename"], {})
        pdf_path = Path(fixture.get("source_pdf", ""))
        checks = {
            "markdown_sha256": document["version_id"] == f"sha256:{sha256(path)}"
            and fixture.get("markdown_sha256") == sha256(path),
            "page_count": len(pages) == document["page_count"] == judgments["documents"][ticker]["page_count"],
            "page_markers_contiguous": sorted(pages) == list(range(1, document["page_count"] + 1)),
            "utf8_clean": "\ufffd" not in text,
            "fixture_accepted": fixture.get("acceptance_status") == "accepted"
            and fixture.get("source_verification") == "verified",
            "source_pdf_exists": pdf_path.is_file(),
            "source_pdf_sha256": pdf_path.is_file() and sha256(pdf_path) == fixture.get("source_pdf_sha256"),
        }
        for name, passed in checks.items():
            if not passed:
                failures.append(f"{ticker}: {name}")
        document_results.append({"ticker": ticker, "checks": checks})

    case_ids = set()
    case_results = []
    for case in judgments["cases"]:
        case_id = case["case_id"]
        ticker = case["ticker"]
        if case_id in case_ids:
            failures.append(f"duplicate case_id: {case_id}")
        case_ids.add(case_id)
        if ticker not in reserved:
            failures.append(f"{case_id}: ticker not reserved")
            continue
        claim = case["claim_text"]
        pages = page_text[ticker]
        matching_pages = [page for page, content in pages.items() if claim in content]
        expected_pages = case["expected_pages"]
        if case["expected_status"] == "verified":
            passed = bool(expected_pages) and set(expected_pages) <= set(matching_pages)
        elif case["expected_status"] == "not_found":
            passed = not expected_pages and not matching_pages
        else:
            passed = False
        if not passed:
            failures.append(f"{case_id}: claim/page expectation mismatch")
        case_results.append({
            "case_id": case_id,
            "expected_status": case["expected_status"],
            "matching_pages": matching_pages,
            "passed": passed,
        })

    report = {
        "schema": "ai-knowledge-claim-citation-holdout-validation/v1",
        "reservation_id": reservation["reservation_id"],
        "document_count": len(reserved),
        "case_count": len(judgments["cases"]),
        "failure_count": len(failures),
        "failures": failures,
        "documents": document_results,
        "cases": case_results,
    }
    args.output.resolve().parent.mkdir(parents=True, exist_ok=True)
    args.output.resolve().write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "reservation_id": report["reservation_id"],
        "document_count": report["document_count"],
        "case_count": report["case_count"],
        "failure_count": report["failure_count"],
    }, ensure_ascii=False, indent=2))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
