"""Regression tests for exact, review-bound Q2 corpus preparation."""

from __future__ import annotations

import sys
import csv
import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPOSITORY_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
BACKEND_DIR = REPOSITORY_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import prepare_q2_corpus  # noqa: E402
from ai_knowledge.application.canonical_table_parser import (  # noqa: E402
    infer_header_depth,
    parse_markdown_grid,
)


INPUT_DIR = Path(os.environ.get(
    "Q2_PREP_TEST_INPUT_DIR",
    r"C:\Users\PC\Downloads\drive-download-20261002T113655Z-1-001",
))
PRIMARY_RECEIPT = REPOSITORY_ROOT / "output" / "q2_full_rescan_20261003" / "primary_verification.json"
INVENTORY = REPOSITORY_ROOT / "output" / "q2_preintegration_audit_20261002" / "inventory.csv"
STRUCTURAL_RECEIPTS = REPOSITORY_ROOT / "output" / "q2_full_rescan_20261003"
CII_RECEIPT = REPOSITORY_ROOT / "output" / "q2_cii_identity_verification_20261003" / "verification.json"
AAT_TRANSCRIPT = REPOSITORY_ROOT / "output" / "q2_corpus_prepared_20261003_support" / "aat_reviewed_sections.json"
AAT_ALIGNMENT = (
    REPOSITORY_ROOT
    / "output"
    / "q2_corpus_prepared_20261003_support"
    / "pdf_alignment_luna"
    / "results"
    / "frozen_artifact_manifest.json"
)
AAT_INDEPENDENT_REVIEW = REPOSITORY_ROOT / "output" / "q2_corpus_prepared_20261003_support" / "root_aat_alignment_review.json"


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _has_corpus_inputs() -> bool:
    return (
        INPUT_DIR.is_dir()
        and PRIMARY_RECEIPT.is_file()
        and INVENTORY.is_file()
        and CII_RECEIPT.is_file()
        and (STRUCTURAL_RECEIPTS / "per_file" / "BID.json").is_file()
        and (STRUCTURAL_RECEIPTS / "per_file" / "CDC.json").is_file()
    )


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _find_report(manifest: dict, ticker: str) -> dict:
    return next(report for report in manifest["reports"] if report["ticker"] == ticker)


def _run_preparation(output_dir: Path, *, primary_receipt: Path = PRIMARY_RECEIPT,
                     input_dir: Path = INPUT_DIR, inventory: Path = INVENTORY,
                     aat_transcript: Path | None = None,
                     aat_alignment: Path | None = None,
                     aat_independent_review: Path | None = None) -> dict:
    return prepare_q2_corpus.prepare_corpus(
        input_dir=input_dir,
        verification_json=primary_receipt,
        inventory=inventory,
        output_dir=output_dir,
        aat_transcript=aat_transcript,
        aat_alignment=aat_alignment,
        aat_independent_review=aat_independent_review,
        structural_receipt_dir=STRUCTURAL_RECEIPTS,
        cii_verification_json=CII_RECEIPT,
    )


