"""Record and verify an R4 foundation postimage guard without rollback.

The utility reads the existing checkpoint manifest dynamically.  ``record``
creates one new report in the foundation output directory; ``verify`` is
read-only.  Protected file bytes are hashed in memory, never decoded or printed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys


ROOT = Path(__file__).resolve().parents[1]
FOUNDATION_REL = "output/r4_foundation_model_independent_20261011"
MANIFEST_REL = f"{FOUNDATION_REL}/checkpoint.json"
REPORT_REL = f"{FOUNDATION_REL}/postimage_report.json"
REPORT_SCHEMA = "r4-foundation-postimage-report/v2"
HASH_RE = re.compile(r"[0-9a-f]{64}")


class CheckpointError(ValueError):
    """A checkpoint path, manifest, or postimage is invalid."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise CheckpointError(message)


def _relative_parts(relative: str) -> tuple[str, ...]:
    _require(type(relative) is str and bool(relative), "checkpoint path must be a non-empty string")
    _require("\\" not in relative and ":" not in relative, "checkpoint paths must be normalized relative paths")
    path = PurePosixPath(relative)
    _require(not path.is_absolute() and path.as_posix() == relative
             and all(part not in {"", ".", ".."} for part in path.parts),
             "absolute and traversal paths are forbidden")
    return path.parts


def _is_reparse_point(info) -> bool:
    attributes = getattr(info, "st_file_attributes", 0)
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    return stat.S_ISLNK(info.st_mode) or bool(attributes & reparse_flag)


def safe_path(root: str | Path, relative: str, *, allow_missing: bool = False) -> Path:
    """Resolve one root-relative path after checking every existing component."""
    root_path = Path(root).absolute()
    _require(root_path.exists() and root_path.is_dir(),
             "repository root must be an existing non-symlink directory")
    # strict=False avoids an extra Windows directory-handle permission that can
    # be denied for freshly-created isolated test roots; existing components
    # are still checked below with lstat and reparse attributes.
    root_resolved = root_path.resolve(strict=False)
    _require(os.path.normcase(os.path.abspath(root_resolved))
             == os.path.normcase(os.path.abspath(root_path))
             and not _is_reparse_point(root_path.lstat()),
             "repository root must resolve to its absolute non-reparse directory")
    parts = _relative_parts(relative)
    candidate = root_path.joinpath(*parts)
    root_abs = os.path.abspath(root_path)
    candidate_abs = os.path.abspath(candidate)
    try:
        contained = os.path.commonpath((root_abs, candidate_abs)) == root_abs
    except ValueError:
        contained = False
    _require(contained and candidate_abs != root_abs, "checkpoint path escapes repository root")
    candidate_resolved = candidate.resolve(strict=False)
    try:
        resolved_contained = os.path.commonpath((os.path.abspath(root_resolved),
                                                  os.path.abspath(candidate_resolved))) \
            == os.path.abspath(root_resolved)
    except ValueError:
        resolved_contained = False
    _require(resolved_contained and os.path.abspath(candidate_resolved) != os.path.abspath(root_resolved),
             "resolved checkpoint path escapes repository root")

    current = root_path
    for index, part in enumerate(parts):
        current = current / part
        final = index == len(parts) - 1
        try:
            info = current.lstat()
        except FileNotFoundError:
            _require(allow_missing and final, f"checkpoint path is missing: {relative}")
            return current
        _require(not _is_reparse_point(info), f"symlink or reparse path is forbidden: {relative}")
        if not final:
            _require(stat.S_ISDIR(info.st_mode), f"checkpoint parent is not a directory: {relative}")
        else:
            _require(stat.S_ISREG(info.st_mode), f"checkpoint target is not a regular file: {relative}")
    return current


def _sha256_path(root: Path, relative: str) -> str | None:
    path = safe_path(root, relative, allow_missing=True)
    if not path.exists():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _strict_json_bytes(data: bytes, label: str) -> dict:
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise CheckpointError(f"{label} contains a duplicate JSON key")
            result[key] = value
        return result

    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=pairs)
    except CheckpointError:
        raise
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise CheckpointError(f"{label} is not valid UTF-8 JSON") from exc
    _require(type(value) is dict, f"{label} must be a JSON object")
    return value


def _read_json(root: Path, relative: str) -> tuple[dict, bytes]:
    path = safe_path(root, relative)
    data = path.read_bytes()
    return _strict_json_bytes(data, relative), data


