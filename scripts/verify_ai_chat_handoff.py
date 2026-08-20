#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "handoff" / "HANDOFF_ARTIFACT_MANIFEST.json"
REQUIRED_SPECS = (
    "docs/AI_TOOLS/BIG_REFACTOR.md",
    "docs/AI_TOOLS/refactor/R2_R3_IMPLEMENTATION_PLAN.md",
    "docs/GRAPH_RAG/AI_CHAT_GRAPH_RAG_ARCHITECTURE_DECISIONS.md",
    "docs/AI_TOOLS/refactor/R2_SEALED60Y_RELEASE_REVIEW_20260726.md",
)
REQUIRED_CODE = (
    "backend/ai_chat",
    "backend/ai_knowledge",
    "backend/clawdata",
    "frontend/src/lib/api/aiChatV2.ts",
    "frontend/src/lib/hooks/useAiChatV2.ts",
    "frontend/src/pages/company/AiChatPanel.tsx",
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while block := handle.read(8 * 1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    failures: list[str] = []
    if not MANIFEST.is_file():
        raise ValueError(f"missing handoff manifest: {MANIFEST}")
    payload = json.loads(MANIFEST.read_text("utf-8"))

    for relative in (*REQUIRED_SPECS, *REQUIRED_CODE):
        if not (ROOT / relative).exists():
            failures.append(f"missing_required_path:{relative}")

    files = payload.get("files") or []
    for item in files:
        relative = str(item.get("path") or "")
        path = ROOT / relative
        if not path.is_file():
            failures.append(f"missing_artifact:{relative}")
            continue
        observed_size = path.stat().st_size
        expected_size = item.get("size")
        if expected_size is None or observed_size != int(expected_size):
            failures.append(f"size_mismatch:{relative}")
            continue
        if _sha256(path) != str(item.get("sha256") or ""):
            failures.append(f"checksum_mismatch:{relative}")

    markdown_count = len(
        list(
            (ROOT / "data/ai_knowledge/vn100_markdown").glob("*.md")
        )
    )
    if markdown_count != 293:
        failures.append(f"markdown_count:{markdown_count}")

    dump = (
        ROOT
        / "output/ai_knowledge_release"
        / "r2_typed_table_v2_20260726_rc2"
        / "knowledge_r2_typed_table_v2.dump"
    )
    if not dump.is_file():
        failures.append("missing_rc2_database_dump")

    result = {
        "schema": "ai-chat-development-handoff-verification/v1",
        "valid": not failures,
        "artifact_file_count": len(files),
        "markdown_count": markdown_count,
        "failure_count": len(failures),
        "failures": failures,
    }
    print(json.dumps(result, ensure_ascii=False))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
