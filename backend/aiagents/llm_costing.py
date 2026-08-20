"""Product-neutral LLM price lookup and cost calculation."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from django.db import models
from django.utils import timezone

from aiagents.models import LlmModelPrice

SIX_PLACES = Decimal("0.000001")
ONE_MILLION = Decimal("1000000")


@dataclass(frozen=True)
class CostCalculation:
    cost_usd: Decimal | None
    snapshot: dict


def calculate_llm_cost(
    provider: str,
    model: str,
    input_tokens: int | None,
    output_tokens: int | None,
    as_of_date=None,
    *,
    consumer: str = "shared",
) -> CostCalculation:
    consumer_name = str(consumer or "shared").strip().lower()[:40]
    if input_tokens is None or output_tokens is None:
        return CostCalculation(None, {"source": "missing_tokens", "consumer": consumer_name})

    effective_date = as_of_date or timezone.localdate()
    price = (
        LlmModelPrice.objects.filter(
            provider=provider,
            model=model,
            is_active=True,
            effective_from__lte=effective_date,
        )
        .filter(models.Q(effective_to__isnull=True) | models.Q(effective_to__gte=effective_date))
        .order_by("-effective_from", "-id")
        .first()
    )
    if price is None:
        return CostCalculation(
            None,
            {"source": "missing_price", "provider": provider, "model": model, "consumer": consumer_name},
        )

    cost = (
        Decimal(input_tokens) * price.input_usd_per_1m_tokens / ONE_MILLION
        + Decimal(output_tokens) * price.output_usd_per_1m_tokens / ONE_MILLION
    ).quantize(SIX_PLACES, rounding=ROUND_HALF_UP)
    return CostCalculation(
        cost,
        {
            "source": "ai_llm_model_prices",
            "consumer": consumer_name,
            "provider": provider,
            "model": model,
            "effective_from": str(price.effective_from),
            "effective_to": None if price.effective_to is None else str(price.effective_to),
            "currency": price.currency,
            "source_note": price.source_note,
            "input_usd_per_1m_tokens": str(price.input_usd_per_1m_tokens),
            "output_usd_per_1m_tokens": str(price.output_usd_per_1m_tokens),
        },
    )

