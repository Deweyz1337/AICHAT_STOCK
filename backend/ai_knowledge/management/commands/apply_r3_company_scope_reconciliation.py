from __future__ import annotations

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from ai_knowledge.application.company_scope_reconciliation import (
    EXECUTION_SCHEMA,
    REVIEWER_ID,
    assert_local_eval_db,
    apply_all,
    load_proposal,
    validate_all,
)
from ai_knowledge.db_router import knowledge_database_alias


class Command(BaseCommand):
    help = "Validate or atomically reconcile only source-proven pending company-scope errors; never approves graph relations."

    def add_arguments(self, parser):
        parser.add_argument("--reconciliation-file", required=True, type=Path)
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--reviewer", default=REVIEWER_ID)

    def handle(self, *args, **options):
        alias = knowledge_database_alias()
        try:
            assert_local_eval_db(alias)
            payload = load_proposal(options["reconciliation_file"].resolve())
            if options["reviewer"] != REVIEWER_ID:
                raise CommandError("reviewer must match the guarded proposal reviewer")
            if options["apply"]:
                with transaction.atomic(using=alias):
                    groups = validate_all(payload, alias, lock=True)
                    result = apply_all(payload, groups, alias, reviewer_id=options["reviewer"])
            else:
                groups = validate_all(payload, alias, lock=False)
                result = {
                    "schema": EXECUTION_SCHEMA,
                    "execution_status": "validated",
                    "reviewer_id": options["reviewer"],
                    "corpus_id": payload["corpus_id"],
                    "db_write_performed": False,
                    "auto_approvals": 0,
                    "groups": [
                        {
                            "ticker": group["plan"]["ticker"],
                            "period_end": group["plan"]["period_end"],
                            "candidate_rejections": len(group["wrong_ids"]),
                            "projected_subsidiary_count": group["projected_count"],
                            "current_coverage_count": group["old_count"],
                            "already_reconciled": group["already_reconciled"],
                        }
                        for group in groups
                    ],
                }
        except CommandError:
            raise
        except Exception as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
