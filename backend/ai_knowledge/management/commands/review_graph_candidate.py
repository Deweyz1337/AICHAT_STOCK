from __future__ import annotations

import json

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from ai_knowledge.application.graph_staging import graph_candidate_eligibility
from ai_knowledge.db_router import knowledge_database_alias
from ai_knowledge.models import (
    GraphReviewStatus,
    KnowledgeRelationCandidate,
    KnowledgeRelationReviewDecision,
)


class Command(BaseCommand):
    help = "Append a review decision for an offline R3 candidate; this never publishes a graph release."

    def add_arguments(self, parser):
        parser.add_argument("candidate_id")
        parser.add_argument("decision", choices=(GraphReviewStatus.ACCEPTED, GraphReviewStatus.REJECTED))
        parser.add_argument("--reviewer", required=True)
        parser.add_argument("--reason-code", required=True)
        parser.add_argument("--reason", required=True)
        parser.add_argument("--artifact-path", default="")
        parser.add_argument("--artifact-sha256", default="")

    def handle(self, *args, **options):
        alias = knowledge_database_alias()
        try:
            candidate = (
                KnowledgeRelationCandidate.objects.using(alias)
                .select_related("subject", "object", "source_version")
                .get(pk=options["candidate_id"])
            )
        except (KnowledgeRelationCandidate.DoesNotExist, ValueError) as exc:
            raise CommandError("Unknown graph candidate") from exc
        decision = options["decision"]
        with transaction.atomic(using=alias):
            eligible, ineligibility_code = graph_candidate_eligibility(
                subject_review_status=candidate.subject.review_status,
                object_review_status=candidate.object.review_status,
                source_lifecycle=candidate.source_version.lifecycle,
                source_answer_acceptance=candidate.source_version.answer_acceptance,
                source_active=candidate.source_version.is_active,
                known_as_of=candidate.known_as_of,
                access_policy_key=candidate.access_policy_key,
            )
            if decision == GraphReviewStatus.REJECTED:
                eligible = False
                ineligibility_code = "review_rejected"
            candidate.review_status = decision
            candidate.graph_eligible = eligible and decision == GraphReviewStatus.ACCEPTED
            candidate.ineligibility_code = "" if candidate.graph_eligible else ineligibility_code
            candidate.save(
                using=alias,
                update_fields=["review_status", "graph_eligible", "ineligibility_code"],
            )
            review = KnowledgeRelationReviewDecision.objects.using(alias).create(
                candidate=candidate,
                decision=decision,
                reviewer_id=options["reviewer"],
                reason_code=options["reason_code"],
                reason=options["reason"],
                artifact_path=options["artifact_path"],
                artifact_sha256=options["artifact_sha256"],
                metadata={
                    "candidate_graph_eligible_after_decision": candidate.graph_eligible,
                    "ineligibility_code": candidate.ineligibility_code,
                },
            )
        self.stdout.write(
            json.dumps(
                {
                    "candidate_id": str(candidate.id),
                    "review_id": str(review.id),
                    "decision": decision,
                    "graph_eligible": candidate.graph_eligible,
                    "ineligibility_code": candidate.ineligibility_code,
                    "graph_published": False,
                    "chat_serving_enabled": False,
                },
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
        )
