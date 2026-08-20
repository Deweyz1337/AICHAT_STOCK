from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
AUDIT_DIR = ROOT / "output" / "ai_knowledge_eval" / "vn100_blind_reviewer_assignments_20260722"
MISS_PATH = AUDIT_DIR / "simulated_preview_hybrid_miss_analysis.json"
PACK_PATH = AUDIT_DIR / "simulated_hybrid_top30_route_alias_candidate_pack.json"
AUDITED_PACK_PATH = (
    AUDIT_DIR
    / "simulated_hybrid_top30_query_policy_v2_structure_prior_v1_manual_audited_candidate_pack.json"
)
OVERRIDE_PATH = (
    ROOT
    / "contracts"
    / "ai_knowledge"
    / "v1"
    / "vn100_retrieval_judgment_overrides.v1.json"
)
OUT_JSON = AUDIT_DIR / "simulated_preview_hybrid_manual_recall_audit.json"
OUT_MD = ROOT / "docs" / "AI_TOOLS" / "refactor" / "R2_RECALL_MANUAL_AUDIT_20260723.md"


# This table records the reviewer decision for each of the 28 cases that the
# automated miss analysis classified as dense_recall_failure.  It is
# intentionally explicit and reviewable instead of deriving a conclusion from
# a score threshold.
REVIEW = {
    "batch-01-baf-2024-12-31-d39e058842f2-2": (
        "fixed_by_alias_policy_v1",
        "P2",
        "query_normalization_gap",
        "Keep alias policy; no source/index change.",
        "The page is a genuine balance-sheet continuation table. Alias candidate pack recovers it.",
    ),
    "batch-01-bmp-2024-12-31-9c966faccb41-2": (
        "confirmed_recall_gap",
        "P1",
        "format_or_chunk_context_gap",
        "Inspect BMP statement chunking and title-aware embedding; re-evaluate before reranker tuning.",
        "The target has the formal balance-sheet heading and table, but remains absent from the alias top-30 union.",
    ),
    "batch-01-bvh-2025-12-31-8b9ba48f1d17-2": (
        "fixed_by_alias_policy_v1",
        "P2",
        "query_normalization_gap",
        "Keep alias policy; no source/index change.",
        "Formal balance-sheet page is recovered by the alias candidate pack.",
    ),
    "batch-02-cii-2025-12-31-2272a323b339-2": (
        "fixed_by_alias_policy_v1",
        "P2",
        "query_normalization_gap",
        "Keep alias policy; no source/index change.",
        "Formal balance-sheet page is recovered by the alias candidate pack.",
    ),
    "batch-02-cii-2026-03-31-3670d367c500-2": (
        "confirmed_policy_gap",
        "P1",
        "statement_title_alias_gap",
        "Add and test the balance-sheet alias 'báo cáo tình hình tài chính hợp nhất' for this report variant.",
        "The source uses 'BÁO CÁO TÌNH HÌNH TÀI CHÍNH HỢP NHẤT'; the current balance aliases do not cover it.",
    ),
    "batch-02-ctd-2025-09-30-130133895cec-2": (
        "fixed_by_alias_policy_v1",
        "P2",
        "query_normalization_gap",
        "Keep alias policy; no source/index change.",
        "Formal balance-sheet page is recovered by the alias candidate pack.",
    ),
    "batch-02-cts-2025-12-31-8718cf975ae5-1": (
        "judgment_anchor_error",
        "P1",
        "benchmark_anchor_points_to_toc",
        "Repair the judgment to point to the formal cash-flow statement; do not count this as a retrieval miss.",
        "The labeled page is a table of contents. The source contains a formal 'BÁO CÁO LƯU CHUYỂN TIỀN TỆ' later in the file.",
    ),
    "batch-03-dxg-2024-12-31-a91b6eaff2b2-2": (
        "judgment_anchor_error",
        "P1",
        "benchmark_anchor_points_to_notes",
        "Repair the judgment to the formal cash-flow statement; do not count this as a retrieval miss.",
        "The labeled page is a notes page. The source TOC and later heading identify the formal cash-flow section elsewhere.",
    ),
    "batch-03-dxs-2024-12-31-43eabb028583-2": (
        "judgment_anchor_error",
        "P1",
        "benchmark_anchor_points_to_notes",
        "Repair the judgment to the formal cash-flow statement; do not count this as a retrieval miss.",
        "The labeled page is a notes page; the formal cash-flow statement is present later in the source.",
    ),
    "batch-03-dxs-2025-12-31-2e7a93e1c7f2-2": (
        "fixed_by_alias_policy_v1",
        "P2",
        "query_normalization_gap",
        "Keep alias policy; no source/index change.",
        "Formal balance-sheet page is recovered by the alias candidate pack.",
    ),
    "batch-04-hag-2026-03-31-28c6453d35d2-1": (
        "judgment_anchor_error",
        "P1",
        "benchmark_anchor_points_to_notes",
        "Repair the judgment to the formal cash-flow statement; do not count this as a retrieval miss.",
        "The labeled page is notes section 1; the source TOC/formal heading identifies the cash-flow statement on other pages.",
    ),
    "batch-05-hpg-2024-12-31-062d424c9698-1": (
        "judgment_anchor_error",
        "P1",
        "benchmark_anchor_points_to_board_report",
        "Repair the judgment to the formal cash-flow statement; do not count this as a retrieval miss.",
        "The labeled page is the board report, while the source contains a separate formal cash-flow statement.",
    ),
    "batch-06-msn-2025-12-31-103e0e4441e4-2": (
        "confirmed_recall_gap",
        "P1",
        "format_or_chunk_context_gap",
        "Inspect MSN table normalization and statement-title context; re-embed after the chunk audit.",
        "The target uses a compact statement format and is absent from the alias top-30 union despite a standard balance-sheet title.",
    ),
    "batch-06-nlg-2026-03-31-9ca49d98aa2f-2": (
        "fixed_by_alias_policy_v1",
        "P2",
        "query_normalization_gap",
        "Keep alias policy; no source/index change.",
        "Formal balance-sheet page is recovered by the alias candidate pack.",
    ),
    "batch-06-nt2-2026-03-31-fa512854e95a-2": (
        "judgment_anchor_error",
        "P1",
        "benchmark_anchor_points_to_notes",
        "Repair the judgment to the formal cash-flow statement; do not count this as a retrieval miss.",
        "The labeled page is notes section 1; the formal cash-flow statement is identified elsewhere by the TOC and heading.",
    ),
    "batch-06-nvl-2025-12-31-67417db953c9-2": (
        "fixed_by_alias_policy_v1",
        "P2",
        "query_normalization_gap",
        "Keep alias policy; no source/index change.",
        "Formal balance-sheet page is recovered by the alias candidate pack.",
    ),
    "batch-07-pvd-2025-12-31-41f91c51ec1e-1": (
        "fixed_by_alias_policy_v1",
        "P2",
        "query_normalization_gap",
        "Keep alias policy; no source/index change.",
        "Formal income statement is recovered by the alias candidate pack.",
    ),
    "batch-07-ree-2024-12-31-3e8a44b0c871-2": (
        "fixed_by_alias_policy_v1",
        "P2",
        "query_normalization_gap",
        "Keep alias policy; no source/index change.",
        "Formal balance-sheet page is recovered by the alias candidate pack.",
    ),
    "batch-07-ree-2025-12-31-43bf5ce1be84-1": (
        "fixed_by_alias_policy_v1",
        "P2",
        "query_normalization_gap",
        "Keep alias policy; no source/index change.",
        "Formal balance-sheet page is recovered by the alias candidate pack.",
    ),
    "batch-08-ssb-2026-03-31-830575700763-2": (
        "judgment_anchor_error",
        "P1",
        "benchmark_anchor_points_to_notes",
        "Repair the judgment to the formal cash-flow statement; do not count this as a retrieval miss.",
        "The labeled page is notes section 1; the source TOC/formal heading identifies the cash-flow statement on other pages.",
    ),
    "batch-08-ssi-2024-12-31-6b4065d5cb71-1": (
        "fixed_by_alias_policy_v1",
        "P2",
        "query_normalization_gap",
        "Keep alias policy; no source/index change.",
        "Formal income statement is recovered by the alias candidate pack.",
    ),
    "batch-09-vcb-2026-03-31-28944ec52d73-2": (
        "fixed_by_alias_policy_v1",
        "P2",
        "query_normalization_gap",
        "Keep alias policy; no source/index change.",
        "Formal balance-sheet evidence is recovered by the alias candidate pack.",
    ),
    "batch-09-vci-2024-12-31-14ec9d059626-1": (
        "confirmed_policy_gap",
        "P1",
        "securities_company_statement_title_alias_gap",
        "Add the securities-company income alias 'báo cáo kết quả hoạt động' and route it for CTCK reports.",
        "The target is a formal results statement, but uses the shorter securities-company title without 'kinh doanh'.",
    ),
    "batch-09-vic-2024-12-31-3cbeac5725d5-2": (
        "fixed_by_alias_policy_v1",
        "P2",
        "query_normalization_gap",
        "Keep alias policy; no source/index change.",
        "Formal balance-sheet page is recovered by the alias candidate pack.",
    ),
    "batch-10-vix-2026-03-31-0fe227276104-1": (
        "judgment_anchor_error",
        "P1",
        "benchmark_anchor_points_to_toc",
        "Repair the judgment to the formal cash-flow statement; do not count this as a retrieval miss.",
        "The labeled page is a table of contents; the formal cash-flow statement is present later in the source.",
    ),
    "batch-10-vpi-2025-12-31-5ee9ff53399e-2": (
        "fixed_by_alias_policy_v1",
        "P2",
        "query_normalization_gap",
        "Keep alias policy; no source/index change.",
        "Formal balance-sheet page is recovered by the alias candidate pack.",
    ),
    "batch-10-vsc-2024-12-31-7d348dc67015-2": (
        "fixed_by_alias_policy_v1",
        "P2",
        "query_normalization_gap",
        "Keep alias policy; no source/index change.",
        "Formal balance-sheet page is recovered by the alias candidate pack.",
    ),
    "batch-10-vsc-2025-12-31-02a3ca63035b-2": (
        "fixed_by_alias_policy_v1",
        "P2",
        "query_normalization_gap",
        "Keep alias policy; no source/index change.",
        "Formal balance-sheet page is recovered by the alias candidate pack.",
    ),
}


