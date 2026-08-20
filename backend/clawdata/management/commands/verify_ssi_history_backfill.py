from __future__ import annotations

import json

from django.core.management.base import BaseCommand

from clawdata.ssi_backfill.verification import check_ssi_endpoints, collect_db_preflight
from clawdata.ssi_backfill.utils import json_default


class Command(BaseCommand):
    help = "Run preflight checks for SSI OHLCV/corporate-action backfill."

    def add_arguments(self, parser):
        parser.add_argument("--preflight-only", action="store_true")
        parser.add_argument("--check-ssi", action="store_true")
        parser.add_argument("--symbol", default="SSI")
        parser.add_argument("--symbols")
        parser.add_argument("--formula-version", default="ssi_inferred_v1")
        parser.add_argument("--local-jsonl")

    def handle(self, *args, **options):
        payload = {
            "db": collect_db_preflight(),
            "formula_version": options["formula_version"],
        }
        if options["check_ssi"]:
            payload["ssi"] = check_ssi_endpoints(options["symbol"])

        self.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2, default=json_default))
