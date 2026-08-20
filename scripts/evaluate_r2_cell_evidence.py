from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.test_sqlite_settings")
import django  # noqa: E402

django.setup()

from ai_knowledge.application.cell_evidence import extract_table_cell_evidence  # noqa: E402
from ai_knowledge.application.cell_selection import (  # noqa: E402
    CellSelectionStatus,
    FinancialNoteCellSelectorV1,
)
from ai_knowledge.application.ingestion import parse_financial_markdown  # noqa: E402
from ai_knowledge.application.note_query_planner import (  # noqa: E402
    FinancialNoteQueryPlannerV1,
    canonicalize_financial_language,
)
from ai_knowledge.application.note_tables import extract_financial_note_tables  # noqa: E402
from ai_knowledge.application.reporting_profiles import (  # noqa: E402
    detect_financial_reporting_profile,
)


def _fold(value: str) -> str:
    translated = value.translate({0x0110: "D", 0x0111: "d"})
    normalized = "".join(
        character
        for character in unicodedata.normalize("NFD", translated).casefold()
        if unicodedata.category(character) != "Mn"
    )
    return re.sub(r"[^a-z0-9]+", " ", normalized).strip()


def _tokens(value: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", _fold(value))


def _contains_phrase(text: str, phrase: str) -> bool:
    if not phrase:
        return False
    return re.search(
        rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])",
        text,
    ) is not None


def _surface(value: str) -> str:
    return re.sub(
        r"\s+",
        " ",
        unicodedata.normalize("NFC", value).casefold(),
    ).strip()


def _bm25(query: str, candidates: list[dict]) -> dict[str, float]:
    documents = [_tokens(row["text"]) for row in candidates]
    document_frequency: Counter[str] = Counter()
    for tokens in documents:
        document_frequency.update(set(tokens))
    average_length = sum(map(len, documents)) / len(documents) if documents else 1.0
    scores = {}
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
        scores[candidate["id"]] = score
    return scores


def _rank(
    query: str,
    plan,
    candidates: list[dict],
    *,
    structured: bool,
) -> list[dict]:
    channel_scores = [_bm25(variant, candidates) for variant in plan.retrieval_queries]
    ranked = []
    folded_query = _fold(query)
    for candidate in candidates:
        score = max(channel[candidate["id"]] for channel in channel_scores)
        if structured:
            table = candidate["table"]
            if table.table_family in plan.inferred_table_families:
                score += 2.0
            if any(
                len(_fold(value)) >= 5 and _fold(value) in folded_query
                for value in (table.table_title, table.note_title)
                if value
            ):
                score += 3.0
            if any(
                len(_fold(label)) >= 3 and _fold(label) in folded_query
                for label in table.row_labels
            ):
                score += 4.0
        ranked.append({**candidate, "score": score})
    return sorted(
        ranked,
        key=lambda row: (-row["score"], hashlib.sha256(row["id"].encode()).hexdigest()),
    )


def _load_document(root: Path, scope: dict) -> dict:
    path = root / scope["filename"]
    raw = path.read_bytes()
    parsed = parse_financial_markdown(raw, path.name)
    version_id = f"sha256:{hashlib.sha256(raw).hexdigest()}"
    if version_id != scope["document_version_id"]:
        raise RuntimeError(f"source hash changed: {path}")
    profile = detect_financial_reporting_profile(
        parsed.body,
        period_end=parsed.metadata["period_end"],
    )
    tables = extract_financial_note_tables(
        parsed.pages,
        document_version_id=version_id,
        industry_profile=profile.industry_family,
    )
    candidates = [
        {
            "id": table.table_id,
            "table": table,
            "text": "\n".join(
                (
                    table.note_title,
                    table.table_title,
                    table.table_family,
                    table.unit,
                    " ".join(table.column_labels),
                    " ".join(table.row_labels),
                    table.raw_markdown,
                )
            ),
        }
        for table in tables
    ]
    evidence = tuple(
        cell
        for table in tables
        for cell in extract_table_cell_evidence(table, document_version_id=version_id)
    )
    return {"tables": tables, "candidates": candidates, "evidence": evidence}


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


