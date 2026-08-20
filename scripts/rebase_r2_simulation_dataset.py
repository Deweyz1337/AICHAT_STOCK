from __future__ import annotations

import argparse
import copy
import hashlib
import json
from pathlib import Path


SUPPORTED_SCHEMA = "ai-knowledge-retrieval-benchmark-preview/v1"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Rebase only the corpus filter of a non-promotable R2 simulation "
            "dataset. Labels, version IDs, pages and source hashes remain unchanged."
        )
    )
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--expected-source-corpus", required=True)
    parser.add_argument("--target-corpus", required=True)
    args = parser.parse_args()

    source = args.input.resolve()
    output = args.output.resolve()
    if source == output:
        raise SystemExit("Input and output must be different files")

    payload = json.loads(source.read_text(encoding="utf-8"))
    if payload.get("schema") != SUPPORTED_SCHEMA:
        raise SystemExit(f"Unsupported schema: {payload.get('schema')!r}")
    if payload.get("acceptance_eligible") is not False:
        raise SystemExit("Dataset must remain acceptance_eligible=false")
    if payload.get("acceptance_promoted") is not False:
        raise SystemExit("Dataset must remain acceptance_promoted=false")

    rebased = copy.deepcopy(payload)
    judgments = rebased.get("judgments")
    if not isinstance(judgments, list) or not judgments:
        raise SystemExit("Dataset has no judgments")

    changed = 0
    for row in judgments:
        filters = row.get("filters")
        if not isinstance(filters, dict):
            raise SystemExit(f"Missing filters for query {row.get('query_id')!r}")
        current = filters.get("corpus_id")
        if current != args.expected_source_corpus:
            raise SystemExit(
                f"Unexpected corpus {current!r} for query {row.get('query_id')!r}"
            )
        filters["corpus_id"] = args.target_corpus
        changed += 1

    rebased["rebase_provenance"] = {
        "purpose": "isolated_local_simulation_only",
        "source_dataset": str(source),
        "source_dataset_sha256": _sha256(source),
        "source_corpus_id": args.expected_source_corpus,
        "target_corpus_id": args.target_corpus,
        "changed_filter_count": changed,
        "labels_changed": False,
        "promotion_eligible": False,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(rebased, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "output": str(output),
                "judgment_count": len(judgments),
                "changed_filter_count": changed,
                "target_corpus_id": args.target_corpus,
                "promotion_eligible": False,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
