"""Release-dated macro facts for the AI chat product.

The heatmap is useful context but its summary rows do not retain a release
vintage.  This adapter reads the normalized observation table instead and
admits only metrics explicitly mapped in ``macro_queries.MACRO_GROUPS``.
"""

from __future__ import annotations

from typing import Any

from clawdata.db import structured_connection

from clawdata.macro_queries import MACRO_GROUPS


def _metric_metadata() -> dict[str, dict[str, str]]:
    return {
        code: {"label": label, "unit": unit}
        for group in MACRO_GROUPS
        for code, label, unit in group["fields"]
    }


def fetch_macro_series_snapshot(
    *,
    observation_as_of: str,
    knowledge_as_of: str,
    limit: int = 24,
    metric_codes: list[str] | None = None,
) -> dict[str, Any]:
    """Return the latest available vintage per curated macro metric.

    Release/vintage metadata is retained when present, but newer official
    observations may not have it populated yet. Period, value and unit remain
    mandatory; release/vintage are optional provenance fields.
    """
    metadata = _metric_metadata()
    requested_codes = [str(code) for code in (metric_codes or []) if str(code) in metadata]
    metric_codes = requested_codes or list(metadata)
    limit = max(1, min(int(limit), len(metric_codes)))
    with structured_connection().cursor() as cursor:
        cursor.execute("SET statement_timeout TO '8s'")
        cursor.execute(
            """
            WITH ranked AS (
                SELECT DISTINCT ON (f.metric_code)
                       f.metric_code, f.period_start, f.period_end, f.frequency,
                       f.value, f.unit_standard, f.source_id, f.source_location,
                       f.release_date, f.vintage_date, f.revision_status, f.confidence
                FROM core_macro.macro_observation_fact f
                WHERE f.country_code = 'VN'
                  AND f.metric_code = ANY(%s)
                  AND f.value IS NOT NULL
                  AND f.period_start <= %s
                  AND (f.release_date IS NULL OR f.release_date <= %s)
                  AND (f.vintage_date IS NULL OR f.vintage_date <= %s)
                ORDER BY f.metric_code, f.period_start DESC, f.release_date DESC,
                         f.vintage_date DESC NULLS LAST
            )
            SELECT * FROM ranked
            ORDER BY release_date DESC, metric_code ASC
            LIMIT %s
            """,
            [metric_codes, observation_as_of, knowledge_as_of, knowledge_as_of, limit],
        )
        columns = [column[0] for column in cursor.description]
        rows = [dict(zip(columns, row)) for row in cursor.fetchall()]

    facts: list[dict[str, Any]] = []
    for row in rows:
        code = str(row["metric_code"])
        info = metadata[code]
        facts.append({
            "metric": code,
            "label": info["label"],
            "value": str(row["value"]),
            # Catalog display unit is the product mapping. Keep the database
            # unit too so an unexpected source unit is visible to the caller.
            "unit": info["unit"],
            "source_unit": row.get("unit_standard"),
            "observation_period": row["period_start"].isoformat() if row.get("period_start") else None,
            "observation_end": row["period_end"].isoformat() if row.get("period_end") else None,
            "frequency": row.get("frequency"),
            "release_date": row["release_date"].isoformat() if row.get("release_date") else None,
            "vintage_date": row["vintage_date"].isoformat() if row.get("vintage_date") else None,
            "revision_status": row.get("revision_status"),
            "confidence": row.get("confidence"),
            "source_id": row.get("source_id"),
            "source_location": row.get("source_location"),
        })
    return {
        "ok": bool(facts),
        "observation_as_of": observation_as_of,
        "knowledge_as_of": knowledge_as_of,
        "requested_metrics": requested_codes,
        "facts": facts,
        "source": "core_macro.macro_observation_fact",
        "selection_policy": "latest_released_vintage_per_curated_metric",
        "error": None if facts else "MACRO_RELEASED_SERIES_NOT_FOUND",
    }
