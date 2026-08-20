#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "handoff" / "HANDOFF_ARTIFACT_MANIFEST.json"
ARTIFACT_ROOTS = (
    "data/ai_knowledge/vn100_markdown",
    "output/ai_knowledge_release",
    "output/ai_knowledge_eval",
    "output/ai_chat_eval",
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while block := handle.read(8 * 1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    files: list[dict[str, object]] = []
    groups: dict[str, dict[str, int]] = {}
    for relative_root in ARTIFACT_ROOTS:
        root = ROOT / relative_root
        if not root.is_dir():
            raise ValueError(f"missing handoff artifact root: {root}")
        group_count = 0
        group_bytes = 0
        for path in sorted(item for item in root.rglob("*") if item.is_file()):
            size = path.stat().st_size
            files.append(
                {
                    "path": path.relative_to(ROOT).as_posix(),
                    "size": size,
                    "sha256": _sha256(path),
                }
            )
            group_count += 1
            group_bytes += size
        groups[relative_root] = {
            "file_count": group_count,
            "bytes": group_bytes,
        }

    git_head = subprocess.check_output(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        text=True,
    ).strip()
    payload = {
        "schema": "ai-chat-development-handoff/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source_git_head": git_head,
        "source_branch": "codex/ai-chat-handoff",
        "artifact_groups": groups,
        "artifact_file_count": len(files),
        "artifact_bytes": sum(int(item["size"]) for item in files),
        "embedding": {
            "model_id": "BAAI/bge-m3",
            "revision": "5617a9f61b028005a4858fdac845db406aefb181",
            "dimension": 1024,
            "included_in_database_dump": True,
            "model_weights_included": False,
        },
        "corpus": {
            "markdown_count": sum(
                1
                for item in files
                if str(item["path"]).startswith(
                    "data/ai_knowledge/vn100_markdown/"
                )
                and str(item["path"]).endswith(".md")
            ),
            "expected_markdown_count": 293,
        },
        "release_status": {
            "r2_production_finalized": False,
            "deployment_executed": False,
            "production_database_modified": False,
            "sealed60x_revealed": True,
            "sealed60y_revealed": True,
            "next_fresh_holdout": "sealed60z",
        },
        "files": files,
    }
    if payload["corpus"]["markdown_count"] != 293:
        raise ValueError("handoff corpus must contain exactly 293 Markdown files")
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        "utf-8",
    )
    print(
        json.dumps(
            {
                "output": str(OUTPUT),
                "file_count": payload["artifact_file_count"],
                "bytes": payload["artifact_bytes"],
                "git_head": git_head,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
