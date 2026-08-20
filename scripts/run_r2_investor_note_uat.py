from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.test_sqlite_settings")
import django  # noqa: E402

django.setup()

from ai_knowledge.application.ingestion import parse_financial_markdown  # noqa: E402
from ai_knowledge.application.note_tables import extract_financial_note_tables  # noqa: E402
from ai_knowledge.application.reporting_profiles import (  # noqa: E402
    detect_financial_reporting_profile,
)
from ai_knowledge.application.table_evidence import verify_table_evidence  # noqa: E402


PROFILE_QUOTAS = {
    "general_enterprise": 8,
    "credit_institution": 6,
    "securities_company": 5,
    "insurance": 1,
}
FAMILY_LABELS = {
    "inventory": "cơ cấu hàng tồn kho",
    "customer_deposits": "cơ cấu tiền gửi khách hàng",
    "loans_and_credit_quality": "cho vay và chất lượng tín dụng",
    "securities_portfolio": "danh mục chứng khoán",
    "receivables": "các khoản phải thu",
    "payables": "các khoản phải trả",
    "borrowings_and_debt": "vay và nợ",
    "fixed_assets": "tài sản cố định",
    "construction_in_progress": "xây dựng cơ bản dở dang",
    "revenue": "cơ cấu doanh thu",
    "expenses": "cơ cấu chi phí",
    "tax": "thuế",
    "equity_and_eps": "vốn chủ sở hữu và EPS",
    "related_parties": "giao dịch với bên liên quan",
    "segment_information": "kết quả theo bộ phận",
    "commitments_and_contingencies": "cam kết và nghĩa vụ tiềm tàng",
    "financial_risk": "rủi ro tài chính",
    "other_financial_note": "thuyết minh liên quan",
}


def _fold(value: str) -> str:
    translated = value.translate({0x0110: "D", 0x0111: "d"})
    return "".join(
        character
        for character in unicodedata.normalize("NFD", translated).casefold()
        if unicodedata.category(character) != "Mn"
    )


