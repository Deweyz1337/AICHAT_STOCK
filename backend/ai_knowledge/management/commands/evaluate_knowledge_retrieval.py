from __future__ import annotations

import json
import re
from datetime import date, datetime, timezone
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from ai_knowledge.application.evaluation import QueryEvaluation, summarize, summarize_groups
from ai_knowledge.application.ports import RetrievalFilter
from ai_knowledge.infrastructure.repository import DjangoKnowledgeSearchRepository
from ai_knowledge.models import KnowledgeChunk, KnowledgeDocumentVersion


class Command(BaseCommand):
    help = "Evaluate PostgreSQL lexical retrieval against a version-pinned page-level judgment set."

    def add_arguments(self, parser):
        parser.add_argument("dataset", type=Path)
        parser.add_argument("--output", type=Path)
        parser.add_argument("--split", choices=("all", "development", "holdout"), default="all")
        parser.add_argument("--limit", type=int, default=10)
        parser.add_argument(
            "--allow-simulation-preview",
            action="store_true",
            help="Explicitly allow a non-promotable simulation preview dataset.",
        )

    def handle(self, *args, **options):
        dataset_path: Path = options["dataset"].resolve()
        payload = json.loads(dataset_path.read_text(encoding="utf-8"))
        is_preview = payload.get("schema") == "ai-knowledge-retrieval-benchmark-preview/v1"
        if is_preview and not options["allow_simulation_preview"]:
            raise CommandError("Simulation preview requires --allow-simulation-preview")
        errors = self._validate_dataset(payload, allow_simulation_preview=options["allow_simulation_preview"])
        if errors:
            raise CommandError("Invalid judgment dataset:\n- " + "\n- ".join(errors))

        selected_split = options["split"]
        limit = max(10, min(int(options["limit"]), 50))
        repository = DjangoKnowledgeSearchRepository()
        evaluations: list[QueryEvaluation] = []
        details: list[dict] = []
        leakage_count = 0

        for judgment in payload["judgments"]:
            context = self._judgment_context(payload, judgment)
            split = context["split"]
            if selected_split != "all" and split != selected_split:
                continue
            filters = RetrievalFilter(
                tenant_key=context["tenant_key"],
                corpus_id=context["corpus_id"],
                ticker=context["ticker"],
                period_end=date.fromisoformat(context["period_end"]),
                report_type=context["report_type"],
                consolidated=context["consolidated"],
            )
            retrieval_query = (
                self._preview_retrieval_query(judgment["query"], context)
                if is_preview
                else judgment["query"]
            )
            results = repository.search_text(retrieval_query, filters, limit=limit)
            relevant_pages = set(judgment["relevant_pages"])
            relevance = tuple(
                int(
                    result.document_version_id == context["version_id"]
                    and result.page_start in relevant_pages
                )
                for result in results
            )
            relevance += (0,) * (limit - len(relevance))
            leaks = [
                result.chunk_id
                for result in results
                if result.ticker != context["ticker"]
                or result.period_end != context["period_end"]
                or result.report_type != context["report_type"]
                or result.consolidated != context["consolidated"]
            ]
            leakage_count += len(leaks)
            evaluations.append(
                QueryEvaluation(
                    query_id=judgment["query_id"],
                    split=split,
                    query_type=judgment.get("query_type", "simulation_preview"),
                    relevant_count=len(relevant_pages),
                    relevance=relevance,
                )
            )
            details.append(
                {
                    "query_id": judgment["query_id"],
                    "split": split,
                    "ticker": context["ticker"],
                    "query_type": judgment.get("query_type", "simulation_preview"),
                    "query": judgment["query"],
                    "retrieval_query": retrieval_query,
                    "relevant_pages": sorted(relevant_pages),
                    "first_relevant_rank": next((i + 1 for i, grade in enumerate(relevance) if grade), None),
                    "results": [
                        {
                            "rank": index,
                            "page": result.page_start,
                            "chunk_id": result.chunk_id,
                            "score": round(result.rank, 8),
                            "relevant": bool(relevance[index - 1]),
                        }
                        for index, result in enumerate(results, start=1)
                    ],
                    "filter_leaks": leaks,
                }
            )

        by_split = {
            split: summarize(row for row in evaluations if row.split == split)
            for split in ("development", "holdout")
            if any(row.split == split for row in evaluations)
        }
        report = {
            "schema": "ai-knowledge-retrieval-evaluation/v1",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "retriever": "postgresql_fts_simple_websearch_v1",
            "dataset_id": payload.get("dataset_id", "vn100-r2-simulated-benchmark-preview"),
            "dataset_path": str(dataset_path),
            "dataset_policy": {
                "simulation_preview": is_preview,
                "acceptance_eligible": payload.get("acceptance_eligible", not is_preview),
                "acceptance_promoted": payload.get("acceptance_promoted", False),
                "metrics_must_not_drive_model_selection": is_preview,
            },
            "selected_split": selected_split,
            "limit": limit,
            "integrity": {"dataset_errors": [], "filter_leakage_count": leakage_count},
            "metrics": {
                "overall": summarize(evaluations),
                "by_split": by_split,
                "by_query_type": summarize_groups(evaluations),
            },
            "queries": details,
        }
        rendered = json.dumps(report, ensure_ascii=False, indent=2)
        if options["output"]:
            output_path: Path = options["output"].resolve()
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(rendered + "\n", encoding="utf-8")
            self.stdout.write(self.style.SUCCESS(f"Wrote {output_path}"))
        self.stdout.write(json.dumps(report["metrics"], ensure_ascii=False, indent=2))
        if leakage_count:
            raise CommandError(f"Retrieval filter leakage detected: {leakage_count}")

    @staticmethod
    def _judgment_context(payload: dict, judgment: dict) -> dict:
        if payload.get("schema") == "ai-knowledge-retrieval-benchmark-preview/v1":
            filters = judgment["filters"]
            return {
                **filters,
                "version_id": judgment["relevant_document_version_id"],
                "split": judgment["benchmark_split"],
            }
        document = payload["documents"][judgment["ticker"]]
        return {
            "tenant_key": payload["tenant_key"],
            "corpus_id": payload["corpus_id"],
            "ticker": judgment["ticker"],
            **document,
        }

    @staticmethod
    def _preview_retrieval_query(query: str, context: dict) -> str:
        """Separate natural-language wording from metadata-filtered FTS terms.

        Ticker, period and question boilerplate are already represented in the
        structured filter. Keeping them in a PostgreSQL websearch query turns
        them into unnecessary AND terms and can force an empty result set.
        """
        value = " ".join(str(query or "").strip().split())
        lowered = value.casefold()
        for canonical in ("kết quả kinh doanh", "tình hình tài chính", "dòng tiền"):
            if lowered.startswith(canonical):
                return canonical
        note = re.match(r"^thuyết minh về\s+(.+?)\s+của\s+[^ ]+\s+trong\s+", value, flags=re.I)
        if note:
            return note.group(1).strip(" .?:")
        value = re.sub(rf"\b{re.escape(context['ticker'])}\b", " ", value, flags=re.I)
        value = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", " ", value)
        value = re.sub(
            r"\b(?:năm|quý|kỳ)\s+kết\s+thúc\s+ngày\b|\btại\s+ngày\b|\bnhư\s+thế\s+nào\b|\bcó\s+nội\s+dung\s+gì\b",
            " ",
            value,
            flags=re.I,
        )
        return " ".join(value.strip(" .?:").split())

    @classmethod
    def _validate_dataset(cls, payload: dict, *, allow_simulation_preview: bool = False) -> list[str]:
        errors: list[str] = []
        schemas = {"ai-knowledge-retrieval-judgments/v1"}
        if allow_simulation_preview:
            schemas.add("ai-knowledge-retrieval-benchmark-preview/v1")
        if payload.get("schema") not in schemas:
            errors.append("unsupported schema")
            return errors
        is_preview = payload.get("schema") == "ai-knowledge-retrieval-benchmark-preview/v1"
        if is_preview and (payload.get("acceptance_eligible") is not False or payload.get("acceptance_promoted") is not False):
            errors.append("simulation preview must remain non-promotable")
        seen_ids: set[str] = set()
        for judgment in payload.get("judgments", []):
            query_id = judgment.get("query_id", "")
            if not query_id or query_id in seen_ids:
                errors.append(f"duplicate or empty query_id: {query_id!r}")
            seen_ids.add(query_id)
            try:
                context = cls._judgment_context(payload, judgment)
            except (KeyError, TypeError):
                errors.append(f"{query_id}: missing document/filter metadata")
                continue
            try:
                version = KnowledgeDocumentVersion.objects.select_related("document").get(
                    version_id=context["version_id"]
                )
            except KnowledgeDocumentVersion.DoesNotExist:
                errors.append(f"{query_id}: version not found: {context.get('version_id')}")
                continue
            if version.document.ticker != context["ticker"]:
                errors.append(f"{query_id}: version provenance does not match ticker")
            if not is_preview and version.source_file != context["source_file"]:
                errors.append(f"{query_id}: version provenance does not match source_file")
            if str(version.document.period_end) != context["period_end"]:
                errors.append(f"{query_id}: version provenance does not match period_end")
            if version.document.report_type != context["report_type"]:
                errors.append(f"{query_id}: version provenance does not match report_type")
            if version.document.consolidated != context["consolidated"]:
                errors.append(f"{query_id}: version provenance does not match consolidated")
            pages = judgment.get("relevant_pages", [])
            if not pages:
                errors.append(f"{query_id}: no relevant pages")
            existing_pages = set(
                KnowledgeChunk.objects.filter(version=version, page_start__in=pages).values_list("page_start", flat=True)
            )
            missing_pages = sorted(set(pages) - existing_pages)
            if missing_pages:
                errors.append(f"{query_id}: relevant pages absent from version: {missing_pages}")
            if context.get("split") not in {"development", "holdout"}:
                errors.append(f"{query_id}: invalid split")
        return errors
