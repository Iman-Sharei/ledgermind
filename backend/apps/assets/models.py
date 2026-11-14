from decimal import Decimal

from django.conf import settings
from django.db import models

from apps.utils.models import TimeStampedModel


class NonCashAsset(TimeStampedModel):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="non_cash_assets")
    name = models.CharField(max_length=120)
    asset_type = models.CharField(max_length=64)
    currency = models.CharField(max_length=3, default="AMD")
    current_value = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0"))
    note = models.TextField(blank=True)

    class Meta:
        indexes = [models.Index(fields=["user"])]


class AssetTransaction(TimeStampedModel):
    class Mode(models.TextChoices):
        BUY = "buy", "Buy"
        SELL = "sell", "Sell"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="asset_transactions")
    asset = models.ForeignKey(NonCashAsset, on_delete=models.CASCADE, related_name="transactions")
    mode = models.CharField(max_length=8, choices=Mode.choices)
    amount = models.DecimalField(max_digits=18, decimal_places=2)
    occurred_on = models.DateField()
    note = models.TextField(blank=True)
    # Optional cash ledger link (Poolaki: «ثبت تراکنش مرتبط با خرید/فروش»)
    linked_transaction = models.ForeignKey(
        "ledger.Transaction",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="source_asset_txns",
    )
