from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from scripts.event_title_i18n.common import (
    LANGUAGES,
    extract_title_prefix,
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
    title_prefix = extract_title_prefix(source_row.get("event_title_vi"))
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
        if title_prefix and not title.startswith(title_prefix):
            errors.append(f"{translation_id}: {field} must preserve title prefix {title_prefix}")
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