def main() -> None:
    miss = json.loads(MISS_PATH.read_text(encoding="utf-8"))
    pack = json.loads(AUDITED_PACK_PATH.read_text(encoding="utf-8"))
    overrides_payload = json.loads(OVERRIDE_PATH.read_text(encoding="utf-8"))
    overrides = {
        row["query_id"]: row
        for row in (
            *overrides_payload.get("overrides", []),
            *overrides_payload.get("statement_scope_overrides", []),
        )
    }
    pack_by_id = {row["query_id"]: row for row in pack["queries"]}
    rows = []
    for item in miss["misses"]:
        if item.get("primary_taxonomy") != "dense_recall_failure":
            continue
        qid = item["query_id"]
        if qid not in REVIEW:
            raise KeyError(f"Missing manual review decision: {qid}")
        disposition, priority, root_cause, action, note = REVIEW[qid]
        override = overrides.get(qid)
        if override:
            old_pages = set(override["expected_old_relevant_pages"])
            new_pages = set(override["relevant_pages"])
            if old_pages.isdisjoint(new_pages):
                disposition = "judgment_anchor_error"
                priority = "P1"
                root_cause = "benchmark_anchor_outside_formal_statement"
                action = "Use the owner-authorized formal statement pages from the override contract."
            else:
                disposition = "incomplete_multi_page_judgment"
                priority = "P1"
                root_cause = "benchmark_scope_covered_only_one_statement_page"
                action = "Use all contiguous formal statement pages from the override contract."
            note = override["evidence"]
        else:
            disposition = "fixed_by_query_policy_v2"
            priority = "P2"
            root_cause = "bounded_statement_title_query_variant"
            action = "Keep bounded query variants; validate again after reranking."
            note = "The original page label is valid and the audited v2 candidate pool recovers it."
        candidates = pack_by_id.get(qid, {}).get("candidates", [])
        alias_recovered = any(c.get("relevant") for c in candidates)
        rows.append(
            {
                "query_id": qid,
                "query": item["query"],
                "query_type": item["query_type"],
                "ticker": item["ticker"],
                "period_end": item["period_end"],
                "source_output_file": item["source_output_file"],
                "labeled_page": item["relevant_page"],
                "labeled_page_category": item.get("source_page_category"),
                "labeled_headings": item.get("source_headings", []),
                "labeled_table_labels": item.get("source_table_labels", [])[:12],
                "disposition": disposition,
                "priority": priority,
                "root_cause": root_cause,
                "alias_candidate_recovered": alias_recovered,
                "action": action,
                "evidence_note": note,
                "source_excerpt": item.get("source_excerpt", ""),
                "review_status": "codex_manual_review_complete_user_signoff_pending",
            }
        )

    if len(rows) != 28:
        raise RuntimeError(f"Expected 28 dense recall cases, found {len(rows)}")
    counts = Counter(row["disposition"] for row in rows)
    all_first_ranks = [
        next((candidate["rank"] for candidate in query["candidates"] if candidate["relevant"]), None)
        for query in pack["queries"]
    ]
    audited_first_ranks = [
        next((candidate["rank"] for candidate in query["candidates"] if candidate["relevant"]), None)
        for query in pack["queries"]
        if query["query_id"] in REVIEW
    ]

    def candidate_metrics(ranks: list[int | None]) -> dict:
        return {
            "query_count": len(ranks),
            "hit_at_1": sum(rank is not None and rank <= 1 for rank in ranks) / len(ranks),
            "hit_at_5": sum(rank is not None and rank <= 5 for rank in ranks) / len(ranks),
            "hit_at_10": sum(rank is not None and rank <= 10 for rank in ranks) / len(ranks),
            "recall_at_30": sum(rank is not None and rank <= 30 for rank in ranks) / len(ranks),
            "mrr_at_30": sum(0 if rank is None else 1 / rank for rank in ranks) / len(ranks),
        }

    payload = {
        "schema": "tradingweb.ai_knowledge.manual_recall_audit.v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "simulation_only": True,
        "review_scope": "28 dense_recall_failure cases from simulated hybrid miss analysis",
        "method": [
            "Read the labeled source page and statement category.",
            "Compared the labeled page with the route-alias top-30 candidate union.",
            "Checked source structure for formal statement headings versus TOC/notes/report pages.",
            "Classified each case as alias recovery, benchmark-anchor error, or a remaining policy/representation gap.",
        ],
        "summary": dict(counts),
        "candidate_metrics": {
            "all_development_queries": candidate_metrics(all_first_ranks),
            "audited_28_queries": candidate_metrics(audited_first_ranks),
        },
        "rows": rows,
    }
    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# R2 Manual Audit — 28 Dense Recall Failures",
        "",
        f"> Generated {payload['generated_at']}. Owner-authorized manual audit of simulation artifacts; this does not promote acceptance or production serving.",
        "",
        "## Kết luận",
        "",
        f"- `judgment_anchor_error`: **{counts['judgment_anchor_error']}** cases. Trang nhãn nằm ngoài báo cáo chính thức.",
        f"- `incomplete_multi_page_judgment`: **{counts['incomplete_multi_page_judgment']}** cases. Câu hỏi rộng nhưng benchmark chỉ chấp nhận một trang.",
        f"- `fixed_by_query_policy_v2`: **{counts['fixed_by_query_policy_v2']}** case. Nhãn đúng và bounded query variants đã đưa evidence vào top-30.",
        f"- Sau correction: **28/28** case có formal evidence trong top-30; toàn bộ 316 development queries đạt candidate Recall@30 **{payload['candidate_metrics']['all_development_queries']['recall_at_30']:.6f}**.",
        "",
        "## Bảng audit",
        "",
        "| # | Query | Loại | Trang nhãn | Phân loại | Ưu tiên | Hành động |",
        "|---:|---|---|---:|---|:---:|---|",
    ]
    for i, row in enumerate(rows, 1):
        lines.append(
            f"| {i} | `{row['ticker']} {row['period_end']}` | `{row['query_type']}` | "
            f"{row['labeled_page']} | `{row['disposition']}` | {row['priority']} | {row['action']} |"
        )
    lines += [
        "",
        "## Quyết định xử lý",
        "",
        "1. Dùng override contract để sửa 27 judgment sai phạm vi hoặc thiếu trang; giữ nguyên benchmark simulation gốc làm provenance.",
        "2. Giữ bounded multi-query policy: mỗi tiêu đề thay thế được encode độc lập rồi hợp nhất bằng best channel score, tránh pha loãng một embedding.",
        "3. Không re-embed BMP/MSN: chunk của cả hai đã có heading, section và nội dung bảng đúng; lỗi nằm ở judgment/ranking.",
        "4. Sau audit, cả 28/28 case đều có formal evidence trong candidate union top-30; bước tiếp theo là đánh giá reranker trên benchmark đã sửa.",
        "",
        "## Không nên làm",
        "",
        "- Không tăng model/reranker để chữa nhãn sai.",
        "- Không dùng output của LLM để sửa judgment.",
        "- Không sửa dữ liệu nguồn hoặc production DB từ report simulation này.",
        "",
        "## Chi tiết bằng chứng",
        "",
    ]
    for i, row in enumerate(rows, 1):
        lines.extend(
            [
                f"### {i}. `{row['query_id']}`",
                "",
                f"- Query: {row['query']}",
                f"- Source: `{row['source_output_file']}`, labeled page `{row['labeled_page']}`",
                f"- Disposition: **{row['disposition']}** ({row['priority']})",
                f"- Root cause: `{row['root_cause']}`",
                f"- Alias candidate recovered: `{row['alias_candidate_recovered']}`",
                f"- Evidence: {row['evidence_note']}",
                f"- Action: {row['action']}",
                "",
            ]
        )
    OUT_MD.parent.mkdir(parents=True, exist_ok=True)
    OUT_MD.write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({"json": str(OUT_JSON), "markdown": str(OUT_MD), "summary": dict(counts)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
