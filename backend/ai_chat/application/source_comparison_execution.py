"""Bounded execution helpers for explicit cross-publication requests.

The normal financial path resolves one table collection.  Source comparison
needs one additional boundary: resolve the same typed plan once per bounded
publication group so a second publication can remain an observed operand.
This module only groups tables and delegates to the existing coordinate
resolver and table executor; it does not calculate or render a new answer.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

from ai_chat.application.source_comparison import SourceIdentity, source_identity
from ai_knowledge.application.coordinate_resolver import (
    CoordinateResolution,
    FinancialCoordinateResolver,
)
from ai_knowledge.application.table_execution import (
    ExecutionResult,
    FinancialTableExecutor,
)
from ai_knowledge.application.typed_query import FinancialQueryPlanV2


DEFAULT_MAX_SOURCE_GROUPS = 4


@dataclass(frozen=True)
class SourceTableGroup:
    """Tables belonging to one publication or one unknown provenance bucket."""

    key: str
    identity: SourceIdentity
    tables: tuple[Any, ...]


@dataclass(frozen=True)
class SourceExecution:
    """One resolver/executor result retained with its source group."""

    group: SourceTableGroup
    resolution: CoordinateResolution
    execution: ExecutionResult


@dataclass(frozen=True)
class SourceExecutionBatch:
    """Bounded per-source results for the composition/validation owner."""

    groups: tuple[SourceTableGroup, ...]
    results: tuple[SourceExecution, ...]
    truncated: bool = False
    max_groups: int = DEFAULT_MAX_SOURCE_GROUPS

    @property
    def ready(self) -> tuple[SourceExecution, ...]:
        return tuple(
            item for item in self.results
            if getattr(item.execution.status, "value", item.execution.status) == "ready"
        )


def _table_record(table: object) -> dict[str, Any]:
    """Expose only provenance fields emitted by typed tables."""

    return {
        "source_type": "typed_financial_table",
        "document_version_id": getattr(table, "document_version_id", None),
        "source_locator": getattr(table, "source_locator", None),
        "source_file": getattr(table, "source_file", None),
        "source_ref": getattr(table, "source_ref", None),
        "primary_source_ref": getattr(table, "primary_source_ref", None),
    }


def _table_identity(table: object) -> SourceIdentity:
    """Add a non-independent version bridge for document grouping only."""

    identity = source_identity(_table_record(table))
    version_identity = source_identity(
        {"document_version_id": getattr(table, "document_version_id", None)}
    )
    keys = tuple(dict.fromkeys((*identity.equivalence_keys, *version_identity.equivalence_keys)))
    return SourceIdentity(
        key=identity.key,
        kind=identity.kind,
        stable=identity.stable,
        equivalence_keys=keys,
        locator=identity.locator,
        reason=identity.reason,
    )


def group_source_tables(
    tables: Iterable[object],
    *,
    max_groups: int = DEFAULT_MAX_SOURCE_GROUPS,
) -> tuple[tuple[SourceTableGroup, ...], bool]:
    """Group typed tables by receipt-level publication identity.

    The grouping key is deliberately based on the existing provenance helper.
    Unknown tables stay in separate buckets for safe execution, but their
    identities remain unknown and therefore cannot count as independent
    sources during comparison.  The boolean reports deterministic truncation
    when the finite source cap is reached.
    """

    if isinstance(max_groups, bool) or max_groups < 1:
        raise ValueError("max_groups must be a positive integer")
    grouped: list[SourceTableGroup] = []
    for table in tuple(tables or ()):
        identity = _table_identity(table)
        keys = set(identity.equivalence_keys)
        matches = [
            index
            for index, current in enumerate(grouped)
            if keys and keys.intersection(current.identity.equivalence_keys)
        ]
        if matches:
            first = matches[0]
            current = grouped[first]
            merged_tables = (*current.tables, table)
            merged_identity_keys = list(current.identity.equivalence_keys)
            merged_identity = current.identity
            for index in reversed(matches[1:]):
                other = grouped.pop(index)
                merged_tables = (*other.tables, *merged_tables)
                if not merged_identity.stable and other.identity.stable:
                    merged_identity = other.identity
                for key in other.identity.equivalence_keys:
                    if key not in merged_identity_keys:
                        merged_identity_keys.append(key)
            if not merged_identity.stable and identity.stable:
                merged_identity = identity
            for key in identity.equivalence_keys:
                if key not in merged_identity_keys:
                    merged_identity_keys.append(key)
            grouped[first] = SourceTableGroup(
                key=(merged_identity.equivalence_keys[0] if merged_identity.equivalence_keys else current.key),
                identity=SourceIdentity(
                    key=merged_identity.key,
                    kind=merged_identity.kind,
                    stable=merged_identity.stable,
                    equivalence_keys=tuple(merged_identity_keys),
                    locator=merged_identity.locator,
                    reason=merged_identity.reason,
                ),
                tables=merged_tables,
            )
            continue
        fallback = f"unknown:{len(grouped) + 1}"
        grouped.append(
            SourceTableGroup(
                key=(identity.equivalence_keys[0] if identity.equivalence_keys else fallback),
                identity=identity,
                tables=(table,),
            )
        )

    truncated = len(grouped) > max_groups
    return tuple(grouped[:max_groups]), truncated


def execute_source_groups(
    plan: FinancialQueryPlanV2,
    tables: Iterable[object],
    resolver: FinancialCoordinateResolver,
    executor: FinancialTableExecutor,
    *,
    max_groups: int = DEFAULT_MAX_SOURCE_GROUPS,
) -> SourceExecutionBatch:
    """Resolve and execute one typed plan independently for each source group."""

    groups, truncated = group_source_tables(tables, max_groups=max_groups)
    results = []
    for group in groups:
        resolution = resolver.resolve(plan, tuple(group.tables))
        execution = executor.execute_resolved(plan, resolution)
        results.append(SourceExecution(group, resolution, execution))
    return SourceExecutionBatch(
        groups=groups,
        results=tuple(results),
        truncated=truncated,
        max_groups=max_groups,
    )


__all__ = [
    "DEFAULT_MAX_SOURCE_GROUPS",
    "SourceExecution",
    "SourceExecutionBatch",
    "SourceTableGroup",
    "execute_source_groups",
    "group_source_tables",
]
