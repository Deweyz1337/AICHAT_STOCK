"""Plan or guardedly apply parser-derived role-date corrections.

The normal mode is read-only and emits a frozen JSON plan.  Applying a plan is
an explicit, separately reviewed operation; it changes only pending candidate
validity bounds and appends ``KnowledgeRelationCorrection`` rows.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connections

from ai_knowledge.application.role_date_reconciliation import (
    POLICY_VERSION,
    RoleDateReconciliationError,
    apply_frozen_plan,
    build_plan,
    candidate_plan_item,
    exact_source_rows,
    safe_new_bounds,
    validate_frozen_plan,
)
from ai_knowledge.db_router import knowledge_database_alias
from ai_knowledge.models import KnowledgeDocument, KnowledgeRelationCandidate


ROLE_PREDICATES = ("HAS_BOARD_MEMBER", "HAS_EXECUTIVE")


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _parser_content(chunk) -> str:
    return f"## {chunk.section_path}\n{chunk.content}" if chunk.section_path else chunk.content


def _candidate_mapping(candidate) -> dict:
    return {
        "candidate_id": str(candidate.id),
        "tenant_key": candidate.tenant_key,
        "corpus_id": candidate.corpus_id,
        "subject_id": str(candidate.subject_id),
        "object_id": str(candidate.object_id),
        "object_canonical_name": candidate.object.canonical_name,
        "entity_type": candidate.object.entity_type,
        "predicate": candidate.predicate,
        "reporting_period_end": candidate.reporting_period_end,
        "valid_from": candidate.valid_from,
        "valid_to": candidate.valid_to,
        "review_status": candidate.review_status,
        "graph_eligible": candidate.graph_eligible,
        "extraction_method": candidate.extraction_method,
        "extraction_version": candidate.extraction_version,
        "source_version_id": candidate.source_version.version_id,
        "source_version_source_sha256": candidate.source_version.source_sha256,
        "source_version_content_sha256": candidate.source_version.content_sha256,
        "source_lifecycle": candidate.source_version.lifecycle,
        "source_is_active": candidate.source_version.is_active,
        "source_answer_acceptance": candidate.source_version.answer_acceptance,
        "source_chunk_id": candidate.source_chunk_id,
        "source_chunk_content_sha256": candidate.source_chunk.content_sha256,
        "raw_line": (candidate.attributes or {}).get("raw_line"),
    }


def _skip_reason(candidate, mapping: dict, parser_content: str) -> str:
    if mapping["review_status"] != "pending":
        return "candidate_not_pending"
    if mapping["entity_type"] != "person":
        return "object_not_person"
    if mapping["extraction_method"] != "deterministic_table":
        return "non_current_extraction_method"
    if _sha256(candidate.source_chunk.content) != candidate.source_chunk.content_sha256:
        return "source_chunk_content_hash_mismatch"
    rows = exact_source_rows(mapping, parser_content)
    if len(rows) == 0:
        return "no_unique_exact_source_row"
    if len(rows) != 1:
        return "ambiguous_exact_source_row"
    row = rows[0]
    if mapping["valid_from"] and row.valid_from and mapping["valid_from"] != row.valid_from:
        return "contradictory_valid_from"
    if mapping["valid_to"] and row.valid_to and mapping["valid_to"] != row.valid_to:
        return "contradictory_valid_to"
    if row.valid_from is None and row.valid_to is None:
        return "parser_has_no_explicit_bounds"
    if safe_new_bounds(mapping, row) is None:
        return "bounds_already_current_or_invalid"
    return "not_proposed"


class Command(BaseCommand):
    help = "Dry-run or apply audited pending-only parser-derived role-date corrections."

    def add_arguments(self, parser):
        parser.add_argument("--corpus-id", required=True)
        parser.add_argument("--tenant-key", default="public")
        parser.add_argument("--ticker")
        parser.add_argument("--candidate-id")
        parser.add_argument("--output", type=Path)
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--plan", type=Path)
        parser.add_argument("--actor-id")
        parser.add_argument("--reason")

    def handle(self, *args, **options):
        if options["apply"]:
            return self._apply(options)
        if options.get("plan"):
            raise CommandError("--plan is only valid with --apply")
        return self._dry_run(options)

    def _dry_run(self, options):
        alias = knowledge_database_alias()
        connection = connections[alias]
        connection.ensure_connection()
        with connection.cursor() as cursor:
            cursor.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")

        documents = KnowledgeDocument.objects.using(alias).filter(
            tenant_key=options["tenant_key"], corpus_id=options["corpus_id"]
        )
        if options.get("ticker"):
            documents = documents.filter(ticker=options["ticker"])
        ticker_count = documents.values("ticker").distinct().count()
        candidates = KnowledgeRelationCandidate.objects.using(alias).filter(
            tenant_key=options["tenant_key"], corpus_id=options["corpus_id"],
            predicate__in=ROLE_PREDICATES,
        ).select_related("subject", "object", "source_version", "source_chunk")
        if options.get("candidate_id"):
            candidates = candidates.filter(pk=options["candidate_id"])
        elif options.get("ticker"):
            candidates = candidates.filter(source_version__document__ticker=options["ticker"])
        candidates = candidates.order_by("source_version_id", "predicate", "reporting_period_end", "id")

        items = []
        skipped = Counter()
        for candidate in candidates:
            mapping = _candidate_mapping(candidate)
            reason = _skip_reason(candidate, mapping, _parser_content(candidate.source_chunk))
            if reason != "not_proposed":
                skipped[reason] += 1
                continue
            item = candidate_plan_item(mapping, source_content=_parser_content(candidate.source_chunk))
            if item is None:
                skipped["plan_item_guard"] += 1
            else:
                items.append(item)
        plan = build_plan(
            tenant_key=options["tenant_key"], corpus_id=options["corpus_id"],
            items=items, skipped_counts=skipped,
        )
        plan.update({
            "command": "reconcile_graph_role_dates",
            "scope": {
                "ticker_count": ticker_count,
                "candidate_count": sum(skipped.values()) + len(items),
                "proposed_candidate_count": len(items),
                "predicates": list(ROLE_PREDICATES),
            },
            "safety": {
                "database_writes": False,
                "source_dates_modified": False,
                "reviewed_or_rejected_candidates_modified": False,
                "entity_canonical_names_modified": False,
                "published_releases_modified": False,
            },
        })
        rendered = json.dumps(plan, ensure_ascii=False, indent=2, sort_keys=True, default=str) + "\n"
        if options.get("output"):
            output = options["output"]
            if output.exists():
                raise CommandError(f"refusing to overwrite existing plan: {output}")
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(rendered, encoding="utf-8", newline="\n")
        self._write_utf8(rendered)

    def _apply(self, options):
        if not options.get("plan"):
            raise CommandError("--apply requires --plan pointing to the reviewed frozen plan")
        if not options.get("actor_id") or not options.get("reason"):
            raise CommandError("--apply requires --actor-id and --reason")
        try:
            plan = json.loads(options["plan"].read_text(encoding="utf-8"))
            validate_frozen_plan(plan)
            if plan.get("tenant_key") != options["tenant_key"] or plan.get("corpus_id") != options["corpus_id"]:
                raise RoleDateReconciliationError("plan tenant/corpus does not match command scope")
            appended = apply_frozen_plan(
                plan=plan,
                alias=knowledge_database_alias(),
                actor_id=options["actor_id"],
                reason=options["reason"],
            )
        except (OSError, ValueError, RoleDateReconciliationError) as exc:
            raise CommandError(str(exc)) from exc
        self._write_utf8(json.dumps({
            "plan_id": plan["plan_id"],
            "appended_corrections": appended,
            "chat_serving_enabled": False,
        }, ensure_ascii=False, indent=2, sort_keys=True))

    def _write_utf8(self, value: str) -> None:
        stream = getattr(self.stdout, "_out", self.stdout)
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
        self.stdout.write(value, ending="")
