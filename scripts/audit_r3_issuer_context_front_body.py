"""Read-only audit of issuer registration identifiers in source context.

Only issuer/company-registration lines are inspected. Investment licences,
subsidiary/associate ownership rows, arbitrary numeric lines, person identity,
and canonical-name merging are outside this audit.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
SCRIPTS_DIR = REPO_ROOT / "scripts"
for path in (BACKEND_DIR, SCRIPTS_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

SCHEMA = "ai-knowledge-r3-issuer-context-audit/v1"
DEFAULT_CORPUS_ID = "vn-financial-reports-r2-combined-wave2-20260813-v3"
DEFAULT_SETTINGS = "config.settings_chat_r2_e2e"
DEFAULT_OUTPUT = Path("output/ai_chat_eval/r3_issuer_context_audit_20260909.json")
# Explicitly requested source-review scope.  The latest-published union remains
# bounded separately by --latest-published; these symbols ensure the dated
# roster review is not lost when a source is not in that global tail.
TICKERS = (
    "CHP",
    "DLG",
    "SVT",
    "GHC",
    "GEG",
    "OGC",
    "ORS",
    "PC1",
    "SHP",
    "TIX2",
    "TMS",
    "TNI",
    "VFG",
    "VNG",
)
_CODE_RE = re.compile(r"(?<!\d)(\d{10,14})(?!\d)")
_ISSUER_TERMS = (
    "mst",
    "m.s.d.n",
    "msdn",
    "mã số thuế",
    "tax code",
    "tax identification",
    "uid:mst",
    "gcn đăng ký doanh nghiệp",
    "gcndkdn",
    "gcnđkdn",
    "giấy chứng nhận đăng ký doanh nghiệp",
    "business registration",
    "tên tổ chức",
    "tên công ty",
    "company name",
    "organization name",
)
_NON_ISSUER_TERMS = (
    "công ty con",
    "công ty liên kết",
    "subsidiary",
    "associate",
    "giấy phép đầu tư",
    "investment licence",
    "investment license",
    "vốn góp",
    "tỷ lệ sở hữu",
    "ownership",
    "chi nhánh",
    "chi nhanh",
    "dependent branch",
    "branch registration",
    "c.t.t.n.h.h",
    "công ty tnhh",
)
_BRIDGE_TERMS = (
    "thay đổi",
    "thay doi",
    "cấp lại",
    "cap lai",
    "chuyển đổi",
    "chuyen doi",
    "đổi từ",
    "doi tu",
    "sang mã số",
    "sang ma so",
    "from ... to",
    "changed from",
    "replaced by",
    "formerly",
    "previously",
)


def _json_bytes(value: Mapping[str, Any]) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _write_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_json_bytes(value))


def _is_issuer_context(line: str) -> bool:
    lowered = str(line).casefold()
    if any(term in lowered for term in _NON_ISSUER_TERMS):
        return False
    return any(term in lowered for term in _ISSUER_TERMS)


def extract_issuer_context_codes(content: str) -> list[dict[str, Any]]:
    """Extract codes only from lines explicitly labelled as issuer context."""

    rows: list[dict[str, Any]] = []
    for line_number, raw_line in enumerate(str(content).splitlines(), start=1):
        line = raw_line.strip()
        if not line or not _is_issuer_context(line):
            continue
        codes = sorted(set(_CODE_RE.findall(line)))
        if not codes:
            continue
        rows.append({
            "line_number": line_number,
            "raw_line": line,
            "codes": codes,
            "bridge_terms_present": any(term in line.casefold() for term in _BRIDGE_TERMS),
        })
    return rows


def classify_identifier_context(
    metadata_tax_code: str,
    rows: Sequence[Mapping[str, Any]],
) -> str:
    codes = {code for row in rows for code in row.get("codes", [])}
    metadata_tax_code = str(metadata_tax_code or "").strip()
    bridges = [row for row in rows if row.get("bridge_terms_present") and len(row.get("codes", [])) >= 2]
    if not codes:
        return "no_issuer_context_code"
    if len(codes) == 1 and metadata_tax_code in codes:
        return "metadata_matches_single_issuer_context_code"
    if len(codes) > 1 and bridges and metadata_tax_code in codes:
        return "explicit_historical_identifier_bridge"
    return "unresolved_issuer_context_conflict"


def context_conflicts(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    by_code: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        for code in row.get("codes", []):
            by_code[str(code)].append({
                "chunk_id": row["chunk_id"],
                "chunk_content_sha256": row["chunk_content_sha256"],
                "location": row["location"],
                "line_number": row["line_number"],
                "raw_line": row["raw_line"],
            })
    codes = sorted(by_code)
    if len(codes) < 2:
        return []
    return [
        {
            "left_code": left,
            "right_code": right,
            "left_evidence": by_code[left],
            "right_evidence": by_code[right],
            "explicit_bridge_in_scanned_context": any(
                item.get("bridge_terms_present")
                for item in rows
                if left in item.get("codes", []) and right in item.get("codes", [])
            ),
        }
        for index, left in enumerate(codes)
        for right in codes[index + 1 :]
    ]


def _record_version(version: Any, alias: str) -> dict[str, Any]:
    from ai_knowledge.models import KnowledgeChunk

    metadata = version.source_metadata if isinstance(version.source_metadata, dict) else {}
    chunks = list(
        KnowledgeChunk.objects.using(alias)
        .filter(version=version)
        .only("chunk_id", "ordinal", "page_start", "page_end", "content", "content_sha256")
        .order_by("ordinal", "chunk_id")
    )
    context_rows: list[dict[str, Any]] = []
    for chunk in chunks:
        location = "front" if int(chunk.ordinal) <= 2 else "body"
        for row in extract_issuer_context_codes(str(chunk.content)):
            context_rows.append({
                **row,
                "chunk_id": str(chunk.chunk_id),
                "chunk_content_sha256": str(chunk.content_sha256),
                "chunk_hash_verified": hashlib.sha256(str(chunk.content).encode("utf-8")).hexdigest() == str(chunk.content_sha256),
                "ordinal": int(chunk.ordinal),
                "page_start": chunk.page_start,
                "page_end": chunk.page_end,
                "location": location,
            })
    classification = classify_identifier_context(str(metadata.get("tax_code") or ""), context_rows)
    return {
        "ticker": str(version.document.ticker),
        "version_id": str(version.version_id),
        "source_file": str(version.source_file),
        "period_end": version.document.period_end.isoformat(),
        "metadata_company_name": str(metadata.get("company_name") or ""),
        "metadata_tax_code": str(metadata.get("tax_code") or ""),
        "metadata_ticker": str(metadata.get("ticker") or ""),
        "classification": classification,
        "issuer_context_code_set": sorted({code for row in context_rows for code in row["codes"]}),
        "issuer_context_rows": context_rows,
        "conflicts": context_conflicts(context_rows),
        "scope": "front_ordinal_0_to_2_plus_all_body_chunks",
        "person_identity_audit": "not_performed",
    }


def audit_database(*, alias: str, corpus_id: str, tickers: Iterable[str], latest_published: int) -> dict[str, Any]:
    from django.db import connections
    from ai_knowledge.models import KnowledgeDocumentVersion

    connection = connections[alias]
    connection.ensure_connection()
    with connection.cursor() as cursor:
        cursor.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
    symbols = {str(ticker).strip().upper() for ticker in tickers if str(ticker).strip()}
    all_published = KnowledgeDocumentVersion.objects.using(alias).filter(
        document__corpus_id=corpus_id,
        document__tenant_key="public",
        lifecycle="published",
    ).select_related("document").order_by("-published_at", "-created_at", "version_id")
    explicit_versions = all_published.filter(document__ticker__in=sorted(symbols))
    versions = list(
        explicit_versions
    )
    versions.extend(list(
        all_published[:max(0, int(latest_published))]
    ))
    selected: list[Any] = []
    selected_ids: set[str] = set()
    for version in versions:
        if str(version.version_id) not in selected_ids:
            selected.append(version)
            selected_ids.add(str(version.version_id))
    records = [_record_version(version, alias) for version in selected]
    return {
        "schema": SCHEMA,
        "mode": "read-only-db-dry-run",
        "database": {
            "alias": alias,
            "host": "127.0.0.1",
            "port": "15434",
            "name": "tradingweb_knowledge_r2_evaluation_1103_20260829",
        },
        "corpus_id": corpus_id,
        "scope": {
            "explicit_tickers": sorted(symbols),
            "latest_published_requested": latest_published,
            "latest_published_scope": "global_corpus_union_explicit_tickers",
            "source_version_count": len(records),
        },
        "records": records,
        "summary": {
            "unresolved_issuer_context_conflicts": sum(
                record["classification"] == "unresolved_issuer_context_conflict"
                for record in records
            ),
            "explicit_historical_bridges": sum(
                record["classification"] == "explicit_historical_identifier_bridge"
                for record in records
            ),
            "database_writes": False,
            "external_calls": False,
            "person_identity_merge": False,
        },
    }


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus-id", default=DEFAULT_CORPUS_ID)
    parser.add_argument("--settings-module", default=DEFAULT_SETTINGS)
    parser.add_argument("--database-alias", default="knowledge")
    parser.add_argument("--ticker", action="append", default=list(TICKERS))
    parser.add_argument("--latest-published", type=int, default=23)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", args.settings_module)
    import django

    django.setup()
    from ai_knowledge.application.governance_scope_reconciliation import assert_local_eval_db
    from ai_knowledge.db_router import knowledge_database_alias

    alias = knowledge_database_alias()
    assert_local_eval_db(alias)
    output = args.output.resolve()
    if output.exists():
        raise RuntimeError(f"output file already exists; choose a fresh audit path: {output}")
    result = audit_database(
        alias=alias,
        corpus_id=args.corpus_id,
        tickers=args.ticker,
        latest_published=args.latest_published,
    )
    _write_json(output, result)
    print(json.dumps({
        "schema": SCHEMA,
        "output": str(output),
        "source_version_count": result["scope"]["source_version_count"],
        "summary": result["summary"],
        "database_writes": False,
        "external_calls": False,
    }, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
