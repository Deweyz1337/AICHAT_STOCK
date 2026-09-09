from __future__ import annotations

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from ai_knowledge.application.governance_scope_reconciliation import (
    EXECUTION_SCHEMA,
    EXPECTED_CORPUS_ID,
    REVIEWER_ID,
    TARGET_SETS,
    assert_local_eval_db,
    apply_groups,
    load_reconciliation_records,
    prepare_artifacts,
    validate_all,
)
from ai_knowledge.db_router import knowledge_database_alias


class Command(BaseCommand):
    help = (
        "Prepare or atomically apply trusted source-proven governance scope fixes; "
        "never deletes candidates or changes issuer/company scope."
    )

    def add_arguments(self, parser):
        parser.add_argument("--reconciliation-dir", required=True, type=Path)
        parser.add_argument("--artifact-dir", required=True, type=Path)
        parser.add_argument("--reviewer", default=REVIEWER_ID)
        parser.add_argument(
            "--target-set",
            choices=sorted(TARGET_SETS),
            default="historical",
            help="Trusted reviewed target set; historical preserves the original five-target replay.",
        )
        parser.add_argument("--prepare", action="store_true")
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        if options["prepare"] and options["apply"]:
            raise CommandError("--prepare and --apply are mutually exclusive")
        if options["apply"] and not options["artifact_dir"].is_dir():
            raise CommandError("--apply requires a prepared artifact directory")
        alias = knowledge_database_alias()
        try:
            assert_local_eval_db(alias)
            targets = TARGET_SETS[options["target_set"]]
            records = load_reconciliation_records(
                options["reconciliation_dir"].resolve(), targets=targets
            )
            live_groups = validate_all(records, alias, targets=targets)
            if options["prepare"]:
                result = prepare_artifacts(
                    records,
                    live_groups,
                    options["artifact_dir"].resolve(),
                    reviewer_id=options["reviewer"],
                )
            elif options["apply"]:
                with transaction.atomic(using=alias):
                    live_groups = validate_all(records, alias, lock=True, targets=targets)
                    result = apply_groups(
                        records,
                        live_groups,
                        options["artifact_dir"].resolve(),
                        reviewer_id=options["reviewer"],
                        alias=alias,
                    )
            else:
                result = {
                    "schema": EXECUTION_SCHEMA,
                    "execution_status": "validated",
                    "reviewer_id": options["reviewer"],
                    "corpus_id": EXPECTED_CORPUS_ID,
                    "db_write_performed": False,
                    "groups": [
                        {
                            "ticker": group["ticker"],
                            "candidate_count": len(group["candidates"]),
                            "excluded_count": len(group["excluded_ids"]),
                            "remaining_count": len(group["remaining"]),
                            "coverage_id": str(group["coverage"].id),
                            "source_gate_state": group["source_gate_state"],
                            "pending_entity_ids": group["pending_entity_ids"],
                        }
                        for group in live_groups
                    ],
                }
        except Exception as exc:
            if isinstance(exc, CommandError):
                raise
            raise CommandError(str(exc)) from exc
        self.stdout.write(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
