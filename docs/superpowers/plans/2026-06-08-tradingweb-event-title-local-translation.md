# TradingWeb Event Title Local Translation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Export every Vietnamese `event_title` from the VPS `tradingweb_events.company_event_timeline` table, translate all rows into English, Simplified Chinese, and Traditional Chinese through batch subagents, and save complete JSONL/CSV artifacts locally without writing translations back to the database.

**Architecture:** This is a local artifact pipeline, not a DB migration. A read-only exporter queries the VPS database through the existing SSH tunnel, a splitter creates deterministic JSONL batches, a task generator writes one subagent prompt per batch, and a merge/validator script proves that every source timeline row has translations for all required languages before the work is considered done.

**Tech Stack:** Python 3, psycopg 3, PowerShell, local SSH tunnel to VPS PostgreSQL, JSONL/CSV artifacts under `output/event_title_i18n/`, Superpowers subagent-driven execution for translation batches.

---

## Scope

In scope:

- Query `tradingweb_events.company_event_timeline` from the VPS `openclaw` database through `127.0.0.1:15432`.
- Export every non-empty `event_title` row with stable identifiers and source metadata.
- Split exported rows into deterministic batches.
- Generate one prompt file per batch so subagents can translate independently.
- Save translated outputs as JSONL and merged JSONL/CSV on local disk.
- Validate 100% coverage across `en`, `cn`, and `tw`.

Out of scope for this plan:

- Creating a new DB translation table.
- Writing translated values back to VPS.
- Changing backend API response shape.
- Changing frontend rendering.
- Performing human editorial review after the local translation artifacts are complete.

Completion definition:

- `output/event_title_i18n/merged/event_title_translations.jsonl` exists.
- `output/event_title_i18n/merged/event_title_translations.csv` exists.
- `output/event_title_i18n/merged/coverage_report.json` has `missing_count: 0`, `duplicate_count: 0`, and `invalid_count: 0`.
- The merged artifact contains one translated row for every exported source row from the current VPS snapshot.

---

## File Structure

Create:

```text
backend/scripts/__init__.py
backend/scripts/event_title_i18n/__init__.py
backend/scripts/event_title_i18n/common.py
backend/scripts/event_title_i18n/export_titles.py
backend/scripts/event_title_i18n/split_batches.py
backend/scripts/event_title_i18n/make_subagent_tasks.py
backend/scripts/event_title_i18n/merge_and_validate.py
backend/scripts/event_title_i18n/pipeline_test.py
docs/event_title_i18n_subagent_rules.md
```

Modify:

```text
.gitignore
```

Generated locally at run time:

```text
output/event_title_i18n/source/event_titles.jsonl
output/event_title_i18n/source/event_titles.csv
output/event_title_i18n/source/translation_manifest.json
output/event_title_i18n/batches/batch_0001.jsonl
output/event_title_i18n/batch_manifest.json
output/event_title_i18n/subagent_tasks/batch_0001.prompt.md
output/event_title_i18n/translations/batch_0001.translated.jsonl
output/event_title_i18n/merged/event_title_translations.jsonl
output/event_title_i18n/merged/event_title_translations.csv
output/event_title_i18n/merged/coverage_report.json
```

Do not commit files under `output/event_title_i18n/`; they are local working artifacts.

---

## Task 1: Ignore Local Translation Artifacts

**Files:**

- Modify: `.gitignore`

- [ ] **Step 1: Add local artifact ignore rule**

Append this line under the existing temp/output section:

```gitignore
output/event_title_i18n/
```

- [ ] **Step 2: Verify ignore rule**

Run:

```powershell
git check-ignore -v output/event_title_i18n/source/event_titles.jsonl
```

Expected:

```text
.gitignore:output/event_title_i18n/	output/event_title_i18n/source/event_titles.jsonl
```

The actual command output includes the `.gitignore` line number between `.gitignore:` and `:output/event_title_i18n/`.

---

## Task 2: Add Package Skeleton And Failing Pipeline Tests

**Files:**

- Create: `backend/scripts/__init__.py`
- Create: `backend/scripts/event_title_i18n/__init__.py`
- Create: `backend/scripts/event_title_i18n/pipeline_test.py`

- [ ] **Step 1: Create package markers**

Create empty files:

```text
backend/scripts/__init__.py
backend/scripts/event_title_i18n/__init__.py
```

- [ ] **Step 2: Create the failing test**

Create `backend/scripts/event_title_i18n/pipeline_test.py`:

```python
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts.event_title_i18n.common import (
    extract_numeric_tokens,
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


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 3: Run test to confirm failure**

Run:

```powershell
$env:PYTHONPATH = (Resolve-Path backend).Path
.\.venv\Scripts\python.exe -m unittest discover -s backend/scripts/event_title_i18n -p "*_test.py"
```

Expected:

```text
ModuleNotFoundError: No module named 'scripts.event_title_i18n.common'
```

---

## Task 3: Add Shared Pipeline Utilities

**Files:**

- Create: `backend/scripts/event_title_i18n/common.py`
- Test: `backend/scripts/event_title_i18n/pipeline_test.py`

- [ ] **Step 1: Create shared helpers**

Create `backend/scripts/event_title_i18n/common.py`:

```python
from __future__ import annotations

