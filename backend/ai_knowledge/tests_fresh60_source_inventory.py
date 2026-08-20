from __future__ import annotations

import sys
from pathlib import Path

from django.test import SimpleTestCase


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from export_r2_fresh60_source_inventory import (  # noqa: E402
    ensure_backend_import_path,
    flatten_typed_table_candidates,
)


class Fresh60SourceInventoryTests(SimpleTestCase):
    def test_adds_backend_to_import_path_for_repo_root_execution(self):
        original = list(sys.path)
        backend = str(ROOT / "backend")
        try:
            sys.path[:] = [value for value in sys.path if value != backend]

            ensure_backend_import_path()

            self.assertEqual(sys.path[0], backend)
        finally:
            sys.path[:] = original

    def test_flattens_mixed_amount_percent_and_dash_cells_separately(self):
        table = {
            "document_version_id": "sha256:vpb",
            "ticker": "VPB",
            "industry_profile": "bank",
            "table_id": "loan-industry-table",
            "table_title": "Dư nợ cho vay theo ngành",
            "table_family": "loans",
            "source_locator": "sha256:vpb:page:42:lines:10-20",
            "cells": [
                {
                    "cell_id": "amount-cell",
                    "row_path": ["Xây dựng"],
                    "column_path": ["31/3/2026", "Số tiền"],
                    "period": "2026-03-31",
                    "position": "closing",
                    "raw_value": "60.019.424",
                    "normalized_value": "60019424000000",
                    "status": "numeric",
                    "unit": "VND",
                    "source_line": 15,
                },
                {
                    "cell_id": "percent-cell",
                    "row_path": ["Xây dựng"],
                    "column_path": ["31/3/2026", "Tỷ trọng"],
                    "period": "2026-03-31",
                    "position": "closing",
                    "raw_value": "5,77",
                    "normalized_value": "5.77",
                    "status": "numeric",
                    "unit": "%",
                    "source_line": 15,
                },
                {
                    "cell_id": "dash-cell",
                    "row_path": ["Nông nghiệp"],
                    "column_path": ["31/3/2026", "Số tiền"],
                    "period": "2026-03-31",
                    "position": "closing",
                    "raw_value": "-",
                    "normalized_value": "",
                    "status": "dash_ambiguous",
                    "unit": "VND",
                    "source_line": 16,
                },
            ],
        }

        rows = flatten_typed_table_candidates(table, sector="bank")

        self.assertEqual(len(rows), 3)
        self.assertEqual(
            rows[0],
            {
                "sector": "bank",
                "ticker": "VPB",
                "document_version_id": "sha256:vpb",
                "source_locator": "sha256:vpb:page:42:lines:10-20",
                "table_id": "loan-industry-table",
                "table_title": "Dư nợ cho vay theo ngành",
                "table_family": "loans",
                "industry_profile": "bank",
                "cell_id": "amount-cell",
                "row_path": ["Xây dựng"],
                "column_path": ["31/3/2026", "Số tiền"],
                "period": "2026-03-31",
                "position": "closing",
                "raw_value": "60.019.424",
                "normalized_value": "60019424000000",
                "value_status": "numeric",
                "unit": "VND",
                "source_lines": [15],
            },
        )
        self.assertEqual(rows[1]["unit"], "%")
        self.assertEqual(rows[1]["normalized_value"], "5.77")
        self.assertEqual(rows[2]["value_status"], "dash_ambiguous")
        self.assertEqual(rows[2]["raw_value"], "-")

    def test_skips_non_financial_label_cells(self):
        table = {
            "document_version_id": "sha256:ssi",
            "ticker": "SSI",
            "table_id": "table-1",
            "cells": [
                {
                    "cell_id": "label",
                    "row_path": ["A"],
                    "column_path": ["Chỉ tiêu"],
                    "raw_value": "Tài sản",
                    "normalized_value": "",
                    "status": "not_applicable",
                    "unit": "VND",
                    "source_line": 4,
                },
                {
                    "cell_id": "reference",
                    "row_path": ["A"],
                    "column_path": ["Thuyết minh"],
                    "raw_value": "12",
                    "normalized_value": "12",
                    "status": "reference_only",
                    "unit": "VND",
                    "source_line": 4,
                },
            ],
        }

        rows = flatten_typed_table_candidates(table, sector="securities")

        self.assertEqual([row["cell_id"] for row in rows], ["reference"])
