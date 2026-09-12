from __future__ import annotations

import json
from pathlib import Path

from django.core.management.base import BaseCommand

from ai_knowledge.application.typed_table_backfill import (
    typed_table_from_v1_contract,
    unresolved_typed_table_from_v1_contract,
)
from ai_knowledge.application.canonical_table_parser import infer_document_unit
from ai_knowledge.models import KnowledgeChunk


class Command(BaseCommand):
    help = (
        "Backfill typed-table V2 metadata without changing chunk content "
        "or rebuilding embeddings."
    )

    def add_arguments(self, parser):
        parser.add_argument("--tenant-key", default="public")
        parser.add_argument("--corpus-id", required=True)
        parser.add_argument("--ticker")
        parser.add_argument("--batch-size", type=int, default=250)
        parser.add_argument("--limit", type=int)
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--export-jsonl")
        parser.add_argument("--reuse-existing", action="store_true")

    def handle(self, *args, **options):
        batch_size = max(1, min(int(options["batch_size"]), 2000))
        queryset = (
            KnowledgeChunk.objects.select_related(
                "version__document"
            )
            .filter(
                version__document__tenant_key=options["tenant_key"],
                version__document__corpus_id=options["corpus_id"],
                section_type="financial_note_table",
                metadata__has_key="table_contract",
            )
            .order_by("version_id", "ordinal")
        )
        if options.get("ticker"):
            queryset = queryset.filter(
                version__document__ticker=str(options["ticker"]).upper()
            )
        if options.get("limit"):
            queryset = queryset[: max(1, int(options["limit"]))]

        parsed_by_identity: dict[tuple[str, str], dict] = {}
        document_units: dict[str, str] = {}
        updates = []
        processed = failed = searchable = unresolved = reused = 0
        failures: list[dict] = []
        for chunk in queryset.iterator(chunk_size=batch_size):
            contract = (chunk.metadata or {}).get("table_contract") or {}
            identity = (
                chunk.version.version_id,
                str(contract.get("table_id") or ""),
            )
            try:
                typed = parsed_by_identity.get(identity)
                if typed is None:
                    existing = (chunk.metadata or {}).get(
                        "typed_table_contract_v2"
                    )
                    if options["reuse_existing"] and isinstance(
                        existing,
                        dict,
                    ):
                        typed = existing
                        reused += 1
                    else:
                        document = chunk.version.document
                        document_unit = document_units.get(
                            chunk.version.version_id
                        )
                        if document_unit is None:
                            evidence = tuple(
                                KnowledgeChunk.objects.filter(
                                    version=chunk.version
                                )
                                .exclude(section_type="financial_note_table")
                                .order_by("ordinal")
                                .values_list("content", flat=True)[:20]
                            )
                            document_unit = infer_document_unit(evidence)
                            document_units[
                                chunk.version.version_id
                            ] = document_unit
                        parse_options = {
                            "document_version_id": chunk.version.version_id,
                            "ticker": document.ticker,
                            "report_period": document.period_end.isoformat(),
                            "report_type": document.report_type,
                            "consolidated": document.consolidated,
                            "document_unit": document_unit,
                        }
                        try:
                            parsed = typed_table_from_v1_contract(
                                contract,
                                **parse_options,
                            )
                        except ValueError as exc:
                            parsed = unresolved_typed_table_from_v1_contract(
                                contract,
                                reason=str(exc),
                                **{
                                    key: value
                                    for key, value in parse_options.items()
                                    if key != "document_unit"
                                },
                            )
                        typed = parsed.as_dict()
                    parsed_by_identity[identity] = typed
                    searchable += int(bool(typed["searchable"]))
                    unresolved += int(not bool(typed["searchable"]))
                if not (
                    options["reuse_existing"]
                    and (chunk.metadata or {}).get(
                        "typed_table_contract_v2"
                    )
                    == typed
                ):
                    metadata = dict(chunk.metadata or {})
                    metadata["typed_table_contract_v2"] = typed
                    chunk.metadata = metadata
                    updates.append(chunk)
                processed += 1
            except (TypeError, ValueError, KeyError) as exc:
                failed += 1
                if len(failures) < 100:
                    failures.append(
                        {
                            "chunk_id": chunk.chunk_id,
                            "error": f"{type(exc).__name__}: {exc}",
                        }
                    )
            if len(updates) >= batch_size:
                self._flush(updates, dry_run=options["dry_run"])

        self._flush(updates, dry_run=options["dry_run"])
        export_path = options.get("export_jsonl")
        if export_path:
            path = Path(export_path).resolve()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                "".join(
                    json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n"
                    for _, row in sorted(parsed_by_identity.items())
                ),
                encoding="utf-8",
            )
        summary = {
            "schema": "typed-table-v2-backfill/v1",
            "tenant_key": options["tenant_key"],
            "corpus_id": options["corpus_id"],
            "ticker": str(options.get("ticker") or "").upper() or None,
            "dry_run": bool(options["dry_run"]),
            "processed_chunk_count": processed,
            "typed_table_count": len(parsed_by_identity),
            "searchable_table_count": searchable,
            "unresolved_table_count": unresolved,
            "reused_table_count": reused,
            "failure_count": failed,
            "failures": failures,
            "content_or_embedding_rebuild": False,
            "export_jsonl": str(Path(export_path).resolve()) if export_path else None,
        }
        self.stdout.write(json.dumps(summary, ensure_ascii=False))
        if failed:
            raise SystemExit(2)

    @staticmethod
    def _flush(chunks: list, *, dry_run: bool) -> None:
        if not chunks:
            return
        if not dry_run:
            KnowledgeChunk.objects.bulk_update(
                chunks,
                ["metadata"],
                batch_size=len(chunks),
            )
        chunks.clear()
