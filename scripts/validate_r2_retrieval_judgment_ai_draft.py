from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path


PAGE_MARKER_RE = re.compile(r"<!-- page:\s*(\d+);[^>]+-->")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate deterministic R2 judgment AI drafts.")
    parser.add_argument("--draft-dir", required=True, type=Path)
    parser.add_argument("--review-dir", required=True, type=Path)
    parser.add_argument("--corpus-root", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args()


def load(path: Path) -> dict:
    return json.loads(path.resolve().read_text(encoding="utf-8"))


def split_pages(text: str) -> dict[int, str]:
    markers = list(PAGE_MARKER_RE.finditer(text))
    return {
        int(marker.group(1)): text[marker.start() : markers[index + 1].start() if index + 1 < len(markers) else len(text)]
        for index, marker in enumerate(markers)
    }


def main() -> int:
    args = parse_args()
    failures: list[str] = []
    originals = {}
    for path in sorted(args.review_dir.resolve().glob("batch-*_retrieval_judgment_review.json")):
        for row in load(path).get("judgments", []):
            originals[row["query_id"]] = row

    manifest_by_version = {}
    for raw in (args.corpus_root.resolve() / "manifest" / "corpus_manifest.jsonl").read_text(encoding="utf-8").splitlines():
        if raw.strip():
            row = json.loads(raw)
            manifest_by_version[row["document_version_id"]] = row["output_file"]
    page_cache = {}
    rows = []
    decisions: Counter[str] = Counter()
    proposed_queries = set()

    packet_paths = sorted(args.draft_dir.resolve().glob("batch-*_retrieval_judgment_review.json"))
    for path in packet_paths:
        packet = load(path)
        if packet.get("acceptance_promoted") is not False:
            failures.append(f"acceptance_promoted:{path.name}")
        for row in packet.get("judgments", []):
            rows.append(row)
            query_id = row["query_id"]
            original = originals.get(query_id)
            if original is None:
                failures.append(f"unknown_query:{query_id}")
                continue
            for field in ("benchmark_split", "relevant_document_version_id", "relevant_pages", "source_pdf_sha256"):
                if row.get(field) != original.get(field):
                    failures.append(f"immutable_review_field_changed:{query_id}:{field}")
            if row.get("review") != original.get("review") or row.get("adjudication") != original.get("adjudication"):
                failures.append(f"human_review_field_changed:{query_id}")
            draft = row.get("ai_draft") or {}
            decision = draft.get("proposed_decision")
            decisions[decision] += 1
            proposed_query = draft.get("proposed_query")
            if decision == "propose_rewrite" and not proposed_query:
                failures.append(f"rewrite_without_query:{query_id}")
            if decision == "propose_reject" and proposed_query is not None:
                failures.append(f"reject_with_query:{query_id}")
            if decision not in {"propose_rewrite", "propose_reject"}:
                failures.append(f"invalid_draft_decision:{query_id}")
            if proposed_query:
                key = " ".join(proposed_query.casefold().split())
                if key in proposed_queries:
                    failures.append(f"duplicate_proposed_query:{query_id}")
                proposed_queries.add(key)

            version_id = row["relevant_document_version_id"]
            output_file = manifest_by_version.get(version_id)
            if output_file != row.get("source_output_file"):
                failures.append(f"manifest_source_mismatch:{query_id}")
                continue
            source = args.corpus_root.resolve() / output_file
            pages = page_cache.setdefault(output_file, split_pages(source.read_text(encoding="utf-8")))
            page = pages.get(row["relevant_pages"][0])
            if page is None:
                failures.append(f"source_page_missing:{query_id}")
            elif hashlib.sha256(page.encode("utf-8")).hexdigest() != draft.get("page_content_sha256"):
                failures.append(f"page_hash_mismatch:{query_id}")

    if len(rows) != len(originals):
        failures.append("candidate_count_mismatch")
    if len({row["query_id"] for row in rows}) != len(rows):
        failures.append("duplicate_query_id")
    summary_payload = load(args.draft_dir / "ai_draft_summary.json")
    expected_summary = summary_payload["summary"]
    if expected_summary["candidate_count"] != len(rows):
        failures.append("summary_candidate_count_mismatch")
    if expected_summary["proposed_rewrite_count"] != decisions["propose_rewrite"]:
        failures.append("summary_rewrite_count_mismatch")
    if expected_summary["proposed_reject_count"] != decisions["propose_reject"]:
        failures.append("summary_reject_count_mismatch")

    result = {
        "schema": "ai-knowledge-retrieval-judgment-ai-draft-validation/v1",
        "summary": {
            "packet_count": len(packet_paths),
            "candidate_count": len(rows),
            "proposed_rewrite_count": decisions["propose_rewrite"],
            "proposed_reject_count": decisions["propose_reject"],
            "unique_proposed_query_count": len(proposed_queries),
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
