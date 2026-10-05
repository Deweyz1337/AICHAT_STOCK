#!/usr/bin/env python3
"""Build a hash-locked, review-separated working copy of the Q2 report corpus.

The source Markdown and source receipts are treated as immutable. Confirmed
transcription fixes are applied only at receipt-listed line locators after the
original inventory hashes, exact old text, and neighboring context all match.

Example:
  python scripts/prepare_q2_corpus.py \
    --input-dir C:/Users/PC/Downloads/drive-download-20261002T113655Z-1-001 \
    --verification-json output/q2_full_rescan_20261003/primary_verification.json \
    --inventory output/q2_preintegration_audit_20261002/inventory.csv \
    --output-dir output/q2_corpus_prepared_20261003

The optional AAT transcript, frozen alignment, and independent review receipt
are accepted as one bound set. Omitting any keeps AAT in review_required.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence


SCHEMA_MANIFEST = "q2-prepared-corpus/v1"
SCHEMA_JOURNAL = "q2-preparation-patch-journal/v1"
SCHEMA_AAT_TRANSCRIPT = "q2-reviewed-page-correction/v1"
SCHEMA_AAT_ALIGNMENT = "aat-pdf-alignment-frozen-artifacts/v1"
HELD_TICKER_REASONS: dict[str, list[str]] = {
    "AAN": ["official_source_arithmetic_inconsistency_requires_review"],
    "ACG": ["official_source_formula_inconsistency_requires_review"],
    "ABS": ["official_source_omits_H1_code32_amount; amount remains unknown"],
    "BTT": ["btt_pdf_comparison_pending"],
}
SEPARATOR_TICKERS = {"BID": 5, "CDC": 1}
EXPECTED_AAT_TRANSCRIPT_SHA256 = "a09a850045f52b72d6a8c835f28891d3758add227fdaad71df14ff0344668bdd"
EXPECTED_AAT_ALIGNMENT_SHA256 = "950f6f9a39b4dbe60010bced03f33b0675336676a4a3b5869c73185fed4ea1cf"
EXPECTED_AAT_CROSSWALK_SHA256 = "59770b4878eb03149257470db522b5314edbe3678efc00892c9cf3fe2777cde0"
EXPECTED_AAT_ROOT_REVIEW_SHA256 = "e5c5e9dda14bacc29872835a597dd500c0079d7a3beb2f776dc17bbd6c9e4202"
EXPECTED_INVENTORY_SHA256 = "83f4a9f2afa53dd72f9c855fad1dba1863008621df288a67d9de6155c604d797"
EXPECTED_PRIMARY_VERIFICATION_SHA256 = "7129860061c6d8804c93fea6c395ceaf932aa4e258209eb0e037435aaa86b9a2"
EXPECTED_CII_VERIFICATION_SHA256 = "946e440c5bb31eef2926c4debca7ee9872b7978f0ba0ed9c98fd6b95f2472f47"
EXPECTED_STRUCTURAL_RECEIPTS_SHA256 = {
    "BID": "04bdec3dd7cdf7cb44f070fd9b09785788e2d4c87c4b296f4b595db47ba22f27",
    "CDC": "4ce50a7a67bc8e164bccae bd0921886b290a936844eb53adbb805798853b6c84".replace(" ", ""),
}


class PreparationError(ValueError):
    """Raised when a source, receipt, locator, or destination fails closed."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path) -> tuple[dict[str, Any], bytes]:
    raw = path.read_bytes()
    try:
        value = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PreparationError(f"invalid JSON receipt {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise PreparationError(f"JSON receipt must contain an object: {path}")
    return value, raw


def _line_parts(text: str) -> list[tuple[str, str]]:
    """Return (line content, exact line ending) pairs without normalizing text."""
    parts: list[tuple[str, str]] = []
    for raw_line in text.splitlines(keepends=True):
        if raw_line.endswith("\r\n"):
            parts.append((raw_line[:-2], "\r\n"))
        elif raw_line.endswith("\n") or raw_line.endswith("\r"):
            parts.append((raw_line[:-1], raw_line[-1:]))
        else:
            parts.append((raw_line, ""))
    if not parts and text == "":
        return []
    return parts


def apply_exact_line_patches(
    text: str, patches: Sequence[Mapping[str, Any]]
) -> tuple[str, list[dict[str, Any]]]:
    """Apply exact whole-line replacements after validating locator and context.

    Each patch uses a 1-based ``line``, ``expected_before`` and
    ``replacement_after``. Optional ``context_before`` and ``context_after``
    must match the immediately adjacent source lines. Duplicate line targets,
    stale text, missing context, or invalid line numbers raise PreparationError.
    The input string is never modified.
    """
    parts = _line_parts(text)
    result = list(parts)
    touched: set[int] = set()
    journal: list[dict[str, Any]] = []
    pending_replacements: list[tuple[int, str, str, dict[str, Any]]] = []
    for patch in patches:
        try:
            line_no = int(patch["line"])
            expected = str(patch["expected_before"])
            replacement = str(patch["replacement_after"])
        except (KeyError, TypeError, ValueError) as exc:
            raise PreparationError("patch requires line, expected_before, replacement_after") from exc
        if line_no < 1 or line_no > len(result):
            raise PreparationError(f"patch line {line_no} is outside 1..{len(result)}")
        if line_no in touched:
            raise PreparationError(f"duplicate patch target at line {line_no}")
        current = parts[line_no - 1][0]
        if current != expected:
            raise PreparationError(
                f"line {line_no} does not match exact expected text: {current!r}"
            )
        for key, neighbor_index in (("context_before", line_no - 2), ("context_after", line_no)):
            if key in patch:
                if patch[key] is None:
                    if 0 <= neighbor_index < len(parts):
                        raise PreparationError(f"{key} for line {line_no} falsely asserts a document boundary")
                    continue
                if neighbor_index < 0 or neighbor_index >= len(parts):
                    raise PreparationError(f"{key} for line {line_no} is out of range")
                if parts[neighbor_index][0] != str(patch[key]):
                    raise PreparationError(f"{key} mismatch at line {line_no}")
        pending_replacements.append((line_no - 1, replacement, parts[line_no - 1][1], dict(patch)))
        touched.add(line_no)
        journal.append({
            "line": line_no,
            "expected_before": expected,
            "replacement_after": replacement,
            "context_before": patch.get("context_before"),
            "context_after": patch.get("context_after"),
        })
    for index, replacement, ending, _patch in pending_replacements:
        result[index] = (replacement, ending)
    return "".join(line + ending for line, ending in result), journal


def _line_text(lines: Sequence[str], line_no: int) -> str:
    if line_no < 1 or line_no > len(lines):
        raise PreparationError(f"source locator line {line_no} is outside the document")
    return lines[line_no - 1]


def _exact_substring_patch(
    *,
    text: str,
    line_no: int,
    old_value: str,
    new_value: str,
    finding_id: str,
    ticker: str,
    source_filename: str,
    source_pdf: Mapping[str, Any],
    source_hash: str,
    original_line_no: int | None = None,
) -> dict[str, Any]:
    lines = text.splitlines()
    before = _line_text(lines, line_no)
    if not old_value:
        raise PreparationError(f"empty old value is not permitted for patch {finding_id}")
    count = before.count(old_value)
    if count != 1:
        raise PreparationError(
            f"patch {finding_id} expected exactly one {old_value!r} at {source_filename}:{line_no}; found {count}"
        )
    after = before.replace(old_value, new_value, 1)
    return {
        "ticker": ticker,
        "finding_id": finding_id,
        "line": line_no,
        "expected_before": before,
        "replacement_after": after,
        "context_before": lines[line_no - 2] if line_no > 1 else None,
        "context_after": lines[line_no] if line_no < len(lines) else None,
        "source_filename": source_filename,
        "source_sha256": source_hash,
        "original_line": original_line_no or line_no,
        "source_pdf": dict(source_pdf),
    }


def _table_cell_blank_patch(
    *, text: str, line_no: int, cell_index: int, expected_cell: str,
    finding_id: str, ticker: str, source_filename: str, source_hash: str,
    source_pdf: Mapping[str, Any],
) -> dict[str, Any]:
    lines = text.splitlines()
    before = _line_text(lines, line_no)
    fields = before.split("|")
    target = cell_index + 1  # first and last split fields are table borders
    if len(fields) < 3 or target >= len(fields) - 1:
        raise PreparationError(f"table cell locator is outside row at {source_filename}:{line_no}")
    if fields[target].strip() != expected_cell:
        raise PreparationError(
            f"table cell at {source_filename}:{line_no}:{cell_index} is {fields[target].strip()!r}, expected {expected_cell!r}"
        )
    fields[target] = re.sub(r"\S.*?\S|\S", "", fields[target], count=1)
    after = "|".join(fields)
    return {
        "ticker": ticker,
        "finding_id": finding_id,
        "line": line_no,
        "expected_before": before,
        "replacement_after": after,
        "context_before": lines[line_no - 2] if line_no > 1 else None,
        "context_after": lines[line_no] if line_no < len(lines) else None,
        "source_filename": source_filename,
        "source_sha256": source_hash,
        "original_line": line_no,
        "source_pdf": dict(source_pdf),
        "cell_index_zero_based": cell_index,
        "expected_cell_before": expected_cell,
        "cell_after": "",
    }


def _normalize_separator_line(line: str) -> str:
    fields = line.split("|")
    if len(fields) < 3 or fields[0].strip() or fields[-1].strip():
        raise PreparationError(f"not a pipe-delimited Markdown separator: {line!r}")
    normalized: list[str] = []
    for field in fields[1:-1]:
        token = field.strip()
        match = re.fullmatch(r"(:?)-+(:?)", token)
        if not match:
            raise PreparationError(f"unrecognized table separator cell {token!r}")
        normalized.append(f" {match.group(1)}---{match.group(2)} ")
    return "|" + "|".join(normalized) + "|"


def _context(patches: Sequence[Mapping[str, Any]], line_no: int) -> tuple[str | None, str | None]:
    match = next((p for p in patches if int(p["line"]) == line_no), None)
    if match is None:
        return None, None
    return match.get("context_before"), match.get("context_after")


def _load_inventory(
    path: Path, *, raw_bytes: bytes | None = None
) -> tuple[list[dict[str, str]], list[str]]:
    raw = path.read_bytes() if raw_bytes is None else raw_bytes
    if sha256_bytes(raw) != EXPECTED_INVENTORY_SHA256:
        raise PreparationError("inventory hash is not the immutable original 50-report inventory")
    try:
        decoded = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise PreparationError(f"inventory CSV is not UTF-8: {path}") from exc
    reader = csv.DictReader(io.StringIO(decoded, newline=""))
    if not reader.fieldnames or "file" not in reader.fieldnames or "sha256" not in reader.fieldnames:
        raise PreparationError("inventory CSV must contain file and sha256 columns")
    rows = [dict(row) for row in reader]
    fields = list(reader.fieldnames)
    if len(rows) != 50:
        raise PreparationError(f"expected exactly 50 inventory rows; found {len(rows)}")
    names = [row["file"] for row in rows]
    if len(set(names)) != len(names):
        raise PreparationError("inventory contains duplicate filenames")
    return rows, fields


def _load_structural_patches(
    *, structural_receipt_dir: Path, inventory_by_file: Mapping[str, Mapping[str, str]], source_texts: Mapping[str, str]
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, dict[str, Any]]]:
    by_ticker: dict[str, list[dict[str, Any]]] = {ticker: [] for ticker in SEPARATOR_TICKERS}
    evidence: dict[str, dict[str, Any]] = {}
    for ticker, expected_count in SEPARATOR_TICKERS.items():
        filename = f"{ticker}__2026-06-30__HN__INTERIM_REVIEWED.md" if ticker == "BID" else f"{ticker}__2026-06-30__HN__QUARTERLY.md"
        inventory_row = inventory_by_file.get(filename)
        if inventory_row is None:
            raise PreparationError(f"missing {ticker} source from inventory")
        receipt_path = structural_receipt_dir / "per_file" / f"{ticker}.json"
        receipt, raw_receipt = read_json(receipt_path)
        if sha256_bytes(raw_receipt) != EXPECTED_STRUCTURAL_RECEIPTS_SHA256[ticker]:
            raise PreparationError(f"{ticker} structural receipt hash differs from the frozen audit")
        if receipt.get("integrity", {}).get("inventory_sha256") != inventory_row["sha256"]:
            raise PreparationError(f"{ticker} structural receipt is not bound to the inventory source hash")
        issues = receipt.get("issues", [])
        short = [issue for issue in issues if issue.get("kind") == "table_separator_too_short_candidate"]
        header_failures = [issue for issue in issues if issue.get("kind") == "parser_table_header_inference_failure"]
        if len(short) != expected_count:
            raise PreparationError(f"{ticker} expected {expected_count} short-separator findings; found {len(short)}")
        lines = source_texts[filename].splitlines()
        for issue in short:
            line_no = int(issue.get("line", 0))
            before = _line_text(lines, line_no)
            if before != issue.get("raw_line"):
                raise PreparationError(f"{ticker} structural raw-line locator mismatch at {line_no}")
            table_start = int(issue.get("table_start_line", 0))
            if table_start != line_no - 1 or not any(int(f.get("line", 0)) == table_start for f in header_failures):
                raise PreparationError(f"{ticker} separator at {line_no} lacks an adjacent parser-header finding")
            after = _normalize_separator_line(before)
            patch = {
                "ticker": ticker,
                "finding_id": f"{ticker}-table-separator-line-{line_no}",
                "line": line_no,
                "expected_before": before,
                "replacement_after": after,
                "context_before": lines[line_no - 2] if line_no > 1 else None,
                "context_after": lines[line_no] if line_no < len(lines) else None,
                "source_filename": filename,
                "source_sha256": inventory_row["sha256"],
                "original_line": line_no,
                "source_pdf": None,
                "structural_evidence": {
                    "receipt_filename": receipt_path.name,
                    "receipt_sha256": sha256_bytes(raw_receipt),
                    "line": line_no,
                    "page": issue.get("page"),
                    "table_start_line": table_start,
                },
            }
            by_ticker[ticker].append(patch)
        evidence[ticker] = {
            "receipt_filename": receipt_path.name,
            "receipt_sha256": sha256_bytes(raw_receipt),
            "short_separator_count": len(short),
            "header_failure_count": len(header_failures),
        }
    return by_ticker, evidence


