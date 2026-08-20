"""Build review candidates for missing financial field translations.

This script does not change the runtime registry or the database. It combines
the missing-field audit with CLAW evidence files and emits a CSV for manual
review.
"""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass
from pathlib import Path


TOOL_DIR = Path(__file__).resolve().parent
REPO_ROOT = TOOL_DIR.parents[1]

MISSING_PATH = TOOL_DIR / "missing_financial_field_translations.csv"
SEED_PATH = TOOL_DIR / "financial_field_registry.seed.json"
OVERRIDE_PATH = TOOL_DIR / "manual_translation_overrides.json"
OUTPUT_PATH = TOOL_DIR / "enrichment_candidates.csv"

CLAW_ROOT = Path(r"C:\Users\WE\PyCharmMiscProject\CLAW")
FIELD_MAPPING_PATH = CLAW_ROOT / "fiintrade" / "FIELD_MAPPING_VERIFIED.md"
CROSS_INDUSTRY_PATH = CLAW_ROOT / "fiintrade" / "good" / "test" / "cross_industry_dump.txt"


INFERRED_LABELS = {
    "bsa33": {
        "vi": "Giá trị còn lại của tài sản cố định thuê tài chính",
        "en": "Net book value of finance lease assets",
        "zh_cn": "融资租赁固定资产 - 账面价值",
        "zh_tw": "融資租賃固定資產 - 帳面價值",
        "evidence": "Between bsa32 accumulated depreciation of tangible fixed assets and bsa36 net book value of intangible fixed assets; finance lease fixed-asset triplet pattern.",
    },
    "bsa34": {
        "vi": "Nguyên giá tài sản cố định thuê tài chính",
        "en": "Finance lease assets - cost",
        "zh_cn": "融资租赁固定资产 - 原值",
        "zh_tw": "融資租賃固定資產 - 原值",
        "evidence": "Between bsa33 and bsa35; cost line in finance lease fixed-asset triplet pattern.",
    },
    "bsa35": {
        "vi": "Hao mòn lũy kế tài sản cố định thuê tài chính",
        "en": "Finance lease assets - accumulated depreciation",
        "zh_cn": "融资租赁固定资产 - 累计折旧",
        "zh_tw": "融資租賃固定資產 - 累計折舊",
        "evidence": "Between bsa34 and bsa36; accumulated depreciation line in finance lease fixed-asset triplet pattern.",
    },
    "bsa41": {
        "vi": "Nguyên giá bất động sản đầu tư",
        "en": "Investment property - cost",
        "zh_cn": "投资性房地产 - 原值",
        "zh_tw": "投資性不動產 - 原值",
        "evidence": "Immediately after bsa40 investment property and before bsa42; cost/depreciation pair pattern.",
    },
    "bsa42": {
        "vi": "Hao mòn lũy kế bất động sản đầu tư",
        "en": "Investment property - accumulated depreciation",
        "zh_cn": "投资性房地产 - 累计折旧",
        "zh_tw": "投資性不動產 - 累計折舊",
        "evidence": "Immediately after bsa41 and before bsa43 long-term investments; accumulated depreciation pair pattern.",
    },
}


@dataclass
class Evidence:
    vi: str = ""
    source: str = ""
    line_no: int | None = None


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def normalize_code(value: str) -> str:
    return str(value or "").strip().lower()


