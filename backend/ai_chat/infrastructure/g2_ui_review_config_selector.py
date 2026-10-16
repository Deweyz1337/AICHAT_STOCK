"""Resolve the review export bound to one staged G2 source manifest.

Legacy and MSN producer configs keep their top-level review fields. The exact
FOX PT01 manifest instead selects its unique nested B32 review by original
canonical source record ID, declared review digest, and pinned bundle path.
"""

from __future__ import annotations

import os
from pathlib import Path, PureWindowsPath
import re
from typing import Any, Mapping


_SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")
_PT01_MANIFEST_SHA256 = "c41122056ffde3af2af567bf3acea52fa2d8d279c32142141fe01c65abaa0abe"


def _is_absolute_path(value: str) -> bool:
    return Path(value).is_absolute() or PureWindowsPath(value).is_absolute()


def _resolved(path: Path) -> Path:
    return path.resolve(strict=False)


def _same_resolved_path(left: Path, right: Path) -> bool:
    return os.path.normcase(str(_resolved(left))) == os.path.normcase(str(_resolved(right)))


def _pt01_source_document_id(manifest: Mapping[str, Any], canonical: Mapping[str, Any]) -> str:
    documents = canonical.get("documents")
    binding = manifest.get("source_binding")
    if not isinstance(documents, list) or len(documents) != 1 or not isinstance(documents[0], dict):
        raise ValueError("pt01_review_canonical_document_scope_invalid")
    document = documents[0]
    if not isinstance(binding, dict):
        raise ValueError("pt01_review_source_binding_missing")
    if (
        document.get("id") != binding.get("source_document_id")
        or document.get("source_version_id") != binding.get("source_version_id")
    ):
        raise ValueError("pt01_review_canonical_document_binding_mismatch")
    record_ids = document.get("source_record_ids")
    if (
        not isinstance(record_ids, list)
        or not record_ids
        or any(not isinstance(value, str) or not value.strip() for value in record_ids)
        or len(set(record_ids)) != len(record_ids)
    ):
        raise ValueError("pt01_review_source_record_ids_invalid")
    version_id = str(document.get("source_version_id") or "")
    original_ids = [value for value in record_ids if value != version_id]
    if len(original_ids) != 1 or original_ids[0] == str(document.get("id") or ""):
        raise ValueError("pt01_review_source_document_id_ambiguous")
    return original_ids[0]


def _pt01_nested_review_binding(
    producer_config: Mapping[str, Any],
    *,
    producer_config_path: Path,
    manifest: Mapping[str, Any],
    canonical: Mapping[str, Any],
) -> dict[str, str]:
    expected_digest = str(manifest.get("review_export_sha256") or "").lower()
    if not _SHA256_RE.fullmatch(expected_digest):
        raise ValueError("pt01_review_export_digest_invalid")
    artifacts = manifest.get("artifacts")
    bundle_pin = artifacts.get("review_bundle") if isinstance(artifacts, dict) else None
    expected_bundle_text = str(bundle_pin.get("path") or "") if isinstance(bundle_pin, dict) else ""
    expected_bundle = Path(expected_bundle_text)
    if not expected_bundle_text or not _is_absolute_path(expected_bundle_text):
        raise ValueError("pt01_review_bundle_pin_invalid")
    if not _SHA256_RE.fullmatch(str(bundle_pin.get("sha256") or "").lower()):
        raise ValueError("pt01_review_bundle_digest_invalid")
    if not producer_config_path.is_absolute():
        raise ValueError("pt01_review_producer_config_path_invalid")

    source_document_id = _pt01_source_document_id(manifest, canonical)
    reviews = producer_config.get("b32_native_reviews")
    if not isinstance(reviews, list) or not reviews or any(not isinstance(item, dict) for item in reviews):
        raise ValueError("pt01_nested_review_entries_invalid")
    source_matches = [
        item for item in reviews
        if str(item.get("source_document_id") or "") == source_document_id
    ]
    if len(source_matches) != 1:
        raise ValueError("pt01_nested_review_entry_ambiguous_or_missing")
    selected = source_matches[0]
    selected_digest = str(selected.get("review_export_sha256") or "").lower()
    if selected_digest != expected_digest:
        raise ValueError("pt01_nested_review_digest_mismatch")
    bundle_value = str(selected.get("review_bundle_path") or "")
    bundle_path = Path(bundle_value)
    if not bundle_value or any(part == ".." for part in PureWindowsPath(bundle_value).parts):
        raise ValueError("pt01_nested_review_bundle_path_invalid")
    if not _is_absolute_path(bundle_value):
        bundle_path = producer_config_path.parent / bundle_path
    if not _same_resolved_path(bundle_path, expected_bundle):
        raise ValueError("pt01_nested_review_bundle_path_mismatch")
    return {
        "review_export_sha256": expected_digest,
        "review_bundle_path": str(expected_bundle),
        "source_document_id": source_document_id,
    }


def resolve_review_export_binding(
    producer_config: Any,
    *,
    producer_config_path: str | Path,
    manifest: Any,
    canonical: Any,
) -> dict[str, str]:
    """Return the exact review digest/path pair used by importer and worker."""
    if not isinstance(producer_config, dict) or not isinstance(manifest, dict) or not isinstance(canonical, dict):
        raise ValueError("review_export_config_shape_invalid")
    config_path = Path(producer_config_path)
    if (
        manifest.get("ticker") == "FOX"
        and manifest.get("business_codes") == ["PT01"]
        and manifest.get("review_export_sha256") is not None
    ):
        return _pt01_nested_review_binding(
            producer_config,
            producer_config_path=config_path,
            manifest=manifest,
            canonical=canonical,
        )

    digest = str(producer_config.get("review_export_sha256") or "").lower()
    bundle_path = Path(str(producer_config.get("review_bundle") or ""))
    if not bundle_path.is_absolute():
        bundle_path = config_path.parent / bundle_path
    return {"review_export_sha256": digest, "review_bundle_path": str(bundle_path)}
