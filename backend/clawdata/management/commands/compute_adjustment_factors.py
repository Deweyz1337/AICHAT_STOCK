from __future__ import annotations

from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError

from clawdata.ssi_backfill.adjustments import cash_dividend_yield, compute_group_adjustment


class Command(BaseCommand):
    help = "Compute a dry-run grouped corporate-action adjustment factor."

    def add_arguments(self, parser):
        parser.add_argument("--prev-adjusted-close-vnd", default="23300")
        parser.add_argument("--cash-amount-vnd", default="1000")
        parser.add_argument("--stock-ratio", default="0.2")
        parser.add_argument("--rights-ratio", default="0.1")
        parser.add_argument("--rights-issue-price-vnd", default="15000")
        parser.add_argument("--future-cumulative-factor", default="1")
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--write-db", action="store_true")
        parser.add_argument("--symbols")
        parser.add_argument("--formula-version", default="ssi_inferred_v1")

    def handle(self, *args, **options):
        if options["write_db"]:
            raise CommandError("DB writes are gated for the first implementation pass. Use --dry-run.")
        if not options["dry_run"]:
            raise CommandError("Use --dry-run for this first implementation pass.")

        result = compute_group_adjustment(
            prev_adjusted_close_vnd=Decimal(options["prev_adjusted_close_vnd"]),
            cash_amount_vnd=Decimal(options["cash_amount_vnd"]),
            stock_ratio=Decimal(options["stock_ratio"]),
            rights_ratio=Decimal(options["rights_ratio"]),
            rights_issue_price_vnd=Decimal(options["rights_issue_price_vnd"]),
            future_cumulative_factor=Decimal(options["future_cumulative_factor"]),
        )
        yield_value = cash_dividend_yield(result.cash_amount_vnd, result.prev_unadjusted_close_vnd)
        self.stdout.write("Grouped adjustment dry-run")
        self.stdout.write(f"formula_version: {options['formula_version']}")
        self.stdout.write(f"prev_adjusted_reference_vnd: {result.prev_adjusted_reference_vnd}")
        self.stdout.write(f"prev_unadjusted_close_vnd: {result.prev_unadjusted_close_vnd}")
        self.stdout.write(f"single_event_factor: {result.single_event_factor}")
        self.stdout.write(f"cumulative_factor_after_event: {result.cumulative_factor_after_event}")
        self.stdout.write(f"cash_dividend_yield: {yield_value}")
