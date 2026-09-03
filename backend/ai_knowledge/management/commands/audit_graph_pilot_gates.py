from __future__ import annotations

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from ai_knowledge.db_router import knowledge_database_alias
from ai_knowledge.models import (
    GraphCompletenessStatus,
    GraphReviewStatus,
    GraphSourceGate,
    KnowledgeGraphSourceGateDecision,
    KnowledgeRelationCandidate,
    KnowledgeRelationSetCoverage,
)


def _latest_source_gate(version_id: int, gate: str, alias: str):
    return (
        KnowledgeGraphSourceGateDecision.objects.using(alias)
        .filter(version_id=version_id, gate=gate)
        .order_by("-created_at", "-id")
        .first()
    )


class Command(BaseCommand):
    help = "Audit identity, temporal, rights, relation and completeness gates for a diversified graph pilot."

    def add_arguments(self, parser):
        parser.add_argument("--manifest", required=True, type=Path)
        parser.add_argument("--output", type=Path)
        parser.add_argument("--strict", action="store_true")

    def handle(self, *args, **options):
        path = options["manifest"].resolve()
        try:
            manifest = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise CommandError(f"invalid pilot manifest: {path}") from exc
        if manifest.get("schema") != "ai-knowledge-graph-pilot/v1":
            raise CommandError("unsupported pilot manifest schema")
        alias = knowledge_database_alias()
        corpus_id = str(manifest.get("corpus_id") or "")
        companies = []
        for company in manifest.get("companies") or []:
            ticker = str(company.get("ticker") or "").upper().strip()
            candidates = list(
                KnowledgeRelationCandidate.objects.using(alias)
                .filter(corpus_id=corpus_id, source_version__document__ticker=ticker)
                .select_related("subject", "object", "source_version")
            )
            version_ids = sorted({item.source_version_id for item in candidates})
            versions = {item.source_version_id: item.source_version for item in candidates}
            temporal = [_latest_source_gate(version_id, GraphSourceGate.TEMPORAL, alias) for version_id in version_ids]
            rights = [_latest_source_gate(version_id, GraphSourceGate.RIGHTS, alias) for version_id in version_ids]
            subject_ids = {item.subject_id for item in candidates}
            coverage = list(
                KnowledgeRelationSetCoverage.objects.using(alias)
                .filter(corpus_id=corpus_id, subject_id__in=subject_ids)
            )
            gate_status = {
                "identity": bool(candidates) and all(
                    item.subject.graph_eligible
                    and item.subject.review_status == GraphReviewStatus.ACCEPTED
                    and item.object.graph_eligible
                    and item.object.review_status == GraphReviewStatus.ACCEPTED
                    for item in candidates
                ),
                "temporal": bool(version_ids) and all(
                    item is not None and item.decision == GraphReviewStatus.ACCEPTED
                    for item in temporal
                ),
                "rights": bool(version_ids) and all(
                    item is not None and item.decision == GraphReviewStatus.ACCEPTED
                    for item in rights
                ),
                "relation": bool(candidates) and all(
                    item.review_status == GraphReviewStatus.ACCEPTED for item in candidates
                ),
                "completeness": bool(coverage) and all(
                    item.review_status == GraphReviewStatus.ACCEPTED
                    and item.completeness_status == GraphCompletenessStatus.COMPLETE
                    and item.expected_cardinality == item.extracted_cardinality
                    for item in coverage
                ),
            }
            identity_pending = sorted({
                str(entity.id)
                for item in candidates
                for entity in (item.subject, item.object)
                if not entity.graph_eligible or entity.review_status != GraphReviewStatus.ACCEPTED
            })
            temporal_pending = sorted(
                versions[version_id].version_id
                for version_id, decision in zip(version_ids, temporal, strict=True)
                if decision is None or decision.decision != GraphReviewStatus.ACCEPTED
            )
            rights_pending = sorted(
                versions[version_id].version_id
                for version_id, decision in zip(version_ids, rights, strict=True)
                if decision is None or decision.decision != GraphReviewStatus.ACCEPTED
            )
            relation_pending = sorted(
                str(item.id)
                for item in candidates
                if item.review_status != GraphReviewStatus.ACCEPTED
            )
            completeness_pending = sorted(
                str(item.id)
                for item in coverage
                if item.review_status != GraphReviewStatus.ACCEPTED
                or item.completeness_status != GraphCompletenessStatus.COMPLETE
                or item.expected_cardinality != item.extracted_cardinality
            )
            companies.append({
                "ticker": ticker,
                "diversification_bucket": company.get("diversification_bucket"),
                "candidate_count": len(candidates),
                "eligible_candidate_count": sum(item.graph_eligible for item in candidates),
                "source_version_count": len(version_ids),
                "coverage_record_count": len(coverage),
                "extraction_status": "candidates_staged" if candidates else "no_candidates_extracted",
                "gates": gate_status,
                "pending_review_targets": {
                    "identity_entity_ids": identity_pending,
                    "temporal_version_ids": temporal_pending,
                    "rights_version_ids": rights_pending,
                    "relation_candidate_ids": relation_pending,
                    "completeness_coverage_ids": completeness_pending,
                },
                "all_gates_passed": all(gate_status.values()),
            })
        payload = {
            "schema": "ai-knowledge-graph-pilot-gate-audit/v1",
            "pilot_id": manifest.get("pilot_id"),
            "corpus_id": corpus_id,
            "company_count": len(companies),
            "all_gates_passed_company_count": sum(item["all_gates_passed"] for item in companies),
            "companies_without_extracted_candidates": [
                item["ticker"] for item in companies if item["extraction_status"] == "no_candidates_extracted"
            ],
            "pending_target_counts": {
                key: sum(len(item["pending_review_targets"][key]) for item in companies)
                for key in (
                    "identity_entity_ids",
                    "temporal_version_ids",
                    "rights_version_ids",
                    "relation_candidate_ids",
                    "completeness_coverage_ids",
                )
            },
            "companies": companies,
            "chat_serving_enabled": False,
        }
        rendered = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        if options["output"]:
            output = options["output"].resolve()
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(rendered, encoding="utf-8")
            self.stdout.write(str(output))
        else:
            self.stdout.write(rendered.rstrip())
        if options["strict"] and payload["all_gates_passed_company_count"] != payload["company_count"]:
            raise CommandError("one or more pilot companies have unresolved graph data gates")