import csv
import hashlib
import json
import os
import re
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable

LANGUAGES = ("en", "cn", "tw")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def normalize_title(value: str | None) -> str:
    return " ".join((value or "").strip().split())


def title_hash(value: str | None) -> str:
    normalized = normalize_title(value).casefold()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]


def extract_numeric_tokens(value: str | None) -> list[str]:
    text = normalize_title(value)
    ratio_tokens = [match.group(0).replace(" ", "") for match in re.finditer(r"\d+\s*:\s*\d+", text)]
    scrubbed = re.sub(r"\d+\s*:\s*\d+", " ", text)
    numeric_tokens = [match.group(0) for match in re.finditer(r"\d+(?:[.,]\d+)*(?:%)?", scrubbed)]
    return ratio_tokens + numeric_tokens


def normalize_numeric_for_compare(value: str) -> str:
    return (
        value.replace(" ", "")
        .replace(".", "")
        .replace(",", "")
        .replace("：", ":")
        .replace("％", "%")
    )


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                value = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{line_number} is not valid JSON: {exc}") from exc
            if not isinstance(value, dict):
                raise ValueError(f"{path}:{line_number} must be a JSON object")
            rows.append(value)
    return rows


def write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True))
            handle.write("\n")


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def date_to_iso(value: Any) -> str:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return "" if value is None else str(value)


def int_or_none(value: Any) -> int | None:
    if value is None:
        return None
    return int(value)


def build_connection_kwargs() -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "host": os.getenv("POSTGRES_HOST", "127.0.0.1"),
        "port": int(os.getenv("POSTGRES_PORT", "15432")),
        "dbname": os.getenv("POSTGRES_DB", "openclaw"),
        "user": os.getenv("POSTGRES_USER", "claw_readonly"),
    }
    password = os.getenv("POSTGRES_PASSWORD")
    if password:
        kwargs["password"] = password
    return kwargs


def source_row_from_db(row: dict[str, Any]) -> dict[str, Any]:
    event_title = normalize_title(row.get("event_title"))
    timeline_id = int(row["timeline_id"])
    numeric_tokens = extract_numeric_tokens(event_title)
    return {
        "translation_id": f"timeline-{timeline_id}",
        "timeline_id": timeline_id,
        "action_id": int_or_none(row.get("action_id")),
        "symbol": row.get("symbol") or "",
        "event_date": date_to_iso(row.get("event_date")),
        "event_type": row.get("event_type") or "",
        "event_code": row.get("event_code") or "",
        "event_title_vi": event_title,
        "title_hash": title_hash(event_title),
        "numeric_tokens": "|".join(numeric_tokens),
        "source": row.get("source") or "",
    }
```

- [ ] **Step 2: Run tests and confirm next missing module**

Run:

```powershell
$env:PYTHONPATH = (Resolve-Path backend).Path
.\.venv\Scripts\python.exe -m unittest discover -s backend/scripts/event_title_i18n -p "*_test.py"
```

Expected:

```text
ModuleNotFoundError: No module named 'scripts.event_title_i18n.merge_and_validate'
```

---

## Task 4: Add Batch Splitter

**Files:**

- Create: `backend/scripts/event_title_i18n/split_batches.py`
- Test: `backend/scripts/event_title_i18n/pipeline_test.py`

- [ ] **Step 1: Create splitter**

Create `backend/scripts/event_title_i18n/split_batches.py`:

```python
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from scripts.event_title_i18n.common import read_jsonl, utc_now_iso, write_json, write_jsonl


