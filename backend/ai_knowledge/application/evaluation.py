from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from typing import Hashable, Iterable, Sequence, TypeVar


Key = TypeVar("Key", bound=Hashable)


@dataclass(frozen=True)
class QueryEvaluation:
    query_id: str
    split: str
    query_type: str
    relevant_count: int
    relevance: tuple[int, ...]


def reciprocal_rank(relevance: Sequence[int]) -> float:
    for index, grade in enumerate(relevance, start=1):
        if grade > 0:
            return 1.0 / index
    return 0.0


def ndcg(relevance: Sequence[int], *, relevant_count: int, k: int) -> float:
    actual = list(relevance[:k])
    dcg = sum(grade / math.log2(index + 2) for index, grade in enumerate(actual))
    ideal_count = min(max(relevant_count, 0), k)
    if ideal_count == 0:
        return 0.0
    ideal = sum(1.0 / math.log2(index + 2) for index in range(ideal_count))
    return dcg / ideal


def unique_binary_relevance(
    keys: Sequence[Key],
    *,
    relevant_keys: set[Key],
) -> tuple[int, ...]:
    """Return binary relevance while crediting each benchmark key once."""

    credited: set[Key] = set()
    relevance: list[int] = []
    for key in keys:
        is_new_relevant = key in relevant_keys and key not in credited
        relevance.append(int(is_new_relevant))
        if is_new_relevant:
            credited.add(key)
    return tuple(relevance)


def summarize(records: Iterable[QueryEvaluation], *, cutoffs: Sequence[int] = (1, 3, 5, 10)) -> dict:
    rows = list(records)
    if not rows:
        return {"query_count": 0}
    for row in rows:
        if row.relevant_count <= 0:
            raise ValueError(f"{row.query_id}: relevant_count must be positive")
        credited_count = sum(1 for grade in row.relevance if grade > 0)
        if credited_count > row.relevant_count:
            raise ValueError(
                f"{row.query_id}: credited relevance {credited_count} exceeds "
                f"relevant_count {row.relevant_count}"
            )
    metrics: dict[str, float | int] = {"query_count": len(rows)}
    for cutoff in cutoffs:
        hits = [1.0 if any(row.relevance[:cutoff]) else 0.0 for row in rows]
        recalls = [
            sum(1 for grade in row.relevance[:cutoff] if grade > 0) / row.relevant_count
            for row in rows
        ]
        metrics[f"hit_rate@{cutoff}"] = round(sum(hits) / len(rows), 6)
        metrics[f"recall@{cutoff}"] = round(sum(recalls) / len(rows), 6)
    metrics["mrr@10"] = round(sum(reciprocal_rank(row.relevance[:10]) for row in rows) / len(rows), 6)
    metrics["ndcg@10"] = round(
        sum(ndcg(row.relevance, relevant_count=row.relevant_count, k=10) for row in rows) / len(rows), 6
    )
    return metrics


def summarize_groups(
    records: Iterable[QueryEvaluation], *, cutoffs: Sequence[int] = (1, 3, 5, 10)
) -> dict:
    groups: dict[str, list[QueryEvaluation]] = defaultdict(list)
    for record in records:
        groups[record.query_type].append(record)
    return {name: summarize(rows, cutoffs=cutoffs) for name, rows in sorted(groups.items())}
