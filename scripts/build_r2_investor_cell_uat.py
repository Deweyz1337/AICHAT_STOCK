from __future__ import annotations

import argparse
import hashlib
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path


ROW_PARAPHRASES = (
    ("Lợi nhuận sau thuế", "lãi ròng sau thuế"),
    ("Doanh thu thuần", "doanh thu thuần"),
    ("Chi phí lãi vay", "tiền lãi vay phải chịu"),
    ("Hàng tồn kho", "tồn kho"),
    ("Phải thu khách hàng", "công nợ phải thu từ khách hàng"),
    ("Phải trả người bán", "công nợ nhà cung cấp"),
    ("Tiền gửi có kỳ hạn", "tiền gửi kỳ hạn"),
    ("Dự phòng", "khoản dự phòng"),
    ("Vay ngắn hạn", "nợ vay ngắn hạn"),
    ("Vay dài hạn", "nợ vay dài hạn"),
)
AMBIGUOUS_SOURCE_CASE_IDS = {
    "cell:MSN:lookup:03",
    "cell:MSN:compare:03",
    "cell:BWE:lookup:07",
    "cell:GEX:lookup:03",
    "cell:DIG:lookup:06",
    "cell:VIB:lookup:02",
    "cell:PNJ:compare:02",
    "cell:TCB:lookup:07",
}


def _paraphrase(value: str) -> str:
    result = value
    for source, target in ROW_PARAPHRASES:
        if source.casefold() in result.casefold():
            start = result.casefold().index(source.casefold())
            result = result[:start] + target + result[start + len(source) :]
            break
    return result


def _positive_query(case: dict, variant: int) -> str:
    ticker = case["scope"]["ticker"]
    evidence = case["expected_evidence"]
    row = _paraphrase(evidence[0]["row_path"][-1])
    if case["intent"] == "comparison" and len(evidence) >= 2:
        first, second = evidence[:2]
        templates = (
            (
                f"So sánh {row} của {ticker} giữa {first['period_label']} "
                f"và {second['period_label']}; cho tôi hai số gốc và nguồn."
            ),
            (
                f"{row} của {ticker} thay đổi thế nào từ {second['period_label']} "
                f"sang {first['period_label']}? Trích đúng số liệu thuyết minh."
            ),
            (
                f"Đối chiếu {row} tại hai kỳ {first['period_label']} và "
                f"{second['period_label']} trong BCTC {ticker}."
            ),
        )
    else:
        period = evidence[0]["period_label"]
        templates = (
            f"Theo thuyết minh BCTC, {row} của {ticker} tại {period} là bao nhiêu?",
            f"{ticker} báo cáo {row} kỳ {period} ở mức nào? Dẫn đúng nguồn.",
            f"Tra giúp tôi số {row} của {ticker} cho {period}.",
        )
    return templates[variant % len(templates)]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-benchmark", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    source = json.loads(args.source_benchmark.read_text(encoding="utf-8"))
    by_document: dict[str, list[dict]] = defaultdict(list)
    for case in source["development"]:
        by_document[case["scope"]["document_version_id"]].append(case)
    positives = []
    adjudicated_ambiguous = []
    selected_documents = []
    for version_id, cases in sorted(by_document.items()):
        ordered = sorted(
            cases,
            key=lambda case: hashlib.sha256(case["query_id"].encode()).hexdigest(),
        )[:4]
        selected_documents.append(ordered[0]["scope"])
        for index, case in enumerate(ordered):
            query = _positive_query(case, index)
            if case["query_id"] in AMBIGUOUS_SOURCE_CASE_IDS:
                adjudicated_ambiguous.append(
                    {
                        "query_id": f"investor-uat:{case['query_id']}",
                        "intent": case["intent"],
                        "query": query,
                        "expected_status": "clarification_required",
                        "expected_evidence": [],
                        "reference_evidence": case["expected_evidence"],
                        "scope": case["scope"],
                        "authorship": "product_owner_adjudicated_ambiguous",
                        "source_case_id": case["query_id"],
                        "adjudication_reason": (
                            "The natural query does not uniquely identify the "
                            "note/table dimension even though the source-derived "
                            "query did."
                        ),
                    }
                )
            else:
                positives.append(
                    {
                        **case,
                        "query_id": f"investor-uat:{case['query_id']}",
                        "query": query,
                        "authorship": "product_owner_written_from_investor_job_template",
                        "source_case_id": case["query_id"],
                    }
                )

    negatives = list(adjudicated_ambiguous)
    scopes = selected_documents
    for index in range(24):
        scope = scopes[index % len(scopes)]
        ticker = scope["ticker"]
        negatives.append(
            {
                "query_id": f"investor-uat:ambiguous:{index + 1:02d}",
                "intent": "point_lookup",
                "query": (
                    f"Cho tôi con số quan trọng trong phần thuyết minh của {ticker} "
                    "nhưng chưa cần xác định khoản mục hay kỳ."
                ),
                "expected_status": "insufficient_evidence",
                "acceptable_statuses": [
                    "insufficient_evidence",
                    "clarification_required",
                    "review_required",
                ],
                "expected_evidence": [],
                "scope": scope,
                "authorship": "product_owner_negative",
            }
        )
    missing_topics = (
        "số lượng vệ tinh đang hoạt động",
        "doanh thu trên sao Hỏa",
        "giá trị tài sản số chưa công bố",
        "lợi nhuận dự báo năm 2099",
    )
    for index in range(24):
        scope = scopes[index % len(scopes)]
        ticker = scope["ticker"]
        topic = missing_topics[index % len(missing_topics)]
        negatives.append(
            {
                "query_id": f"investor-uat:missing:{index + 1:02d}",
                "intent": "point_lookup",
                "query": f"{topic} của {ticker} là bao nhiêu? Cho nguồn từ BCTC.",
                "expected_status": "insufficient_evidence",
                "acceptable_statuses": [
                    "insufficient_evidence",
                    "clarification_required",
                    "review_required",
                ],
                "expected_evidence": [],
                "scope": scope,
                "authorship": "product_owner_negative",
            }
        )
    report = {
        "schema": "ai-knowledge-financial-cell-investor-uat/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "development_only_product_owner_authored",
        "promotion_eligible": False,
        "limitations": [
            "Queries are product-owner written but expected evidence is seeded from the source-derived development set.",
            "This set tests investor phrasing and abstention; it does not replace independent source review.",
        ],
        "summary": {
            "document_count": len(by_document),
            "positive_count": len(positives),
            "negative_count": len(negatives),
            "adjudicated_ambiguous_count": len(adjudicated_ambiguous),
        },
        "development": positives,
        "negative": negatives,
        "holdout_sealed": {
            "case_count": 0,
            "policy": "diagnostic_uat_only",
        },
    }
    args.output.resolve().parent.mkdir(parents=True, exist_ok=True)
    args.output.resolve().write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report["summary"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