def clean_label(value: str) -> str:
    text = re.sub(r"`|\*\*|✅|⚠️|⚠|⊕", "", value or "")
    text = re.sub(r"\([^)]*verified[^)]*\)", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s+", " ", text).strip()
    return text.strip(" -")


def parse_verified_mapping(path: Path) -> dict[str, Evidence]:
    if not path.exists():
        return {}
    found: dict[str, Evidence] = {}
    line_pattern = re.compile(r"^\|\s*`?([A-Za-z][A-Za-z0-9_]+)`?\s*\|\s*([^|]+?)\s*\|")
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        match = line_pattern.match(line)
        if not match:
            continue
        code = normalize_code(match.group(1))
        label = clean_label(match.group(2))
        if not code or not label or label.lower() in {"ý nghĩa", "code"}:
            continue
        found.setdefault(code, Evidence(vi=label, source="FIELD_MAPPING_VERIFIED.md", line_no=line_no))
    return found


def parse_cross_industry_order(path: Path) -> dict[str, dict[str, str]]:
    if not path.exists():
        return {}
    text = path.read_text(encoding="utf-16")
    section = ""
    order: list[str] = []
    code_line = re.compile(r"^\s*([A-Za-z][A-Za-z0-9_]+)\s*\|")
    for line in text.splitlines():
        upper = line.upper()
        if "BALANCE SHEET" in upper:
            section = "balance_sheet"
            continue
        if "INCOME STATEMENT" in upper or "KET QUA" in upper:
            section = "income_statement"
            continue
        if "CASH FLOW" in upper or "LUU CHUYEN" in upper:
            section = "cash_flow"
            continue
        match = code_line.match(line)
        if not match:
            continue
        code = normalize_code(match.group(1))
        if section == "balance_sheet" and code.startswith(("bsa", "bsb", "bss", "bsi")):
            order.append(code)

    neighbors: dict[str, dict[str, str]] = {}
    for index, code in enumerate(order):
        before = order[index - 1] if index > 0 else ""
        after = order[index + 1] if index + 1 < len(order) else ""
        neighbors[code] = {"neighbor_before": before, "neighbor_after": after}
    return neighbors


def main() -> int:
    seed = load_json(SEED_PATH)
    overrides = load_json(OVERRIDE_PATH)
    verified = parse_verified_mapping(FIELD_MAPPING_PATH)
    neighbors = parse_cross_industry_order(CROSS_INDUSTRY_PATH)

    with MISSING_PATH.open(encoding="utf-8-sig", newline="") as handle:
        missing_rows = list(csv.DictReader(handle))

    output_fields = [
        "field_code",
        "stmt_type",
        "scope",
        "row_count",
        "symbol_count",
        "current_status",
        "candidate_vi",
        "candidate_en",
        "candidate_zh_cn",
        "candidate_zh_tw",
        "evidence_source",
        "confidence",
        "neighbor_before",
        "neighbor_after",
        "recommendation",
        "notes",
    ]

    rows = []
    for item in missing_rows:
        code = normalize_code(item["field_code"])
        override = overrides.get(code, {})
        verified_evidence = verified.get(code)
        inferred = INFERRED_LABELS.get(code)
        neighbor = neighbors.get(code, {})

        current_status = "missing"
        candidate_vi = ""
        source = ""
        confidence = "none"
        recommendation = "keep_missing"
        notes = ""

        if verified_evidence:
            candidate_vi = verified_evidence.vi
            source = f"{verified_evidence.source}:{verified_evidence.line_no}"
            confidence = "verified_vi"
            recommendation = "review_translations"
            current_status = "verified_vi_source"
        elif inferred:
            candidate_vi = inferred["vi"]
            source = "cross_industry_dump.txt:neighbor_inference"
            confidence = "inferred_high"
            recommendation = "review_required"
            current_status = "inferred_candidate"
            notes = inferred["evidence"]
        elif override:
            source = "manual_translation_overrides.json"
            confidence = "translation_override_only"
            recommendation = "needs_vi_source"
            current_status = "translation_only"

        candidate_en = override.get("en", "")
        candidate_zh_cn = override.get("zh_cn", "")
        candidate_zh_tw = override.get("zh_tw", "")
        if inferred:
            candidate_en = candidate_en or inferred["en"]
            candidate_zh_cn = candidate_zh_cn or inferred["zh_cn"]
            candidate_zh_tw = candidate_zh_tw or inferred["zh_tw"]

        if code in seed:
            current_status = "already_in_seed"
            recommendation = "skip"

        rows.append({
            "field_code": code,
            "stmt_type": item["stmt_type"],
            "scope": item["scope"],
            "row_count": item["row_count"],
            "symbol_count": item["symbol_count"],
            "current_status": current_status,
            "candidate_vi": candidate_vi,
            "candidate_en": candidate_en,
            "candidate_zh_cn": candidate_zh_cn,
            "candidate_zh_tw": candidate_zh_tw,
            "evidence_source": source,
            "confidence": confidence,
            "neighbor_before": neighbor.get("neighbor_before", ""),
            "neighbor_after": neighbor.get("neighbor_after", ""),
            "recommendation": recommendation,
            "notes": notes,
        })

    with OUTPUT_PATH.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=output_fields)
        writer.writeheader()
        writer.writerows(rows)

    print(f"Wrote {len(rows)} candidates to {OUTPUT_PATH}")
    for key in ("verified_vi", "inferred_high", "translation_override_only", "none"):
        count = sum(1 for row in rows if row["confidence"] == key)
        print(f"{key}: {count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