def _copy_receipt(source: Path, destination: Path, expected_sha256: str) -> dict[str, Any]:
    if not source.is_file():
        raise PreparationError(f"required immutable receipt is missing: {source}")
    expected = str(expected_sha256).lower()
    if not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise PreparationError(f"validated receipt hash is missing or malformed: {source}")
    actual = sha256_file(source)
    if actual.lower() != expected:
        raise PreparationError(f"receipt hash mismatch: {source}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)
    copied_hash = sha256_file(destination)
    if copied_hash.lower() != expected or sha256_file(source).lower() != expected:
        raise PreparationError(f"receipt changed while copying: {source}")
    return {
        "source_path": str(source),
        "copied_path": str(destination),
        "sha256": expected,
        "bytes": destination.stat().st_size,
    }


def _relative_receipt_record(record: Mapping[str, Any], staging: Path) -> dict[str, Any]:
    result = dict(record)
    result["copied_path"] = Path(str(result["copied_path"])).relative_to(staging).as_posix()
    return result


def _cii_source_surface(value: str, field: str) -> str:
    """Render only the CII receipt's normalized ISO dates as its exact MD form."""
    if field not in {"balance_sheet_date", "approval_date"}:
        return value
    match = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", value)
    if not match:
        raise PreparationError(f"CII normalized date is not ISO-8601: {value!r}")
    year, month, day = match.groups()
    return f"{int(day)} tháng {int(month)} năm {year}"


def _validate_aat_receipts(
    transcript_path: Path | None,
    alignment_manifest_path: Path | None,
    independent_review_path: Path | None,
    *,
    source_row: Mapping[str, str],
    primary_documents: Sequence[Mapping[str, Any]],
) -> dict[str, Any] | None:
    """Bind the reviewed AAT page edits to the exact Markdown and frozen PDF map."""
    if transcript_path is None and alignment_manifest_path is None and independent_review_path is None:
        return None
    if transcript_path is None or alignment_manifest_path is None or independent_review_path is None:
        raise PreparationError("AAT transcript, frozen alignment manifest, and independent review receipt are required together")
    transcript, transcript_raw = read_json(transcript_path)
    alignment, alignment_raw = read_json(alignment_manifest_path)
    independent_review, independent_review_raw = read_json(independent_review_path)
    if transcript.get("schema") != SCHEMA_AAT_TRANSCRIPT or transcript.get("ticker") != "AAT":
        raise PreparationError("unsupported AAT reviewed-section transcript schema or ticker")
    if alignment.get("schema") != SCHEMA_AAT_ALIGNMENT:
        raise PreparationError("unsupported AAT frozen alignment manifest schema")
    if transcript.get("input_file") != source_row["file"] or transcript.get("input_sha256", "").lower() != source_row["sha256"].lower():
        raise PreparationError("AAT transcript is not bound to the exact original Markdown filename and hash")
    if sha256_bytes(transcript_raw) != EXPECTED_AAT_TRANSCRIPT_SHA256:
        raise PreparationError("AAT transcript hash is not the root-verified immutable receipt")
    if sha256_bytes(alignment_raw) != EXPECTED_AAT_ALIGNMENT_SHA256:
        raise PreparationError("AAT alignment hash is not the frozen reviewed artifact manifest")
    if sha256_bytes(independent_review_raw) != EXPECTED_AAT_ROOT_REVIEW_SHA256:
        raise PreparationError("AAT independent alignment-review hash is not the frozen root receipt")
    old_pdf = transcript.get("old_pdf", {})
    new_pdf = transcript.get("new_pdf", {})
    old_hash = str(old_pdf.get("sha256", "")).lower()
    new_hash = str(new_pdf.get("sha256", "")).lower()
    aat_pdf_docs = [doc for doc in primary_documents if str(doc.get("ticker", "")).upper() == "AAT"]
    if not any(str(doc.get("pdf_sha256", "")).lower() == old_hash for doc in aat_pdf_docs):
        raise PreparationError("AAT original PDF hash does not match the primary verification receipt")
    if not any(str(doc.get("pdf_sha256", "")).lower() == new_hash for doc in aat_pdf_docs):
        raise PreparationError("AAT corrected PDF hash does not match the primary verification receipt")
    manifest_inputs = {str(item.get("sha256", "")).lower(): item for item in alignment.get("inputs", [])}
    if old_hash not in manifest_inputs or new_hash not in manifest_inputs:
        raise PreparationError("AAT frozen alignment manifest is not bound to both PDF editions")
    related_transcripts = alignment.get("related_independent_review_artifacts", [])
    if not any(
        Path(str(item.get("path", ""))).name == transcript_path.name
        and str(item.get("sha256", "")).lower() == sha256_bytes(transcript_raw)
        for item in related_transcripts
    ):
        raise PreparationError("AAT alignment manifest does not freeze this reviewed transcript hash")
    crosswalk_record = next((
        item for item in alignment.get("artifacts", [])
        if Path(str(item.get("path", ""))).name == "aat_2026_q2_physical_page_crosswalk.json"
    ), None)
    if crosswalk_record is None:
        raise PreparationError("AAT frozen manifest does not list the page crosswalk artifact")
    crosswalk_path = Path(str(crosswalk_record.get("path", ""))).resolve()
    if not crosswalk_path.is_file() or sha256_file(crosswalk_path) != str(crosswalk_record.get("sha256", "")).lower():
        raise PreparationError("AAT physical page crosswalk is missing or its frozen hash differs")
    if sha256_file(crosswalk_path) != EXPECTED_AAT_CROSSWALK_SHA256:
        raise PreparationError("AAT physical page crosswalk is not the root-reviewed immutable artifact")
    crosswalk, crosswalk_raw = read_json(crosswalk_path)
    if crosswalk.get("schema") != "aat-pdf-physical-page-alignment/v1":
        raise PreparationError("unsupported AAT physical page crosswalk schema")
    crosswalk_sources = {str(item.get("sha256", "")).lower(): item for item in crosswalk.get("sources", [])}
    if old_hash not in crosswalk_sources or new_hash not in crosswalk_sources:
        raise PreparationError("AAT crosswalk source hashes do not match the two reviewed PDF editions")
    summary = crosswalk.get("summary", {})
    if (
        int(summary.get("original_pages", 0)) != int(old_pdf.get("page_count", 0))
        or int(summary.get("corrected_pages", 0)) != int(new_pdf.get("page_count", 0))
        or int(summary.get("mapped_pairs", 0)) != int(old_pdf.get("page_count", 0))
        or int(summary.get("removed_or_unmatched_original_pages", -1)) != 0
        or int(summary.get("exact_raster_and_extracted_content_matches_at_two_scales", 0)) != 50
        or int(summary.get("changed_visual_pages", 0)) != 1
    ):
        raise PreparationError("AAT crosswalk summary does not cover all original pages")
    mapping = crosswalk.get("old_to_new_physical_page_map", [])
    old_pages = int(old_pdf.get("page_count", 0))
    new_pages = int(new_pdf.get("page_count", 0))
    if len(mapping) != old_pages:
        raise PreparationError("AAT crosswalk is missing original page pairs")
    page_map: dict[int, int] = {}
    for pair in mapping:
        old_page = int(pair.get("original_physical_page", 0))
        new_page = int(pair.get("corrected_physical_page", 0))
        if old_page in page_map or new_page < 1 or new_page > new_pages or new_page in page_map.values():
            raise PreparationError("AAT crosswalk contains duplicate or out-of-range physical page mapping")
        page_map[old_page] = new_page
    if set(page_map) != set(range(1, old_pages + 1)):
        raise PreparationError("AAT crosswalk does not map every original physical page")
    exact_pairs = [
        pair for pair in mapping
        if pair.get("page_status") == "exact_rasters_two_scales_with_structural_differences"
    ]
    changed_pairs = [pair for pair in mapping if pair.get("page_status") == "changed_visual_page"]
    if len(exact_pairs) != 50 or len(changed_pairs) != 1:
        raise PreparationError("AAT crosswalk does not have the reviewed 50 exact pairs plus one changed page")
    for pair in exact_pairs:
        proof = pair.get("evidence", {})
        required_equal = (
            "render_equal_96_dpi", "render_equal_144_dpi", "normalized_text_equal",
            "embedded_image_pixels_equal", "page_geometry_equal",
        )
        if any(proof.get(key) is not True for key in required_equal):
            raise PreparationError(
                f"AAT inherited page pair {pair.get('original_physical_page')} lacks exact two-scale/text/image/geometry evidence"
            )
    if (
        int(changed_pairs[0].get("original_physical_page", 0)) != 4
        or int(changed_pairs[0].get("corrected_physical_page", 0)) != 6
    ):
        raise PreparationError("AAT crosswalk changed-page locator is not the reviewed old page 4 to new page 6")
    added_pages = sorted(set(range(1, new_pages + 1)) - set(page_map.values()))
    declared_added = crosswalk.get("added_or_unmatched_corrected_pages", [])
    declared_added_pages = sorted(int(item.get("corrected_physical_page", item.get("physical_page", 0))) for item in declared_added)
    if added_pages != declared_added_pages or added_pages != [1, 5]:
        raise PreparationError("AAT crosswalk added-page list does not match its physical mapping")
    inserted = transcript.get("insert_pages", [])
    inserted_pages = sorted(int(item.get("new_pdf_page", 0)) for item in inserted)
    if inserted_pages != added_pages:
        raise PreparationError("AAT transcript insert_pages do not exactly cover unmatched corrected pages")
    if len(inserted) != 2 or sorted(int(item.get("after_old_page", -1)) for item in inserted) != [0, 3]:
        raise PreparationError("AAT inserted pages must be anchored after old pages 0 and 3")
    if len(transcript.get("line_patches", [])) != 5:
        raise PreparationError("AAT transcript must have the five visually reviewed exact line patches")
    if transcript.get("source_notes_to_preserve") is None:
        raise PreparationError("AAT transcript must retain its source anomaly notes")
    if independent_review.get("schema") != "q2-root-aat-alignment-review/v1" or independent_review.get("status") != "reviewed_source_preparation_only":
        raise PreparationError("AAT independent review receipt has an unsupported schema or status")
    for section, expected_path, expected_hash in (
        ("transcript", transcript_path, EXPECTED_AAT_TRANSCRIPT_SHA256),
        ("alignment_manifest", alignment_manifest_path, EXPECTED_AAT_ALIGNMENT_SHA256),
        ("page_crosswalk", crosswalk_path, EXPECTED_AAT_CROSSWALK_SHA256),
    ):
        entry = independent_review.get(section, {})
        if Path(str(entry.get("path", ""))).name != expected_path.name or str(entry.get("sha256", "")).lower() != expected_hash:
            raise PreparationError(f"AAT independent review receipt does not bind {section}")
    input_markdown = independent_review.get("input_markdown", {})
    if Path(str(input_markdown.get("path", ""))).name != source_row["file"] or str(input_markdown.get("sha256", "")).lower() != source_row["sha256"].lower():
        raise PreparationError("AAT independent review receipt is not bound to the source Markdown")
    if independent_review.get("all_frozen_artifact_and_pdf_hashes_verified") is not True:
        raise PreparationError("AAT independent review did not verify all frozen evidence hashes")
    exact_map = sorted(
        [int(pair["original_physical_page"]), int(pair["corrected_physical_page"])]
        for pair in exact_pairs
    )
    independent_pairs = sorted([int(pair[0]), int(pair[1])] for pair in independent_review.get("exact_visual_page_pairs", []))
    if exact_map != independent_pairs:
        raise PreparationError("AAT independent review exact-page pairs disagree with the frozen crosswalk")
    if independent_review.get("changed_visual_page_pairs") != [[4, 6]] or independent_review.get("added_physical_pages") != [1, 5]:
        raise PreparationError("AAT independent review does not pin changed 4→6 and inserted pages 1/5")
    if int(independent_review.get("approved_transcript_line_patch_count", 0)) != 5:
        raise PreparationError("AAT independent review did not approve all five transcript patches")
    if sorted(independent_review.get("independent_visual_review_pages", [])) != [1, 4, 5, 6, 12]:
        raise PreparationError("AAT independent review page list differs from the reviewed pages")
    return {
        "transcript_path": str(transcript_path),
        "transcript_sha256": sha256_bytes(transcript_raw),
        "transcript_raw": transcript_raw,
        "alignment_manifest_path": str(alignment_manifest_path),
        "alignment_manifest_sha256": sha256_bytes(alignment_raw),
        "alignment_manifest_raw": alignment_raw,
        "crosswalk_path": str(crosswalk_path),
        "crosswalk_sha256": sha256_bytes(crosswalk_raw),
        "crosswalk_raw": crosswalk_raw,
        "independent_review_path": str(independent_review_path),
        "independent_review_sha256": sha256_bytes(independent_review_raw),
        "independent_review_raw": independent_review_raw,
        "independent_review": independent_review,
        "transcript": transcript,
        "crosswalk": crosswalk,
        "old_pdf_sha256": old_hash,
        "new_pdf_sha256": new_hash,
        "old_pdf_pages": old_pages,
        "new_pdf_pages": new_pages,
        "old_to_new_page_map": page_map,
        "added_pages": added_pages,
        "scope_limit": transcript.get("scope_limit"),
    }


def _build_aat_working_copy(
    source_text: str, receipt: Mapping[str, Any]
) -> tuple[str, list[dict[str, Any]], dict[str, Any]]:
    transcript = receipt["transcript"]
    crosswalk = receipt["crosswalk"]
    page_map: Mapping[int, int] = receipt["old_to_new_page_map"]
    line_patches: list[dict[str, Any]] = []
    original_lines = source_text.splitlines()
    helper_patches: list[dict[str, Any]] = []
    for item in transcript.get("line_patches", []):
        line_no = int(item["original_md_line"])
        before = _line_text(original_lines, line_no)
        if before != item.get("old_line"):
            raise PreparationError(f"AAT exact line anchor mismatch at original Markdown line {line_no}")
        original_pdf_page = item.get("original_pdf_page")
        new_pdf_page = item.get("new_pdf_page")
        if original_pdf_page is None:
            if new_pdf_page is not None:
                raise PreparationError("AAT frontmatter line patch must not assert a PDF page")
        elif page_map.get(int(original_pdf_page)) != int(new_pdf_page):
            raise PreparationError(f"AAT line patch page mapping mismatch at original line {line_no}")
        helper_patches.append({
            "line": line_no,
            "expected_before": before,
            "replacement_after": str(item["new_line"]),
            "context_before": original_lines[line_no - 2] if line_no > 1 else None,
            "context_after": original_lines[line_no] if line_no < len(original_lines) else None,
        })
        line_patches.append({
            "finding_id": str(item.get("field")),
            "original_locator": {"line": line_no, "pdf_page": original_pdf_page},
            "expected_before": before,
            "replacement_after": str(item["new_line"]),
            "new_pdf_page": new_pdf_page,
            "context_before": original_lines[line_no - 2] if line_no > 1 else None,
            "context_after": original_lines[line_no] if line_no < len(original_lines) else None,
        })
    patched_text, _ = apply_exact_line_patches(source_text, helper_patches)
    patched_parts = _line_parts(patched_text)
    page_marker = re.compile(r"^<!-- page: (\d+); source: page_(\d{3})\.png -->$")
    page_starts: list[tuple[int, int, int]] = []
    for index, (line, _ending) in enumerate(patched_parts):
        match = page_marker.fullmatch(line)
        if match:
            page_no = int(match.group(1))
            source_no = int(match.group(2))
            if page_no != source_no or page_no not in page_map:
                raise PreparationError(f"AAT original page marker is not in the exact crosswalk: {line}")
            page_starts.append((index, page_no, source_no))
    if len(page_starts) != int(receipt["old_pdf_pages"]) or [x[1] for x in page_starts] != list(range(1, int(receipt["old_pdf_pages"]) + 1)):
        raise PreparationError("AAT Markdown page markers do not enumerate the 51 old physical pages")
    page_blocks: list[tuple[int, list[tuple[str, str, int]]]] = []
    preamble = [(line, ending, index + 1) for index, (line, ending) in enumerate(patched_parts[:page_starts[0][0]])]
    for marker_index, (start, old_page, _source_page) in enumerate(page_starts):
        end = page_starts[marker_index + 1][0] if marker_index + 1 < len(page_starts) else len(patched_parts)
        block = [(line, ending, index + 1) for index, (line, ending) in enumerate(patched_parts[start:end], start=start)]
        page_blocks.append((old_page, block))
    if not patched_parts or not any(line.startswith("page_count:") for line, _ending in patched_parts[:12]):
        raise PreparationError("AAT source frontmatter page_count locator is missing")
    newline = next((ending for _line, ending in patched_parts if ending), "\n")
    insertions = {int(item["after_old_page"]): item for item in transcript.get("insert_pages", [])}
    output_parts: list[tuple[str, str, int | None]] = [(line, ending, old_line) for line, ending, old_line in preamble]
    page_line_map: dict[int, int] = {
        old_line_no: index + 1 for index, (_line, _ending, old_line_no) in enumerate(preamble)
    }
    page_rewrites: list[dict[str, Any]] = []
    page_marker_rewrites: list[dict[str, Any]] = []
    page_image_reference_rewrites: list[dict[str, Any]] = []
    inserted_page_mappings: list[dict[str, Any]] = []

    def append_inserted(item: Mapping[str, Any]) -> None:
        page = int(item["new_pdf_page"])
        marker = f"<!-- page: {page}; source: page_{page:03d}.png -->"
        start_line = len(output_parts) + 1
        output_parts.append((marker, newline, None))
        body = str(item.get("markdown_body", ""))
        body_lines = body.splitlines()
        for body_line in body_lines:
            if page_marker.fullmatch(body_line):
                raise PreparationError("AAT inserted page body must not contain a page marker")
            output_parts.append((body_line, newline, None))
        inserted_page_mappings.append({
            "page_status": "added_corrected_edition_page",
            "original_locator": {"after_original_physical_page": int(item["after_old_page"]), "source_pdf_sha256": receipt["old_pdf_sha256"]},
            "current_locator": {
                "physical_pdf_page": page,
                "markdown_page_marker_line": start_line,
                "markdown_page_start_line": start_line,
                "markdown_page_end_line": len(output_parts),
                "source_pdf_sha256": receipt["new_pdf_sha256"],
            },
            "transcribed_from_pdf_page": page,
        })

    if 0 in insertions:
        append_inserted(insertions[0])
    for old_page, block in page_blocks:
        new_page = int(page_map[old_page])
        current_marker_line = len(output_parts) + 1
        for block_index, (line, ending, old_line_no) in enumerate(block):
            if block_index == 0:
                marker = f"<!-- page: {new_page}; source: page_{new_page:03d}.png -->"
                if old_line_no is not None:
                    page_line_map[old_line_no] = len(output_parts) + 1
                page_marker_rewrites.append({
                    "original_locator": {"file": "AAT__2026-06-30__HN__QUARTERLY.md", "line": old_line_no, "physical_pdf_page": old_page},
                    "current_locator": {"line": len(output_parts) + 1, "physical_pdf_page": new_page},
                    "expected_before": line,
                    "replacement_after": marker,
                    "alignment_status": next((pair.get("alignment_status") for pair in crosswalk["old_to_new_physical_page_map"] if int(pair["original_physical_page"]) == old_page), None),
                    "page_status": next((pair.get("page_status") for pair in crosswalk["old_to_new_physical_page_map"] if int(pair["original_physical_page"]) == old_page), None),
                    "source_pdf_hashes": {"original": receipt["old_pdf_sha256"], "corrected": receipt["new_pdf_sha256"]},
                })
                output_parts.append((marker, ending or newline, old_line_no))
                continue
            def replace_page_ref(match: re.Match[str]) -> str:
                old_ref = int(match.group(1))
                if old_ref not in page_map:
                    raise PreparationError(f"AAT image page reference {old_ref} has no crosswalk mapping")
                new_ref = int(page_map[old_ref])
                page_image_reference_rewrites.append({
                    "original_locator": {"file": "AAT__2026-06-30__HN__QUARTERLY.md", "line": old_line_no, "physical_pdf_page": old_page},
                    "current_locator": {"line": len(output_parts) + 1, "physical_pdf_page": new_page},
                    "expected_before": match.group(0),
                    "replacement_after": f"page_{new_ref:03d}.png",
                    "referenced_original_page": old_ref,
                    "referenced_corrected_page": new_ref,
                    "source_pdf_hashes": {"original": receipt["old_pdf_sha256"], "corrected": receipt["new_pdf_sha256"]},
                })
                return f"page_{new_ref:03d}.png"
            rewritten = re.sub(r"page_(\d{3})\.png", replace_page_ref, line)
            if old_line_no is not None:
                page_line_map[old_line_no] = len(output_parts) + 1
            output_parts.append((rewritten, ending, old_line_no))
        page_rewrites.append({
            "original_physical_page": old_page,
            "corrected_physical_page": new_page,
            "alignment_status": next((pair.get("alignment_status") for pair in crosswalk["old_to_new_physical_page_map"] if int(pair["original_physical_page"]) == old_page), None),
            "page_status": next((pair.get("page_status") for pair in crosswalk["old_to_new_physical_page_map"] if int(pair["original_physical_page"]) == old_page), None),
            "original_marker_line": block[0][2],
            "corrected_marker_line": current_marker_line,
        })
        if old_page in insertions:
            append_inserted(insertions[old_page])
    if set(page_line_map.keys()) != set(range(1, len(patched_parts) + 1)):
        raise PreparationError("AAT page reconstruction lost one or more original Markdown lines")
    all_marker_numbers = [
        int(match.group(1))
        for line, _ending, _origin in output_parts
        if (match := page_marker.fullmatch(line))
    ]
    if all_marker_numbers != list(range(1, int(receipt["new_pdf_pages"]) + 1)):
        raise PreparationError("AAT reconstructed page markers are not the exact 1..53 corrected sequence")
    corrected_text = "".join(line + ending for line, ending, _origin in output_parts)
    if sha256_bytes(corrected_text.encode("utf-8")) == sha256_bytes(source_text.encode("utf-8")):
        raise PreparationError("AAT corrected working copy unexpectedly matches the old edition")
    for item in line_patches:
        old_line = int(item["original_locator"]["line"])
        item["current_locator"] = {
            "line": page_line_map[old_line],
            "pdf_page": item["new_pdf_page"],
        }
    for note in transcript.get("source_notes_to_preserve", []):
        old_page = int(note["original_pdf_page"])
        new_page = int(note["new_pdf_page"])
        if page_map.get(old_page) != new_page:
            raise PreparationError(f"AAT preserved-source note {note.get('id')} has a wrong page mapping")
        note_line = int(note["original_md_line"])
        note_text = _line_text(original_lines, note_line)
        if note.get("id") == "AAT-source-total-assets-code270":
            matches_source_row = (
                "TỔNG CỘNG TÀI SẢN" in note_text
                and re.search(r"\|\s*(?:\*\*)?270(?:\*\*)?\s*\|", note_text) is not None
            )
        else:
            tokens = [token.strip() for token in re.split(r"[—–]", str(note.get("source_text", ""))) if token.strip()]
            matches_source_row = all(token.casefold() in note_text.casefold() for token in tokens)
        if not matches_source_row:
            raise PreparationError(f"AAT preserved-source note {note.get('id')} does not match its original line")
    reconstruction = {
        "old_to_new_physical_page_map": [dict(item) for item in crosswalk["old_to_new_physical_page_map"]],
        "added_corrected_pages": [dict(item) for item in crosswalk.get("added_or_unmatched_corrected_pages", [])],
        "page_rewrites": page_rewrites,
        "page_marker_rewrites": page_marker_rewrites,
        "page_image_reference_rewrites": page_image_reference_rewrites,
        "inserted_page_mappings": inserted_page_mappings,
        "line_patches": line_patches,
        "source_notes_to_preserve": transcript.get("source_notes_to_preserve", []),
        "corrected_markdown_sha256": sha256_bytes(corrected_text.encode("utf-8")),
        "scope_limit": transcript.get("scope_limit"),
    }
    return corrected_text, line_patches, reconstruction


def _json_write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def _csv_write(path: Path, fieldnames: Sequence[str], rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    encoding = "utf-8-sig" if path.name == "status_vi.csv" else "utf-8"
    with path.open("w", encoding=encoding, newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(fieldnames), extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def prepare_corpus(
    *,
    input_dir: str | Path,
    verification_json: str | Path,
    inventory: str | Path,
    output_dir: str | Path,
    aat_transcript: str | Path | None = None,
    aat_alignment: str | Path | None = None,
    aat_independent_review: str | Path | None = None,
    structural_receipt_dir: str | Path | None = None,
    cii_verification_json: str | Path | None = None,
) -> dict[str, Any]:
    input_path = Path(input_dir).resolve()
    inventory_path = Path(inventory).resolve()
    verification_path = Path(verification_json).resolve()
    output_path = Path(output_dir).resolve()
    cii_path = Path(cii_verification_json).resolve() if cii_verification_json else None
    if os.path.lexists(output_path):
        raise PreparationError(f"output collision: destination already exists: {output_path}")
    if not input_path.is_dir():
        raise PreparationError(f"input directory does not exist: {input_path}")
    inventory_raw = inventory_path.read_bytes()
    inventory_file_hash = sha256_bytes(inventory_raw)
    inventory_rows, inventory_fields = _load_inventory(inventory_path, raw_bytes=inventory_raw)
    inventory_by_file = {row["file"]: row for row in inventory_rows}
    source_paths = {name: input_path / name for name in inventory_by_file}
    md_files = sorted(p.name for p in input_path.iterdir() if p.is_file() and p.suffix.lower() == ".md")
    if set(md_files) != set(inventory_by_file):
        raise PreparationError("input directory Markdown filenames do not exactly match the 50-row inventory")
    source_bytes: dict[str, bytes] = {}
    source_texts: dict[str, str] = {}
    for filename, source in source_paths.items():
        if source.is_symlink():
            raise PreparationError(f"source Markdown must not be a symlink: {filename}")
        raw = source.read_bytes()
        actual = sha256_bytes(raw)
        expected = inventory_by_file[filename]["sha256"].lower()
        if actual != expected:
            raise PreparationError(f"source hash mismatch for {filename}: expected {expected}, got {actual}")
        try:
            source_texts[filename] = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise PreparationError(f"source Markdown is not UTF-8: {filename}") from exc
        source_bytes[filename] = raw

    primary, primary_raw = read_json(verification_path)
    if sha256_bytes(primary_raw) != EXPECTED_PRIMARY_VERIFICATION_SHA256:
        raise PreparationError("primary verification receipt hash differs from the frozen audit")
    if primary.get("schema") != "q2-full-rescan-primary-visual-review/v1":
        raise PreparationError("unsupported primary verification receipt schema")
    primary_documents = primary.get("documents")
    if not isinstance(primary_documents, list):
        raise PreparationError("primary verification receipt has no documents array")
    primary_by_ticker: dict[str, list[dict[str, Any]]] = {}
    for document in primary_documents:
        filename = Path(str(document.get("md_file", ""))).name
        row = inventory_by_file.get(filename)
        if row is None:
            raise PreparationError(f"primary receipt references unknown source Markdown: {filename}")
        if str(document.get("md_sha256", "")).lower() != row["sha256"].lower():
            raise PreparationError(f"primary receipt source hash mismatch for {filename}")
        ticker = str(document.get("ticker", row.get("ticker", ""))).upper()
        primary_by_ticker.setdefault(ticker, []).append(document)

    cii_receipt: dict[str, Any] | None = None
    cii_raw: bytes | None = None
    if cii_path is None:
        cii_path = verification_path.parent.parent / "q2_cii_identity_verification_20261003" / "verification.json"
    if cii_path.is_file():
        cii_receipt, cii_raw = read_json(cii_path)
        if sha256_bytes(cii_raw) != EXPECTED_CII_VERIFICATION_SHA256:
            raise PreparationError("older CII identity receipt hash differs from the frozen verification")
        if cii_receipt.get("schema") != "cii-source-identity-verification/v1":
            raise PreparationError("unsupported older CII identity receipt schema")
        cii_filename = Path(str(cii_receipt.get("input", {}).get("path", ""))).name
        cii_row = inventory_by_file.get(cii_filename)
        if cii_row is None or str(cii_receipt.get("input", {}).get("sha256", "")).lower() != cii_row["sha256"].lower():
            raise PreparationError("older CII identity receipt is not bound to the inventoried CII source")
    else:
        raise PreparationError("required older CII identity verification receipt is missing")

    aat_row = inventory_by_file.get("AAT__2026-06-30__HN__QUARTERLY.md")
    if aat_row is None:
        raise PreparationError("AAT source missing from inventory")
    aat_receipt = _validate_aat_receipts(
        Path(aat_transcript).resolve() if aat_transcript else None,
        Path(aat_alignment).resolve() if aat_alignment else None,
        Path(aat_independent_review).resolve() if aat_independent_review else None,
        source_row=aat_row,
        primary_documents=primary_documents,
    )
    corrected_aat: str | None = None
    aat_patch_journal: list[dict[str, Any]] = []
    aat_reconstruction: dict[str, Any] | None = None
    if aat_receipt is not None:
        corrected_aat, aat_patch_journal, aat_reconstruction = _build_aat_working_copy(
            source_texts[aat_row["file"]], aat_receipt
        )
    aat_page_review_sets: dict[str, Any] | None = None
    if aat_receipt is not None:
        primary_pages_by_pdf: dict[str, dict[str, Any]] = {}
        for document in primary_by_ticker.get("AAT", []):
            pdf_hash = str(document.get("pdf_sha256", "")).lower()
            pages_raw = document.get(
                "visually_inspected_pdf_pages_including_previous_verification",
                document.get("visually_inspected_pdf_pages", []),
            )
            if not re.fullmatch(r"[0-9a-f]{64}", pdf_hash) or not isinstance(pages_raw, list):
                raise PreparationError("AAT primary receipt has an invalid PDF hash or reviewed-page list")
            pages = sorted({int(page) for page in pages_raw})
            if any(page < 1 or page > int(document.get("pdf_page_count", 0)) for page in pages):
                raise PreparationError("AAT primary receipt has an out-of-range reviewed page")
            if pdf_hash in primary_pages_by_pdf:
                raise PreparationError("AAT primary receipt repeats a PDF edition")
            primary_pages_by_pdf[pdf_hash] = {
                "edition": str(document.get("edition", "")),
                "pdf_sha256": pdf_hash,
                "pages": pages,
            }
        old_hash = aat_receipt["old_pdf_sha256"]
        new_hash = aat_receipt["new_pdf_sha256"]
        if old_hash not in primary_pages_by_pdf or new_hash not in primary_pages_by_pdf:
            raise PreparationError("AAT primary reviewed-page sets do not cover both PDF editions")
        independent_pages = sorted(
            int(page) for page in aat_receipt["independent_review"].get("independent_visual_review_pages", [])
        )
        if len(independent_pages) != len(set(independent_pages)) or any(
            page < 1 or page > aat_receipt["new_pdf_pages"] for page in independent_pages
        ):
            raise PreparationError("AAT independent corrected-PDF review has invalid page locators")
        independent_record = {
            "edition": str(aat_receipt["transcript"]["new_pdf"]["edition"]),
            "pdf_sha256": new_hash,
            "pages": independent_pages,
        }
        union_by_edition: list[dict[str, Any]] = []
        for pdf_hash in (old_hash, new_hash):
            primary_record = primary_pages_by_pdf[pdf_hash]
            independent_record_for_edition = independent_record if pdf_hash == new_hash else None
            union_pages = sorted(set(primary_record["pages"]) | set(
                independent_record_for_edition["pages"] if independent_record_for_edition else []
            ))
            union_by_edition.append({
                "edition": primary_record["edition"],
                "pdf_sha256": pdf_hash,
                "pages": union_pages,
                "review_sources": ["primary_verification"] + (
                    ["independent_corrected_pdf_review"] if independent_record_for_edition else []
                ),
            })
        aat_page_review_sets = {
            "primary_reviewed_pdf_pages": [primary_pages_by_pdf[old_hash], primary_pages_by_pdf[new_hash]],
            "independent_corrected_pdf_reviewed_pages": independent_record,
            "reviewed_page_union_by_edition": union_by_edition,
        }

    aat_receipt_summary = None if aat_receipt is None else {
        "transcript_path": aat_receipt["transcript_path"],
        "transcript_sha256": aat_receipt["transcript_sha256"],
        "alignment_manifest_path": aat_receipt["alignment_manifest_path"],
        "alignment_manifest_sha256": aat_receipt["alignment_manifest_sha256"],
        "crosswalk_path": aat_receipt["crosswalk_path"],
        "crosswalk_sha256": aat_receipt["crosswalk_sha256"],
        "independent_review_path": aat_receipt["independent_review_path"],
        "independent_review_sha256": aat_receipt["independent_review_sha256"],
        "source_markdown_sha256": aat_row["sha256"],
        "source_pdf_sha256": aat_receipt["old_pdf_sha256"],
        "corrected_pdf_sha256": aat_receipt["new_pdf_sha256"],
        "source_edition": aat_receipt["transcript"]["old_pdf"]["edition"],
        "corrected_edition": aat_receipt["transcript"]["new_pdf"]["edition"],
        "source_pdf_pages": aat_receipt["old_pdf_pages"],
        "corrected_pdf_pages": aat_receipt["new_pdf_pages"],
        "page_review_sets": aat_page_review_sets,
        "reconstruction": aat_reconstruction,
    }

    structure_dir = Path(structural_receipt_dir).resolve() if structural_receipt_dir else verification_path.parent
    structural_patches_by_ticker, structural_evidence = _load_structural_patches(
        structural_receipt_dir=structure_dir,
        inventory_by_file=inventory_by_file,
        source_texts=source_texts,
    )

    patches_by_file: dict[str, list[dict[str, Any]]] = {name: [] for name in inventory_by_file}
    annotations_by_ticker: dict[str, list[dict[str, Any]]] = {}
    for ticker, documents in primary_by_ticker.items():
        for document in documents:
            filename = Path(str(document["md_file"])).name
            for finding in document.get("findings", []):
                annotations_by_ticker.setdefault(ticker, []).append({
                    "finding_id": finding.get("id"),
                    "status": finding.get("status"),
                    "field": finding.get("field"),
                    "finding": finding.get("finding"),
                    "impact": finding.get("impact"),
                    "md_lines": finding.get("md_lines", []),
                    "pdf_pages": finding.get("pdf_pages", []),
                })
                if finding.get("status") != "confirmed_md_transcription_error":
                    continue
                md_lines = finding.get("md_lines")
                if not isinstance(md_lines, list) or not md_lines:
                    raise PreparationError(f"confirmed finding {finding.get('id')} has no Markdown locators")
                old_value = str(finding.get("md_value", ""))
                new_value = str(finding.get("pdf_value", ""))
                pages = finding.get("pdf_pages", [])
                source_pdf = {
                    "filename": Path(str(document.get("pdf_file", ""))).name,
                    "sha256": document.get("pdf_sha256"),
                    "page_count": document.get("pdf_page_count"),
                    "pages": pages,
                    "landing_page": document.get("publisher_landing"),
                    "attachment": document.get("publisher_attachment"),
                }
                for index, line_no in enumerate(md_lines):
                    patch = _exact_substring_patch(
                        text=source_texts[filename],
                        line_no=int(line_no),
                        old_value=old_value,
                        new_value=new_value,
                        finding_id=str(finding.get("id")),
                        ticker=ticker,
                        source_filename=filename,
                        source_pdf=source_pdf,
                        source_hash=inventory_by_file[filename]["sha256"],
                    )
                    if pages:
                        patch["source_pdf"]["page"] = pages[min(index, len(pages) - 1)]
                    patches_by_file[filename].append(patch)

    for finding in cii_receipt.get("findings", []):
        filename = Path(str(cii_receipt["input"]["path"])).name
        page = finding.get("pdf_page")
        field = str(finding.get("field", ""))
        source_old = str(finding["md_value"])
        source_new = str(finding["verified_value"])
        source_pdf = {
            "filename": Path(str(cii_receipt["primary_pdf"]["path"])).name,
            "sha256": cii_receipt["primary_pdf"]["sha256"],
            "page_count": cii_receipt["primary_pdf"]["pages"],
            "page": page,
            "landing_page": cii_receipt["primary_pdf"].get("source_landing_page"),
            "attachment": cii_receipt["primary_pdf"].get("publisher_attachment"),
        }
        ticker = "CII"
        annotations_by_ticker.setdefault(ticker, []).append({
            "finding_id": f"CII-identity-{finding.get('field')}-line-{finding.get('md_line')}",
            "status": "confirmed_md_transcription_error",
            "field": finding.get("field"),
            "md_lines": [finding.get("md_line")],
            "pdf_pages": [page],
            "finding": finding.get("finding"),
            "receipt_old_value": source_old,
            "receipt_new_value": source_new,
        })
        field = str(finding.get("field", ""))
        source_old = str(finding["md_value"])
        source_new = str(finding["verified_value"])
        patches_by_file[filename].append(_exact_substring_patch(
            text=source_texts[filename],
            line_no=int(finding["md_line"]),
            old_value=_cii_source_surface(source_old, field),
            new_value=_cii_source_surface(source_new, field),
            finding_id=f"CII-identity-{finding.get('field')}-line-{finding.get('md_line')}",
            ticker=ticker,
            source_filename=filename,
            source_pdf=source_pdf,
            source_hash=inventory_by_file[filename]["sha256"],
        ))

    for ticker, patches in structural_patches_by_ticker.items():
        row = next((row for row in inventory_rows if row.get("ticker", "").upper() == ticker), None)
        if row is None:
            raise PreparationError(f"missing inventory row for structural patch {ticker}")
        patches_by_file[row["file"]].extend(patches)

    abs_file = "ABS__2026-06-30__SINGLE__QUARTERLY.md"
    abs_docs = primary_by_ticker.get("ABS", [])
    abs_findings = [f for d in abs_docs for f in d.get("findings", []) if f.get("id") == "ABS-source-omitted-other-expense-H1"]
    if len(abs_findings) != 1:
        raise PreparationError("ABS missing-amount receipt must identify exactly one code32 finding")
    abs_finding = abs_findings[0]
    patches_by_file[abs_file].append(_table_cell_blank_patch(
        text=source_texts[abs_file],
        line_no=int(abs_finding["md_lines"][1]),
        cell_index=5,
        expected_cell="-",
        finding_id=str(abs_finding["id"]),
        ticker="ABS",
        source_filename=abs_file,
        source_hash=inventory_by_file[abs_file]["sha256"],
        source_pdf={
            "filename": Path(str(abs_docs[0].get("pdf_file", ""))).name,
            "sha256": abs_docs[0].get("pdf_sha256"),
            "page_count": abs_docs[0].get("pdf_page_count"),
            "pages": abs_finding.get("pdf_pages", []),
            "page": abs_finding.get("pdf_pages", [None])[0],
            "landing_page": abs_docs[0].get("publisher_landing"),
            "attachment": abs_docs[0].get("publisher_attachment"),
        },
    ))

    expected_edit_counts = {"CII": 10, "BMP": 6, "CCL": 13, "ABT": 9}
    actual_edit_counts: dict[str, int] = {}
    for filename, source_patches in patches_by_file.items():
        ticker = inventory_by_file[filename].get("ticker", Path(filename).stem.split("_")[0]).upper()
        actual_edit_counts[ticker] = actual_edit_counts.get(ticker, 0) + len(source_patches)
    if any(actual_edit_counts.get(ticker, 0) != expected for ticker, expected in expected_edit_counts.items()):
        raise PreparationError(f"confirmed transcription edit counts differ from reviewed values: {actual_edit_counts}")
    if sum(len(source_patches) for source_patches in structural_patches_by_ticker.values()) != 6:
        raise PreparationError("expected exactly six receipt-backed BID/CDC separator fixes")
    if len(patches_by_file[abs_file]) != 1 or len(patches_by_file["BID__2026-06-30__HN__INTERIM_REVIEWED.md"]) != 5 or len(patches_by_file["CDC__2026-06-30__HN__QUARTERLY.md"]) != 1:
        raise PreparationError("targeted ABS/BID/CDC patch counts differ from review receipt")

    before_source_hashes = {filename: sha256_bytes(raw) for filename, raw in source_bytes.items()}
    output_path.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{output_path.name}.staging-", dir=output_path.parent))
    try:
        receipt_records: list[dict[str, Any]] = []
        copied_primary = _relative_receipt_record(
            _copy_receipt(
                verification_path,
                staging / "receipts" / "primary_verification.json",
                sha256_bytes(primary_raw),
            ), staging
        )
        receipt_records.append(copied_primary)
        copied_cii = _relative_receipt_record(
            _copy_receipt(
                cii_path,
                staging / "receipts" / "cii_identity_verification.json",
                sha256_bytes(cii_raw or b""),
            ), staging
        )
        receipt_records.append(copied_cii)
        receipt_records.append(_relative_receipt_record(
            _copy_receipt(
                source_paths[aat_row["file"]],
                staging / "receipts" / "original_md" / aat_row["file"],
                aat_row["sha256"],
            ),
            staging,
        ))

        pdf_receipts: dict[str, dict[str, Any]] = {}
        pdf_sources: dict[str, tuple[Path, str]] = {}
        for document in primary_documents:
            pdf_name = document.get("pdf_file")
            pdf_hash = document.get("pdf_sha256")
            if not pdf_name or not pdf_hash:
                continue
            source_pdf = Path(str(pdf_name)).resolve()
            key = str(pdf_hash).lower()
            previous = pdf_sources.get(key)
            if previous and previous[0] != source_pdf and sha256_file(source_pdf) != key:
                raise PreparationError(f"primary PDF hash reference conflict for {pdf_name}")
            pdf_sources[key] = (source_pdf, Path(str(pdf_name)).name)
        primary_pdf = cii_receipt["primary_pdf"]
        cii_pdf_path = Path(str(primary_pdf["path"])).resolve()
        pdf_sources[str(primary_pdf["sha256"]).lower()] = (cii_pdf_path, cii_pdf_path.name)
        for pdf_hash, (source_pdf, pdf_name) in sorted(pdf_sources.items()):
            archived_name = f"{pdf_hash[:12]}__{Path(pdf_name).name}"
            record = _relative_receipt_record(
                _copy_receipt(source_pdf, staging / "receipts" / "primary_pdfs" / archived_name, pdf_hash), staging
            )
            pdf_receipts[pdf_hash] = record
            receipt_records.append(record)

        if aat_receipt is not None:
            aat_receipt_specs = (
                ("transcript_path", "transcript_sha256", "aat_reviewed_sections.json"),
                ("alignment_manifest_path", "alignment_manifest_sha256", "aat_alignment_frozen_manifest.json"),
                ("crosswalk_path", "crosswalk_sha256", "aat_physical_page_crosswalk.json"),
                ("independent_review_path", "independent_review_sha256", "root_aat_alignment_review.json"),
            )
            for source_key, hash_key, archive_name in aat_receipt_specs:
                receipt_records.append(_relative_receipt_record(
                    _copy_receipt(
                        Path(str(aat_receipt[source_key])),
                        staging / "receipts" / "aat" / archive_name,
                        str(aat_receipt[hash_key]),
                    ),
                    staging,
                ))

        structural_receipts: dict[str, dict[str, Any]] = {}
        for ticker in SEPARATOR_TICKERS:
            source = structure_dir / "per_file" / f"{ticker}.json"
            destination = staging / "receipts" / "structural" / source.name
            structural_receipts[ticker] = _relative_receipt_record(
                _copy_receipt(source, destination, str(structural_evidence[ticker]["receipt_sha256"])), staging
            )
            receipt_records.append(structural_receipts[ticker])

        report_entries: list[dict[str, Any]] = []
        patch_journal: list[dict[str, Any]] = []
        all_inventory_rows: list[dict[str, str]] = []
        ready_inventory_rows: list[dict[str, str]] = []
        review_inventory_rows: list[dict[str, str]] = []
        status_rows: list[dict[str, Any]] = []
        source_archive_rows: list[dict[str, Any]] = []

        for source_row in inventory_rows:
            filename = source_row["file"]
            ticker = source_row.get("ticker", Path(filename).stem.split("_")[0]).upper()
            patches = sorted(patches_by_file[filename], key=lambda item: int(item["line"]))
            source_text = source_texts[filename]
            edited_text, _helper_journal = apply_exact_line_patches(source_text, patches)
            if ticker == "AAT" and corrected_aat is not None:
                edited_text = corrected_aat
            reasons = list(HELD_TICKER_REASONS.get(ticker, []))
            if ticker == "AAT" and aat_receipt is None:
                reasons.extend([
                    "aat_corrected_edition_transcript_pending",
                    "aat_alignment_missing",
                    "aat_independent_alignment_review_missing",
                ])
            disposition = "review_required" if reasons else "ready"
            folder = "review_required" if disposition == "review_required" else "ready"
            output_file = staging / folder / filename
            output_file.parent.mkdir(parents=True, exist_ok=True)
            output_bytes = edited_text.encode("utf-8")
            output_file.write_bytes(output_bytes)
            output_hash = sha256_bytes(output_bytes)
            report_docs = primary_by_ticker.get(ticker, [])
            source_document_records: list[dict[str, Any]] = []
            for document in report_docs:
                pdf_hash = str(document.get("pdf_sha256", "")).lower()
                pdf_record = pdf_receipts.get(pdf_hash)
                source_document_records.append({
                    "edition": document.get("edition"),
                    "source_filename": Path(str(document.get("md_file", ""))).name,
                    "source_markdown_sha256": document.get("md_sha256"),
                    "pdf_filename": Path(str(document.get("pdf_file", ""))).name,
                    "pdf_sha256": document.get("pdf_sha256"),
                    "pdf_page_count": document.get("pdf_page_count"),
                    "visually_inspected_pdf_pages": document.get("visually_inspected_pdf_pages_including_previous_verification", document.get("visually_inspected_pdf_pages", [])),
                    "receipt_copy": pdf_record.get("copied_path") if pdf_record else None,
                    "finding_ids": [finding.get("id") for finding in document.get("findings", [])],
                })
                if ticker == "AAT" and aat_page_review_sets is not None:
                    pdf_hash = str(document.get("pdf_sha256", "")).lower()
                    primary_set = next(
                        item for item in aat_page_review_sets["primary_reviewed_pdf_pages"]
                        if item["pdf_sha256"] == pdf_hash
                    )
                    independent_set = aat_page_review_sets["independent_corrected_pdf_reviewed_pages"]
                    union_set = next(
                        item for item in aat_page_review_sets["reviewed_page_union_by_edition"]
                        if item["pdf_sha256"] == pdf_hash
                    )
                    source_document_records[-1].update({
                        "primary_reviewed_pages": primary_set["pages"],
                        "primary_reviewed_pages_edition": primary_set["edition"],
                        "primary_reviewed_pages_pdf_sha256": pdf_hash,
                        "independent_corrected_pdf_reviewed_pages": (
                            independent_set["pages"] if pdf_hash == independent_set["pdf_sha256"] else []
                        ),
                        "independent_corrected_pdf_reviewed_pages_sha256": independent_set["pdf_sha256"],
                        "reviewed_page_union": union_set["pages"],
                        "reviewed_page_union_edition": union_set["edition"],
                        "reviewed_page_union_pdf_sha256": pdf_hash,
                    })
            report_patch_journal: list[dict[str, Any]] = []
            for patch in patches:
                before_context, after_context = _context(patches, int(patch["line"]))
                if patch.get("context_before") is not None and patch.get("context_after") is not None:
                    before_context, after_context = patch.get("context_before"), patch.get("context_after")
                journal_entry = {
                    "ticker": ticker,
                    "finding_id": patch["finding_id"],
                    "source_filename": filename,
                    "source_sha256": source_row["sha256"],
                    "original_locator": {"file": filename, "line": patch.get("original_line", patch["line"])},
                    "current_locator": {"file": f"{folder}/{filename}", "line": int(patch["line"])},
                    "expected_before": patch["expected_before"],
                    "replacement_after": patch["replacement_after"],
                    "context_before": before_context,
                    "context_after": after_context,
                    "source_pdf": patch.get("source_pdf"),
                    "structural_evidence": patch.get("structural_evidence"),
                    "cell_index_zero_based": patch.get("cell_index_zero_based"),
                    "expected_cell_before": patch.get("expected_cell_before"),
                    "cell_after": patch.get("cell_after"),
                    "replacement_document_sha256": patch.get("replacement_document_sha256"),
                    "supersession": patch.get("supersession"),
                }
                report_patch_journal.append(journal_entry)
                patch_journal.append(journal_entry)
            if ticker == "AAT" and aat_receipt is not None:
                for patch in aat_patch_journal:
                    journal_entry = {
                        "ticker": "AAT",
                        "finding_id": patch["finding_id"],
                        "source_filename": filename,
                        "source_sha256": source_row["sha256"],
                        "original_locator": {"file": filename, **patch["original_locator"]},
                        "current_locator": {"file": f"{folder}/{filename}", **patch["current_locator"]},
                        "expected_before": patch["expected_before"],
                        "replacement_after": patch["replacement_after"],
                        "context_before": patch.get("context_before"),
                        "context_after": patch.get("context_after"),
                        "source_pdf": {
                            "filename": Path(str(aat_receipt["transcript"]["new_pdf"]["path"])).name,
                            "sha256": aat_receipt["new_pdf_sha256"],
                            "page_count": aat_receipt["new_pdf_pages"],
                            "page": patch.get("new_pdf_page"),
                        },
                        "supersession": {
                            "source_edition": aat_receipt["transcript"]["old_pdf"]["edition"],
                            "corrected_edition": aat_receipt["transcript"]["new_pdf"]["edition"],
                            "source_markdown_sha256": source_row["sha256"],
                            "source_pdf_sha256": aat_receipt["old_pdf_sha256"],
                            "corrected_pdf_sha256": aat_receipt["new_pdf_sha256"],
                        },
                    }
                    report_patch_journal.append(journal_entry)
                    patch_journal.append(journal_entry)
            quality_annotations = annotations_by_ticker.get(ticker, [])
            if ticker == "AAT" and aat_receipt is not None:
                quality_annotations.append({
                    "finding_id": "AAT-official-correction-integrated",
                    "status": "verified_superseding_source_edition",
                    "edition": aat_receipt["transcript"]["new_pdf"]["edition"],
                    "source_pdf_sha256": aat_receipt["new_pdf_sha256"],
                    "changed_pdf_pages": aat_receipt["added_pages"] + [
                        int(pair["corrected_physical_page"])
                        for pair in aat_receipt["crosswalk"]["old_to_new_physical_page_map"]
                        if pair.get("page_status") == "changed_visual_page"
                    ],
                    "supersedes_source_sha256": source_row["sha256"],
                    "source_notes_to_preserve": aat_reconstruction["source_notes_to_preserve"] if aat_reconstruction else [],
                    "alignment_scope_limit": aat_receipt["scope_limit"],
                })
            report_entry = {
                "ticker": ticker,
                "source_filename": filename,
                "source_sha256": source_row["sha256"],
                "output_path": f"{folder}/{filename}",
                "output_sha256": output_hash,
                "disposition": disposition,
                "review_reasons": reasons,
                "applied_patches": report_patch_journal,
                "source_documents": source_document_records,
                "quality_annotations": quality_annotations,
                "preparation_scope_note": "Ready means preparation checks passed only; it is not graph admission or full-PDF certification.",
            }
            report_entries.append(report_entry)
            updated_row = dict(source_row)
            updated_row["sha256"] = output_hash
            if ticker == "AAT" and aat_receipt is not None:
                updated_row["pages"] = str(aat_receipt["new_pdf_pages"])
            all_inventory_rows.append(updated_row)
            if disposition == "ready":
                ready_inventory_rows.append(updated_row)
            else:
                review_inventory_rows.append(updated_row)
            status_rows.append({
                "Mã": ticker,
                "Tệp nguồn": filename,
                "SHA-256 nguồn": source_row["sha256"],
                "Trạng thái chuẩn bị": disposition,
                "Đường dẫn bản làm việc": f"{folder}/{filename}",
                "SHA-256 bản làm việc": output_hash,
                "Lý do rà soát": "; ".join(reasons),
                "Số chỉnh sửa có kiểm chứng": len(report_patch_journal),
            })
            source_archive_rows.append({
                "ticker": ticker,
                "source_filename": filename,
                "original_path": str(source_paths[filename]),
                "original_sha256": source_row["sha256"],
                "prepared_path": f"{folder}/{filename}",
                "prepared_sha256": output_hash,
                "disposition": disposition,
            })

        # Preserve a copy of the exact inventory rows, changing only hash/page
        # count for the reviewed working copy as appropriate.
        _csv_write(staging / "ready" / "inventory.csv", inventory_fields, ready_inventory_rows)
        _csv_write(staging / "review_required" / "inventory.csv", inventory_fields, review_inventory_rows)
        _csv_write(staging / "prepared_inventory.csv", inventory_fields, all_inventory_rows)
        _csv_write(
            staging / "status_vi.csv",
            ["Mã", "Tệp nguồn", "SHA-256 nguồn", "Trạng thái chuẩn bị", "Đường dẫn bản làm việc", "SHA-256 bản làm việc", "Lý do rà soát", "Số chỉnh sửa có kiểm chứng"],
            status_rows,
        )
        _csv_write(
            staging / "source_archive.csv",
            ["ticker", "source_filename", "original_path", "original_sha256", "prepared_path", "prepared_sha256", "disposition"],
            source_archive_rows,
        )
        _json_write(staging / "patch_journal.json", {
            "schema": SCHEMA_JOURNAL,
            "patch_count": len(patch_journal),
            "page_mapping_count": len(aat_reconstruction["page_marker_rewrites"]) if aat_reconstruction else 0,
            "inserted_page_count": len(aat_reconstruction["added_corrected_pages"]) if aat_reconstruction else 0,
            "patches": patch_journal,
            "page_mappings": aat_reconstruction["page_marker_rewrites"] if aat_reconstruction else [],
            "page_image_reference_rewrites": aat_reconstruction["page_image_reference_rewrites"] if aat_reconstruction else [],
            "inserted_pages": aat_reconstruction["added_corrected_pages"] if aat_reconstruction else [],
        })

        # Recheck originals after all copying and editing; the preparation run
        # must never alter its input corpus.
        for filename, source in source_paths.items():
            if sha256_file(source) != before_source_hashes[filename]:
                raise PreparationError(f"original source changed during preparation: {filename}")

        generated_artifacts: list[dict[str, Any]] = []
        for path in sorted(staging.rglob("*")):
            if path.is_file():
                generated_artifacts.append({
                    "path": path.relative_to(staging).as_posix(),
                    "sha256": sha256_file(path),
                    "bytes": path.stat().st_size,
                })
        summary = {
            "ready_count": sum(1 for report in report_entries if report["disposition"] == "ready"),
            "review_required_count": sum(1 for report in report_entries if report["disposition"] == "review_required"),
            "patch_count": len(patch_journal),
            "page_mapping_count": len(aat_reconstruction["page_marker_rewrites"]) if aat_reconstruction else 0,
            "inserted_page_count": len(aat_reconstruction["added_corrected_pages"]) if aat_reconstruction else 0,
        }
        manifest = {
            "schema": SCHEMA_MANIFEST,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "summary": summary,
            "sources": {
                "input_directory": str(input_path),
                "inventory_file": str(inventory_path),
                "inventory_sha256": inventory_file_hash,
                "primary_verification_file": str(verification_path),
                "primary_verification_sha256": sha256_bytes(primary_raw),
                "cii_identity_verification_file": str(cii_path),
                "cii_identity_verification_sha256": sha256_bytes(cii_raw or b""),
                "structural_receipts": structural_evidence,
                "primary_pdf_receipts": pdf_receipts,
                "aat_receipts": aat_receipt_summary,
                "original_hashes_reverified_after_preparation": True,
            },
            "immutable_receipts": receipt_records,
            "generated_artifacts": generated_artifacts,
            "reports": report_entries,
            "limits": [
                "A ready disposition means source hash and preparation checks passed; it does not certify every PDF page.",
                "AAN and ACG published arithmetic/formula values are preserved without calculated substitutions.",
                "ABS code32 H1 is blank/unknown in the prepared copy; no amount is inferred.",
                "BTT remains held pending issuer PDF comparison.",
                "No database, production backend, or graph admission was accessed by this preparation tool.",
            ],
        }
        _json_write(staging / "manifest.json", manifest)
        manifest_hash = sha256_file(staging / "manifest.json")
        (staging / "manifest.sha256").write_text(f"{manifest_hash}  manifest.json\n", encoding="ascii", newline="\n")
        if os.path.lexists(output_path):
            raise PreparationError(f"output collision appeared during preparation: {output_path}")
        os.replace(staging, output_path)
        return {**summary, "output_dir": str(output_path), "manifest_sha256": manifest_hash}
    except Exception:
        if staging.exists():
            shutil.rmtree(staging)
        raise


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", required=True, type=Path)
    parser.add_argument("--verification-json", required=True, type=Path)
    parser.add_argument("--inventory", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--aat-transcript", type=Path)
    parser.add_argument("--aat-alignment", type=Path)
    parser.add_argument("--aat-independent-review", type=Path)
    parser.add_argument("--structural-receipt-dir", type=Path)
    parser.add_argument("--cii-verification-json", type=Path)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        result = prepare_corpus(
            input_dir=args.input_dir,
            verification_json=args.verification_json,
            inventory=args.inventory,
            output_dir=args.output_dir,
            aat_transcript=args.aat_transcript,
            aat_alignment=args.aat_alignment,
            aat_independent_review=args.aat_independent_review,
            structural_receipt_dir=args.structural_receipt_dir,
            cii_verification_json=args.cii_verification_json,
        )
    except (OSError, PreparationError) as exc:
        print(f"prepare_q2_corpus: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
