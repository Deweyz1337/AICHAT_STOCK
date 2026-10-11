"""Source-only checkpoint for the provider-independent R4 continuation.

--begin records preimages once; --record records postimages once; --verify
checks the rollback guard. --rollback refuses *any* changed owned file before
restoring anything. Runtime databases, secrets and previous batches are excluded.
"""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output/r4_surrounding_20261008"
OWNED = (
    "backend/ai_chat/application/research/live.py",
    "backend/ai_chat/application/research/preparation.py",
    "backend/ai_chat/domain/research_preparation.py",
    "backend/ai_chat/infrastructure/research_repository.py",
    "backend/ai_chat/infrastructure/research_preparation_repository.py",
    "backend/ai_chat/research_store/models.py",
    "backend/ai_chat/research_store/management/commands/research_worker.py",
    "backend/ai_chat/research_store/views.py",
    "backend/ai_chat/research_store/templates/research/local.html",
    "backend/ai_chat/research_store/migrations/0005_researchpreparation.py",
    "backend/ai_chat/tests_research_preparation.py",
    "backend/config/settings_research_live.py",
    "backend/config/settings_research_internal.py",
    "backend/config/settings_research_sources.py",
    "backend/config/urls_research_local.py",
    "contracts/ai_chat/research/v1/research_evidence.schema.json",
    "scripts/check_r4_persistence.py",
    "scripts/check_r4_sources_ui.cjs",
    "scripts/check_r4_surrounding_checkpoint.py",
    "docs/AI_TOOLS/refactor/R4_CONTINUATION_20261008.md",
    "docs/AI_TOOLS/refactor/R4_MAINTAINER_GUIDE.md",
)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def safe(relative):
    assert relative in OWNED
    path = ROOT / relative
    assert path.resolve().is_relative_to(ROOT.resolve()) and not path.is_symlink()
    return path


def inventory():
    paths = set()
    for folder, suffixes in (("backend", {".py"}), ("frontend/src", {".ts", ".tsx"}),
                             ("contracts", {".json"}), ("docs", {".md"}),
                             ("scripts", {".py", ".cjs", ".ps1"})):
        paths.update(p for p in (ROOT / folder).rglob("*")
                     if p.is_file() and p.suffix in suffixes and not p.is_symlink()
                     and "node_modules" not in p.parts)
    return {p.relative_to(ROOT).as_posix(): sha(p.read_bytes()) for p in sorted(paths)}


# Accept readable positional modes without fighting argparse's option parsing.
import sys
if len(sys.argv) == 2 and sys.argv[1].startswith("--"):
    sys.argv[1] = sys.argv[1][2:]
parser = argparse.ArgumentParser()
parser.add_argument("mode", choices=["begin", "record", "verify", "rollback"])
args = parser.parse_args()
OUT.mkdir(parents=True, exist_ok=True)
manifest_path = OUT / "checkpoint.json"
if args.mode == "begin":
    assert not manifest_path.exists(), "Checkpoint already exists; never overwrite it"
    (OUT / ".gitignore").write_text("checkpoint_before/\ncheckpoint_after/\nlocal/\npg-test-*/\n", encoding="utf-8")
    entries = []
    for relative in OWNED:
        path = safe(relative)
        data = path.read_bytes() if path.exists() else None
        entries.append({"path": relative, "before": sha(data) if data is not None else None})
        if data is not None:
            backup = OUT / "checkpoint_before" / relative
            backup.parent.mkdir(parents=True, exist_ok=True)
            backup.write_bytes(data)
    manifest_path.write_text(json.dumps({"files": entries, "protected_before": inventory()}, indent=2), encoding="utf-8")
    print("Created source checkpoint; no databases or credentials copied.")
else:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if args.mode == "record":
        assert all("after" not in item for item in manifest["files"]), "Postimages already recorded"
        for entry in manifest["files"]:
            path = safe(entry["path"])
            assert path.is_file(), f"Missing owned result: {entry['path']}"
            data = path.read_bytes()
            entry["after"] = sha(data)
            backup = OUT / "checkpoint_after" / entry["path"]
            backup.parent.mkdir(parents=True, exist_ok=True)
            backup.write_bytes(data)
        current = inventory()
        manifest["unowned_changes"] = [path for path, value in manifest["protected_before"].items()
                                      if path not in OWNED and current.get(path) != value]
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        print(json.dumps({"owned_files": len(OWNED), "unowned_changes": manifest["unowned_changes"]}))
    else:
        prepared = []
        for entry in manifest["files"]:
            path = safe(entry["path"])
            assert path.is_file() and sha(path.read_bytes()) == entry["after"], f"Rollback refused: {entry['path']} changed"
            backup = OUT / "checkpoint_before" / entry["path"]
            data = backup.read_bytes() if entry["before"] is not None else None
            assert data is None or sha(data) == entry["before"], "Checkpoint preimage damaged"
            prepared.append((path, data))
        if args.mode == "rollback":
            for path, data in prepared:
                if data is None:
                    path.unlink()  # Verified single owned file, never recursive.
                else:
                    path.write_bytes(data)
        print(f"{args.mode}: guarded {len(prepared)} source files; runtime state preserved.")
