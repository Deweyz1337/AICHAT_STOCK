from __future__ import annotations

import json

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from ai_knowledge.db_router import knowledge_database_alias
from ai_knowledge.models import (
    GraphReviewStatus,
    KnowledgeEntity,
    KnowledgeEntityReviewDecision,
)


class Command(BaseCommand):
    help = "Append an offline R3 entity-identity decision; this never publishes a graph release."

    def add_arguments(self, parser):
        parser.add_argument("entity_id")
        parser.add_argument("decision", choices=(GraphReviewStatus.ACCEPTED, GraphReviewStatus.REJECTED))
        parser.add_argument("--reviewer", required=True)
        parser.add_argument("--reason-code", required=True)
        parser.add_argument("--reason", required=True)
        parser.add_argument("--artifact-path", default="")
        parser.add_argument("--artifact-sha256", default="")

    def handle(self, *args, **options):
        alias = knowledge_database_alias()
        try:
            entity = KnowledgeEntity.objects.using(alias).get(pk=options["entity_id"])
        except (KnowledgeEntity.DoesNotExist, ValueError) as exc:
            raise CommandError("Unknown graph entity") from exc
        decision = options["decision"]
        with transaction.atomic(using=alias):
            entity.review_status = decision
            entity.graph_eligible = decision == GraphReviewStatus.ACCEPTED
            entity.save(using=alias, update_fields=["review_status", "graph_eligible", "updated_at"])
            review = KnowledgeEntityReviewDecision.objects.using(alias).create(
                entity=entity,
                decision=decision,
                reviewer_id=options["reviewer"],
                authority_kind_snapshot=entity.authority_kind,
                authority_ref_snapshot=entity.authority_ref,
                reason_code=options["reason_code"],
                reason=options["reason"],
                artifact_path=options["artifact_path"],
                artifact_sha256=options["artifact_sha256"],
                metadata={"entity_graph_eligible_after_decision": entity.graph_eligible},
            )
        self.stdout.write(
            json.dumps(
                {
                    "entity_id": str(entity.id),
                    "review_id": str(review.id),
                    "decision": decision,
                    "graph_eligible": entity.graph_eligible,
                    "graph_published": False,
                    "chat_serving_enabled": False,
                },
                indent=2,
                sort_keys=True,
            )
        )