class ExactLinePatchTests(unittest.TestCase):
    def test_changes_only_the_exact_reviewed_line(self) -> None:
        source = (
            "Current period: 30/06/2024\n"
            "Comparative period: 30/06/2024\n"
            "Address: P. 9, Q. 6\n"
            "Other note mentioning 2024 and P. 9, Q. 6\n"
        )
        patch = {
            "line": 1,
            "expected_before": "Current period: 30/06/2024",
            "replacement_after": "Current period: 30/06/2026",
            "context_after": "Comparative period: 30/06/2024",
        }

        prepared, journal = prepare_q2_corpus.apply_exact_line_patches(source, [patch])

        self.assertEqual(
            prepared,
            "Current period: 30/06/2026\n"
            "Comparative period: 30/06/2024\n"
            "Address: P. 9, Q. 6\n"
            "Other note mentioning 2024 and P. 9, Q. 6\n",
        )
        self.assertEqual(source.splitlines()[0], "Current period: 30/06/2024")
        self.assertEqual(len(journal), 1)

    def test_refuses_stale_old_cell_without_mutating_source(self) -> None:
        source = "Header: 30/06/2026\nComparative: 30/06/2024\n"
        patch = {
            "line": 1,
            "expected_before": "Header: 30/06/2024",
            "replacement_after": "Header: 30/06/2026",
        }

        with self.assertRaises(ValueError):
            prepare_q2_corpus.apply_exact_line_patches(source, [patch])

        self.assertEqual(source, "Header: 30/06/2026\nComparative: 30/06/2024\n")

    def test_refuses_context_drift_and_out_of_range_locators(self) -> None:
        source = "Current: 2024\nComparative: 2025\n"
        context_drift = {
            "line": 1,
            "expected_before": "Current: 2024",
            "replacement_after": "Current: 2026",
            "context_after": "Comparative: 2026",
        }
        out_of_range = {
            "line": 3,
            "expected_before": "",
            "replacement_after": "Unexpected insertion",
        }

        for patch in (context_drift, out_of_range):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                prepare_q2_corpus.apply_exact_line_patches(source, [patch])

        self.assertEqual(source, "Current: 2024\nComparative: 2025\n")

    def test_refuses_duplicate_targets_and_does_not_return_partial_edits(self) -> None:
        source = "First: old\nSecond: old\n"
        patches = [
            {"line": 1, "expected_before": "First: old", "replacement_after": "First: new"},
            {"line": 1, "expected_before": "First: old", "replacement_after": "First: other"},
        ]

        with self.assertRaises(ValueError):
            prepare_q2_corpus.apply_exact_line_patches(source, patches)

        self.assertEqual(source, "First: old\nSecond: old\n")

    def test_adjacent_patches_validate_context_against_original_source(self) -> None:
        source = "Frontmatter: old A\nFrontmatter: old B\nUnrelated: keep\n"
        patches = [
            {
                "line": 1,
                "expected_before": "Frontmatter: old A",
                "replacement_after": "Frontmatter: new A",
                "context_after": "Frontmatter: old B",
            },
            {
                "line": 2,
                "expected_before": "Frontmatter: old B",
                "replacement_after": "Frontmatter: new B",
                "context_before": "Frontmatter: old A",
            },
        ]

        prepared, journal = prepare_q2_corpus.apply_exact_line_patches(source, patches)

        self.assertEqual(
            prepared,
            "Frontmatter: new A\nFrontmatter: new B\nUnrelated: keep\n",
        )
        self.assertEqual(len(journal), 2)
        self.assertEqual(source, "Frontmatter: old A\nFrontmatter: old B\nUnrelated: keep\n")


