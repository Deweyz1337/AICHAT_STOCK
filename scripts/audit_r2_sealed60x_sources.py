#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import unicodedata
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = ROOT / "backend"


def parse_source_locator(locator: str) -> dict[str, int | str]:
    match = re.fullmatch(
        r"(sha256:[0-9a-f]+):page:(\d+):lines:(\d+)-(\d+)",
        locator,
    )
    if match is None:
        raise ValueError(f"invalid source locator: {locator}")
    return {
        "document_version_id": match.group(1),
        "page": int(match.group(2)),
        "line_start": int(match.group(3)),
        "line_end": int(match.group(4)),
    }


def extract_page_lines(markdown: str, page: int) -> dict[int, str]:
    lines = markdown.splitlines()
    marker = re.compile(r"^<!-- page:\s*(\d+);")
    start = None
    end = len(lines)
    for index, line in enumerate(lines):
        match = marker.match(line)
        if match is None:
            continue
        current = int(match.group(1))
        if current == page:
            start = index
        elif start is not None:
            end = index
            break
    if start is None:
        return {}
    return {
        local_index: line
        for local_index, line in enumerate(lines[start:end], 1)
    }


def _normalize(value: str) -> str:
    translated = value.translate({0x0110: "D", 0x0111: "d"})
    folded = "".join(
        character
        for character in unicodedata.normalize("NFD", translated).casefold()
        if unicodedata.category(character) != "Mn"
    )
    return re.sub(r"[^a-z0-9]+", " ", folded).strip()