def _manifest(root: Path, manifest_relative: str):
    manifest, data = _read_json(root, manifest_relative)
    _require(manifest.get("schema_version") == "r4-foundation-checkpoint/v1",
             "checkpoint manifest schema is unsupported")
    _require(type(manifest.get("files")) is list, "checkpoint manifest.files must be an array")
    _require(type(manifest.get("ownership")) is dict, "checkpoint manifest.ownership must be an object")
    _require(type(manifest.get("protected_before")) is dict,
             "checkpoint manifest.protected_before must be an object")
    stated_root = manifest.get("root")
    _require(type(stated_root) is str and os.path.normcase(os.path.abspath(stated_root))
             == os.path.normcase(os.path.abspath(root)), "checkpoint manifest root does not match")

    owned = []
    for owner, paths in manifest["ownership"].items():
        _require(type(owner) is str and type(paths) is list, "checkpoint ownership entry is invalid")
        for path in paths:
            _relative_parts(path)
            owned.append(path)
    _require(len(owned) == len(set(owned)), "checkpoint ownership paths are duplicated")

    entries = {}
    for item in manifest["files"]:
        _require(type(item) is dict and set(item) == {"path", "before"}
                 and type(item.get("path")) is str,
                 "checkpoint file entry is invalid")
        path = item["path"]
        _relative_parts(path)
        before = item.get("before")
        _require(before is None or (type(before) is str and HASH_RE.fullmatch(before) is not None),
                 f"checkpoint preimage hash is invalid: {path}")
        _require(path not in entries, "checkpoint files contain duplicate paths")
        entries[path] = before
    _require(set(entries) == set(owned), "manifest files and ownership inventory differ")

    protected = {}
    for path, digest in manifest["protected_before"].items():
        _relative_parts(path)
        _require(type(digest) is str and HASH_RE.fullmatch(digest) is not None,
                 f"protected baseline hash is invalid: {path}")
        protected[path] = digest

    # Some paths can be both owned and listed in the original protected
    # inventory.  Exclude an overlap from the effective protected set only
    # when both inventories attest the same preimage; otherwise the manifest
    # is ambiguous and cannot be used to record a checkpoint.
    authorized_owned_overlap = {}
    for path in sorted(set(entries) & set(protected)):
        owned_before = entries[path]
        protected_before = protected[path]
        _require(owned_before is not None and owned_before == protected_before,
                 f"owned/protected overlap preimage differs: {path}")
        owners = sorted(owner for owner, paths in manifest["ownership"].items() if path in paths)
        authorized_owned_overlap[path] = {
            "owners": owners,
            "owned_before": owned_before,
            "protected_before": protected_before,
        }
    effective_protected = {path: digest for path, digest in protected.items()
                           if path not in authorized_owned_overlap}
    return manifest, data, entries, effective_protected, authorized_owned_overlap


def _protected_status(root: Path, protected: dict[str, str], recorded_hashes=None) -> tuple[dict, dict]:
    current_hashes = {}
    statuses = {}
    for path, baseline in sorted(protected.items()):
        current = _sha256_path(root, path)
        current_hashes[path] = current
        baseline_status = "MATCH" if current == baseline else ("MISSING" if current is None else "CHANGED")
        if recorded_hashes is None:
            statuses[path] = {"baseline": baseline_status}
            continue
        recorded = recorded_hashes.get(path)
        record_status = "MATCH" if current == recorded else ("MISSING" if current is None else "CHANGED")
        statuses[path] = {"baseline": baseline_status, "postimage": record_status}
    return current_hashes, statuses


def _inventory_counts(manifest: dict, entries: dict[str, str | None],
                      effective_protected: dict[str, str], authorized_overlap: dict) -> dict:
    return {
        "owned_paths": len(entries),
        "protected_before_paths": len(manifest["protected_before"]),
        "effective_protected_paths": len(effective_protected),
        "authorized_owned_overlap_paths": len(authorized_overlap),
    }


