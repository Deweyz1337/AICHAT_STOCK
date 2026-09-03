from __future__ import annotations

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from ai_knowledge.application.graph_gate_review import GraphGateReviewError, SourceGateReviewService
from ai_knowledge.db_router import knowledge_database_alias
from ai_knowledge.models import GraphReviewStatus, GraphSourceGate


class Command(BaseCommand):
    help = "Append an audited temporal or source-rights decision and recompute affected graph candidates."

    def add_arguments(self, parser):
        parser.add_argument("version_id")
        parser.add_argument("gate", choices=GraphSourceGate.values)
        parser.add_argument("decision", choices=(GraphReviewStatus.ACCEPTED, GraphReviewStatus.REJECTED))
        parser.add_argument("--reviewer", required=True)
        parser.add_argument("--reason-code", required=True)
        parser.add_argument("--reason", required=True)
        parser.add_argument("--artifact", required=True, type=Path)

    def handle(self, *args, **options):
        alias = knowledge_database_alias()
        try:
            review = SourceGateReviewService().decide(
                version_id=options["version_id"],
                gate=options["gate"],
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
            "version_id": review.version.version_id,
            "gate": review.gate,
            "decision": review.decision,
            "artifact_sha256": review.artifact_sha256,
            "chat_serving_enabled": False,
        }, sort_keys=True))
