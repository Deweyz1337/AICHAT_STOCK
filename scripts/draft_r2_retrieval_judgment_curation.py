from __future__ import annotations

import argparse
import hashlib
import json
import re
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


PAGE_MARKER_RE = re.compile(r"<!-- page:\s*(\d+);[^>]+-->")
HEADING_RE = re.compile(r"^#{1,6}\s+(.+?)\s*$", re.MULTILINE)
LOW_VALUE_NOTE_PATTERNS = (
    "dac diem hoat dong",
    "don vi bao cao",
    "nhung thong tin khac",
    "thong in khai quat",
    "thong tin chung",
    "thong tin cong ty",
    "thong tin doanh nghiep",
    "thong tin khai quat",
    "thong tin ve cong ty",
)
MATERIAL_NOTE_KEYWORDS = {
    "bao cao bo phan": 100,
    "tai cau truc": 95,
    "cong ty con": 90,
    "cau truc": 85,
    "ben lien quan": 85,
    "von dieu le": 75,
    "co dong": 75,
    "han che dau tu": 70,
    "nganh nghe kinh doanh": 55,
    "linh vuc kinh doanh": 50,
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Create deterministic AI-assisted drafts for R2 judgment review.")
    parser.add_argument("--review-dir", required=True, type=Path)
    parser.add_argument("--corpus-root", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    return parser.parse_args()


def fold(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value.casefold().replace("đ", "d"))
    ascii_text = "".join(char for char in normalized if not unicodedata.combining(char))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", ascii_text).split())


def split_pages(text: str) -> dict[int, str]:
    markers = list(PAGE_MARKER_RE.finditer(text))
    return {
        int(marker.group(1)): text[marker.start() : markers[index + 1].start() if index + 1 < len(markers) else len(text)]
        for index, marker in enumerate(markers)
    }


def clean_heading(value: str) -> str:
    value = re.sub(r"\([^)]*(?:tiếp theo|continued)[^)]*\)", "", value, flags=re.I)
    # Remove common Vietnamese note numbering, including compact forms such as
    # ``6a.`` and ``3-`` where the source heading has no whitespace after the
    # delimiter. Keep the rule deliberately narrow so genuine text is intact.
    value = re.sub(
        r"^\s*(?:\([A-Za-z]\)\s*|[A-Za-z][.)]\s*|[IVXLCDM]+[.)]\s*|\d+(?:\.\d+)*[.)]\s*|\d+[A-Za-z]?[.)-]?\s+)",
        "",
        value,
    )
    return " ".join(value.strip(" .:-").split())


def meaningful_headings(page: str) -> list[str]:
    rows = []
    for heading in HEADING_RE.findall(page):
        cleaned = clean_heading(heading)
        value = fold(cleaned)
        if len(value) < 5:
            continue
        if any(
            marker in value
            for marker in (
                "bao cao tai chinh",
                "ban thuyet minh bao cao tai chinh",
                "thuyet minh bao cao tai chinh",
                "cho nam tai chinh ket thuc",
                "quy i nam",
            )
        ):
            continue
        if cleaned not in rows:
            rows.append(cleaned)
    return rows


def table_labels(page: str) -> list[str]:
    labels = []
    for line in page.splitlines():
        if not line.lstrip().startswith("|"):
            continue
        for cell in line.strip().strip("|").split("|"):
            value = re.sub(r"[*_`]", "", cell).strip()
            if len(value) < 5 or re.fullmatch(r"[-: .()\d]+", value):
                continue
            if value not in labels:
                labels.append(value)
    return labels


def classify_page(page: str) -> str:
    value = fold(page)
    labels = " ".join(fold(label) for label in table_labels(page)[:30])
    if "luu chuyen tien" in value:
        return "cash_flow"
    if (
        "ket qua hoat dong" in value
        or "doanh thu hoat dong" in labels
        or ("loi nhuan sau thue" in value and "doanh thu" in value)
    ):
        return "income_statement"
    if (
        "bang can doi" in value
        or "bao cao tinh hinh tai chinh" in value
        or ("tai san" in labels and ("so cuoi nam" in labels or "no phai tra" in value))
    ):
        return "balance_sheet"
    if "thuyet minh bao cao tai chinh" in value:
        return "financial_notes"
    return "other"


def is_toc(page: str) -> bool:
    labels = {fold(label) for label in table_labels(page)[:20]}
    value = fold(page)
    return (
        ("noi dung" in labels and "trang" in labels)
        or ("bao cao kiem toan doc lap" in value and "muc luc" in value)
    )


def period_phrase(report_type: str, period_end: str) -> str:
    return f"quý kết thúc ngày {period_end}" if report_type == "quarterly_financial_statement" else f"năm kết thúc ngày {period_end}"


def material_note_subject(headings: list[str]) -> str | None:
    ranked = []
    for index, heading in enumerate(headings):
        value = fold(heading)
        if any(pattern in value for pattern in LOW_VALUE_NOTE_PATTERNS):
            continue
        if value.startswith(("cho nam", "tai ngay", "vao ngay", "giai doan tai chinh")):
            continue
        score = max((weight for keyword, weight in MATERIAL_NOTE_KEYWORDS.items() if keyword in value), default=0)
        if score:
            # Keep the evidence heading readable in the proposed query even
            # when the source uses a residual list marker or table label.
            subject = re.sub(
                r"^\s*(?:\([a-z]\)|[a-z][.)]|\d+[.)-]?)\s*",
                "",
                heading,
                flags=re.I,
            )
            subject = " ".join(subject.strip(" .:-").split())
            ranked.append((score, -index, subject))
    return max(ranked)[2] if ranked else None


def draft_decision(row: dict, page: str) -> dict:
    ticker = row["filters"]["ticker"]
    period_end = row["filters"]["period_end"]
    period = period_phrase(row["filters"]["report_type"], period_end)
    category = classify_page(page)
    headings = meaningful_headings(page)
    labels = table_labels(page)
    page_hash = hashlib.sha256(page.encode("utf-8")).hexdigest()
    base = {
        "method": "deterministic_source_page_curation/v1",
        "status": "ai_assisted_draft_only",
        "page_content_sha256": page_hash,
        "detected_page_category": category,
        "evidence_headings": headings[:5],
        "evidence_table_labels": labels[:8],
        "proposed_query": None,
        "proposed_decision": "propose_reject",
        "reason_codes": [],
    }
    if is_toc(page):
        base["reason_codes"] = ["page_is_table_of_contents", "low_investor_retrieval_value"]
        return base
    if category == "income_statement":
        base.update(
            proposed_query=f"Kết quả kinh doanh của {ticker} trong {period} như thế nào?",
            proposed_decision="propose_rewrite",
            reason_codes=["investor_style_statement_query", "source_page_supports_query"],
        )
        return base
    if category == "balance_sheet":
        base.update(
            proposed_query=f"Tình hình tài chính của {ticker} tại ngày {period_end} như thế nào?",
            proposed_decision="propose_rewrite",
            reason_codes=["investor_style_statement_query", "source_page_supports_query"],
        )
        return base
    if category == "cash_flow":
        base.update(
            proposed_query=f"Dòng tiền của {ticker} trong {period} như thế nào?",
            proposed_decision="propose_rewrite",
            reason_codes=["investor_style_statement_query", "source_page_supports_query"],
        )
        return base
    if category == "financial_notes":
        subject = material_note_subject(headings)
        if subject:
            base.update(
                proposed_query=f"Thuyết minh về {subject.lower()} của {ticker} trong {period} có nội dung gì?",
                proposed_decision="propose_rewrite",
                reason_codes=["specific_note_heading", "source_page_supports_query"],
            )
        else:
            base["reason_codes"] = ["generic_company_overview_note", "low_investor_retrieval_value"]
        return base
    base["reason_codes"] = ["non_financial_disclosure_page", "low_investor_retrieval_value"]
    return base


def main() -> int:
    args = parse_args()
    corpus_root = args.corpus_root.resolve()
    review_paths = sorted(args.review_dir.resolve().glob("batch-*_retrieval_judgment_review.json"))
    if not review_paths:
        raise ValueError("No retrieval review packets found")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    markdown_index = {path.name: path for path in corpus_root.glob("*.md")}
    manifest_by_version = {}
    for raw in (corpus_root / "manifest" / "corpus_manifest.jsonl").read_text(encoding="utf-8").splitlines():
        if raw.strip():
            manifest_row = json.loads(raw)
            manifest_by_version[manifest_row["document_version_id"]] = manifest_row["output_file"]
    page_cache: dict[str, dict[int, str]] = {}
    counts: Counter[str] = Counter()
    candidate_count = 0
    seen_proposed_queries: set[str] = set()

    for packet_path in review_paths:
        packet = json.loads(packet_path.read_text(encoding="utf-8"))
        drafted = []
        for row in packet["judgments"]:
            candidate_count += 1
            version_id = row["relevant_document_version_id"]
            output_file = manifest_by_version.get(version_id)
            source = markdown_index.get(output_file or "")
            if source is None:
                raise ValueError(f"Manifest source not found for {row['query_id']}: {version_id}")
            pages = page_cache.setdefault(source.name, split_pages(source.read_text(encoding="utf-8")))
            page_number = row["relevant_pages"][0]
            if page_number not in pages:
                raise ValueError(f"Missing page {page_number} for {row['query_id']}")
            ai_draft = draft_decision(row, pages[page_number])
            proposed_query = ai_draft.get("proposed_query")
            if proposed_query:
                query_key = fold(proposed_query)
                if query_key in seen_proposed_queries:
                    ai_draft.update(
                        proposed_query=None,
                        proposed_decision="propose_reject",
                        reason_codes=["duplicate_proposed_query", "benchmark_redundancy"],
                    )
                else:
                    seen_proposed_queries.add(query_key)
            counts[ai_draft["proposed_decision"]] += 1
            counts[f"category:{ai_draft['detected_page_category']}"] += 1
            drafted.append({**row, "source_output_file": source.name, "ai_draft": ai_draft})
        output_payload = {
            **packet,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "status": "ai_assisted_draft_and_independent_review_required",
            "acceptance_promoted": False,
            "judgments": drafted,
        }
        (args.output_dir / packet_path.name).write_text(
            json.dumps(output_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    summary = {
        "schema": "ai-knowledge-retrieval-judgment-ai-draft-summary/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "independent_review_required",
        "acceptance_promoted": False,
        "summary": {
            "packet_count": len(review_paths),
            "candidate_count": candidate_count,
            "proposed_rewrite_count": counts["propose_rewrite"],
            "proposed_reject_count": counts["propose_reject"],
            "page_category_counts": {
                key.removeprefix("category:"): value
                for key, value in sorted(counts.items())
                if key.startswith("category:")
            },
        },
        "safety": {
            "human_review_fields_modified": False,
            "holdout_split_modified": False,
            "retrieval_acceptance_promoted": False,
            "answer_acceptance_promoted": False,
        },
    }
    (args.output_dir / "ai_draft_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary["summary"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
