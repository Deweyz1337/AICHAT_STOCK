from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from scripts.event_title_i18n.common import read_jsonl, utc_now_iso, write_json, write_jsonl


def split_batches(source_path: Path, batch_dir: Path, translation_dir: Path, batch_size: int) -> dict[str, Any]:
    if batch_size < 1:
        raise ValueError("batch_size must be greater than zero")
    rows = read_jsonl(source_path)
    batch_dir.mkdir(parents=True, exist_ok=True)
    translation_dir.mkdir(parents=True, exist_ok=True)
    batches: list[dict[str, Any]] = []
    for index in range(0, len(rows), batch_size):
        batch_number = len(batches) + 1
        batch_id = f"batch_{batch_number:04d}"
        batch_rows = rows[index:index + batch_size]
        batch_path = batch_dir / f"{batch_id}.jsonl"
        expected_output_path = translation_dir / f"{batch_id}.translated.jsonl"
        write_jsonl(batch_path, batch_rows)
        batches.append(
            {
                "batch_id": batch_id,
                "input_path": str(batch_path),
                "expected_output_path": str(expected_output_path),
                "row_count": len(batch_rows),
                "translation_ids": [row["translation_id"] for row in batch_rows],
            }
        )
    return {
        "generated_at": utc_now_iso(),
        "source_path": str(source_path),
        "batch_size": batch_size,
        "batch_count": len(batches),
        "source_count": len(rows),
        "batches": batches,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Split event title export into JSONL translation batches.")
    parser.add_argument("--source", default="output/event_title_i18n/source/event_titles.jsonl")
    parser.add_argument("--batch-dir", default="output/event_title_i18n/batches")
    parser.add_argument("--translation-dir", default="output/event_title_i18n/translations")
    parser.add_argument("--batch-size", type=int, default=80)
    parser.add_argument("--manifest", default="output/event_title_i18n/batch_manifest.json")
    args = parser.parse_args()

    manifest = split_batches(
        source_path=Path(args.source),
        batch_dir=Path(args.batch_dir),
        translation_dir=Path(args.translation_dir),
        batch_size=args.batch_size,
    )
    write_json(Path(args.manifest), manifest)
    print(f"created {manifest['batch_count']} batches for {manifest['source_count']} event titles")
    print(f"manifest: {args.manifest}")


if __name__ == "__main__":
    main()
