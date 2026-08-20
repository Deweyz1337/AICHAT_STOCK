from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from django.test import SimpleTestCase


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from audit_r2_sealed60x_sources import (  # noqa: E402
    audit_coordinate,
    extract_page_lines,
    parse_source_locator,
)


class Sealed60XSourceAuditTests(SimpleTestCase):
    def test_parses_locator_and_extracts_page_local_lines(self):
        locator = (
            "sha256:abc:page:2:lines:3-5"
        )
        markdown = "\n".join(
            (
                "<!-- page: 1; source: page_001.png -->",
                "one",
                "<!-- page: 2; source: page_002.png -->",
                "",
                "header",
                "| row | 123 |",
                "tail",
            )
        )

        parsed = parse_source_locator(locator)
        page_lines = extract_page_lines(markdown, parsed["page"])

        self.assertEqual(
            parsed,
            {
                "document_version_id": "sha256:abc",
                "page": 2,
                "line_start": 3,
                "line_end": 5,
            },
        )
        self.assertEqual(page_lines[3], "header")
        self.assertEqual(page_lines[4], "| row | 123 |")

    def test_audits_column_period_and_unit_against_source_page(self):
        markdown = "\n".join(
            (
                "<!-- page: 1; source: page_001.png -->",
                "",
                "| Chỉ tiêu | 31/03/2026 VND |",
                "| Tiền | 123 |",
            )
        )
        coordinate = {
            "cell_id": "cell-cash",
            "document_version_id": "sha256:abc",
            "source_locator": "sha256:abc:page:1:lines:3-4",
            "source_lines": [4],
            "raw_value": "123",
            "row_path": ["Tiền"],
            "column_path": ["31/03/2026"],
            "period": "2026-03-31",
            "unit": "VND",
        }
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.md"
            source.write_text(markdown, "utf-8")

            result = audit_coordinate(
                coordinate,
                source_uri=str(source),
                expected_document_version_id="sha256:abc",
            )

        self.assertTrue(result["column_semantics_found"])
        self.assertTrue(result["period_found"])
        self.assertTrue(result["unit_found"])
        self.assertTrue(result["verified"])

    def test_accepts_unpadded_vietnamese_numeric_date(self):
        markdown = "\n".join(
            (
                "<!-- page: 1; source: page_001.png -->",
                "",
                "| Chỉ tiêu | Tại ngày 30.9.2025 VND |",
                "| Thuế phải nộp | 123 |",
            )
        )
        coordinate = {
            "cell_id": "cell-tax",
            "document_version_id": "sha256:abc",
            "source_locator": "sha256:abc:page:1:lines:3-4",
            "source_lines": [4],
            "raw_value": "123",
            "row_path": ["Thuế phải nộp"],
            "column_path": ["Tại ngày 30.9.2025"],
            "period": "2025-09-30",
            "unit": "VND",
        }
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.md"
            source.write_text(markdown, "utf-8")

            result = audit_coordinate(
                coordinate,
                source_uri=str(source),
                expected_document_version_id="sha256:abc",
            )

        self.assertTrue(result["period_found"])
        self.assertTrue(result["verified"])

    def test_rejects_coordinate_bound_to_another_document_version(self):
        markdown = "\n".join(
            (
                "<!-- page: 1; source: page_001.png -->",
                "",
                "| Chỉ tiêu | 31/03/2026 VND |",
                "| Tiền | 123 |",
            )
        )
        coordinate = {
            "cell_id": "cell-cash",
            "document_version_id": f"sha256:{'b' * 64}",
            "source_locator": (
                f"sha256:{'b' * 64}:page:1:lines:3-4"
            ),
            "source_lines": [4],
            "raw_value": "123",
            "row_path": ["Tiền"],
            "column_path": ["31/03/2026"],
            "period": "2026-03-31",
            "unit": "VND",
        }
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.md"
            source.write_text(markdown, "utf-8")

            result = audit_coordinate(
                coordinate,
                source_uri=str(source),
                expected_document_version_id=f"sha256:{'a' * 64}",
            )

        self.assertFalse(result["document_version_matches"])
        self.assertFalse(result["verified"])

    def test_report_metadata_alone_does_not_prove_period(self):
        markdown = "\n".join(
            (
                "<!-- page: 1; source: page_001.png -->",
                "",
                "| Chỉ tiêu | VND |",
                "| Tiền | 123 |",
            )
        )
        coordinate = {
            "cell_id": "cell-cash",
            "document_version_id": "sha256:abc",
            "source_locator": "sha256:abc:page:1:lines:3-4",
            "source_lines": [4],
            "raw_value": "123",
            "row_path": ["Tiền"],
            "column_path": ["VND"],
            "period": "2026-03-31",
            "unit": "VND",
        }
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.md"
            source.write_text(markdown, "utf-8")

            result = audit_coordinate(
                coordinate,
                source_uri=str(source),
                report_period="2026-03-31",
                expected_document_version_id="sha256:abc",
            )

        self.assertFalse(result["period_found"])
        self.assertFalse(result["verified"])