def split_batches(source_path: Path, batch_dir: Path, translation_dir: Path, batch_size: int) -> dict[str, Any]:
    if batch_size < 1:
        raise ValueError("batch_size must be greater than zero")
    rows = read_jsonl(source_path)
    batch_dir.mkdir(parents=True, exist_ok=True)
    translation_dir.mkdir(parents=True, exist_ok=True)
    batches: list[dict[str, Any]] = []
    for index in range(0, len(rows), batch_size):
        batch_number = len(batches) + 1
        batch_id = f"batch_{batch_number:04d}"
        batch_rows = rows[index:index + batch_size]
        batch_path = batch_dir / f"{batch_id}.jsonl"
        expected_output_path = translation_dir / f"{batch_id}.translated.jsonl"
        write_jsonl(batch_path, batch_rows)
        batches.append(
            {
                "batch_id": batch_id,
                "input_path": str(batch_path),
                "expected_output_path": str(expected_output_path),
                "row_count": len(batch_rows),
                "translation_ids": [row["translation_id"] for row in batch_rows],
            }
        )
    return {
        "generated_at": utc_now_iso(),
        "source_path": str(source_path),
        "batch_size": batch_size,
        "batch_count": len(batches),
        "source_count": len(rows),
        "batches": batches,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Split event title export into JSONL translation batches.")
    parser.add_argument("--source", default="output/event_title_i18n/source/event_titles.jsonl")
    parser.add_argument("--batch-dir", default="output/event_title_i18n/batches")
    parser.add_argument("--translation-dir", default="output/event_title_i18n/translations")
    parser.add_argument("--batch-size", type=int, default=80)
    parser.add_argument("--manifest", default="output/event_title_i18n/batch_manifest.json")
    args = parser.parse_args()

    manifest = split_batches(
        source_path=Path(args.source),
        batch_dir=Path(args.batch_dir),
        translation_dir=Path(args.translation_dir),
        batch_size=args.batch_size,
    )
    write_json(Path(args.manifest), manifest)
    print(f"created {manifest['batch_count']} batches for {manifest['source_count']} event titles")
    print(f"manifest: {args.manifest}")


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Run tests and confirm merge module is still missing**

Run:

```powershell
$env:PYTHONPATH = (Resolve-Path backend).Path
.\.venv\Scripts\python.exe -m unittest discover -s backend/scripts/event_title_i18n -p "*_test.py"
```

Expected:

```text
ModuleNotFoundError: No module named 'scripts.event_title_i18n.merge_and_validate'
```

---

## Task 5: Add Merge And Coverage Validator

**Files:**

- Create: `backend/scripts/event_title_i18n/merge_and_validate.py`
- Test: `backend/scripts/event_title_i18n/pipeline_test.py`

- [ ] **Step 1: Create validator**

Create `backend/scripts/event_title_i18n/merge_and_validate.py`:

```python
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from scripts.event_title_i18n.common import (
    LANGUAGES,
    normalize_numeric_for_compare,
    read_jsonl,
    utc_now_iso,
    write_csv,
    write_json,
    write_jsonl,
)

TRANSLATION_FIELDS = {
    "en": "title_en",
    "cn": "title_cn",
    "tw": "title_tw",
}


def numeric_token_present(token: str, translated_title: str) -> bool:
    comparable_token = normalize_numeric_for_compare(token)
    comparable_title = normalize_numeric_for_compare(translated_title)
    return comparable_token in comparable_title


def validate_translation_row(source_row: dict[str, Any], translated_row: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    translation_id = source_row["translation_id"]
    symbol = source_row["symbol"]
    if translated_row.get("translation_id") != translation_id:
        errors.append(f"{translation_id}: translation_id mismatch")
    if translated_row.get("event_title_vi") != source_row["event_title_vi"]:
        errors.append(f"{translation_id}: event_title_vi changed")
    for language in LANGUAGES:
        field = TRANSLATION_FIELDS[language]
        title = str(translated_row.get(field) or "").strip()
        if not title:
            errors.append(f"{translation_id}: missing {field}")
            continue
        if symbol and symbol not in title:
            errors.append(f"{translation_id}: {field} must preserve symbol {symbol}")
        for token in str(source_row.get("numeric_tokens") or "").split("|"):
            if token and not numeric_token_present(token, title):
                errors.append(f"{translation_id}: {field} missing numeric token {token}")
    confidence = translated_row.get("confidence")
    if not isinstance(confidence, (int, float)) or confidence < 0 or confidence > 1:
        errors.append(f"{translation_id}: confidence must be a number from 0 to 1")
    if not isinstance(translated_row.get("needs_review"), bool):
        errors.append(f"{translation_id}: needs_review must be boolean")
    return errors


def load_translation_rows(translation_dir: Path) -> tuple[dict[str, dict[str, Any]], list[str]]:
    translations: dict[str, dict[str, Any]] = {}
    duplicate_ids: list[str] = []
    for path in sorted(translation_dir.glob("batch_*.translated.jsonl")):
        for row in read_jsonl(path):
            translation_id = str(row.get("translation_id") or "")
            if translation_id in translations:
                duplicate_ids.append(translation_id)
            translations[translation_id] = row
    return translations, duplicate_ids


def merge_and_validate(source_path: Path, translation_dir: Path, merged_dir: Path) -> dict[str, Any]:
    source_rows = read_jsonl(source_path)
    source_by_id = {row["translation_id"]: row for row in source_rows}
    translations, duplicate_ids = load_translation_rows(translation_dir)
    missing_ids = [translation_id for translation_id in source_by_id if translation_id not in translations]
    extra_ids = [translation_id for translation_id in translations if translation_id not in source_by_id]
    invalid_errors: list[str] = []
    merged_rows: list[dict[str, Any]] = []

    for translation_id, source_row in source_by_id.items():
        translated_row = translations.get(translation_id)
        if translated_row is None:
            continue
        row_errors = validate_translation_row(source_row, translated_row)
        invalid_errors.extend(row_errors)
        merged_rows.append(
            {
                **source_row,
                "title_en": str(translated_row.get("title_en") or "").strip(),
                "title_cn": str(translated_row.get("title_cn") or "").strip(),
                "title_tw": str(translated_row.get("title_tw") or "").strip(),
                "confidence": translated_row.get("confidence"),
                "needs_review": translated_row.get("needs_review"),
                "translation_notes": str(translated_row.get("translation_notes") or "").strip(),
            }
        )

    report = {
        "generated_at": utc_now_iso(),
        "source_count": len(source_rows),
        "translated_count": len(translations),
        "merged_count": len(merged_rows),
        "missing_count": len(missing_ids),
        "duplicate_count": len(duplicate_ids),
        "extra_count": len(extra_ids),
        "invalid_count": len(invalid_errors),
        "missing_ids": missing_ids[:200],
        "duplicate_ids": duplicate_ids[:200],
        "extra_ids": extra_ids[:200],
        "invalid_errors": invalid_errors[:500],
    }

    merged_dir.mkdir(parents=True, exist_ok=True)
    write_jsonl(merged_dir / "event_title_translations.jsonl", merged_rows)
    write_csv(
        merged_dir / "event_title_translations.csv",
        merged_rows,
        [
            "translation_id",
            "timeline_id",
            "action_id",
            "symbol",
            "event_date",
            "event_type",
            "event_code",
            "event_title_vi",
            "title_en",
            "title_cn",
            "title_tw",
            "confidence",
            "needs_review",
            "translation_notes",
            "source",
            "title_hash",
            "numeric_tokens",
        ],
    )
    write_json(merged_dir / "coverage_report.json", report)

    if report["missing_count"] or report["duplicate_count"] or report["extra_count"] or report["invalid_count"]:
        raise SystemExit(f"coverage validation failed: {merged_dir / 'coverage_report.json'}")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Merge and validate local event title translations.")
    parser.add_argument("--source", default="output/event_title_i18n/source/event_titles.jsonl")
    parser.add_argument("--translation-dir", default="output/event_title_i18n/translations")
    parser.add_argument("--merged-dir", default="output/event_title_i18n/merged")
    args = parser.parse_args()
    report = merge_and_validate(Path(args.source), Path(args.translation_dir), Path(args.merged_dir))
    print(f"coverage ok: {report['merged_count']} translated event titles")
    print(f"merged jsonl: {Path(args.merged_dir) / 'event_title_translations.jsonl'}")
    print(f"merged csv: {Path(args.merged_dir) / 'event_title_translations.csv'}")


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Run tests and verify they pass**

Run:

```powershell
$env:PYTHONPATH = (Resolve-Path backend).Path
.\.venv\Scripts\python.exe -m unittest discover -s backend/scripts/event_title_i18n -p "*_test.py"
```

Expected:

```text
Ran 3 tests

OK
```

---

## Task 6: Add VPS Exporter

**Files:**

- Create: `backend/scripts/event_title_i18n/export_titles.py`

- [ ] **Step 1: Create exporter**

Create `backend/scripts/event_title_i18n/export_titles.py`:

```python
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row

from scripts.event_title_i18n.common import (
    build_connection_kwargs,
    source_row_from_db,
    utc_now_iso,
    write_csv,
    write_json,
    write_jsonl,
)

SOURCE_QUERY = """
SELECT timeline_id, action_id, symbol, event_date, event_type, event_code, event_title, source
FROM tradingweb_events.company_event_timeline
WHERE event_title IS NOT NULL
  AND btrim(event_title) <> ''
ORDER BY symbol ASC, event_date ASC, timeline_id ASC
"""

SOURCE_QUERY_WITH_LIMIT = """
SELECT timeline_id, action_id, symbol, event_date, event_type, event_code, event_title, source
FROM tradingweb_events.company_event_timeline
WHERE event_title IS NOT NULL
  AND btrim(event_title) <> ''
ORDER BY symbol ASC, event_date ASC, timeline_id ASC
LIMIT %(limit)s
"""


def fetch_event_titles(limit: int | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    connection_kwargs = build_connection_kwargs()
    query = SOURCE_QUERY_WITH_LIMIT if limit else SOURCE_QUERY
    params = {"limit": limit} if limit else None
    with psycopg.connect(**connection_kwargs, row_factory=dict_row) as conn:
        with conn.cursor() as cursor:
            cursor.execute("SET statement_timeout TO '30s'")
            cursor.execute("SELECT current_database() AS database_name, current_user AS user_name")
            db_info = dict(cursor.fetchone())
            cursor.execute(query, params)
            rows = [source_row_from_db(dict(row)) for row in cursor.fetchall()]
    return rows, db_info


def write_export(output_dir: Path, rows: list[dict[str, Any]], db_info: dict[str, Any], limit: int | None) -> dict[str, Any]:
    source_dir = output_dir / "source"
    jsonl_path = source_dir / "event_titles.jsonl"
    csv_path = source_dir / "event_titles.csv"
    manifest_path = source_dir / "translation_manifest.json"
    write_jsonl(jsonl_path, rows)
    write_csv(
        csv_path,
        rows,
        [
            "translation_id",
            "timeline_id",
            "action_id",
            "symbol",
            "event_date",
            "event_type",
            "event_code",
            "event_title_vi",
            "title_hash",
            "numeric_tokens",
            "source",
        ],
    )
    manifest = {
        "generated_at": utc_now_iso(),
        "database": db_info.get("database_name"),
        "database_user": db_info.get("user_name"),
        "source_table": "tradingweb_events.company_event_timeline",
        "source_count": len(rows),
        "limit": limit,
        "jsonl_path": str(jsonl_path),
        "csv_path": str(csv_path),
        "languages_required": ["en", "cn", "tw"],
    }
    write_json(manifest_path, manifest)
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Export event titles from VPS PostgreSQL for local translation.")
    parser.add_argument("--output-dir", default="output/event_title_i18n")
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()
    limit = args.limit if args.limit > 0 else None
    rows, db_info = fetch_event_titles(limit=limit)
    manifest = write_export(Path(args.output_dir), rows, db_info, limit)
    print(f"exported {manifest['source_count']} event titles from {manifest['source_table']}")
    print(f"jsonl: {manifest['jsonl_path']}")
    print(f"csv: {manifest['csv_path']}")
```

- [ ] **Step 2: Run unit tests**

Run:

```powershell
$env:PYTHONPATH = (Resolve-Path backend).Path
.\.venv\Scripts\python.exe -m unittest discover -s backend/scripts/event_title_i18n -p "*_test.py"
```

Expected:

```text
Ran 3 tests

OK
```

---

## Task 7: Add Subagent Task Generator And Translation Rules

**Files:**

- Create: `docs/event_title_i18n_subagent_rules.md`
- Create: `backend/scripts/event_title_i18n/make_subagent_tasks.py`

- [ ] **Step 1: Create subagent translation rules**

Create `docs/event_title_i18n_subagent_rules.md`:

```markdown
# Event Title I18n Subagent Rules

You translate Vietnamese corporate event titles from TRADINGWEB into English, Simplified Chinese, and Traditional Chinese.

## Output Schema

Each output line must be a JSON object:

```json
{
  "translation_id": "timeline-123",
  "symbol": "VIC",
  "event_title_vi": "VIC - Tổ chức ĐHĐCĐ thường niên 2026",
  "title_en": "VIC - 2026 Annual General Meeting",
  "title_cn": "VIC - 2026年年度股东大会",
  "title_tw": "VIC - 2026年年度股東大會",
  "confidence": 0.95,
  "needs_review": false,
  "translation_notes": ""
}
```

## Rules

- Preserve the ticker exactly at the beginning of each title.
- Preserve all years, ratios, percentages, prices, and share quantities.
- Translate `ĐHĐCĐ thường niên` as Annual General Meeting, 年度股东大会, 年度股東大會.
- Translate `ĐHĐCĐ bất thường` as Extraordinary General Meeting, 临时股东大会, 臨時股東大會.
- Translate `Phát hành cổ phiếu thưởng` as bonus share issuance, 发行红股, 發行紅股.
- Translate `cổ đông hiện hữu` as existing shareholders, 现有股东, 現有股東.
- Translate `cổ tức tiền mặt` as cash dividend, 现金股息, 現金股息.
- Translate `trả cổ tức bằng cổ phiếu` as stock dividend, 股票股息, 股票股息.
- Translate `tỷ lệ 5 : 1` as ratio 5:1, 比例5:1, 比例5:1.
- Translate `giá 15.000 đồng/cp` as price VND 15,000/share, 价格为每股15,000越南盾, 價格為每股15,000越南盾.
- Keep titles concise. Do not add commentary inside title fields.
- Set `needs_review` to true when the Vietnamese title is ambiguous or malformed.
- Set `confidence` from 0 to 1.
- Write only JSONL to the requested output file.
```

- [ ] **Step 2: Create task generator**

Create `backend/scripts/event_title_i18n/make_subagent_tasks.py`:

```python
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def load_manifest(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def build_prompt(batch: dict[str, Any], rules_path: Path) -> str:
    input_path = batch["input_path"]
    output_path = batch["expected_output_path"]
    row_count = batch["row_count"]
    batch_id = batch["batch_id"]
    return f"""# Event Title Translation Task: {batch_id}

Read the rules file first:

```text
{rules_path}
```

Input JSONL:

```text
{input_path}
```

Output JSONL:

```text
{output_path}
```

Translate exactly {row_count} input rows into English, Simplified Chinese, and Traditional Chinese.

Required steps:

1. Read every JSON object from the input JSONL.
2. Create one output JSON object per input object.
3. Preserve `translation_id`, `symbol`, and `event_title_vi` exactly.
4. Fill `title_en`, `title_cn`, and `title_tw`.
5. Fill `confidence`, `needs_review`, and `translation_notes`.
6. Write JSONL to the output path.
7. Do not modify source files or database state.
"""


def make_subagent_tasks(manifest_path: Path, task_dir: Path, rules_path: Path) -> dict[str, Any]:
    manifest = load_manifest(manifest_path)
    task_dir.mkdir(parents=True, exist_ok=True)
    tasks: list[dict[str, Any]] = []
    for batch in manifest["batches"]:
        prompt = build_prompt(batch, rules_path)
        task_path = task_dir / f"{batch['batch_id']}.prompt.md"
        task_path.write_text(prompt, encoding="utf-8")
        tasks.append(
            {
                "batch_id": batch["batch_id"],
                "task_path": str(task_path),
                "input_path": batch["input_path"],
                "expected_output_path": batch["expected_output_path"],
                "row_count": batch["row_count"],
            }
        )
    return {
        "task_count": len(tasks),
        "tasks": tasks,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Create one subagent prompt file per event title translation batch.")
    parser.add_argument("--manifest", default="output/event_title_i18n/batch_manifest.json")
    parser.add_argument("--task-dir", default="output/event_title_i18n/subagent_tasks")
    parser.add_argument("--rules", default="docs/event_title_i18n_subagent_rules.md")
    args = parser.parse_args()
    result = make_subagent_tasks(Path(args.manifest), Path(args.task_dir), Path(args.rules))
    print(f"created {result['task_count']} subagent task prompts")
    for task in result["tasks"][:10]:
        print(f"{task['batch_id']}: {task['task_path']}")


if __name__ == "__main__":
    main()
```

- [ ] **Step 3: Run unit tests**

Run:

```powershell
$env:PYTHONPATH = (Resolve-Path backend).Path
.\.venv\Scripts\python.exe -m unittest discover -s backend/scripts/event_title_i18n -p "*_test.py"
```

Expected:

```text
Ran 3 tests

OK
```

---

## Task 8: Export Current VPS Event Titles

**Files:**

- Runtime artifact: `output/event_title_i18n/source/event_titles.jsonl`
- Runtime artifact: `output/event_title_i18n/source/event_titles.csv`
- Runtime artifact: `output/event_title_i18n/source/translation_manifest.json`

- [ ] **Step 1: Start the VPS tunnel**

Open a separate PowerShell terminal and run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB
ssh -N -L 15432:127.0.0.1:5432 nick-claw1
```

Expected:

```text
The command keeps running without printing output.
```

- [ ] **Step 2: Load local DB environment**

In the implementation terminal:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB
if (Test-Path .env) {
  Get-Content .env | ForEach-Object {
    if ($_ -match '^([^#=]+)=(.*)$') {
      [Environment]::SetEnvironmentVariable($matches[1], $matches[2], 'Process')
    }
  }
}
$env:POSTGRES_HOST = '127.0.0.1'
$env:POSTGRES_PORT = '15432'
$env:POSTGRES_DB = 'openclaw'
$env:POSTGRES_USER = if ($env:POSTGRES_USER) { $env:POSTGRES_USER } else { 'claw_readonly' }
$env:PYTHONPATH = (Resolve-Path backend).Path
```

Expected:

```text
No output.
```

- [ ] **Step 3: Smoke test DB access**

Run:

```powershell
.\.venv\Scripts\python.exe -c "import psycopg, os; conn=psycopg.connect(host=os.getenv('POSTGRES_HOST'), port=os.getenv('POSTGRES_PORT'), dbname=os.getenv('POSTGRES_DB'), user=os.getenv('POSTGRES_USER'), password=os.getenv('POSTGRES_PASSWORD')); cur=conn.cursor(); cur.execute('select current_database(), current_user'); print(cur.fetchone()); conn.close()"
```

Expected:

```text
('openclaw', 'claw_readonly')
```

If the local environment uses another read-capable VPS user, the second tuple value prints that username instead of `claw_readonly`.

- [ ] **Step 4: Export all event titles**

Run:

```powershell
.\.venv\Scripts\python.exe -m scripts.event_title_i18n.export_titles --output-dir output/event_title_i18n
```

Expected:

```text
exported 123 event titles from tradingweb_events.company_event_timeline
jsonl: output\event_title_i18n\source\event_titles.jsonl
csv: output\event_title_i18n\source\event_titles.csv
```

The numeric count in the first line is generated from the VPS snapshot and must be greater than zero.

- [ ] **Step 5: Confirm manifest count**

Run:

```powershell
Get-Content output/event_title_i18n/source/translation_manifest.json
```

Expected shape:

```json
{
  "database": "openclaw",
  "languages_required": [
    "en",
    "cn",
    "tw"
  ],
  "source_count": 1,
  "source_table": "tradingweb_events.company_event_timeline"
}
```

The actual `source_count` must match the full VPS snapshot and will usually be greater than `1`.

---

## Task 9: Split Export Into Translation Batches

**Files:**

- Runtime artifact: `output/event_title_i18n/batches/*.jsonl`
- Runtime artifact: `output/event_title_i18n/batch_manifest.json`

- [ ] **Step 1: Split into batches**

Run:

```powershell
$env:PYTHONPATH = (Resolve-Path backend).Path
.\.venv\Scripts\python.exe -m scripts.event_title_i18n.split_batches --source output/event_title_i18n/source/event_titles.jsonl --batch-dir output/event_title_i18n/batches --translation-dir output/event_title_i18n/translations --batch-size 80 --manifest output/event_title_i18n/batch_manifest.json
```

Expected:

```text
created 2 batches for 123 event titles
manifest: output/event_title_i18n/batch_manifest.json
```

The actual batch count depends on `--batch-size`. The event title count must equal `source_count` in `translation_manifest.json`.

- [ ] **Step 2: Inspect first batch**

Run:

```powershell
Get-Content output/event_title_i18n/batches/batch_0001.jsonl | Select-Object -First 3
```

Expected:

```json
{"action_id":101,"event_title_vi":"VIC - Tổ chức ĐHĐCĐ thường niên 2026","translation_id":"timeline-1"}
```

The actual first row depends on the VPS ordering. The output must be JSONL with source rows and no translated title fields.

---

## Task 10: Generate Subagent Prompts

**Files:**

- Runtime artifact: `output/event_title_i18n/subagent_tasks/*.prompt.md`

- [ ] **Step 1: Generate task prompt files**

Run:

```powershell
$env:PYTHONPATH = (Resolve-Path backend).Path
.\.venv\Scripts\python.exe -m scripts.event_title_i18n.make_subagent_tasks --manifest output/event_title_i18n/batch_manifest.json --task-dir output/event_title_i18n/subagent_tasks --rules docs/event_title_i18n_subagent_rules.md
```

Expected:

```text
created 2 subagent task prompts
batch_0001: output\event_title_i18n\subagent_tasks\batch_0001.prompt.md
```

- [ ] **Step 2: Inspect first prompt**

Run:

```powershell
Get-Content output/event_title_i18n/subagent_tasks/batch_0001.prompt.md | Select-Object -First 40
```

Expected:

```text
# Event Title Translation Task: batch_0001
Read the rules file first:
```

---

## Task 11: Dispatch Translation Subagents

**Files:**

- Runtime input: `output/event_title_i18n/subagent_tasks/*.prompt.md`
- Runtime output: `output/event_title_i18n/translations/*.translated.jsonl`

- [ ] **Step 1: Count task prompts**

Run:

```powershell
$expected = (Get-ChildItem output/event_title_i18n/subagent_tasks/*.prompt.md).Count
$expected
```

Expected:

```text
2
```

This must match `batch_count` in `output/event_title_i18n/batch_manifest.json`.

- [ ] **Step 2: Dispatch subagents in waves**

Use `superpowers:subagent-driven-development`. Dispatch one fresh subagent per prompt file. For large exports, use waves of 5 to 10 prompt files so review remains manageable.

The dispatcher message for each subagent must be:

```text
Read the task prompt file at C:\Users\WE\Projects\TRADINGWEB\output\event_title_i18n\subagent_tasks\batch_0001.prompt.md and complete exactly that translation task. Write only the requested JSONL output file. Do not modify source files, scripts, docs, or database state.
```

For `batch_0002.prompt.md`, replace only the concrete filename in the path with `batch_0002.prompt.md`. Continue until every prompt file has a matching translated output.

- [ ] **Step 3: Check batch output count**

Run:

```powershell
$expected = (Get-ChildItem output/event_title_i18n/batches/batch_*.jsonl).Count
$actual = (Get-ChildItem output/event_title_i18n/translations/batch_*.translated.jsonl -ErrorAction SilentlyContinue).Count
"$actual / $expected translated batch files"
```

Expected:

```text
2 / 2 translated batch files
```

- [ ] **Step 4: Inspect one translated output**

Run:

```powershell
Get-Content output/event_title_i18n/translations/batch_0001.translated.jsonl | Select-Object -First 2
```

Expected:

```json
{"confidence":0.95,"event_title_vi":"VIC - Tổ chức ĐHĐCĐ thường niên 2026","needs_review":false,"symbol":"VIC","title_cn":"VIC - 2026年年度股东大会","title_en":"VIC - 2026 Annual General Meeting","title_tw":"VIC - 2026年年度股東大會","translation_id":"timeline-1","translation_notes":""}
```

The exact symbols and titles depend on the first VPS batch.

---

## Task 12: Merge And Validate 100% Coverage

**Files:**

- Runtime artifact: `output/event_title_i18n/merged/event_title_translations.jsonl`
- Runtime artifact: `output/event_title_i18n/merged/event_title_translations.csv`
- Runtime artifact: `output/event_title_i18n/merged/coverage_report.json`

- [ ] **Step 1: Run merge and coverage validation**

Run:

```powershell
$env:PYTHONPATH = (Resolve-Path backend).Path
.\.venv\Scripts\python.exe -m scripts.event_title_i18n.merge_and_validate --source output/event_title_i18n/source/event_titles.jsonl --translation-dir output/event_title_i18n/translations --merged-dir output/event_title_i18n/merged
```

Expected success:

```text
coverage ok: 123 translated event titles
merged jsonl: output\event_title_i18n\merged\event_title_translations.jsonl
merged csv: output\event_title_i18n\merged\event_title_translations.csv
```

If validation fails, open:

```powershell
Get-Content output/event_title_i18n/merged/coverage_report.json
```

Fix only the listed translated batch files, then rerun merge and validation.

- [ ] **Step 2: Verify final report**

Run:

```powershell
Get-Content output/event_title_i18n/merged/coverage_report.json
```

Expected shape:

```json
{
  "duplicate_count": 0,
  "extra_count": 0,
  "invalid_count": 0,
  "missing_count": 0,
  "merged_count": 1,
  "source_count": 1,
  "translated_count": 1
}
```

The actual counts must equal the VPS export count.

- [ ] **Step 3: Verify CSV opens with expected columns**

Run:

```powershell
Import-Csv output/event_title_i18n/merged/event_title_translations.csv | Select-Object -First 1 | Format-List
```

Expected fields include:

```text
translation_id
timeline_id
action_id
symbol
event_date
event_type
event_code
event_title_vi
title_en
title_cn
title_tw
confidence
needs_review
translation_notes
```

---

## Task 13: Final Verification And Handoff Summary

**Files:**

- Source code files created in `backend/scripts/event_title_i18n/`
- Local artifacts under `output/event_title_i18n/`

- [ ] **Step 1: Run pure Python tests**

Run:

```powershell
$env:PYTHONPATH = (Resolve-Path backend).Path
.\.venv\Scripts\python.exe -m unittest discover -s backend/scripts/event_title_i18n -p "*_test.py"
```

Expected:

```text
Ran 3 tests

OK
```

- [ ] **Step 2: Run Django system check**

Run:

```powershell
.\.venv\Scripts\python.exe backend\manage.py check
```

Expected:

```text
System check identified no issues
```

- [ ] **Step 3: Confirm no generated translation artifacts are staged**

Run:

```powershell
git status --short
```

Expected:

```text
M .gitignore
?? backend/scripts/__init__.py
?? backend/scripts/event_title_i18n/
?? docs/event_title_i18n_subagent_rules.md
?? docs/superpowers/plans/2026-06-08-tradingweb-event-title-local-translation.md
```

No `output/event_title_i18n/` files should appear.

- [ ] **Step 4: Write local handoff note**

Create this local file after validation passes:

```text
output/event_title_i18n/README.local.txt
```

Content:

```text
TRADINGWEB event_title translation local artifacts

Source:
- VPS table: tradingweb_events.company_event_timeline
- Export: output/event_title_i18n/source/event_titles.jsonl

Final translated artifacts:
- output/event_title_i18n/merged/event_title_translations.jsonl
- output/event_title_i18n/merged/event_title_translations.csv
- output/event_title_i18n/merged/coverage_report.json

Completion rule:
- coverage_report.json has missing_count = 0
- coverage_report.json has duplicate_count = 0
- coverage_report.json has invalid_count = 0

Database import is not part of this run.
```

- [ ] **Step 5: Commit only scripts/docs**

Run:

```powershell
git add .gitignore backend/scripts/__init__.py backend/scripts/event_title_i18n docs/event_title_i18n_subagent_rules.md docs/superpowers/plans/2026-06-08-tradingweb-event-title-local-translation.md
git commit -m "chore: add local event title translation pipeline plan and scripts"
```

Expected:

```text
chore: add local event title translation pipeline plan and scripts
```

The full Git output also includes the active branch name and generated commit hash.

---

## Self Review Checklist

- [ ] The plan queries only `tradingweb_events.company_event_timeline` and never writes to VPS.
- [ ] The generated source artifact contains every non-empty `event_title` from the current VPS snapshot.
- [ ] The generated prompt files give subagents exact input and output paths.
- [ ] The validator rejects missing language fields, duplicate translations, extra translations, changed Vietnamese titles, missing ticker symbols, and missing numeric tokens.
- [ ] Completion is defined by merged JSONL/CSV plus a zero-error coverage report.
- [ ] DB table design and DB import are explicitly left for a later decision.
