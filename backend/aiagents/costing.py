"""Cost helpers shared by the Trading Agents analysis runtime."""

from decimal import Decimal

from django.db import models
from django.db.models import Sum

from aiagents.llm_costing import CostCalculation, calculate_llm_cost
from aiagents.models import AnalysisRun


def refresh_run_cost(run: AnalysisRun) -> None:
    total = run.usage_rows.exclude(cost_usd__isnull=True).aggregate(total=Sum("cost_usd"))["total"]
    run.estimated_cost_usd = total or Decimal("0.000000")
    run.save(update_fields=["estimated_cost_usd", "updated_at"])


def aggregate_usage_costs(
    *,
    tenant_key: str | None = None,
    since=None,
    until=None,
) -> dict:
    """Return a privacy-safe cost roll-up from Trading Agents analysis usage."""
    from aiagents.models import AnalysisUsage

    qs = AnalysisUsage.objects.exclude(cost_usd__isnull=True)
    if tenant_key:
        qs = qs.filter(analysis_run__tenant_key=tenant_key)
    if since is not None:
        qs = qs.filter(created_at__gte=since)
    if until is not None:
        qs = qs.filter(created_at__lt=until)

    total = qs.aggregate(total=Sum("cost_usd"))["total"] or Decimal("0.000000")
    by_model = list(
        qs.values("provider", "model")
        .annotate(cost_usd=Sum("cost_usd"), calls=models.Count("id"))
        .order_by("-cost_usd")
    )
    return {
        "total_cost_usd": str(total),
        "by_model": [
            {
                "provider": row["provider"],
                "model": row["model"],
                "cost_usd": str(row["cost_usd"] or Decimal("0")),
                "calls": row["calls"],
            }
            for row in by_model
        ],
        "row_count": qs.count(),
    }