def audit_coordinate(
    coordinate: dict,
    *,
    source_uri: str,
    report_period: str = "",
    expected_document_version_id: str = "",
) -> dict:
    source_path = Path(source_uri)
    result = {
        "cell_id": str(coordinate.get("cell_id") or ""),
        "source_uri": source_uri,
        "source_exists": source_path.is_file(),
        "document_version_matches": False,
        "page_found": False,
        "source_line_found": False,
        "raw_value_found": False,
        "row_semantics_found": False,
        "column_semantics_found": False,
        "period_found": False,
        "unit_found": False,
        "locator_range_valid": False,
        "evidence_line": "",
        "verified": False,
    }
    if not source_path.is_file():
        return result
    locator = parse_source_locator(
        str(coordinate.get("source_locator") or "")
    )
    coordinate_version_id = str(
        coordinate.get("document_version_id") or ""
    )
    locator_version_id = str(
        locator.get("document_version_id") or ""
    )
    result["document_version_matches"] = bool(
        coordinate_version_id
    ) and coordinate_version_id == locator_version_id and (
        not expected_document_version_id
        or coordinate_version_id == expected_document_version_id
    )
    source_text = source_path.read_text(encoding="utf-8-sig")
    page_lines = extract_page_lines(
        source_text,
        locator["page"],
    )
    result["page_found"] = bool(page_lines)
    source_lines = [
        int(value) for value in coordinate.get("source_lines") or ()
    ]
    result["locator_range_valid"] = bool(source_lines) and all(
        locator["line_start"] <= line <= locator["line_end"]
        for line in source_lines
    )
    selected = [page_lines.get(line, "") for line in source_lines]
    result["source_line_found"] = bool(selected) and all(selected)
    raw_value = str(coordinate.get("raw_value") or "")
    result["raw_value_found"] = bool(raw_value) and any(
        raw_value in line for line in selected
    )
    row_path = [
        str(value) for value in coordinate.get("row_path") or ()
    ]
    row_leaf = _normalize(row_path[-1]) if row_path else ""
    selected_normalized = " ".join(_normalize(line) for line in selected)
    result["row_semantics_found"] = bool(row_leaf) and (
        row_leaf in selected_normalized
    )
    scoped_lines = [
        page_lines.get(line, "")
        for line in range(
            locator["line_start"],
            locator["line_end"] + 1,
        )
    ]
    scoped_normalized = " ".join(
        _normalize(line) for line in scoped_lines
    )
    evidence_window_lines = [
        page_lines.get(line, "")
        for line in range(
            max(1, int(locator["line_start"]) - 30),
            int(locator["line_end"]) + 31,
        )
    ]
    evidence_window_normalized = " ".join(
        _normalize(line) for line in evidence_window_lines
    )
    document_normalized = _normalize(source_text)
    raw_column_parts = [
        str(value)
        for value in coordinate.get("column_path") or ()
        if str(value)
    ]
    column_parts = [
        _normalize(str(value))
        for value in raw_column_parts
        if _normalize(str(value))
    ]
    result["column_semantics_found"] = (
        bool(column_parts)
        and all(part in scoped_normalized for part in column_parts)
    ) or (
        any("%" in value for value in raw_column_parts)
        and "%" in " ".join(scoped_lines)
    )
    period = str(coordinate.get("period") or "")
    if not period:
        result["period_found"] = True
    else:
        variants = {_normalize(period)}
        match = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", period)
        if match:
            year, month, day = match.groups()
            variants.update(
                {
                    _normalize(f"{day}/{month}/{year}"),
                    _normalize(f"{day}.{month}.{year}"),
                    _normalize(f"{day}-{month}-{year}"),
                    _normalize(
                        f"{int(day)}/{int(month)}/{year}"
                    ),
                    _normalize(
                        f"{int(day)}.{int(month)}.{year}"
                    ),
                    _normalize(
                        f"{int(day)}-{int(month)}-{year}"
                    ),
                    _normalize(
                        f"Ngày {int(day)} tháng {int(month)} năm {year}"
                    ),
                }
            )
        period_in_page = any(
            variant in document_normalized for variant in variants
        )
        opening_semantics = (
            str(coordinate.get("position") or "") == "opening"
            and (
                result["column_semantics_found"]
                or result["row_semantics_found"]
            )
            and any(
                marker in " ".join(column_parts)
                or marker
                in " ".join(
                    _normalize(value) for value in row_path
                )
                for marker in (
                    "so dau nam",
                    "dau nam",
                    "beginning of year",
                    "01 01",
                )
            )
        )
        result["period_found"] = period_in_page or opening_semantics
    raw_unit = str(coordinate.get("unit") or "")
    unit = _normalize(raw_unit)
    if unit in {"vnd", "dong", "dong viet nam"}:
        result["unit_found"] = (
            "vnd" in evidence_window_normalized
            or "dong" in evidence_window_normalized
            or "don vi tinh vnd" in document_normalized
            or (
                "don vi tien te" in document_normalized
                and "vnd" in document_normalized
            )
        )
    elif "trieu" in unit:
        result["unit_found"] = (
            "trieu" in evidence_window_normalized
            and (
                "vnd" in evidence_window_normalized
                or "dong" in evidence_window_normalized
            )
        ) or "don vi tinh trieu vnd" in document_normalized
    elif "ngan" in unit or "nghin" in unit:
        result["unit_found"] = (
            (
                "ngan" in evidence_window_normalized
                or "nghin" in evidence_window_normalized
            )
            and (
                "vnd" in evidence_window_normalized
                or "dong" in evidence_window_normalized
            )
        )
    elif raw_unit.strip() == "%":
        result["unit_found"] = "%" in " ".join(evidence_window_lines)
    else:
        result["unit_found"] = (
            bool(unit) and unit in evidence_window_normalized
        )
    result["evidence_line"] = " | ".join(selected)
    result["verified"] = all(
        result[field]
        for field in (
            "source_exists",
            "document_version_matches",
            "page_found",
            "source_line_found",
            "raw_value_found",
            "row_semantics_found",
            "column_semantics_found",
            "period_found",
            "unit_found",
            "locator_range_valid",
        )
    )
    return result