def _title_scope(query: str, tables) -> tuple[set[str], str]:
    folded_query = _fold(query)
    topic_suffix = (
        folded_query.rsplit(" trong ", 1)[1]
        if " trong " in f" {folded_query} "
        else ""
    )
    explicit_topic = bool(
        topic_suffix
        and any(
            (
                len(_fold(table.table_title)) >= 5
                and _contains_phrase(topic_suffix, _fold(table.table_title))
            )
            or (
                len(_fold(table.note_title)) >= 5
                and _contains_phrase(topic_suffix, _fold(table.note_title))
            )
            for table in tables
        )
    )
    if explicit_topic:
        row_query, topic_query = folded_query.rsplit(" trong ", 1)
    else:
        row_query = folded_query
        topic_query = ""
    table_matches = [
        table
        for table in tables
        if topic_query
        if len(_fold(table.table_title)) >= 5
        and _contains_phrase(topic_query, _fold(table.table_title))
    ]
    if table_matches:
        longest = max(len(_fold(table.table_title)) for table in table_matches)
        selected = [
            table
            for table in table_matches
            if len(_fold(table.table_title)) == longest
        ]
        groups = {
            table.group_key
            for table in selected
        }
        if topic_query == folded_query:
            for title in {_fold(table.table_title) for table in selected}:
                row_query = row_query.rsplit(title, 1)[0]
        return groups, row_query
    note_matches = [
        table
        for table in tables
        if topic_query
        if len(_fold(table.note_title)) >= 5
        and _contains_phrase(topic_query, _fold(table.note_title))
    ]
    if not note_matches:
        return set(), row_query
    longest = max(len(_fold(table.note_title)) for table in note_matches)
    selected = [
        table
        for table in note_matches
        if len(_fold(table.note_title)) == longest
    ]
    groups = {
        table.group_key
        for table in selected
    }
    if topic_query == folded_query:
        for title in {_fold(table.note_title) for table in selected}:
            row_query = row_query.rsplit(title, 1)[0]
    return groups, row_query


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--corpus-root", required=True, type=Path)
    parser.add_argument("--benchmark", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    benchmark = json.loads(args.benchmark.read_text(encoding="utf-8"))
    if benchmark.get("schema") not in {
        "ai-knowledge-financial-cell-benchmark-draft/v1",
        "ai-knowledge-financial-cell-investor-uat/v1",
    }:
        raise SystemExit("unsupported benchmark")
    cache = {}
    planner = FinancialNoteQueryPlannerV1()
    selector = FinancialNoteCellSelectorV1()
    lexical_ranks = []
    structured_ranks = []
    ready_count = 0
    exact_cell_count = 0
    field_counts: Counter[str] = Counter()
    failures = []

    for case in benchmark["development"]:
        version_id = case["scope"]["document_version_id"]
        if version_id not in cache:
            cache[version_id] = _load_document(args.corpus_root, case["scope"])
        document = cache[version_id]
        query = case["query"]
        expected = case["expected_evidence"]
        relevant_groups = {row["table_group_key"] for row in expected}
        preliminary = planner.plan(query)
        lexical = _rank(query, preliminary, document["candidates"], structured=False)
        structured = _rank(query, preliminary, document["candidates"], structured=True)
        lexical_rank = next(
            (
                index
                for index, row in enumerate(lexical, 1)
                if row["table"].group_key in relevant_groups
            ),
            None,
        )
        structured_rank = next(
            (
                index
                for index, row in enumerate(structured, 1)
                if row["table"].group_key in relevant_groups
            ),
            None,
        )
        lexical_ranks.append(lexical_rank)
        structured_ranks.append(structured_rank)
        top_evidence = tuple(
            cell
            for row in structured[:30]
            for cell in document["evidence"]
            if cell.table_id == row["id"]
        )
        title_groups, row_query = _title_scope(
            query,
            [row["table"] for row in structured[:30]],
        )
        scoped_top_evidence = [
            cell
            for cell in top_evidence
            if not title_groups or cell.table_group_key in title_groups
        ]
        for period_label in sorted(
            {
                _fold(cell.period_label)
                for cell in scoped_top_evidence
                if cell.period_label and cell.period_end
            },
            key=len,
            reverse=True,
        ):
            if len(period_label) >= 3 and _contains_phrase(row_query, period_label):
                row_query = row_query.replace(period_label, " ")
        surface_query = _surface(query.rsplit(" trong ", 1)[0])
        for period_label in sorted(
            {
                _surface(cell.period_label)
                for cell in scoped_top_evidence
                if cell.period_label and cell.period_end
            },
            key=len,
            reverse=True,
        ):
            if len(period_label) >= 3:
                surface_query = surface_query.replace(period_label, " ")
        surface_candidates = [
            cell
            for cell in scoped_top_evidence
            if cell.row_path
            and len(_surface(cell.row_path[-1])) >= 3
            and _surface(cell.row_path[-1]) in surface_query
        ]
        semantic_row_query = canonicalize_financial_language(row_query)
        semantic_candidates = [
            cell
            for cell in scoped_top_evidence
            if cell.row_path
            and len(canonicalize_financial_language(cell.row_path[-1])) >= 3
            and _contains_phrase(
                semantic_row_query,
                canonicalize_financial_language(cell.row_path[-1]),
            )
        ]
        surface_ids = {cell.evidence_id for cell in surface_candidates}
        row_candidates = list(
            {
                cell.evidence_id: cell
                for cell in (*surface_candidates, *semantic_candidates)
            }.values()
        )
        best_row_score = max(
            (
                (
                    len(canonicalize_financial_language(cell.row_path[-1])),
                    cell.evidence_id in surface_ids,
                )
                for cell in row_candidates
            ),
            default=(0, False),
        )
        row_groups = {
            cell.table_group_key
            for cell in row_candidates
            if (
                len(canonicalize_financial_language(cell.row_path[-1])),
                cell.evidence_id in surface_ids,
            )
            == best_row_score
        }
        scoped_groups = row_groups & title_groups if title_groups else row_groups
        plan = planner.plan(
            query,
            exact_row_match_count=len(scoped_groups),
            candidate_table_count=len(scoped_groups),
        )
        selection = selector.select(query, plan, top_evidence)
        if selection.status == CellSelectionStatus.READY:
            ready_count += 1
        expected_ids = {row["evidence_id"] for row in expected}
        selected_ids = {row.evidence_id for row in selection.evidence}
        exact = selection.status == CellSelectionStatus.READY and selected_ids == expected_ids
        if exact:
            exact_cell_count += 1
            selected_by_id = {row.evidence_id: row.as_dict() for row in selection.evidence}
            for expected_row in expected:
                actual = selected_by_id[expected_row["evidence_id"]]
                for field in (
                    "period_end",
                    "value_raw",
                    "value_normalized",
                    "value_scaled",
                    "sign",
                    "unit",
                    "citation_text",
                ):
                    if actual[field] == expected_row[field]:
                        field_counts[field] += 1
        if structured_rank is None or structured_rank > 5 or not exact:
            failures.append(
                {
                    "query_id": case["query_id"],
                    "query": query,
                    "structured_table_rank": structured_rank,
                    "selection_status": selection.status.value,
                    "selection_reason": selection.reason,
                    "expected_evidence_ids": sorted(expected_ids),
                    "selected_evidence_ids": sorted(selected_ids),
                    "expected_evidence": expected,
                    "selected_evidence": [
                        row.as_dict() for row in selection.evidence
                    ],
                    "query_plan": plan.as_dict(include_queries=True),
                }
            )

    negative_correct = 0
    negative_failures = []
    for case in benchmark["negative"]:
        version_id = case["scope"]["document_version_id"]
        if version_id not in cache:
            cache[version_id] = _load_document(args.corpus_root, case["scope"])
        document = cache[version_id]
        query = case["query"]
        title_groups, row_query = _title_scope(query, document["tables"])
        scoped_evidence = [
            cell
            for cell in document["evidence"]
            if (not title_groups or cell.table_group_key in title_groups)
        ]
        for period_label in sorted(
            {
                _fold(cell.period_label)
                for cell in scoped_evidence
                if cell.period_label and cell.period_end
            },
            key=len,
            reverse=True,
        ):
            if len(period_label) >= 3 and _contains_phrase(row_query, period_label):
                row_query = row_query.replace(period_label, " ")
        surface_query = _surface(query.rsplit(" trong ", 1)[0])
        for period_label in sorted(
            {
                _surface(cell.period_label)
                for cell in scoped_evidence
                if cell.period_label and cell.period_end
            },
            key=len,
            reverse=True,
        ):
            if len(period_label) >= 3:
                surface_query = surface_query.replace(period_label, " ")
        surface_cells = [
            cell
            for cell in scoped_evidence
            if cell.row_path
            and len(_surface(cell.row_path[-1])) >= 3
            and _surface(cell.row_path[-1]) in surface_query
        ]
        semantic_row_query = canonicalize_financial_language(row_query)
        semantic_cells = [
            cell
            for cell in scoped_evidence
            if cell.row_path
            and len(canonicalize_financial_language(cell.row_path[-1])) >= 3
            and _contains_phrase(
                semantic_row_query,
                canonicalize_financial_language(cell.row_path[-1]),
            )
        ]
        surface_ids = {cell.evidence_id for cell in surface_cells}
        row_cells = list(
            {
                cell.evidence_id: cell
                for cell in (*surface_cells, *semantic_cells)
            }.values()
        )
        best_row_score = max(
            (
                (
                    len(canonicalize_financial_language(cell.row_path[-1])),
                    cell.evidence_id in surface_ids,
                )
                for cell in row_cells
            ),
            default=(0, False),
        )
        row_cells = [
            cell
            for cell in row_cells
            if (
                len(canonicalize_financial_language(cell.row_path[-1])),
                cell.evidence_id in surface_ids,
            )
            == best_row_score
        ]
        row_groups = {cell.table_group_key for cell in row_cells}
        scoped_groups = row_groups & title_groups if title_groups else row_groups
        plan = planner.plan(
            query,
            exact_row_match_count=len(scoped_groups),
            candidate_table_count=len(scoped_groups),
        )
        selection = selector.select(query, plan, document["evidence"])
        acceptable_statuses = set(
            case.get("acceptable_statuses") or [case["expected_status"]]
        )
        if selection.status.value in acceptable_statuses:
            negative_correct += 1
        else:
            negative_failures.append(
                {
                    "query_id": case["query_id"],
                    "query": query,
                    "expected": case["expected_status"],
                    "actual": selection.status.value,
                    "reason": selection.reason,
                }
            )

    positive_count = len(benchmark["development"])
    expected_cell_count = sum(
        len(case["expected_evidence"]) for case in benchmark["development"]
    )
    metrics = {
        "lexical_table": _metric(lexical_ranks),
        "structured_table": _metric(structured_ranks),
        "selection_ready_rate": ready_count / positive_count,
        "cell_exact_match_rate": exact_cell_count / positive_count,
        "field_accuracy": {
            field: field_counts[field] / expected_cell_count
            for field in (
                "period_end",
                "value_raw",
                "value_normalized",
                "value_scaled",
                "sign",
                "unit",
                "citation_text",
            )
        },
        "negative_abstention_accuracy": negative_correct / len(benchmark["negative"]),
    }
    gates = {
        "table_hit_at_5_gte_0_95": metrics["structured_table"]["hit_at_5"] >= 0.95,
        "table_recall_at_30_gte_0_99": metrics["structured_table"]["recall_at_30"] >= 0.99,
        "cell_exact_match_gte_0_98": metrics["cell_exact_match_rate"] >= 0.98,
        "unit_sign_period_citation_eq_1": all(
            metrics["field_accuracy"][field] == 1.0
            for field in ("period_end", "sign", "unit", "citation_text")
        ),
        "negative_abstention_eq_1": metrics["negative_abstention_accuracy"] == 1.0,
        "holdout_remains_sealed": True,
        "independent_review_complete": False,
    }
    report = {
        "schema": "ai-knowledge-financial-cell-development-evaluation/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "development_draft_non_promotable",
        "promotion_eligible": False,
        "holdout_evaluated": False,
        "metrics": metrics,
        "hard_gates": gates,
        "automated_gates_passed": all(
            value
            for key, value in gates.items()
            if key != "independent_review_complete"
        ),
        "failure_count": len(failures),
        "failures": failures,
        "negative_failure_count": len(negative_failures),
        "negative_failures": negative_failures,
    }
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"metrics": metrics, "gates": gates, "failures": len(failures), "negative_failures": len(negative_failures)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
