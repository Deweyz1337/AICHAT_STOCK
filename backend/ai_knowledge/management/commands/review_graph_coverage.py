from __future__ import annotations

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from ai_knowledge.application.graph_gate_review import CoverageReviewService, GraphGateReviewError
from ai_knowledge.db_router import knowledge_database_alias
from ai_knowledge.models import GraphReviewStatus


class Command(BaseCommand):
    help = "Append an audited relation-set completeness decision; this never publishes a graph release."

    def add_arguments(self, parser):
        parser.add_argument("coverage_id")
        parser.add_argument("decision", choices=(GraphReviewStatus.ACCEPTED, GraphReviewStatus.REJECTED))
        parser.add_argument("--reviewer", required=True)
        parser.add_argument("--reason-code", required=True)
        parser.add_argument("--reason", required=True)
        parser.add_argument("--artifact", required=True, type=Path)

    def handle(self, *args, **options):
        alias = knowledge_database_alias()
        try:
            review = CoverageReviewService().decide(
                coverage_id=options["coverage_id"],
                decision=options["decision"],
                reviewer_id=options["reviewer"],
                reason_code=options["reason_code"],
                reason=options["reason"],
                artifact_path=options["artifact"],
                database_alias=alias,
            )
        except GraphGateReviewError as exc:
            raise CommandError(f"{exc.code}: {exc}") from exc
        self.stdout.write(json.dumps({
            "review_id": str(review.id),
            "coverage_id": str(review.coverage_id),
            "decision": review.decision,
            "expected_cardinality": review.expected_cardinality,
            "chat_serving_enabled": False,
        }, sort_keys=True))