def record(root: str | Path, manifest_relative: str = MANIFEST_REL,
           report_relative: str = REPORT_REL) -> dict:
    """Write one new postimage report; never overwrite a prior report."""
    root_path = Path(root).absolute()
    manifest_relative = manifest_relative.replace("\\", "/")
    report_relative = report_relative.replace("\\", "/")
    _require(report_relative.startswith("output/"), "postimage report must stay under output/")
    manifest, manifest_bytes, entries, effective_protected, authorized_overlap = _manifest(
        root_path, manifest_relative)
    _require(report_relative not in entries and report_relative != manifest_relative,
             "report path overlaps a checkpoint-owned or manifest path")
    report_path = safe_path(root_path, report_relative, allow_missing=True)
    _require(not report_path.exists(), "postimage report already exists; refusing overwrite")

    owned_postimages = {}
    for relative, before in sorted(entries.items()):
        current = _sha256_path(root_path, relative)
        _require(current is not None, f"owned postimage is missing: {relative}")
        owned_postimages[relative] = {"before": before, "postimage": current}

    protected_hashes, protected_status = _protected_status(root_path, effective_protected)
    clean_protected = all(item["baseline"] == "MATCH" for item in protected_status.values())
    report = {
        "schema_version": REPORT_SCHEMA,
        "root": os.path.abspath(root_path),
        "manifest_path": manifest_relative,
        "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
        "ownership": manifest["ownership"],
        "inventory_counts": _inventory_counts(manifest, entries, effective_protected, authorized_overlap),
        "owned_postimages": owned_postimages,
        "authorized_owned_overlap": authorized_overlap,
        "protected_postimages": protected_hashes,
        "protected_diff_at_record": protected_status,
        "guard_status_at_record": "CLEAN" if clean_protected else "PROTECTED_DIFF",
    }
    report_bytes = (json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    # Exclusive creation ensures a pre-existing path or symlink cannot be replaced.
    with report_path.open("xb") as target:
        target.write(report_bytes)
        target.flush()
        os.fsync(target.fileno())
    return report


def verify(root: str | Path, manifest_relative: str = MANIFEST_REL,
           report_relative: str = REPORT_REL) -> dict:
    """Verify postimages and protected hashes without writing any file."""
    root_path = Path(root).absolute()
    manifest_relative = manifest_relative.replace("\\", "/")
    report_relative = report_relative.replace("\\", "/")
    manifest, manifest_bytes, entries, effective_protected, authorized_overlap = _manifest(
        root_path, manifest_relative)
    report, _ = _read_json(root_path, report_relative)
    expected_keys = {
        "schema_version", "root", "manifest_path", "manifest_sha256", "ownership", "inventory_counts",
        "owned_postimages", "authorized_owned_overlap", "protected_postimages", "protected_diff_at_record",
        "guard_status_at_record",
    }
    _require(set(report) == expected_keys, "postimage report fields do not match schema")
    _require(report["schema_version"] == REPORT_SCHEMA, "postimage report schema is unsupported")
    _require(os.path.normcase(os.path.abspath(report["root"]))
             == os.path.normcase(os.path.abspath(root_path)), "postimage report root does not match")
    _require(report["manifest_path"] == manifest_relative, "postimage report references another manifest")
    current_manifest_hash = hashlib.sha256(manifest_bytes).hexdigest()
    _require(report["manifest_sha256"] == current_manifest_hash, "checkpoint manifest changed since record")
    _require(report["ownership"] == manifest["ownership"], "checkpoint ownership changed since record")
    _require(report["inventory_counts"] == _inventory_counts(
        manifest, entries, effective_protected, authorized_overlap),
        "checkpoint inventory counts differ from manifest")
    _require(report["authorized_owned_overlap"] == authorized_overlap,
             "authorized owned/protected overlap inventory differs from manifest")
    _require(type(report["owned_postimages"]) is dict and set(report["owned_postimages"]) == set(entries),
             "postimage ownership inventory differs from manifest")
    _require(type(report["protected_postimages"]) is dict
             and set(report["protected_postimages"]) == set(effective_protected),
             "effective protected postimage inventory differs from manifest")
    for relative, postimage in report["protected_postimages"].items():
        _require(type(postimage) is str and HASH_RE.fullmatch(postimage) is not None,
                 f"protected postimage hash is invalid: {relative}")

    owned_status = {}
    for relative, expected in sorted(report["owned_postimages"].items()):
        _require(type(expected) is dict and set(expected) == {"before", "postimage"},
                 f"postimage entry is invalid: {relative}")
        _require(expected["before"] == entries[relative],
                 f"postimage preimage differs from manifest: {relative}")
        postimage = expected["postimage"]
        _require(type(postimage) is str and HASH_RE.fullmatch(postimage) is not None,
                 f"postimage hash is invalid: {relative}")
        current = _sha256_path(root_path, relative)
        owned_status[relative] = "MATCH" if current == postimage else (
            "MISSING" if current is None else "CHANGED")

    protected_hashes, protected_status = _protected_status(
        root_path, effective_protected, report["protected_postimages"])
    owned_clean = all(status == "MATCH" for status in owned_status.values())
    protected_clean = all(item["baseline"] == "MATCH" and item["postimage"] == "MATCH"
                          for item in protected_status.values())
    return {
        "schema_version": REPORT_SCHEMA,
        "comparison_status": "CLEAN" if owned_clean and protected_clean else "MISMATCH",
        "owned_postimage_status": owned_status,
        "authorized_owned_overlap": authorized_overlap,
        "protected_status": protected_status,
        "protected_diff_from_baseline": sorted(
            path for path, status in protected_status.items() if status["baseline"] != "MATCH"),
        "protected_diff_since_record": sorted(
            path for path, status in protected_status.items() if status["postimage"] != "MATCH"),
        "secret_or_database_content_printed": False,
        "rollback_available": False,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("record", "verify"))
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--manifest", default=MANIFEST_REL)
    parser.add_argument("--report", default=REPORT_REL)
    args = parser.parse_args(argv)
    try:
        result = record(args.root, args.manifest, args.report) if args.mode == "record" else verify(
            args.root, args.manifest, args.report)
    except (CheckpointError, OSError) as exc:
        print(f"checkpoint {args.mode} failed: {exc}", file=sys.stderr)
        return 3
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
    status = result.get("comparison_status", result.get("guard_status_at_record"))
    return 0 if status in {"CLEAN", None} else 2


if __name__ == "__main__":
    raise SystemExit(main())
