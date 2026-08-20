"""Build a compact JSON translation seed from VNEngine CSV exports.

The output intentionally contains labels and lookup keys only. It does not
include financial-report fact values, price history, descriptions, or long HTML
history fields.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any


CSV_FILES = {
    "companies": "public_companies.csv",
    "report_terms": "public_report_norm_definition.csv",
    "derived_metrics": "public_derived_metric_mapping.csv",
    "metric_pillars": "public_metric_pillar_mapping.csv",
    "icb_level1": "public_icb_level1.csv",
    "icb_level2": "public_icb_level2.csv",
    "icb_level3": "public_icb_level3.csv",
    "icb_level4": "public_icb_level4.csv",
    "icb_level5": "public_icb_level5.csv",
}


def main() -> int:
    parser = argparse.ArgumentParser(description="Build VNEngine translation seed JSON")
    parser.add_argument("--csv-dir", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--pretty", action="store_true")
    args = parser.parse_args()

    csv_dir = Path(args.csv_dir)
    payload = {
        "source": "vnengine_csv_exports",
        "version": 1,
        "notes": [
            "Labels only; financial statement values are intentionally excluded.",
            "Use report_norm_id + business_type + report_type to map financial statement rows.",
            "Use symbol/company_id to map company display names and aliases.",
        ],
        "companies": build_companies(csv_dir / CSV_FILES["companies"]),
        "financial_statement_terms": build_report_terms(csv_dir / CSV_FILES["report_terms"]),
        "derived_metrics": build_derived_metrics(csv_dir / CSV_FILES["derived_metrics"]),
        "metric_pillars": build_metric_pillars(csv_dir / CSV_FILES["metric_pillars"]),
        "industries": build_industries(csv_dir),
    }

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2 if args.pretty else None)
        handle.write("\n")
    print(json.dumps(summary(payload, out_path), ensure_ascii=False))
    return 0


def build_companies(path: Path) -> list[dict[str, Any]]:
    rows = []
    for row in read_rows(path):
        rows.append(
            compact(
                {
                    "company_id": as_int(row.get("id")),
                    "symbol": upper(row.get("ticker")),
                    "exchange": clean(row.get("exchange")),
                    "is_active": parse_bool(row.get("is_active")),
                    "labels": labels(
                        vi=row.get("name"),
                        en=row.get("name_en"),
                        zh_cn=row.get("name_cn"),
                        zh_tw=row.get("name_tw"),
                    ),
                    "icb": compact(
                        {
                            "level1_id": as_int(row.get("icb_level1_id")),
                            "level2_id": as_int(row.get("icb_level2_id")),
                            "level3_id": as_int(row.get("icb_level3_id")),
                            "level4_id": as_int(row.get("icb_level4_id")),
                            "level5_id": as_int(row.get("icb_level5_id")),
                        }
                    ),
                }
            )
        )
    return rows


def build_report_terms(path: Path) -> list[dict[str, Any]]:
    rows = []
    for row in read_rows(path):
        rows.append(
            compact(
                {
                    "term_id": as_int(row.get("id")),
                    "report_norm_id": clean(row.get("report_norm_id")),
                    "parent_norm_id": clean(row.get("parent_norm_id")),
                    "business_type": clean(row.get("business_type")),
                    "report_type": clean(row.get("report_type")),
                    "level": as_int(row.get("level")),
                    "display_order": as_int(row.get("display_order")),
                    "bold": parse_bool(row.get("bold")),
                    "statement": labels(
                        vi=row.get("component_name"),
                        zh_cn=row.get("component_name_cn"),
                        zh_tw=row.get("component_name_tw"),
                    ),
                    "labels": labels(
                        vi=row.get("name"),
                        en=row.get("name_en"),
                        zh_cn=row.get("name_cn"),
                        zh_tw=row.get("name_tw"),
                    ),
                    "unit": labels(
                        vi=row.get("unit"),
                        en=row.get("unit_en"),
                        zh_cn=row.get("unit_cn"),
                        zh_tw=row.get("unit_tw"),
                    ),
                }
            )
        )
    return rows


def build_derived_metrics(path: Path) -> list[dict[str, Any]]:
    return [
        compact(
            {
                "metric_code": clean(row.get("derived_column")),
                "labels": labels(vi=row.get("cstc_norm_name")),
                "source_reports": split_csv(row.get("source_reports"), sep="+"),
            }
        )
        for row in read_rows(path)
    ]


def build_metric_pillars(path: Path) -> list[dict[str, Any]]:
    return [
        compact(
            {
                "id": as_int(row.get("id")),
                "profile_name": clean(row.get("profile_name")),
                "business_type": clean(row.get("business_type")),
                "pillar": clean(row.get("pillar")),
                "weight": as_float(row.get("weight")),
                "labels": labels(vi=row.get("metric_name")),
            }
        )
        for row in read_rows(path)
    ]


def build_industries(csv_dir: Path) -> list[dict[str, Any]]:
    result = []
    for level in range(1, 6):
        parent_key = f"icb_level{level - 1}_id" if level > 1 else None
        for row in read_rows(csv_dir / CSV_FILES[f"icb_level{level}"]):
            result.append(
                compact(
                    {
                        "level": level,
                        "id": as_int(row.get("id")),
                        "parent_id": as_int(row.get(parent_key)) if parent_key else None,
                        "labels": labels(
                            vi=row.get("name"),
                            en=row.get("name_en"),
                            zh_cn=row.get("name_cn"),
                            zh_tw=row.get("name_tw"),
                        ),
                    }
                )
            )
    return result


def read_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        raise FileNotFoundError(path)
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def labels(vi: str | None = None, en: str | None = None, zh_cn: str | None = None, zh_tw: str | None = None) -> dict[str, str]:
    return compact({"vi": clean(vi), "en": clean(en), "zh_cn": clean(zh_cn), "zh_tw": clean(zh_tw)})


def clean(value: str | None) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def upper(value: str | None) -> str | None:
    text = clean(value)
    return text.upper() if text else None


def parse_bool(value: str | None) -> bool | None:
    text = clean(value)
    if text is None:
        return None
    lowered = text.lower()
    if lowered in {"t", "true", "1", "yes", "y"}:
        return True
    if lowered in {"f", "false", "0", "no", "n"}:
        return False
    return None


def as_int(value: str | None) -> int | None:
    text = clean(value)
    if text is None:
        return None
    try:
        return int(float(text))
    except ValueError:
        return None


def as_float(value: str | None) -> float | None:
    text = clean(value)
    if text is None:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def split_csv(value: str | None, sep: str = ",") -> list[str]:
    text = clean(value)
    if not text:
        return []
    return [part.strip() for part in text.split(sep) if part.strip()]


def compact(value: dict[str, Any]) -> dict[str, Any]:
    return {key: item for key, item in value.items() if item not in (None, "", [], {})}


def summary(payload: dict[str, Any], out_path: Path) -> dict[str, Any]:
    return {
        "status": "success",
        "out": str(out_path),
        "companies": len(payload["companies"]),
        "financial_statement_terms": len(payload["financial_statement_terms"]),
        "derived_metrics": len(payload["derived_metrics"]),
        "metric_pillars": len(payload["metric_pillars"]),
        "industries": len(payload["industries"]),
    }


if __name__ == "__main__":
    raise SystemExit(main())
