from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from pypdf import PdfReader


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build a fail-closed local reconciliation ledger for missing R2 PDFs.")
    parser.add_argument("--audit-dir", required=True, type=Path)
    parser.add_argument("--pdf-inventory", required=True, type=Path)
    parser.add_argument("--manual-decisions", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args()


def load_json(path: Path) -> dict:
    return json.loads(path.resolve().read_text(encoding="utf-8"))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def normalized_tokens(value: str) -> set[str]:
    return {token for token in re.sub(r"[^A-Z0-9]+", " ", value.upper()).split() if token}


def scope_signal(path: Path) -> str:
    tokens = normalized_tokens(path.stem)
    if tokens & {"HN", "HOPNHAT", "CONSOLIDATED"}:
        return "consolidated"
    if tokens & {"RIENG", "SINGLE", "SEPARATE"}:
        return "separate"
    return "unknown"


def period_signal(path: Path, document: dict) -> bool:
    name = path.stem.upper()
    year = document["period_end"][:4]
    if document["report_type"] == "quarterly_financial_statement":
        return year in name and bool(re.search(r"(?:^|[_\- ])Q0?1(?:[_\- ]|$)", name))
    return year in name


def main() -> int:
    args = parse_args()
    audit_dir = args.audit_dir.resolve()
    aggregate = load_json(audit_dir / "all_batches_audit_summary.json")
    manual_payload = load_json(args.manual_decisions)
    manual = {
        (row["output_file"], row["candidate_source_pdf_sha256"]): row
        for row in manual_payload.get("decisions", [])
    }

    missing: list[tuple[str, dict]] = []
    for audit_path in sorted(audit_dir.glob("batch-*_audit.json")):
        audit = load_json(audit_path)
        for document in audit.get("documents", []):
            if document.get("source_check", {}).get("status") == "source_missing":
                missing.append((audit["batch_id"], document))

    inventory = []
    for raw in args.pdf_inventory.resolve().read_text(encoding="utf-8-sig").splitlines():
        path = Path(raw.strip())
        if path.is_file():
            inventory.append(path)

    by_ticker: dict[str, list[Path]] = defaultdict(list)
    tickers = {document["ticker"] for _, document in missing}
    for path in inventory:
        tokens = normalized_tokens(path.stem)
        for ticker in tickers & tokens:
            by_ticker[ticker].append(path)

    page_cache: dict[Path, int | None] = {}
    hash_cache: dict[Path, str] = {}
    documents = []
    classification_counts: defaultdict[str, int] = defaultdict(int)
    for batch_id, document in missing:
        candidates_by_hash: dict[str, dict] = {}
        for path in by_ticker.get(document["ticker"], []):
            try:
                source_hash = hash_cache.setdefault(path, sha256_file(path))
            except OSError:
                continue
            if source_hash in candidates_by_hash:
                candidates_by_hash[source_hash]["duplicate_paths"].append(str(path))
                continue
            if path not in page_cache:
                try:
                    page_cache[path] = len(PdfReader(str(path)).pages)
                except Exception:
                    page_cache[path] = None
            pages = page_cache[path]
            period_matches = period_signal(path, document)
            page_matches = pages == document["page_count"]
            expected_scope = "consolidated" if document["consolidated"] else "separate"
            observed_scope = scope_signal(path)
            if not period_matches:
                classification = "rejected_period_mismatch"
            elif not page_matches:
                classification = "rejected_page_count_mismatch"
            elif observed_scope != "unknown" and observed_scope != expected_scope:
                classification = "rejected_scope_mismatch"
            elif observed_scope == "unknown":
                classification = "manual_visual_scope_review_required"
            else:
                classification = "manual_identity_and_content_review_required"
            decision = manual.get((document["output_file"], source_hash))
            if decision:
                classification = decision["decision"]
            candidates_by_hash[source_hash] = {
                "source_pdf_sha256": source_hash,
                "selected_path": str(path),
                "duplicate_paths": [],
                "pdf_page_count": pages,
                "markdown_page_count": document["page_count"],
                "period_name_match": period_matches,
                "page_count_match": page_matches,
                "expected_scope": expected_scope,
                "filename_scope_signal": observed_scope,
                "classification": classification,
                "manual_decision": decision,
            }
        candidates = sorted(
            candidates_by_hash.values(),
            key=lambda row: (
                not row["period_name_match"],
                not row["page_count_match"],
                row["classification"],
                row["selected_path"],
            ),
        )
        for candidate in candidates:
            classification_counts[candidate["classification"]] += 1
        viable = [
            candidate
            for candidate in candidates
            if candidate["classification"]
            in {"manual_visual_scope_review_required", "manual_identity_and_content_review_required"}
        ]
        documents.append(
            {
                "batch_id": batch_id,
                "output_file": document["output_file"],
                "document_version_id": document["document_version_id"],
                "ticker": document["ticker"],
                "period_end": document["period_end"],
                "declared_source_file": document["source_check"]["declared_source_file"],
                "status": "candidate_review_required" if viable else "source_acquisition_required",
                "candidate_count": len(candidates),
                "viable_candidate_count": len(viable),
                "candidates": candidates,
            }
        )

    report = {
        "schema": "ai-knowledge-missing-source-reconciliation/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "corpus_id": aggregate["corpus_id"],
        "corpus_fingerprint": aggregate["corpus_fingerprint"],
        "summary": {
            "missing_document_count": len(documents),
            "documents_with_viable_local_candidate": sum(row["viable_candidate_count"] > 0 for row in documents),
            "source_acquisition_required_count": sum(row["status"] == "source_acquisition_required" for row in documents),
            "manual_decision_count": len(manual),
            "candidate_classification_counts": dict(sorted(classification_counts.items())),
            "source_acceptance_promoted_count": 0,
        },
        "safety": {
            "filename_only_acceptance_forbidden": True,
            "page_count_only_acceptance_forbidden": True,
            "scope_match_required": True,
            "source_files_modified": False,
        },
        "documents": documents,
    }
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
