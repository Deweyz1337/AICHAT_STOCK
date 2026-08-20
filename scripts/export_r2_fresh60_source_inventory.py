#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path
from typing import Iterable


ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = ROOT / "backend"
SECTOR_TICKERS = {
    "bank": {
        "ACB",
        "BID",
        "CTG",
        "EIB",
        "HDB",
        "LPB",
        "MBB",
        "MSB",
        "OCB",
        "SHB",
        "SSB",
        "STB",
        "TCB",
        "TPB",
        "VCB",
        "VIB",
        "VPB",
    },
    "real_estate": {
        "BCM",
        "DIG",
        "DXG",
        "DXS",
        "HDC",
        "HDG",
        "KBC",
        "KDH",
        "NLG",
        "NVL",
        "PDR",
        "VHM",
        "VIC",
        "VRE",
    },
    "securities": {
        "BSI",
        "CTS",
        "DSE",
        "FTS",
        "HCM",
        "SSI",
        "VCI",
        "VDS",
    },
}
REVIEWABLE_STATUSES = {
    "numeric",
    "zero_explicit",
    "subtotal",
    "derived",
    "dash_ambiguous",
    "reference_only",
}


def ensure_backend_import_path() -> None:
    backend = str(BACKEND_ROOT)
    if backend not in sys.path:
        sys.path.insert(0, backend)


def flatten_typed_table_candidates(
    table: dict,
    *,
    sector: str,
) -> list[dict[str, object]]:
    common = {
        "sector": sector,
        "ticker": str(table.get("ticker") or "").upper(),
        "document_version_id": str(
            table.get("document_version_id") or ""
        ),
        "source_locator": str(table.get("source_locator") or ""),
        "table_id": str(table.get("table_id") or ""),
        "table_title": str(table.get("table_title") or ""),
        "table_family": str(table.get("table_family") or ""),
        "industry_profile": str(table.get("industry_profile") or ""),
    }
    rows: list[dict[str, object]] = []
    for cell in table.get("cells") or ():
        if not isinstance(cell, dict):
            continue
        status = str(cell.get("status") or "")
        if status not in REVIEWABLE_STATUSES:
            continue
        source_line = cell.get("source_line")
        rows.append(
            {
                **common,
                "cell_id": str(cell.get("cell_id") or ""),
                "row_path": [
                    str(item) for item in cell.get("row_path") or ()
                ],
                "column_path": [
                    str(item) for item in cell.get("column_path") or ()
                ],
                "period": str(cell.get("period") or ""),
                "position": str(cell.get("position") or ""),
                "raw_value": str(cell.get("raw_value") or ""),
                "normalized_value": str(
                    cell.get("normalized_value") or ""
                ),
                "value_status": status,
                "unit": str(cell.get("unit") or ""),
                "source_lines": (
                    [int(source_line)]
                    if isinstance(source_line, int) and source_line > 0
                    else []
                ),
            }
        )
    return rows


def sector_for_ticker(ticker: str) -> str:
    normalized = ticker.upper()
    for sector, tickers in SECTOR_TICKERS.items():
        if normalized in tickers:
            return sector
    return ""


def iter_active_typed_tables(
    *,
    tenant_key: str,
    corpus_id: str,
) -> Iterable[dict]:
    ensure_backend_import_path()
    os.environ.setdefault(
        "DJANGO_SETTINGS_MODULE",
        "config.settings_chat_r2_e2e",
    )
    import django

    django.setup()
    from ai_knowledge.models import KnowledgeChunk

    chunks = (
        KnowledgeChunk.objects.filter(
            version__document__tenant_key=tenant_key,
            version__document__corpus_id=corpus_id,
            version__is_active=True,
            metadata__has_key="typed_table_contract_v2",
        )
        .select_related("version", "version__document")
        .order_by(
            "version__document__ticker",
            "version__version_id",
            "ordinal",
        )
    )
    for chunk in chunks.iterator(chunk_size=200):
        contract = (chunk.metadata or {}).get("typed_table_contract_v2")
        if not isinstance(contract, dict):
            continue
        yield {
            **contract,
            "ticker": (
                contract.get("ticker") or chunk.version.document.ticker
            ),
            "document_version_id": (
                contract.get("document_version_id")
                or chunk.version.version_id
            ),
        }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tenant-key", default="public")
    parser.add_argument("--corpus-id", required=True)
    parser.add_argument(
        "--sectors",
        default="bank,real_estate,securities",
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    requested = {
        value.strip()
        for value in args.sectors.split(",")
        if value.strip()
    }
    unknown = requested - set(SECTOR_TICKERS)
    if unknown:
        raise ValueError(
            "unknown sectors: " + ", ".join(sorted(unknown))
        )

    rows: list[dict[str, object]] = []
    for table in iter_active_typed_tables(
        tenant_key=args.tenant_key,
        corpus_id=args.corpus_id,
    ):
        sector = sector_for_ticker(str(table.get("ticker") or ""))
        if sector not in requested:
            continue
        rows.extend(flatten_typed_table_candidates(table, sector=sector))
    rows.sort(
        key=lambda row: (
            str(row["sector"]),
            str(row["ticker"]),
            str(row["document_version_id"]),
            str(row["table_id"]),
            str(row["cell_id"]),
        )
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(
                json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n"
            )
    counts = Counter(str(row["sector"]) for row in rows)
    status_counts = Counter(str(row["value_status"]) for row in rows)
    print(
        json.dumps(
            {
                "output": str(args.output.resolve()),
                "row_count": len(rows),
                "sector_counts": dict(sorted(counts.items())),
                "status_counts": dict(sorted(status_counts.items())),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
