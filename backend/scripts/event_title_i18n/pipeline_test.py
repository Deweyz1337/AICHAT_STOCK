from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts.event_title_i18n.common import (
    extract_numeric_tokens,
    extract_title_prefix,
    normalize_title,
    read_jsonl,
    title_hash,
    write_jsonl,
)
from scripts.event_title_i18n.merge_and_validate import merge_and_validate
from scripts.event_title_i18n.split_batches import split_batches


class EventTitleI18nPipelineTest(unittest.TestCase):
    def test_normalize_and_hash_are_stable(self) -> None:
        title = "  VIC -  Phát hành cổ phiếu thưởng tỷ lệ 100%  "
        self.assertEqual(normalize_title(title), "VIC - Phát hành cổ phiếu thưởng tỷ lệ 100%")
        self.assertEqual(title_hash(title), title_hash("VIC - Phát hành cổ phiếu thưởng tỷ lệ 100%"))

    def test_extract_numeric_tokens_preserves_year_ratio_percent_and_price(self) -> None:
        title = "SSI - Phát hành cổ phiếu cho cổ đông hiện hữu tỷ lệ 5 : 1 giá 15.000 đồng/cp năm 2026"
        self.assertEqual(extract_numeric_tokens(title), ["5:1", "15.000", "2026"])

    def test_extract_title_prefix_preserves_source_title_prefix(self) -> None:
        self.assertEqual(extract_title_prefix("E1SSHN30-Tổ chức ĐHĐCĐ thường niên năm 2017"), "E1SSHN30")
        self.assertEqual(extract_title_prefix("VIC - Tổ chức ĐHĐCĐ thường niên 2026"), "VIC")
        self.assertEqual(extract_title_prefix("Đại hội Đồng Cổ đông"), "")

    def test_split_batches_and_merge_validate_full_coverage(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source.jsonl"
            batches = root / "batches"
            translations = root / "translations"
            merged = root / "merged"
            rows = [
                {
                    "translation_id": "timeline-1",
                    "timeline_id": 1,
                    "action_id": 101,
                    "symbol": "VIC",
                    "event_date": "2026-04-21",
                    "event_type": "agm",
                    "event_code": "AGME",
                    "event_title_vi": "VIC - Tổ chức ĐHĐCĐ thường niên 2026",
                    "title_hash": "hash1",
                    "numeric_tokens": "2026",
                    "source": "ssi",
                },
                {
                    "translation_id": "timeline-2",
                    "timeline_id": 2,
                    "action_id": 102,
                    "symbol": "SSI",
                    "event_date": "2026-05-01",
                    "event_type": "rights_issue",
                    "event_code": "ISS",
                    "event_title_vi": "SSI - Phát hành cổ phiếu cho cổ đông hiện hữu tỷ lệ 5 : 1 giá 15.000 đồng/cp",
                    "title_hash": "hash2",
                    "numeric_tokens": "5:1|15.000",
                    "source": "ssi",
                },
            ]
            write_jsonl(source, rows)

            manifest = split_batches(source, batches, translations, batch_size=1)
            self.assertEqual(len(manifest["batches"]), 2)
            self.assertEqual((batches / "batch_0001.jsonl").exists(), True)
            self.assertEqual((batches / "batch_0002.jsonl").exists(), True)

            translations.mkdir(parents=True, exist_ok=True)
            write_jsonl(
                translations / "batch_0001.translated.jsonl",
                [
                    {
                        "translation_id": "timeline-1",
                        "symbol": "VIC",
                        "event_title_vi": "VIC - Tổ chức ĐHĐCĐ thường niên 2026",
                        "title_en": "VIC - 2026 Annual General Meeting",
                        "title_cn": "VIC - 2026年年度股东大会",
                        "title_tw": "VIC - 2026年年度股東大會",
                        "confidence": 0.95,
                        "needs_review": False,
                        "translation_notes": "",
                    }
                ],
            )
            write_jsonl(
                translations / "batch_0002.translated.jsonl",
                [
                    {
                        "translation_id": "timeline-2",
                        "symbol": "SSI",
                        "event_title_vi": "SSI - Phát hành cổ phiếu cho cổ đông hiện hữu tỷ lệ 5 : 1 giá 15.000 đồng/cp",
                        "title_en": "SSI - Share issuance to existing shareholders at a 5:1 ratio, price VND 15,000/share",
                        "title_cn": "SSI - 向现有股东按5:1比例发行股票，价格为每股15,000越南盾",
                        "title_tw": "SSI - 向現有股東按5:1比例發行股票，價格為每股15,000越南盾",
                        "confidence": 0.93,
                        "needs_review": False,
                        "translation_notes": "",
                    }
                ],
            )

            report = merge_and_validate(source, translations, merged)
            self.assertEqual(report["source_count"], 2)
            self.assertEqual(report["translated_count"], 2)
            self.assertEqual(report["missing_count"], 0)
            self.assertEqual(report["duplicate_count"], 0)
            self.assertEqual(report["invalid_count"], 0)

            merged_rows = read_jsonl(merged / "event_title_translations.jsonl")
            self.assertEqual(len(merged_rows), 2)
            self.assertEqual(json.loads((merged / "coverage_report.json").read_text(encoding="utf-8"))["source_count"], 2)

    def test_merge_validate_rejects_changed_title_prefix(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source.jsonl"
            translations = root / "translations"
            merged = root / "merged"
            write_jsonl(
                source,
                [
                    {
                        "translation_id": "timeline-1",
                        "timeline_id": 1,
                        "action_id": 101,
                        "symbol": "FUESSV50",
                        "event_date": "2026-04-21",
                        "event_type": "agm",
                        "event_code": "AGME",
                        "event_title_vi": "E1SSHN30-Tổ chức ĐHĐCĐ thường niên năm 2017",
                        "title_hash": "hash1",
                        "numeric_tokens": "30|2017",
                        "source": "ssi",
                    }
                ],
            )
            translations.mkdir(parents=True, exist_ok=True)
            write_jsonl(
                translations / "batch_0001.translated.jsonl",
                [
                    {
                        "translation_id": "timeline-1",
                        "symbol": "FUESSV50",
                        "event_title_vi": "E1SSHN30-Tổ chức ĐHĐCĐ thường niên năm 2017",
                        "title_en": "FUESSV50 - 2017 Annual General Meeting (30)",
                        "title_cn": "FUESSV50 - 2017年年度股东大会 (30)",
                        "title_tw": "FUESSV50 - 2017年年度股東大會 (30)",
                        "confidence": 0.95,
                        "needs_review": False,
                        "translation_notes": "",
                    }
                ],
            )

            with self.assertRaises(SystemExit) as exc:
                merge_and_validate(source, translations, merged)

            self.assertIn("coverage validation failed", str(exc.exception))
            report = json.loads((merged / "coverage_report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["invalid_count"], 3)
            self.assertIn("must preserve title prefix E1SSHN30", "\n".join(report["invalid_errors"]))


if __name__ == "__main__":
    unittest.main()