def _ensure_django() -> None:
    if str(BACKEND_ROOT) not in sys.path:
        sys.path.insert(0, str(BACKEND_ROOT))
    os.environ.setdefault(
        "DJANGO_SETTINGS_MODULE",
        "config.settings_knowledge_local",
    )
    import django

    django.setup()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("--json-out", type=Path, required=True)
    parser.add_argument("--markdown-out", type=Path, required=True)
    args = parser.parse_args()
    _ensure_django()
    from ai_knowledge.models import KnowledgeDocumentVersion

    catalog = json.loads(args.catalog.read_text("utf-8-sig"))
    cases = list(catalog.get("cases") or ())
    version_ids = {
        str(case.get("source_review", {}).get("document_version_id") or "")
        for case in cases
    }
    versions = {
        version.version_id: version
        for version in KnowledgeDocumentVersion.objects.filter(
            version_id__in=version_ids
        )
    }
    audit_rows: list[dict] = []
    for case in cases:
        review = case.get("source_review") or {}
        coordinates = list(review.get("expected_cells") or ())
        coordinates.extend(review.get("safety_coordinates") or ())
        version_id = str(review.get("document_version_id") or "")
        version = versions.get(version_id)
        source_uri = str(version.source_uri) if version else ""
        report_period = (
            version.document.period_end.isoformat() if version else ""
        )
        coordinate_results = [
            audit_coordinate(
                coordinate,
                source_uri=source_uri,
                report_period=report_period,
                expected_document_version_id=version_id,
            )
            for coordinate in coordinates
        ]
        audit_rows.append(
            {
                "case_id": str(case.get("case_id") or ""),
                "ticker": str(case.get("ticker") or ""),
                "question": str(case.get("question") or ""),
                "coordinate_count": len(coordinates),
                "verified": bool(coordinate_results)
                and all(row["verified"] for row in coordinate_results),
                "coordinates": coordinate_results,
            }
        )
    failures = [
        row["case_id"] for row in audit_rows if not row["verified"]
    ]
    payload = {
        "schema": "r2-sealed60x-direct-source-audit/v2",
        "catalog": str(args.catalog.resolve()),
        "catalog_sha256": hashlib.sha256(
            args.catalog.resolve().read_bytes()
        ).hexdigest(),
        "database": os.getenv("KNOWLEDGE_POSTGRES_DB", ""),
        "case_count": len(audit_rows),
        "verified_count": len(audit_rows) - len(failures),
        "failure_count": len(failures),
        "failures": failures,
        "cases": audit_rows,
        "chatbot_output_consulted": False,
        "sealed_run_executed": False,
        "deployment_executed": False,
    }
    json_out = args.json_out.resolve()
    json_out.parent.mkdir(parents=True, exist_ok=True)
    json_out.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        "utf-8",
    )
    markdown_lines = [
        "# R2 Sealed60X direct source review",
        "",
        f"- Cases: {len(audit_rows)}",
        f"- Verified: {payload['verified_count']}",
        f"- Failures: {payload['failure_count']}",
        "",
    ]
    for row in audit_rows:
        status = "PASS" if row["verified"] else "REVIEW"
        markdown_lines.extend(
            (
                f"## {row['case_id']} — {row['ticker']} — {status}",
                "",
                row["question"],
                "",
            )
        )
        for coordinate in row["coordinates"]:
            markdown_lines.extend(
                (
                    f"- Cell: `{coordinate['cell_id']}`",
                    f"- Source: `{coordinate['source_uri']}`",
                    f"- Evidence: `{coordinate['evidence_line']}`",
                    "",
                )
            )
    markdown_out = args.markdown_out.resolve()
    markdown_out.parent.mkdir(parents=True, exist_ok=True)
    markdown_out.write_text(
        "\n".join(markdown_lines).rstrip() + "\n",
        "utf-8",
    )
    print(
        json.dumps(
            {
                "case_count": len(audit_rows),
                "verified_count": payload["verified_count"],
                "failure_count": payload["failure_count"],
                "failures": failures,
            },
            ensure_ascii=False,
        )
    )
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
