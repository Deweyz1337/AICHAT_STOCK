from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ReleaseValidationFailure:
    code: str
    detail: str


@dataclass(frozen=True)
class ReleaseValidationResult:
    valid: bool
    failures: tuple[ReleaseValidationFailure, ...]
    counts: dict[str, int]

    def as_dict(self) -> dict:
        return {
            "schema": "ai-knowledge-typed-table-release-validation/v2",
            "valid": self.valid,
            "failure_count": len(self.failures),
            "failures": [
                {"code": failure.code, "detail": failure.detail}
                for failure in self.failures
            ],
            "counts": self.counts,
        }


def _load_json(path: Path) -> dict:
    payload = json.loads(path.read_text("utf-8-sig"))
    if not isinstance(payload, dict):
        raise ValueError(f"{path}: expected JSON object")
    return payload


def _jsonl(path: Path) -> tuple[dict, ...]:
    rows = []
    for number, line in enumerate(
        path.read_text("utf-8-sig").splitlines(),
        start=1,
    ):
        if not line.strip():
            continue
        payload = json.loads(line)
        if not isinstance(payload, dict):
            raise ValueError(f"{path}:{number}: expected JSON object")
        rows.append(payload)
    return tuple(rows)


def validate_typed_table_release(
    release_dir: Path | str,
) -> ReleaseValidationResult:
    root = Path(release_dir).resolve()
    failures: list[ReleaseValidationFailure] = []
    manifest_path = root / "release_manifest.json"
    if not manifest_path.is_file():
        return ReleaseValidationResult(
            valid=False,
            failures=(
                ReleaseValidationFailure(
                    "missing_release_manifest",
                    str(manifest_path),
                ),
            ),
            counts={},
        )
    try:
        manifest = _load_json(manifest_path)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return ReleaseValidationResult(
            valid=False,
            failures=(
                ReleaseValidationFailure(
                    "invalid_release_manifest",
                    str(exc),
                ),
            ),
            counts={},
        )
    if manifest.get("schema") != "ai-knowledge-typed-table-release/v2":
        failures.append(
            ReleaseValidationFailure(
                "invalid_release_schema",
                str(manifest.get("schema")),
            )
        )
    if int(manifest.get("document_count") or 0) != 293:
        failures.append(
            ReleaseValidationFailure(
                "unexpected_document_count",
                str(manifest.get("document_count")),
            )
        )

    source_contract = manifest.get("source_manifest") or {}
    source_path = root / str(source_contract.get("path") or "")
    if not source_path.is_file():
        failures.append(
            ReleaseValidationFailure(
                "missing_source_manifest",
                str(source_path),
            )
        )
    else:
        actual_hash = hashlib.sha256(source_path.read_bytes()).hexdigest()
        if actual_hash != source_contract.get("sha256"):
            failures.append(
                ReleaseValidationFailure(
                    "source_manifest_hash_mismatch",
                    f"expected={source_contract.get('sha256')} actual={actual_hash}",
                )
            )

    typed_path = root / "typed_tables.jsonl"
    typed_rows: tuple[dict, ...] = ()
    if not typed_path.is_file():
        failures.append(
            ReleaseValidationFailure(
                "missing_typed_tables",
                str(typed_path),
            )
        )
    else:
        try:
            typed_rows = _jsonl(typed_path)
        except (ValueError, json.JSONDecodeError) as exc:
            failures.append(
                ReleaseValidationFailure(
                    "invalid_typed_tables",
                    str(exc),
                )
            )
    expected_typed = manifest.get("typed_table") or {}
    versions = {
        (
            row.get("schema_version"),
            row.get("parser_version"),
        )
        for row in typed_rows
    }
    expected_pair = (
        expected_typed.get("schema_version"),
        expected_typed.get("parser_version"),
    )
    if any(pair != expected_pair for pair in versions):
        failures.append(
            ReleaseValidationFailure(
                "mixed_typed_table_versions",
                repr(sorted(versions, key=str)),
            )
        )
    invalid_searchable = sum(
        bool(row.get("searchable"))
        and bool(row.get("validation_issues"))
        for row in typed_rows
    )
    if invalid_searchable:
        failures.append(
            ReleaseValidationFailure(
                "searchable_table_has_validation_issues",
                str(invalid_searchable),
            )
        )

    claims_path = root / str(
        manifest.get("accepted_claims") or "accepted_claims.jsonl"
    )
    claim_rows: tuple[dict, ...] = ()
    if claims_path.is_file():
        try:
            claim_rows = _jsonl(claims_path)
        except (ValueError, json.JSONDecodeError) as exc:
            failures.append(
                ReleaseValidationFailure(
                    "invalid_accepted_claims",
                    str(exc),
                )
            )
    invalid_claims = sum(
        row.get("status") == "accepted"
        and (
            not row.get("source_cell_ids")
            or not row.get("execution_trace_id")
        )
        for row in claim_rows
    )
    if invalid_claims:
        failures.append(
            ReleaseValidationFailure(
                "accepted_claim_missing_lineage",
                str(invalid_claims),
            )
        )

    embedding = manifest.get("embedding") or {}
    if embedding.get("included"):
        embedding_path = root / str(embedding.get("manifest_path") or "")
        if not embedding_path.is_file():
            failures.append(
                ReleaseValidationFailure(
                    "missing_embedding_manifest",
                    str(embedding_path),
                )
            )
        else:
            actual_embedding = _load_json(embedding_path)
            model_contract = (
                (actual_embedding.get("models") or {}).get("bge_m3")
                or actual_embedding
            )
            actual_model_id = model_contract.get("model_id")
            actual_revision = model_contract.get("revision")
            actual_dimension = (
                model_contract.get("dimension")
                or model_contract.get("expected_dimension")
            )
            if actual_model_id != embedding.get("model_id"):
                failures.append(
                    ReleaseValidationFailure(
                        "embedding_model_mismatch",
                        str(actual_model_id),
                    )
                )
            if actual_revision != embedding.get("revision"):
                failures.append(
                    ReleaseValidationFailure(
                        "embedding_revision_mismatch",
                        str(actual_revision),
                    )
                )
            if int(actual_dimension or 0) != int(
                embedding.get("dimension") or 0
            ):
                failures.append(
                    ReleaseValidationFailure(
                        "embedding_dimension_mismatch",
                        (
                            f"manifest={embedding.get('dimension')} "
                            f"actual={actual_dimension}"
                        ),
                    )
                )

    for field, code in (
        ("benchmark_report", "missing_benchmark_report"),
        ("e2e_report", "missing_e2e_report"),
    ):
        artifact = root / str(manifest.get(field) or "")
        if not artifact.is_file():
            failures.append(ReleaseValidationFailure(code, str(artifact)))
        else:
            try:
                report = _load_json(artifact)
            except (ValueError, json.JSONDecodeError) as exc:
                failures.append(
                    ReleaseValidationFailure(
                        f"invalid_{field}",
                        str(exc),
                    )
                )
            else:
                if report.get("status") != "passed":
                    failures.append(
                        ReleaseValidationFailure(
                            f"{field}_not_passed",
                            str(report.get("status")),
                        )
                    )

    counts = {
        "document_count": int(manifest.get("document_count") or 0),
        "typed_table_count": len(typed_rows),
        "searchable_table_count": sum(
            bool(row.get("searchable")) for row in typed_rows
        ),
        "unresolved_table_count": sum(
            not bool(row.get("searchable")) for row in typed_rows
        ),
        "accepted_claim_count": sum(
            row.get("status") == "accepted" for row in claim_rows
        ),
    }
    return ReleaseValidationResult(
        valid=not failures,
        failures=tuple(failures),
        counts=counts,
    )