def _tokens(value: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", _fold(value))


def _bm25(query: str, candidates: list[dict], limit: int = 30) -> list[dict]:
    documents = [_tokens(row["text"]) for row in candidates]
    if not documents:
        return []
    document_frequency: Counter[str] = Counter()
    for tokens in documents:
        document_frequency.update(set(tokens))
    average_length = sum(map(len, documents)) / len(documents) or 1.0
    ranked = []
    for candidate, tokens in zip(candidates, documents, strict=True):
        frequencies = Counter(tokens)
        score = 0.0
        for token in _tokens(query):
            frequency = frequencies[token]
            if not frequency:
                continue
            inverse_frequency = math.log(
                1
                + (len(documents) - document_frequency[token] + 0.5)
                / (document_frequency[token] + 0.5)
            )
            denominator = frequency + 1.2 * (
                0.25 + 0.75 * len(tokens) / average_length
            )
            score += inverse_frequency * frequency * 2.2 / denominator
        ranked.append({**candidate, "score": score})
    return sorted(
        ranked,
        key=lambda row: (-row["score"], hashlib.sha256(row["id"].encode()).hexdigest()),
    )[:limit]


def _rank(rows: list[dict], expected: str, field: str = "id") -> int | None:
    return next(
        (index for index, row in enumerate(rows, 1) if row[field] == expected),
        None,
    )


def _rank_any(rows: list[dict], relevant: set[str], field: str = "id") -> int | None:
    return next(
        (index for index, row in enumerate(rows, 1) if row[field] in relevant),
        None,
    )


def _metric(ranks: list[int | None]) -> dict:
    count = len(ranks)
    return {
        "queries": count,
        "hit_at_1": sum(rank == 1 for rank in ranks) / count,
        "hit_at_5": sum(rank is not None and rank <= 5 for rank in ranks) / count,
        "hit_at_10": sum(rank is not None and rank <= 10 for rank in ranks) / count,
        "recall_at_30": sum(rank is not None and rank <= 30 for rank in ranks) / count,
        "mrr": sum(1 / rank for rank in ranks if rank) / count,
    }


def _select_tables(tables: tuple, count: int) -> list:
    by_family: dict[str, list] = defaultdict(list)
    for table in tables:
        if table.row_labels and (table.note_title or table.table_title):
            by_family[table.table_family].append(table)
    for rows in by_family.values():
        rows.sort(key=lambda table: hashlib.sha256(table.table_id.encode()).hexdigest())
    selected = []
    families = sorted(by_family)
    while len(selected) < count:
        progressed = False
        for family in families:
            if by_family[family]:
                selected.append(by_family[family].pop(0))
                progressed = True
                if len(selected) == count:
                    break
        if not progressed:
            break
    return selected


def _question(index: int, *, ticker: str, period: str, table, row: str) -> tuple[str, str]:
    topic = table.table_title or table.note_title
    family = FAMILY_LABELS[table.table_family]
    columns = [label for label in table.column_labels if label]
    variants = (
        (
            "point_lookup",
            f"{row} của {ticker} trong thuyết minh {topic} là bao nhiêu ở kỳ {period}?",
        ),
        (
            "composition",
            f"{family} của {ticker} gồm những khoản mục nào? Cho tôi bảng và nguồn trong báo cáo {period}.",
        ),
        (
            "period_comparison",
            f"So sánh {row} của {ticker} giữa các kỳ được trình bày trong bảng {topic}.",
        ),
        (
            "source_trace",
            f"Tìm đúng thuyết minh, số trang và bằng chứng nguồn cho {row} của {ticker}.",
        ),
        (
            "investor_interpretation_input",
            f"Nhà đầu tư cần xem {family} của {ticker}; hãy lấy bảng {topic} làm dữ liệu đầu vào.",
        ),
        (
            "column_aware",
            f"Trong {topic} của {ticker}, {row} được trình bày theo {', '.join(columns[:2]) or 'các kỳ'} thế nào?",
        ),
    )
    return variants[index % len(variants)]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--corpus-root", required=True, type=Path)
    parser.add_argument("--formal-benchmark", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--questions-per-document", default=12, type=int)
    args = parser.parse_args()
    formal = json.loads(args.formal_benchmark.read_text(encoding="utf-8"))
    excluded_files = {row["filename"] for row in formal["panel"]}

    discovered: dict[str, list[tuple[Path, object, object, str]]] = defaultdict(list)
    for path in sorted(args.corpus_root.glob("*.md")):
        if path.name in excluded_files:
            continue
        raw = path.read_bytes()
        parsed = parse_financial_markdown(raw, path.name)
        profile = detect_financial_reporting_profile(
            parsed.body,
            period_end=parsed.metadata["period_end"],
        )
        discovered[profile.industry_family].append(
            (path, parsed, profile, f"sha256:{hashlib.sha256(raw).hexdigest()}")
        )
    selected_documents = []
    for profile, quota in PROFILE_QUOTAS.items():
        candidates = sorted(
            discovered[profile],
            key=lambda row: hashlib.sha256(row[0].name.encode()).hexdigest(),
        )
        used_tickers = set()
        for row in candidates:
            ticker = row[1].metadata["ticker"]
            if ticker in used_tickers:
                continue
            tables = extract_financial_note_tables(
                row[1].pages,
                document_version_id=row[3],
                industry_profile=profile,
            )
            usable = _select_tables(tables, args.questions_per_document)
            if len(usable) < args.questions_per_document:
                continue
            selected_documents.append((*row, usable))
            used_tickers.add(ticker)
            if len(used_tickers) == quota:
                break

    cases = []
    page_ranks = []
    table_ranks = []
    verifier_counts: Counter[str] = Counter()
    failures = []
    route_counts: Counter[str] = Counter()
    family_counts: Counter[str] = Counter()
    for path, parsed, profile, version_id, selected_tables in selected_documents:
        page_candidates = [
            {"id": f"{version_id}:page:{page}", "page": page, "text": content}
            for page, content in parsed.pages
        ]
        all_tables = extract_financial_note_tables(
            parsed.pages,
            document_version_id=version_id,
            industry_profile=profile.industry_family,
        )
        table_candidates = [
            {
                "id": table.table_id,
                "page": table.page_start,
                "text": "\n".join(
                    (
                        table.note_title,
                        table.table_title,
                        FAMILY_LABELS[table.table_family],
                        table.unit,
                        " ".join(table.column_labels),
                        " ".join(table.row_labels),
                        table.raw_markdown,
                    )
                ),
            }
            for table in all_tables
        ]
        table_by_id = {table.table_id: table for table in all_tables}
        for index, table in enumerate(selected_tables):
            row_label = table.row_labels[index % len(table.row_labels)]
            route, query = _question(
                index,
                ticker=parsed.metadata["ticker"],
                period=parsed.metadata["period_end"],
                table=table,
                row=row_label,
            )
            route_counts[route] += 1
            family_counts[table.table_family] += 1
            page_rows = _bm25(query, page_candidates)
            table_rows = _bm25(query, table_candidates)
            if route == "composition":
                relevant_table_ids = {
                    candidate.table_id
                    for candidate in all_tables
                    if candidate.table_family == table.table_family
                }
                relevance_policy = "same_document_same_table_family"
            elif route == "source_trace":
                folded_row = _fold(row_label)
                relevant_table_ids = {
                    candidate.table_id
                    for candidate in all_tables
                    if any(_fold(label) == folded_row for label in candidate.row_labels)
                }
                relevance_policy = "same_document_exact_row_label"
            else:
                relevant_table_ids = {
                    candidate.table_id
                    for candidate in all_tables
                    if candidate.group_key == table.group_key
                }
                relevance_policy = "exact_table_group"
            relevant_pages = {
                f"{version_id}:page:{table_by_id[table_id].page_start}"
                for table_id in relevant_table_ids
            }
            page_rank = _rank_any(page_rows, relevant_pages)
            table_rank = _rank_any(table_rows, relevant_table_ids)
            exact_table_rank = _rank(table_rows, table.table_id)
            verifier = verify_table_evidence(table, row_label=row_label)
            verifier_counts[verifier.decision] += 1
            case = {
                "query_id": f"investor-note:{parsed.metadata['ticker']}:{index + 1:02d}",
                "query": query,
                "route": route,
                "profile": profile.industry_family,
                "table_family": table.table_family,
                "scope": {
                    "filename": path.name,
                    "ticker": parsed.metadata["ticker"],
                    "period_end": parsed.metadata["period_end"],
                    "document_version_id": version_id,
                },
                "expected": {
                    "table_id": table.table_id,
                    "page": table.page_start,
                    "row_label": row_label,
                    "relevance_policy": relevance_policy,
                    "relevant_table_ids": sorted(relevant_table_ids),
                },
                "result": {
                    "page_rank": page_rank,
                    "table_rank": table_rank,
                    "exact_table_rank": exact_table_rank,
                    "verifier": verifier.decision,
                    "top5_table_ids": [row["id"] for row in table_rows[:5]],
                },
            }
            cases.append(case)
            page_ranks.append(page_rank)
            table_ranks.append(table_rank)
            if table_rank is None or table_rank > 5 or verifier.decision != "verified":
                failures.append(case)

    result = {
        "schema": "ai-knowledge-investor-note-exploratory-uat/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "exploratory_ai_user_simulation_non_promotable",
        "promotion_eligible": False,
        "formal_holdout_evaluated": False,
        "formal_panel_files_excluded": sorted(excluded_files),
        "document_count": len(selected_documents),
        "document_profiles": dict(
            Counter(row[2].industry_family for row in selected_documents)
        ),
        "route_counts": dict(route_counts),
        "table_family_counts": dict(family_counts),
        "metrics": {
            "page_lexical": _metric(page_ranks),
            "table_child_lexical": _metric(table_ranks),
            "verifier_counts": dict(verifier_counts),
        },
        "failure_count": len(failures),
        "failures": failures,
        "cases": cases,
    }
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "documents": result["document_count"],
                "profiles": result["document_profiles"],
                "queries": len(cases),
                "metrics": result["metrics"],
                "failures": len(failures),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