@unittest.skipUnless(_has_corpus_inputs(), "the locked local Q2 corpus receipts are unavailable")
class CorpusPreparationTests(unittest.TestCase):
    def test_no_alignment_keeps_aat_held_and_all_other_editions_traceable(self) -> None:
        with tempfile.TemporaryDirectory(prefix="q2prep-no-aat-") as temporary:
            output_dir = Path(temporary) / "prepared"
            source_hashes = {path.name: _hash(path) for path in INPUT_DIR.glob("*.md")}

            result = _run_preparation(output_dir)

            manifest = _load_json(output_dir / "manifest.json")
            self.assertEqual(len(manifest["reports"]), 50)
            self.assertEqual(result["ready_count"] + result["review_required_count"], 50)
            self.assertEqual(result["manifest_sha256"], _hash(output_dir / "manifest.json"))
            self.assertTrue(manifest["sources"]["original_hashes_reverified_after_preparation"])
            with (output_dir / "status_vi.csv").open(encoding="utf-8-sig", newline="") as stream:
                status_rows = list(csv.DictReader(stream))
            self.assertEqual(len(status_rows), 50)
            self.assertTrue(all(row["Trạng thái chuẩn bị"] in {"ready", "review_required"} for row in status_rows))

            aat = _find_report(manifest, "AAT")
            self.assertEqual(aat["disposition"], "review_required")
            self.assertIn("aat_alignment_missing", aat["review_reasons"])
            self.assertIn("aat_corrected_edition_transcript_pending", aat["review_reasons"])
            self.assertEqual(
                (output_dir / aat["output_path"]).read_bytes(),
                (INPUT_DIR / aat["source_filename"]).read_bytes(),
            )
            self.assertEqual(
                {doc["pdf_page_count"] for doc in aat["source_documents"]},
                {51, 53},
            )
            self.assertEqual(len(aat["source_documents"]), 2)

            for ticker in ("AAN", "ACG"):
                report = _find_report(manifest, ticker)
                self.assertEqual(report["disposition"], "review_required")
                self.assertTrue(report["review_reasons"])
                self.assertEqual(
                    (output_dir / report["output_path"]).read_bytes(),
                    (INPUT_DIR / report["source_filename"]).read_bytes(),
                    f"{ticker} published amounts must stay unchanged while held",
                )

            abs_report = _find_report(manifest, "ABS")
            self.assertEqual(abs_report["disposition"], "review_required")
            abs_text = (output_dir / abs_report["output_path"]).read_text(encoding="utf-8")
            code32 = next(line for line in abs_text.splitlines() if "| 32 |" in line)
            self.assertEqual(code32.split("|")[6].strip(), "")
            self.assertNotIn("404,440,167", code32)

            baf = _find_report(manifest, "BAF")
            self.assertEqual(baf["disposition"], "ready")
            self.assertEqual(
                (output_dir / baf["output_path"]).read_bytes(),
                (INPUT_DIR / baf["source_filename"]).read_bytes(),
                "verified signed presentation must remain unchanged",
            )
            self.assertIn(
                "verified_valid_source_presentation",
                {annotation.get("status") for annotation in baf["quality_annotations"]},
            )

            # Every changed source line must be named by an exact patch journal
            # entry; this catches whole-document year/address replacements and
            # collateral edits to comparative columns.
            for report in manifest["reports"]:
                source_lines = (INPUT_DIR / report["source_filename"]).read_text(encoding="utf-8").splitlines()
                output_lines = (output_dir / report["output_path"]).read_text(encoding="utf-8").splitlines()
                self.assertEqual(len(source_lines), len(output_lines), report["ticker"])
                patches_by_line = {
                    int(patch["current_locator"]["line"]): patch
                    for patch in report["applied_patches"]
                }
                changed_lines = {
                    line_no
                    for line_no, (before, after) in enumerate(zip(source_lines, output_lines), start=1)
                    if before != after
                }
                self.assertLessEqual(changed_lines, set(patches_by_line), report["ticker"])
                for line_no in changed_lines:
                    patch = patches_by_line[line_no]
                    self.assertEqual(patch["expected_before"], source_lines[line_no - 1])
                    self.assertEqual(patch["replacement_after"], output_lines[line_no - 1])

            # Exercise the actual canonical table parser against the six
            # reviewed BID/CDC separator rows in the prepared reports.
            parsed_separator_tables = 0
            for ticker in ("BID", "CDC"):
                structural = _load_json(STRUCTURAL_RECEIPTS / "per_file" / f"{ticker}.json")
                issues = [
                    issue for issue in structural["issues"]
                    if issue.get("kind") == "table_separator_too_short_candidate"
                ]
                self.assertEqual(len(issues), 5 if ticker == "BID" else 1)
                report = _find_report(manifest, ticker)
                self.assertEqual(report["disposition"], "ready")
                lines = (output_dir / report["output_path"]).read_text(encoding="utf-8").splitlines()
                for issue in issues:
                    start = int(issue["table_start_line"]) - 1
                    table_lines = []
                    for line in lines[start:]:
                        if not line.strip() or "|" not in line:
                            break
                        table_lines.append(line)
                    rows = parse_markdown_grid("\n".join(table_lines))
                    self.assertGreater(infer_header_depth(rows), 0, f"{ticker}:{start + 1}")
                    parsed_separator_tables += 1
            self.assertEqual(parsed_separator_tables, 6)

            self.assertEqual(
                {path.name: _hash(path) for path in INPUT_DIR.glob("*.md")},
                source_hashes,
                "preparation must not write to original Markdown files",
            )

    def test_reviewed_aat_supersession_reconstructs_53_pages_and_keeps_source_anomalies(self) -> None:
        required = (AAT_TRANSCRIPT, AAT_ALIGNMENT, AAT_INDEPENDENT_REVIEW)
        if not all(path.is_file() for path in required):
            self.skipTest("root-reviewed AAT transcript/alignment receipts are unavailable")
        with tempfile.TemporaryDirectory(prefix="q2prep-aat-positive-") as temporary:
            output_dir = Path(temporary) / "prepared"
            source_hash = _hash(INPUT_DIR / "AAT__2026-06-30__HN__QUARTERLY.md")

            result = _run_preparation(
                output_dir,
                aat_transcript=AAT_TRANSCRIPT,
                aat_alignment=AAT_ALIGNMENT,
                aat_independent_review=AAT_INDEPENDENT_REVIEW,
            )

            manifest = _load_json(output_dir / "manifest.json")
            aat = _find_report(manifest, "AAT")
            self.assertEqual(aat["disposition"], "ready")
            self.assertEqual(aat["review_reasons"], [])
            self.assertEqual((result["ready_count"], result["review_required_count"]), (46, 4))
            self.assertEqual(_hash(INPUT_DIR / aat["source_filename"]), source_hash)
            self.assertEqual(aat["source_sha256"], source_hash)
            self.assertEqual({doc["pdf_page_count"] for doc in aat["source_documents"]}, {51, 53})
            self.assertEqual(len(aat["source_documents"]), 2)
            transcript = _load_json(AAT_TRANSCRIPT)
            aat_receipts = manifest["sources"]["aat_receipts"]
            self.assertEqual(aat_receipts["source_edition"], transcript["old_pdf"]["edition"])
            self.assertEqual(aat_receipts["corrected_edition"], transcript["new_pdf"]["edition"])
            self.assertEqual(
                {doc["pdf_sha256"] for doc in aat["source_documents"]},
                {transcript["old_pdf"]["sha256"], transcript["new_pdf"]["sha256"]},
            )
            self.assertEqual(
                {doc["pdf_sha256"]: doc["pdf_page_count"] for doc in aat["source_documents"]},
                {transcript["old_pdf"]["sha256"]: 51, transcript["new_pdf"]["sha256"]: 53},
            )
            aat_docs_by_hash = {doc["pdf_sha256"]: doc for doc in aat["source_documents"]}
            old_hash = transcript["old_pdf"]["sha256"]
            new_hash = transcript["new_pdf"]["sha256"]
            self.assertEqual(aat_docs_by_hash[old_hash]["primary_reviewed_pages"], [4])
            self.assertEqual(aat_docs_by_hash[old_hash]["independent_corrected_pdf_reviewed_pages"], [])
            self.assertEqual(aat_docs_by_hash[old_hash]["reviewed_page_union"], [4])
            self.assertEqual(aat_docs_by_hash[new_hash]["primary_reviewed_pages"], [1, 5, 6, 7])
            self.assertEqual(
                aat_docs_by_hash[new_hash]["independent_corrected_pdf_reviewed_pages"],
                [1, 4, 5, 6, 12],
            )
            self.assertEqual(aat_docs_by_hash[new_hash]["reviewed_page_union"], [1, 4, 5, 6, 7, 12])
            page_sets = aat_receipts["page_review_sets"]
            self.assertEqual(
                {entry["pdf_sha256"]: entry["pages"] for entry in page_sets["primary_reviewed_pdf_pages"]},
                {old_hash: [4], new_hash: [1, 5, 6, 7]},
            )
            self.assertEqual(page_sets["independent_corrected_pdf_reviewed_pages"]["pages"], [1, 4, 5, 6, 12])
            self.assertEqual(
                {entry["pdf_sha256"]: entry["pages"] for entry in page_sets["reviewed_page_union_by_edition"]},
                {old_hash: [4], new_hash: [1, 4, 5, 6, 7, 12]},
            )

            working_copy = output_dir / aat["output_path"]
            text = working_copy.read_text(encoding="utf-8")
            page_numbers = [int(value) for value in re.findall(r"^<!-- page: (\d+); source: page_\d{3}\.png -->$", text, re.M)]
            self.assertEqual(page_numbers, list(range(1, 54)))
            self.assertIn("## CÔNG BỐ THÔNG TIN BẤT THƯỜNG", text)
            self.assertIn("| **NỢ PHẢI TRẢ** | **300** |", text)
            code440 = next(line for line in text.splitlines() if "**440**" in line and "TỔNG CỘNG NGUỒN VỐN" in line)
            self.assertIn("1,484,804,218,470", code440)

            # Keep the issuer's own printed anomalies visible with source notes;
            # preparation must not normalize them to a standard template.
            total_assets = next(line for line in text.splitlines() if "TỔNG CỘNG TÀI SẢN" in line)
            self.assertIn("270", total_assets)
            self.assertIn("03/06/2026", text)
            aat_annotation = next(
                item for item in aat["quality_annotations"]
                if item.get("status") == "verified_superseding_source_edition"
            )
            self.assertEqual(aat_annotation["changed_pdf_pages"], [1, 5, 6])
            self.assertEqual(len(aat_annotation["source_notes_to_preserve"]), 2)

            reconstruction = manifest["sources"]["aat_receipts"]["reconstruction"]
            self.assertEqual(len(reconstruction["old_to_new_physical_page_map"]), 51)
            self.assertEqual(
                (reconstruction["old_to_new_physical_page_map"][3]["original_physical_page"],
                 reconstruction["old_to_new_physical_page_map"][3]["corrected_physical_page"]),
                (4, 6),
            )
            self.assertEqual(
                {item["corrected_physical_page"] for item in reconstruction["added_corrected_pages"]},
                {1, 5},
            )
            aat_patch_rows = [patch for patch in _load_json(output_dir / "patch_journal.json")["patches"] if patch["ticker"] == "AAT"]
            self.assertEqual(len(aat_patch_rows), 5)
            source_lines = (INPUT_DIR / aat["source_filename"]).read_text(encoding="utf-8").splitlines()
            output_lines = text.splitlines()
            self.assertEqual(
                {patch["original_locator"]["line"] for patch in aat_patch_rows},
                {3, 4, 86, 126, 137},
            )
            page_pairs = {int(item["original_physical_page"]): int(item["corrected_physical_page"])
                          for item in reconstruction["old_to_new_physical_page_map"]}
            for patch in aat_patch_rows:
                original_line = int(patch["original_locator"]["line"])
                current_line = int(patch["current_locator"]["line"])
                self.assertEqual(patch["expected_before"], source_lines[original_line - 1])
                self.assertEqual(patch["replacement_after"], output_lines[current_line - 1])
                original_pdf_page = patch["original_locator"].get("pdf_page")
                corrected_pdf_page = patch["current_locator"].get("pdf_page")
                if original_pdf_page is not None:
                    self.assertEqual(page_pairs[int(original_pdf_page)], int(corrected_pdf_page))

            edited_tickers = set()
            for report in manifest["reports"]:
                source = INPUT_DIR / report["source_filename"]
                prepared = output_dir / report["output_path"]
                if _hash(source) != _hash(prepared):
                    edited_tickers.add(report["ticker"])
            self.assertEqual(edited_tickers, {"ABT", "ABS", "AAT", "BID", "BMP", "CCL", "CDC", "CII"})

            journal = _load_json(output_dir / "patch_journal.json")
            patches = journal["patches"]
            self.assertEqual(journal["patch_count"], len(patches))
            self.assertEqual(
                {ticker: sum(patch["ticker"] == ticker for patch in patches)
                 for ticker in ("ABT", "ABS", "AAT", "BID", "BMP", "CCL", "CDC", "CII")},
                {"ABT": 9, "ABS": 1, "AAT": 5, "BID": 5, "BMP": 6, "CCL": 13, "CDC": 1, "CII": 10},
            )
            self.assertEqual(journal["patch_count"], 50)
            self.assertEqual(sum(bool(patch.get("structural_evidence")) for patch in patches), 6)
            self.assertEqual(sum(patch["ticker"] == "ABS" for patch in patches), 1)

            # Receipt paths in the final manifest must resolve inside the
            # renamed output tree, not point back to a vanished staging path.
            for record in manifest["immutable_receipts"]:
                copied = Path(record["copied_path"])
                self.assertFalse(copied.is_absolute())
                archived = output_dir / copied
                self.assertTrue(archived.is_file(), record["copied_path"])
                self.assertEqual(_hash(archived), record["sha256"])

    def test_aat_old_full_line_anchor_is_fail_closed(self) -> None:
        required = (AAT_TRANSCRIPT, AAT_ALIGNMENT, AAT_INDEPENDENT_REVIEW)
        if not all(path.is_file() for path in required):
            self.skipTest("root-reviewed AAT transcript/alignment receipts are unavailable")
        inventory_rows, _ = prepare_q2_corpus._load_inventory(INVENTORY)
        aat_row = next(row for row in inventory_rows if row["ticker"] == "AAT")
        primary = _load_json(PRIMARY_RECEIPT)
        receipt = prepare_q2_corpus._validate_aat_receipts(
            AAT_TRANSCRIPT,
            AAT_ALIGNMENT,
            AAT_INDEPENDENT_REVIEW,
            source_row=aat_row,
            primary_documents=primary["documents"],
        )
        receipt["transcript"]["line_patches"][0]["old_line"] = "tampered old source cell"
        source_text = (INPUT_DIR / aat_row["file"]).read_text(encoding="utf-8")

        with self.assertRaises(prepare_q2_corpus.PreparationError):
            prepare_q2_corpus._build_aat_working_copy(source_text, receipt)

    def test_partial_aat_receipts_cannot_create_a_ready_report(self) -> None:
        if not AAT_TRANSCRIPT.is_file():
            self.skipTest("root-reviewed AAT transcript is unavailable")
        with tempfile.TemporaryDirectory(prefix="q2prep-aat-partial-") as temporary:
            output_dir = Path(temporary) / "prepared"

            with self.assertRaises(prepare_q2_corpus.PreparationError):
                _run_preparation(output_dir, aat_transcript=AAT_TRANSCRIPT)

            self.assertFalse(output_dir.exists())
            self.assertEqual(list(Path(temporary).glob(f".{output_dir.name}.staging-*")), [])

    def test_tampered_root_review_transcript_or_alignment_is_rejected_before_output(self) -> None:
        required = (AAT_TRANSCRIPT, AAT_ALIGNMENT, AAT_INDEPENDENT_REVIEW)
        if not all(path.is_file() for path in required):
            self.skipTest("root-reviewed AAT transcript/alignment receipts are unavailable")
        with tempfile.TemporaryDirectory(prefix="q2prep-aat-receipt-tamper-") as temporary:
            temp_root = Path(temporary)
            cases = (
                ("transcript", AAT_TRANSCRIPT, "aat_reviewed_sections.json"),
                ("alignment", AAT_ALIGNMENT, "frozen_artifact_manifest.json"),
                ("independent_review", AAT_INDEPENDENT_REVIEW, "root_aat_alignment_review.json"),
            )
            for label, source_path, filename in cases:
                with self.subTest(receipt=label):
                    case_root = temp_root / label
                    case_root.mkdir()
                    receipt_copy = case_root / filename
                    data = _load_json(source_path)
                    data["tamper_probe"] = label
                    receipt_copy.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                    output_dir = case_root / "prepared"
                    kwargs = {
                        "aat_transcript": AAT_TRANSCRIPT,
                        "aat_alignment": AAT_ALIGNMENT,
                        "aat_independent_review": AAT_INDEPENDENT_REVIEW,
                    }
                    if label == "transcript":
                        kwargs["aat_transcript"] = receipt_copy
                    elif label == "alignment":
                        kwargs["aat_alignment"] = receipt_copy
                    else:
                        kwargs["aat_independent_review"] = receipt_copy

                    with self.assertRaises(prepare_q2_corpus.PreparationError):
                        _run_preparation(output_dir, **kwargs)

                    self.assertFalse(output_dir.exists())
                    self.assertEqual(list(case_root.glob(f".{output_dir.name}.staging-*")), [])

    def test_changed_verified_new_value_is_rejected_even_when_source_cell_matches(self) -> None:
        with tempfile.TemporaryDirectory(prefix="q2prep-new-value-tamper-") as temporary:
            temp_root = Path(temporary)
            receipt_copy = temp_root / "primary.json"
            primary = _load_json(PRIMARY_RECEIPT)
            bmp = next(doc for doc in primary["documents"] if doc["ticker"] == "BMP")
            finding = next(item for item in bmp["findings"] if item["id"] == "BMP-current-period-2024")
            self.assertEqual(finding["md_value"], "30/6/2024")
            finding["pdf_value"] = "30/6/2025"
            receipt_copy.write_text(json.dumps(primary, ensure_ascii=False), encoding="utf-8")
            output_dir = temp_root / "prepared"

            with self.assertRaises(prepare_q2_corpus.PreparationError):
                _run_preparation(output_dir, primary_receipt=receipt_copy)

            self.assertFalse(output_dir.exists())
            self.assertEqual(list(temp_root.glob(f".{output_dir.name}.staging-*")), [])

    def test_existing_output_collision_preserves_arbitrary_work(self) -> None:
        with tempfile.TemporaryDirectory(prefix="q2prep-collision-") as temporary:
            output_dir = Path(temporary) / "already-owned"
            output_dir.mkdir()
            sentinel = output_dir / "keep.txt"
            sentinel.write_text("pre-existing review data\n", encoding="utf-8")
            before = _hash(sentinel)

            with self.assertRaises(prepare_q2_corpus.PreparationError):
                _run_preparation(output_dir)

            self.assertEqual(_hash(sentinel), before)
            self.assertEqual([path.name for path in output_dir.iterdir()], ["keep.txt"])

    def test_cli_refuses_an_existing_output_directory(self) -> None:
        with tempfile.TemporaryDirectory(prefix="q2prep-cli-collision-") as temporary:
            output_dir = Path(temporary) / "owned"
            output_dir.mkdir()
            sentinel = output_dir / "keep.txt"
            sentinel.write_text("review evidence\n", encoding="utf-8")
            error = io.StringIO()

            with contextlib.redirect_stderr(error):
                exit_code = prepare_q2_corpus.main([
                    "--input-dir", str(INPUT_DIR),
                    "--verification-json", str(PRIMARY_RECEIPT),
                    "--inventory", str(INVENTORY),
                    "--output-dir", str(output_dir),
                    "--structural-receipt-dir", str(STRUCTURAL_RECEIPTS),
                    "--cii-verification-json", str(CII_RECEIPT),
                ])

            self.assertEqual(exit_code, 2)
            self.assertIn("output collision", error.getvalue())
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "review evidence\n")

    def test_changed_input_hash_fails_before_creating_output(self) -> None:
        with tempfile.TemporaryDirectory(prefix="q2prep-input-drift-") as temporary:
            temp_root = Path(temporary)
            input_copy = temp_root / "input"
            shutil.copytree(INPUT_DIR, input_copy)
            changed = input_copy / "AAM__2026-06-30__SINGLE__INTERIM_REVIEWED.md"
            changed.write_bytes(changed.read_bytes() + b"\n")
            output_dir = temp_root / "prepared"

            with self.assertRaises(prepare_q2_corpus.PreparationError):
                _run_preparation(output_dir, input_dir=input_copy)

            self.assertFalse(output_dir.exists())
            self.assertEqual(list(temp_root.glob(f".{output_dir.name}.staging-*")), [])

    def test_tampered_inventory_snapshot_is_rejected_even_if_path_is_restored(self) -> None:
        with tempfile.TemporaryDirectory(prefix="q2prep-inventory-race-") as temporary:
            temp_root = Path(temporary)
            inventory_copy = temp_root / "inventory.csv"
            original_inventory = INVENTORY.read_bytes()
            old_row = b"AAN__2026-06-30__HN__QUARTERLY.md,AAN,"
            new_row = b"AAN__2026-06-30__HN__QUARTERLY.md,AAX,"
            self.assertIn(old_row, original_inventory)
            tampered_snapshot = original_inventory.replace(old_row, new_row, 1)
            self.assertNotEqual(tampered_snapshot, original_inventory)
            inventory_copy.write_bytes(original_inventory)
            output_dir = temp_root / "prepared"
            original_read_bytes = Path.read_bytes
            injected = False

            def unstable_inventory_read(path: Path) -> bytes:
                nonlocal injected
                data = original_read_bytes(path)
                if path.resolve() == inventory_copy.resolve() and not injected:
                    # Return a well-formed altered snapshot while restoring the
                    # on-disk copy before any later path-based hash operation.
                    inventory_copy.write_bytes(original_inventory)
                    injected = True
                    return tampered_snapshot
                return data

            with mock.patch.object(Path, "read_bytes", new=unstable_inventory_read):
                with self.assertRaises(prepare_q2_corpus.PreparationError):
                    _run_preparation(output_dir, inventory=inventory_copy)

            self.assertTrue(injected, "inventory snapshot race hook did not run")
            self.assertEqual(inventory_copy.read_bytes(), original_inventory)
            self.assertFalse(output_dir.exists())
            self.assertEqual(list(temp_root.glob(f".{output_dir.name}.staging-*")), [])

    def test_tampered_old_cell_receipt_fails_before_creating_output(self) -> None:
        with tempfile.TemporaryDirectory(prefix="q2prep-receipt-drift-") as temporary:
            temp_root = Path(temporary)
            receipt_copy = temp_root / "primary.json"
            primary = _load_json(PRIMARY_RECEIPT)
            bmp = next(doc for doc in primary["documents"] if doc["ticker"] == "BMP")
            finding = next(item for item in bmp["findings"] if item["id"] == "BMP-current-period-2024")
            finding["md_value"] = "30/6/2025"
            receipt_copy.write_text(json.dumps(primary, ensure_ascii=False), encoding="utf-8")
            output_dir = temp_root / "prepared"

            with self.assertRaises(prepare_q2_corpus.PreparationError):
                _run_preparation(output_dir, primary_receipt=receipt_copy)

            self.assertFalse(output_dir.exists())
            self.assertEqual(list(temp_root.glob(f".{output_dir.name}.staging-*")), [])

    def test_tampered_pdf_hash_rolls_back_staging_tree(self) -> None:
        with tempfile.TemporaryDirectory(prefix="q2prep-pdf-drift-") as temporary:
            temp_root = Path(temporary)
            receipt_copy = temp_root / "primary.json"
            primary = _load_json(PRIMARY_RECEIPT)
            bmp = next(doc for doc in primary["documents"] if doc["ticker"] == "BMP")
            bmp["pdf_sha256"] = "0" * 64
            receipt_copy.write_text(json.dumps(primary, ensure_ascii=False), encoding="utf-8")
            output_dir = temp_root / "prepared"

            with self.assertRaises(prepare_q2_corpus.PreparationError):
                _run_preparation(output_dir, primary_receipt=receipt_copy)

            self.assertFalse(output_dir.exists())
            self.assertEqual(list(temp_root.glob(f".{output_dir.name}.staging-*")), [])

    def test_receipt_changed_between_preflight_and_archive_copy_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory(prefix="q2prep-copy-race-") as temporary:
            temp_root = Path(temporary)
            receipt_copy = temp_root / "primary_verification.json"
            receipt_copy.write_bytes(PRIMARY_RECEIPT.read_bytes())
            output_dir = temp_root / "prepared"
            original_copy = prepare_q2_corpus._copy_receipt
            changed_during_copy = False

            def change_temp_receipt_before_archive(source, destination, *args, **kwargs):
                nonlocal changed_during_copy
                if Path(source).resolve() == receipt_copy.resolve() and not changed_during_copy:
                    # Mutate only this disposable copy, after prepare_corpus has
                    # parsed and hash-checked it but before it is archived.
                    receipt_copy.write_bytes(receipt_copy.read_bytes() + b" ")
                    changed_during_copy = True
                return original_copy(source, destination, *args, **kwargs)

            with mock.patch.object(
                prepare_q2_corpus,
                "_copy_receipt",
                side_effect=change_temp_receipt_before_archive,
            ):
                with self.assertRaises(prepare_q2_corpus.PreparationError):
                    _run_preparation(output_dir, primary_receipt=receipt_copy)

            self.assertTrue(changed_during_copy, "race probe did not reach receipt archival")
            self.assertNotEqual(_hash(receipt_copy), _hash(PRIMARY_RECEIPT))
            self.assertFalse(output_dir.exists())
            self.assertEqual(list(temp_root.glob(f".{output_dir.name}.staging-*")), [])


if __name__ == "__main__":
    unittest.main()
