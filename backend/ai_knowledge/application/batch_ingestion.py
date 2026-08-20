from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from ai_knowledge.application.ingestion import parse_financial_markdown


ALLOWED_MANIFEST_STATES = {"accepted", "review_required", "quarantined"}


@dataclass(frozen=True)
class CorpusBatchEntry:
    output_file: str
    source_path: Path
    document_version_id: str
    manifest_status: str
    retrieval_accepted: bool
    page_count: int
    ticker: str
    supersedes_document_version_id: str | None

    def as_dict(self) -> dict:
        return {
            "output_file": self.output_file,
            "document_version_id": self.document_version_id,
            "manifest_status": self.manifest_status,
            "retrieval_accepted": self.retrieval_accepted,
            "page_count": self.page_count,
            "ticker": self.ticker,
            "supersedes_document_version_id": self.supersedes_document_version_id,
        }


@dataclass(frozen=True)
class CorpusBatchPlan:
    corpus_root: Path
    validation_report_sha256: str
    corpus_fingerprint: str
    entries: tuple[CorpusBatchEntry, ...]
    skipped: tuple[dict, ...]
    warnings: tuple[dict, ...]

    def as_dict(self) -> dict:
        return {
            "schema": "ai-knowledge-corpus-batch-plan/v1",
            "validation_report_sha256": self.validation_report_sha256,
            "corpus_fingerprint": self.corpus_fingerprint,
            "summary": {
                "stage_count": len(self.entries),
                "retrieval_accepted_count": sum(row.retrieval_accepted for row in self.entries),
                "answer_accepted_count": 0,
                "skipped_count": len(self.skipped),
                "warning_count": len(self.warnings),
                "page_count": sum(row.page_count for row in self.entries),
            },
            "entries": [row.as_dict() for row in self.entries],
            "skipped": list(self.skipped),
            "warnings": list(self.warnings),
        }


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _load_jsonl(path: Path) -> list[dict]:
    rows = []
    for line_number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not raw.strip():
            continue
        value = json.loads(raw)
        if not isinstance(value, dict):
            raise ValueError(f"{path}:{line_number}: row must be an object")
        rows.append(value)
    return rows


def _resolve_inside(root: Path, relative: str) -> Path:
    if not relative or Path(relative).is_absolute():
        raise ValueError("package_path must be relative")
    resolved = (root / relative.replace("\\", "/")).resolve()
    resolved.relative_to(root)
    return resolved


def prepare_corpus_batch(corpus_root: Path, *, allow_review_required: bool = False) -> CorpusBatchPlan:
    root = corpus_root.resolve()
    manifest_dir = root / "manifest"
    validation_path = manifest_dir / "validation_report.json"
    manifest_path = manifest_dir / "corpus_manifest.jsonl"
    quarantine_path = manifest_dir / "quarantine.jsonl"
    for required in (validation_path, manifest_path, quarantine_path):
        if not required.is_file():
            raise ValueError(f"required corpus artifact is missing: {required}")

    validation_bytes = validation_path.read_bytes()
    validation = json.loads(validation_bytes.decode("utf-8"))
    if validation.get("status") != "passed" or validation.get("errors") != 0:
        raise ValueError("corpus validation report has not passed")

    quarantine_rows = _load_jsonl(quarantine_path)
    quarantined_files = {
        str(row.get("output_file") or row.get("source_file") or row.get("package_path"))
        for row in quarantine_rows
    }
    entries: list[CorpusBatchEntry] = []
    skipped: list[dict] = []
    warnings: list[dict] = []
    seen_files: set[str] = set()
    seen_versions: set[str] = set()

    for row in _load_jsonl(manifest_path):
        output_file = str(row.get("output_file") or "")
        version_id = str(row.get("document_version_id") or "")
        status = str(row.get("status") or "")
        if not output_file or output_file in seen_files:
            raise ValueError(f"missing or duplicate output_file: {output_file!r}")
        if version_id in seen_versions:
            raise ValueError(f"duplicate document version: {version_id}")
        if status not in ALLOWED_MANIFEST_STATES:
            raise ValueError(f"invalid manifest status for {output_file}: {status}")
        seen_files.add(output_file)
        seen_versions.add(version_id)
        source = _resolve_inside(root, str(row.get("package_path") or ""))
        if not source.is_file() or source.name != output_file:
            raise ValueError(f"manifest source is missing or renamed: {output_file}")
        actual_hash = sha256_file(source)
        if version_id != f"sha256:{actual_hash}" or row.get("packaged_document_hash") != actual_hash:
            raise ValueError(f"immutable hash mismatch: {output_file}")
        supersedes = row.get("supersedes_document_version_id")
        if supersedes is not None:
            supersedes = str(supersedes)
            if (
                not supersedes.startswith("sha256:")
                or len(supersedes) != 71
                or any(char not in "0123456789abcdef" for char in supersedes.removeprefix("sha256:"))
                or supersedes == version_id
            ):
                raise ValueError(f"invalid supersedes_document_version_id for {output_file}")

        if output_file in quarantined_files or status == "quarantined":
            skipped.append({"output_file": output_file, "reason": "quarantined"})
            continue
        if status == "review_required" and not allow_review_required:
            skipped.append({"output_file": output_file, "reason": "review_required_not_allowed"})
            continue

        parsed = parse_financial_markdown(source.read_bytes(), source.name)
        if status == "review_required":
            warnings.append(
                {
                    "output_file": output_file,
                    "code": "staging_review_required",
                    "message": "Mechanical staging only; retrieval and answer acceptance remain pending.",
                }
            )
        entries.append(
            CorpusBatchEntry(
                output_file=output_file,
                source_path=source,
                document_version_id=version_id,
                manifest_status=status,
                retrieval_accepted=status == "accepted",
                page_count=int(parsed.metadata["page_count"]),
                ticker=str(parsed.metadata["ticker"]),
                supersedes_document_version_id=supersedes,
            )
        )

    declared_documents = validation.get("counts", {}).get("documents")
    if declared_documents != len(seen_files):
        raise ValueError(
            f"validation/manifest inventory mismatch: validation={declared_documents}, manifest={len(seen_files)}"
        )
    fingerprint_payload = "\n".join(sorted(row.document_version_id for row in entries)).encode("utf-8")
    return CorpusBatchPlan(
        corpus_root=root,
        validation_report_sha256=hashlib.sha256(validation_bytes).hexdigest(),
        corpus_fingerprint=hashlib.sha256(fingerprint_payload).hexdigest(),
        entries=tuple(entries),
        skipped=tuple(skipped),
        warnings=tuple(warnings),
    )
