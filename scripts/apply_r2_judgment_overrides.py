from __future__ import annotations

import argparse
import hashlib
import json
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Apply traceable owner-approved page overrides to a simulation benchmark preview."
    )
    parser.add_argument("--dataset", required=True, type=Path)
    parser.add_argument("--overrides", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args()


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    args = parse_args()
    dataset = json.loads(args.dataset.resolve().read_text(encoding="utf-8"))
    overrides = json.loads(args.overrides.resolve().read_text(encoding="utf-8"))
    if dataset.get("schema") != "ai-knowledge-retrieval-benchmark-preview/v1":
        raise RuntimeError("Only simulation benchmark preview/v1 is supported")
    if overrides.get("schema") != "ai-knowledge-retrieval-judgment-overrides/v1":
        raise RuntimeError("Unsupported override schema")
    if dataset.get("acceptance_eligible") is not False or dataset.get("acceptance_promoted") is not False:
        raise RuntimeError("Dataset must remain simulation-only and non-promotable")

    output = deepcopy(dataset)
    rows = {row["query_id"]: row for row in output["judgments"]}
    audit_log = []
    configured_overrides = [
        *overrides.get("overrides", []),
        *overrides.get("statement_scope_overrides", []),
    ]
    for override in configured_overrides:
        query_id = override["query_id"]
        if query_id not in rows:
            raise RuntimeError(f"Unknown query_id: {query_id}")
        row = rows[query_id]
        if row["relevant_document_version_id"] != override["expected_document_version_id"]:
            raise RuntimeError(f"Document version mismatch: {query_id}")
        if row["relevant_pages"] != override["expected_old_relevant_pages"]:
            raise RuntimeError(f"Old page judgment mismatch: {query_id}")
        row["relevant_pages"] = override["relevant_pages"]
        row["resolution"] = "owner_authorized_manual_source_audit"
        row["review_provenance"] = "simulation_only_owner_authorized_not_human_acceptance"
        audit_log.append(
            {
                "query_id": query_id,
                "old_relevant_pages": override["expected_old_relevant_pages"],
                "new_relevant_pages": override["relevant_pages"],
                "source_output_file": override["source_output_file"],
                "evidence": override["evidence"],
            }
        )

    output["status"] = "simulation_preview_with_owner_authorized_page_corrections"
    output["acceptance_eligible"] = False
    output["acceptance_promoted"] = False
    output["manual_override_provenance"] = {
        "applied_at": datetime.now(timezone.utc).isoformat(),
        "base_dataset_sha256": digest(args.dataset.resolve()),
        "override_contract_sha256": digest(args.overrides.resolve()),
        "override_count": len(audit_log),
        "audit_log": audit_log,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "output": str(args.output.resolve()),
                "judgment_count": len(output["judgments"]),
                "override_count": len(audit_log),
                "acceptance_promoted": output["acceptance_promoted"],
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
