#!/usr/bin/env python3
"""Deterministically validate an R2 Markdown financial-statement corpus.

This validator is intentionally independent from the Chat/R1 runtime. It checks
package integrity, Markdown mechanics, temporal/scope metadata, provenance page
markers, coverage registries and an optional pilot-fixture registry. It never
embeds, ingests or mutates the corpus.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable

import yaml


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FIXTURES = ROOT / "contracts" / "ai_knowledge" / "v1" / "vn100_pilot_fixtures.v1.json"

HASH_RE = re.compile(r"^[0-9a-f]{64}$")
VERSION_RE = re.compile(r"^sha256:([0-9a-f]{64})$")
FILENAME_RE = re.compile(
    r"^(?P<ticker>[A-Z0-9]+)__(?P<period_end>\d{4}-\d{2}-\d{2})__"
    r"(?P<scope>HN|SINGLE)__(?P<kind>ANNUAL_AUDITED|QUARTERLY)\.md$"
)
PAGE_RE = re.compile(r"<!-- page:\s*(\d+);\s*source:\s*[^>]+-->")
GENERATION_RE = re.compile(
    r"(?:\bwait(?:!|,|\s+let)|\blet me\b|\blet's\b|\bi will transcribe\b|"
    r"\bdid i type\b|\bmy draft\b|\blook closely\b|\bdouble check\b|"
    r"continue writing the file content|not main transcription|\bcorrection:)",
    re.IGNORECASE,
)
PLACEHOLDER_RE = re.compile(r"\bTODO\b|\{TICKER\}|\{company\}|https?://example\.com", re.IGNORECASE)
REQUIRED_METADATA = {
    "schema",
    "source_file",
    "job_id",
    "page_count",
    "language",
    "transcription",
    "company_name",
    "ticker",
    "report_title",
    "report_type",
    "consolidated",
    "period_label",
    "period_end",
}
REQUIRED_PACKAGE_FILES = {
    "corpus_manifest.jsonl",
    "checksums.sha256",
    "PACKAGE_README.txt",
    "quarantine.jsonl",
    "repair_evidence.jsonl",
    "missing_targets.jsonl",
    "exclusions.jsonl",
    "fixture_source_evidence.jsonl",
}


@dataclass(frozen=True)
class Issue:
    severity: str
    code: str
    location: str
    message: str


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_jsonl(path: Path, issues: list[Issue], *, required: bool = True) -> list[dict[str, Any]]:
    if not path.is_file():
        if required:
            issues.append(Issue("error", "missing_artifact", str(path), "required JSONL file is missing"))
        return []
    rows: list[dict[str, Any]] = []
    for line_number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not raw.strip():
            continue
        try:
            value = json.loads(raw)
        except json.JSONDecodeError as exc:
            issues.append(Issue("error", "invalid_jsonl", f"{path}:{line_number}", str(exc)))
            continue
        if not isinstance(value, dict):
            issues.append(Issue("error", "invalid_jsonl_row", f"{path}:{line_number}", "row must be an object"))
            continue
        rows.append(value)
    return rows


def parse_frontmatter(path: Path) -> tuple[dict[str, Any], list[str]]:
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("missing opening YAML delimiter")
    try:
        end = lines.index("---", 1)
    except ValueError as exc:
        raise ValueError("missing closing YAML delimiter") from exc
    value = yaml.safe_load("\n".join(lines[1:end]))
    if not isinstance(value, dict):
        raise ValueError("frontmatter must be a mapping")
    return value, lines


def resolve_inside(root: Path, relative: str) -> Path:
    if not relative or Path(relative).is_absolute():
        raise ValueError("path must be non-empty and relative to corpus root")
    candidate = (root / Path(relative.replace("\\", "/"))).resolve()
    candidate.relative_to(root.resolve())
    return candidate


def validate_markdown(path: Path, issues: list[Issue]) -> dict[str, Any] | None:
    try:
        metadata, lines = parse_frontmatter(path)
    except (UnicodeDecodeError, yaml.YAMLError, ValueError) as exc:
        issues.append(Issue("error", "invalid_markdown_header", str(path), str(exc)))
        return None

    missing = sorted(key for key in REQUIRED_METADATA if metadata.get(key) is None or metadata.get(key) == "")
    if missing:
        issues.append(Issue("error", "missing_metadata", str(path), f"missing fields: {missing}"))

    filename = FILENAME_RE.match(path.name)
    if not filename:
        issues.append(Issue("error", "invalid_filename", str(path), "filename does not match canonical grammar"))
    else:
        expected_type = (
            "annual_audited_financial_statement"
            if filename.group("kind") == "ANNUAL_AUDITED"
            else "quarterly_financial_statement"
        )
        expected_scope = filename.group("scope") == "HN"
        comparisons = {
            "ticker": filename.group("ticker"),
            "period_end": filename.group("period_end"),
            "report_type": expected_type,
            "consolidated": expected_scope,
        }
        for key, expected in comparisons.items():
            if metadata.get(key) != expected:
                issues.append(
                    Issue("error", "filename_metadata_mismatch", str(path), f"{key}={metadata.get(key)!r}; expected {expected!r}")
                )

    text = "\n".join(lines)
    if "\ufffd" in text:
        issues.append(Issue("error", "replacement_character", str(path), "contains Unicode replacement character"))
    if text.count("```") % 2:
        issues.append(Issue("error", "unbalanced_fence", str(path), "Markdown code fences are unbalanced"))

    for line_number, line in enumerate(lines, 1):
        if GENERATION_RE.search(line):
            issues.append(Issue("error", "generation_artifact", f"{path}:{line_number}", line[:240]))
        if PLACEHOLDER_RE.search(line):
            issues.append(Issue("error", "placeholder", f"{path}:{line_number}", line[:240]))

    page_numbers = [int(match.group(1)) for line in lines if (match := PAGE_RE.search(line))]
    page_count = metadata.get("page_count")
    if not isinstance(page_count, int) or page_count < 1:
        issues.append(Issue("error", "invalid_page_count", str(path), f"page_count={page_count!r}"))
    elif page_numbers != list(range(1, page_count + 1)):
        issues.append(
            Issue(
                "error",
                "page_sequence",
                str(path),
                f"declared 1..{page_count}, canonical markers={len(page_numbers)}; sequence differs",
            )
        )

    if not metadata.get("tax_code"):
        issues.append(Issue("warning", "missing_tax_code", str(path), "ticker-only R2 is allowed; Graph entity resolution is gated"))
    return metadata


def validate_checksums(corpus_root: Path, checksum_path: Path, issues: list[Issue]) -> dict[str, str]:
    checksums: dict[str, str] = {}
    if not checksum_path.is_file():
        issues.append(Issue("error", "missing_artifact", str(checksum_path), "checksum file is missing"))
        return checksums
    for line_number, raw in enumerate(checksum_path.read_text(encoding="utf-8").splitlines(), 1):
        if not raw.strip():
            continue
        parts = raw.split(None, 1)
        if len(parts) != 2 or not HASH_RE.fullmatch(parts[0]):
            issues.append(Issue("error", "invalid_checksum_row", f"{checksum_path}:{line_number}", raw))
            continue
        expected, relative = parts[0], parts[1].strip()
        if relative in checksums:
            issues.append(Issue("error", "duplicate_checksum_path", f"{checksum_path}:{line_number}", relative))
            continue
        checksums[relative] = expected
        try:
            path = resolve_inside(corpus_root, relative)
        except (ValueError, OSError) as exc:
            issues.append(Issue("error", "unsafe_checksum_path", f"{checksum_path}:{line_number}", str(exc)))
            continue
        if not path.is_file():
            issues.append(Issue("error", "checksum_target_missing", relative, "target file does not exist"))
        elif sha256_file(path) != expected:
            issues.append(Issue("error", "checksum_mismatch", relative, "SHA-256 differs"))
    return checksums


def locate_sources(values: Iterable[str], source_roots: list[Path]) -> list[str]:
    wanted = {Path(value).name.lower() for value in values if value}
    matches: list[str] = []
    for source_root in source_roots:
        if not source_root.is_dir():
            continue
        for path in source_root.rglob("*.pdf"):
            if path.name.lower() in wanted:
                matches.append(str(path))
    return sorted(set(matches))


def validate_fixtures(
    registry_path: Path,
    corpus_root: Path,
    metadata_by_file: dict[str, dict[str, Any]],
    source_roots: list[Path],
    issues: list[Issue],
    require_accepted: bool,
) -> dict[str, Any]:
    if not registry_path.is_file():
        issues.append(Issue("error", "missing_fixture_registry", str(registry_path), "fixture registry is missing"))
        return {"total": 0, "accepted": 0, "source_available": 0}
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    fixtures = registry.get("fixtures")
    if not isinstance(fixtures, list) or not fixtures:
        issues.append(Issue("error", "empty_fixture_registry", str(registry_path), "fixtures must be a non-empty list"))
        return {"total": 0, "accepted": 0, "source_available": 0}

    ids: set[str] = set()
    evidence_by_fixture: dict[str, dict[str, Any]] = {}
    evidence_path = corpus_root / "manifest" / "fixture_source_evidence.jsonl"
    if evidence_path.is_file():
        for index, raw in enumerate(evidence_path.read_text(encoding="utf-8").splitlines(), 1):
            try:
                evidence = json.loads(raw)
            except json.JSONDecodeError as exc:
                issues.append(Issue("error", "invalid_fixture_evidence_json", f"{evidence_path}:{index}", str(exc)))
                continue
            fixture_key = evidence.get("fixture_id")
            if fixture_key:
                evidence_by_fixture[str(fixture_key)] = evidence
    accepted = 0
    source_available = 0
    sectors: set[str] = set()
    for fixture in fixtures:
        fixture_id = fixture.get("fixture_id")
        output_file = fixture.get("output_file")
        location = f"{registry_path}:{fixture_id or output_file}"
        if not fixture_id or fixture_id in ids:
            issues.append(Issue("error", "duplicate_fixture_id", location, str(fixture_id)))
        ids.add(str(fixture_id))
        sectors.add(str(fixture.get("sector")))
        metadata = metadata_by_file.get(str(output_file))
        if metadata is None:
            issues.append(Issue("error", "fixture_file_missing", location, str(output_file)))
            continue
        for key, expected in fixture.get("expected", {}).items():
            if metadata.get(key) != expected:
                issues.append(Issue("error", "fixture_metadata_mismatch", location, f"{key}: {metadata.get(key)!r} != {expected!r}"))

        acceptance = fixture.get("acceptance_status")
        verification = fixture.get("source_verification")
        if acceptance == "accepted":
            accepted += 1
            if verification != "verified":
                issues.append(Issue("error", "accepted_without_source_verification", location, str(verification)))
            evidence = evidence_by_fixture.get(str(fixture_id))
            if not evidence or evidence.get("status") != "verified":
                issues.append(Issue("error", "accepted_without_evidence_record", location, "fixture_source_evidence.jsonl has no verified row"))
            elif evidence.get("output_file") != output_file:
                issues.append(Issue("error", "fixture_evidence_file_mismatch", location, str(evidence.get("output_file"))))
        elif acceptance != "candidate":
            issues.append(Issue("error", "invalid_fixture_status", location, str(acceptance)))

        locator_values = fixture.get("source_locator", {}).get("values", [])
        matches = locate_sources(locator_values, source_roots)
        if matches:
            source_available += 1
        elif source_roots:
            issues.append(Issue("warning", "fixture_source_not_found", location, f"searched: {locator_values}"))

    if len(sectors) < int(registry.get("minimum_sector_groups", 1)):
        issues.append(Issue("error", "fixture_sector_coverage", str(registry_path), f"only {len(sectors)} sector groups"))
    minimum_accepted = int(registry.get("minimum_accepted_fixtures", 0))
    if require_accepted and accepted < minimum_accepted:
        issues.append(Issue("error", "fixtures_not_accepted", str(registry_path), f"accepted {accepted}; minimum required {minimum_accepted}"))
    return {"total": len(fixtures), "accepted": accepted, "minimum_accepted": minimum_accepted, "source_available": source_available, "sector_groups": len(sectors)}


def validate_corpus(
    corpus_root: Path,
    fixture_registry: Path | None = None,
    source_roots: list[Path] | None = None,
    require_accepted: bool = False,
) -> dict[str, Any]:
    corpus_root = corpus_root.resolve()
    manifest_dir = corpus_root / "manifest"
    issues: list[Issue] = []
    source_roots = source_roots or []

    if not corpus_root.is_dir():
        return {"status": "failed", "errors": 1, "warnings": 0, "issues": [asdict(Issue("error", "missing_corpus", str(corpus_root), "directory does not exist"))]}
    for name in sorted(REQUIRED_PACKAGE_FILES):
        if not (manifest_dir / name).is_file():
            issues.append(Issue("error", "missing_artifact", str(manifest_dir / name), "required package artifact is missing"))

    manifest_rows = load_jsonl(manifest_dir / "corpus_manifest.jsonl", issues)
    quarantine_rows = load_jsonl(manifest_dir / "quarantine.jsonl", issues)
    repair_rows = load_jsonl(manifest_dir / "repair_evidence.jsonl", issues)
    missing_rows = load_jsonl(manifest_dir / "missing_targets.jsonl", issues)
    exclusion_rows = load_jsonl(manifest_dir / "exclusions.jsonl", issues)
    checksums = validate_checksums(corpus_root, manifest_dir / "checksums.sha256", issues)

    markdown_files = {path.name: path for path in corpus_root.glob("*.md")}
    metadata_by_file: dict[str, dict[str, Any]] = {}
    for name, path in sorted(markdown_files.items()):
        metadata = validate_markdown(path, issues)
        if metadata is not None:
            metadata_by_file[name] = metadata

    rows_by_file: dict[str, dict[str, Any]] = {}
    version_ids: set[str] = set()
    for row_number, row in enumerate(manifest_rows, 1):
        output_file = row.get("output_file")
        location = f"{manifest_dir / 'corpus_manifest.jsonl'}:{row_number}"
        if not isinstance(output_file, str) or output_file in rows_by_file:
            issues.append(Issue("error", "duplicate_manifest_file", location, str(output_file)))
            continue
        rows_by_file[output_file] = row
        version_id = row.get("document_version_id")
        match = VERSION_RE.fullmatch(str(version_id))
        if not match or version_id in version_ids:
            issues.append(Issue("error", "invalid_document_version", location, str(version_id)))
        version_ids.add(str(version_id))
        package_path = row.get("package_path")
        try:
            path = resolve_inside(corpus_root, str(package_path))
        except (ValueError, OSError) as exc:
            issues.append(Issue("error", "invalid_package_path", location, str(exc)))
            continue
        if path.name != output_file or not path.is_file():
            issues.append(Issue("error", "manifest_file_missing", location, str(package_path)))
            continue
        actual_hash = sha256_file(path)
        if row.get("packaged_document_hash") != actual_hash or version_id != f"sha256:{actual_hash}":
            issues.append(Issue("error", "manifest_hash_mismatch", location, output_file))
        if not HASH_RE.fullmatch(str(row.get("source_body_hash"))):
            issues.append(Issue("error", "invalid_source_body_hash", location, output_file))
        if row.get("status") not in {"review_required", "accepted", "quarantined"}:
            issues.append(Issue("error", "invalid_lifecycle_status", location, str(row.get("status"))))
        normalized_package_path = str(package_path).replace("\\", "/")
        if normalized_package_path not in {item.replace("\\", "/") for item in checksums}:
            issues.append(Issue("error", "manifest_checksum_missing", location, str(package_path)))

    if set(markdown_files) != set(rows_by_file):
        issues.append(
            Issue(
                "error",
                "manifest_inventory_mismatch",
                str(corpus_root),
                f"Markdown={len(markdown_files)}, manifest={len(rows_by_file)}",
            )
        )
    if quarantine_rows:
        issues.append(Issue("warning", "quarantine_not_empty", str(manifest_dir / "quarantine.jsonl"), f"{len(quarantine_rows)} rows"))
    if len(markdown_files) + len(missing_rows) != 300:
        issues.append(
            Issue("error", "target_coverage_mismatch", str(manifest_dir / "missing_targets.jsonl"), f"documents + missing targets = {len(markdown_files) + len(missing_rows)}, expected 300")
        )
    for index, row in enumerate(exclusion_rows, 1):
        if row.get("action") != "exclude" or not row.get("reason") or not row.get("source_file"):
            issues.append(Issue("error", "invalid_exclusion", f"{manifest_dir / 'exclusions.jsonl'}:{index}", str(row)))
    repair_old_version_ids = {
        row.get("old_document_version_id")
        for row in repair_rows
        if row.get("old_document_version_id")
    }
    for index, row in enumerate(repair_rows, 1):
        new_version = row.get("new_document_version_id")
        if new_version and new_version not in version_ids and new_version not in repair_old_version_ids:
            issues.append(Issue("warning", "historical_repair_version", f"{manifest_dir / 'repair_evidence.jsonl'}:{index}", str(new_version)))

    fixture_summary = {"total": 0, "accepted": 0, "source_available": 0, "sector_groups": 0}
    if fixture_registry:
        fixture_summary = validate_fixtures(
            fixture_registry.resolve(), corpus_root, metadata_by_file, source_roots, issues, require_accepted
        )

    errors = sum(issue.severity == "error" for issue in issues)
    warnings = sum(issue.severity == "warning" for issue in issues)
    return {
        "schema": "r2-corpus-validation-report/v1",
        "status": "passed" if errors == 0 else "failed",
        "corpus_root": str(corpus_root),
        "counts": {
            "documents": len(markdown_files),
            "manifest_rows": len(manifest_rows),
            "checksum_entries": len(checksums),
            "repair_evidence_rows": len(repair_rows),
            "missing_targets": len(missing_rows),
            "exclusions": len(exclusion_rows),
            "quarantine_rows": len(quarantine_rows),
        },
        "fixtures": fixture_summary,
        "errors": errors,
        "warnings": warnings,
        "issues": [asdict(issue) for issue in issues],
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, required=True, help="corpus root containing Markdown and manifest/")
    parser.add_argument("--fixtures", type=Path, default=DEFAULT_FIXTURES, help="pilot fixture registry JSON")
    parser.add_argument("--no-fixtures", action="store_true", help="skip fixture-registry validation")
    parser.add_argument("--source-root", type=Path, action="append", default=[], help="optional root searched for source PDFs")
    parser.add_argument("--require-fixtures-accepted", action="store_true", help="fail unless the registry minimum accepted fixture gate is met")
    parser.add_argument("--output", type=Path, help="write JSON validation report")
    parser.add_argument("--strict-warnings", action="store_true", help="return failure when warnings remain")
    return parser


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args()
    report = validate_corpus(
        args.corpus,
        None if args.no_fixtures else args.fixtures,
        args.source_root,
        args.require_fixtures_accepted,
    )
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    if report["errors"] or (args.strict_warnings and report["warnings"]):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
