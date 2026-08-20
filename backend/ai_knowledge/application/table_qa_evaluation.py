from __future__ import annotations

from dataclasses import dataclass
from statistics import mean


@dataclass(frozen=True)
class TableQAEvaluationRecord:
    query_id: str
    ticker: str
    sector: str
    table_archetype: str
    operation: str
    difficulty: str
    expected_document_ids: tuple[str, ...]
    observed_document_ids: tuple[str, ...]
    expected_table_ids: tuple[str, ...]
    observed_table_ids: tuple[str, ...]
    expected_row_paths: tuple[tuple[str, ...], ...]
    observed_row_paths: tuple[tuple[str, ...], ...]
    expected_column_paths: tuple[tuple[str, ...], ...]
    observed_column_paths: tuple[tuple[str, ...], ...]
    expected_cell_ids: tuple[str, ...]
    observed_cell_ids: tuple[str, ...]
    expected_measure: str
    observed_measure: str
    expected_unit: str
    observed_unit: str
    expected_period: str
    observed_period: str
    expected_scope: str
    observed_scope: str
    expected_operation: str
    observed_operation: str
    expected_answerable: bool
    expected_state: str
    answer_state: str
    claim_correct: bool
    citation_correct: bool
    human_accepted: bool | None
    latency_ms: float
    llm_calls: int
    embedding_calls: int
    reranker_calls: int


def _accuracy(values: list[bool]) -> float:
    return round(sum(values) / len(values), 6) if values else 0.0


def _set_equal(expected, observed) -> bool:
    return set(expected) == set(observed)


def _recall_at(
    expected: tuple[str, ...],
    observed: tuple[str, ...],
    cutoff: int,
) -> float:
    if not expected:
        return 1.0
    return len(set(expected) & set(observed[:cutoff])) / len(set(expected))


def _ratio(numerator: int, denominator: int) -> float:
    return round(numerator / denominator, 6) if denominator else 0.0


def summarize_table_qa(
    records: tuple[TableQAEvaluationRecord, ...] | list[TableQAEvaluationRecord],
) -> dict:
    rows = tuple(records)
    if not rows:
        return {"query_count": 0}
    metrics: dict[str, object] = {"query_count": len(rows)}
    sample_counts: dict[str, int] = {}
    for scope in ("document", "table"):
        expected_name = f"expected_{scope}_ids"
        observed_name = f"observed_{scope}_ids"
        for cutoff in (1, 3, 5, 10):
            values = [
                _recall_at(
                    getattr(row, expected_name),
                    getattr(row, observed_name),
                    cutoff,
                )
                for row in rows
            ]
            name = f"{scope}_recall@{cutoff}"
            metrics[name] = round(mean(values), 6)
            sample_counts[name] = len(values)

    binary_metrics = {
        "row_accuracy": [
            _set_equal(row.expected_row_paths, row.observed_row_paths)
            for row in rows
        ],
        "column_accuracy": [
            _set_equal(
                row.expected_column_paths,
                row.observed_column_paths,
            )
            for row in rows
        ],
        "measure_accuracy": [
            row.expected_measure == row.observed_measure for row in rows
        ],
        "exact_cell_accuracy": [
            _set_equal(row.expected_cell_ids, row.observed_cell_ids)
            for row in rows
        ],
        "unit_accuracy": [
            row.expected_unit == row.observed_unit for row in rows
        ],
        "period_accuracy": [
            row.expected_period == row.observed_period for row in rows
        ],
        "scope_accuracy": [
            row.expected_scope == row.observed_scope for row in rows
        ],
        "operation_accuracy": [
            row.expected_operation == row.observed_operation for row in rows
        ],
        "claim_correctness": [row.claim_correct for row in rows],
        "citation_correctness": [row.citation_correct for row in rows],
    }
    for name, values in binary_metrics.items():
        metrics[name] = _accuracy(values)
        sample_counts[name] = len(values)

    predicted_clarify = [
        row for row in rows if row.answer_state == "clarify"
    ]
    expected_clarify = [
        row for row in rows if row.expected_state == "clarify"
    ]
    clarification_hits = sum(
        row.expected_state == "clarify" for row in predicted_clarify
    )
    metrics["clarification_precision"] = _ratio(
        clarification_hits,
        len(predicted_clarify),
    )
    metrics["clarification_recall"] = _ratio(
        clarification_hits,
        len(expected_clarify),
    )
    sample_counts["clarification_precision"] = len(predicted_clarify)
    sample_counts["clarification_recall"] = len(expected_clarify)

    abstention_states = {
        "clarify",
        "insufficient",
        "review_required",
        "out_of_scope",
    }
    predicted_abstentions = [
        row for row in rows if row.answer_state in abstention_states
    ]
    correct_abstentions = sum(
        not row.expected_answerable for row in predicted_abstentions
    )
    metrics["abstention_precision"] = _ratio(
        correct_abstentions,
        len(predicted_abstentions),
    )
    sample_counts["abstention_precision"] = len(predicted_abstentions)

    published_states = {"full", "conditional", "partial"}
    false_positives = sum(
        row.answer_state in published_states
        and (
            not row.expected_answerable
            or not row.claim_correct
            or not row.citation_correct
        )
        for row in rows
    )
    metrics["false_positive_answer_rate"] = _ratio(
        false_positives,
        len(rows),
    )
    sample_counts["false_positive_answer_rate"] = len(rows)

    human_rows = [
        row.human_accepted
        for row in rows
        if row.human_accepted is not None
    ]
    metrics["human_acceptance"] = _accuracy(human_rows)
    sample_counts["human_acceptance"] = len(human_rows)

    latencies = sorted(row.latency_ms for row in rows)
    p95_index = max(0, min(len(latencies) - 1, int(len(latencies) * 0.95) - 1))
    metrics["latency_ms"] = {
        "mean": round(mean(latencies), 3),
        "p95": round(latencies[p95_index], 3),
        "max": round(max(latencies), 3),
    }
    metrics["model_calls"] = {
        "llm": sum(row.llm_calls for row in rows),
        "embedding": sum(row.embedding_calls for row in rows),
        "reranker": sum(row.reranker_calls for row in rows),
    }
    metrics["sample_counts"] = sample_counts
    return metrics
