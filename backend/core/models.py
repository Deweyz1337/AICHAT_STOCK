from django.db import models


class ExchangeRate(models.Model):
    """
    Stores exchange rates from VND to other currencies.
    Updated daily via management command.
    """
    currency = models.CharField(
        max_length=3,
        primary_key=True,
        help_text="Currency code (e.g., RMB, TWD, USD)"
    )
    rate = models.DecimalField(
        max_digits=20,
        decimal_places=10,
        help_text="Conversion rate: 1 VND = ? target currency"
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Exchange Rate"
        verbose_name_plural = "Exchange Rates"

    def __str__(self):
        return f"VND → {self.currency}: {self.rate}"
