from __future__ import annotations

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError

from ai_knowledge.application.review import KnowledgeReviewService, ReviewError
from ai_knowledge.models import KnowledgeDocumentVersion, KnowledgeReviewDecision


class Command(BaseCommand):
    help = "Record an audited retrieval or answer decision for one staged knowledge version."

    def add_arguments(self, parser):
        parser.add_argument("--version-id", required=True)
        parser.add_argument("--gate", required=True, choices=("retrieval", "answer"))
        parser.add_argument("--decision", required=True, choices=("accepted", "rejected"))
        parser.add_argument("--artifact", required=True, type=Path)
        parser.add_argument("--reviewer", required=True)
        parser.add_argument("--reason", required=True)

    def handle(self, *args, **options):
        try:
            result = KnowledgeReviewService().decide(
                version_id=options["version_id"],
                gate=options["gate"],
                decision=options["decision"],
                reviewer_id=options["reviewer"],
                artifact_path=options["artifact"],
                reason=options["reason"],
            )
        except KnowledgeDocumentVersion.DoesNotExist as exc:
            raise CommandError(f"knowledge version not found: {options['version_id']}") from exc
        except (ReviewError, DatabaseError, OSError) as exc:
            code = getattr(exc, "code", type(exc).__name__)
            raise CommandError(f"{code}: {exc}") from exc

        payload = {
            "review_id": str(result.review.id),
            "version_id": result.version.version_id,
            "gate": result.review.gate,
            "decision": result.review.decision,
            "reviewer_id": result.review.reviewer_id,
            "artifact_sha256": result.review.artifact_sha256,
            "retrieval_acceptance": result.version.retrieval_acceptance,
            "answer_acceptance": result.version.answer_acceptance,
        }
        self.stdout.write(self.style.SUCCESS(json.dumps(payload, ensure_ascii=False)))
