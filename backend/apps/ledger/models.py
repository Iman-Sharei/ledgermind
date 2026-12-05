from decimal import Decimal

from django.conf import settings
from django.db import models

from apps.utils.models import TimeStampedModel


class Currency(models.TextChoices):
    AMD = "AMD", "AMD"
    EUR = "EUR", "EUR"
    USD = "USD", "USD"
    GBP = "GBP", "GBP"
    RUB = "RUB", "RUB"


class AccountKind(models.TextChoices):
    BANK_CARD = "bank_card", "Bank card"
    OTHER = "other", "Other source"


class CategoryKind(models.TextChoices):
    EXPENSE = "expense", "Expense"
    INCOME = "income", "Income"


class TransactionType(models.TextChoices):
    EXPENSE = "expense", "Expense"
    INCOME = "income", "Income"
    TRANSFER = "transfer", "Transfer"
    INITIAL = "initial", "Initial balance"
    # Poolaki «جابجایی طرف‌حساب»: mutates AccountBook.balance but excluded from income/expense reports
    PARTY_TRANSFER = "party_transfer", "Party transfer"


class AccountBook(TimeStampedModel):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="accounts")
    kind = models.CharField(max_length=16, choices=AccountKind.choices, default=AccountKind.OTHER)
    name = models.CharField(max_length=120)
    currency = models.CharField(max_length=3, choices=Currency.choices, default=Currency.AMD)
    balance = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))
    card_number_last4 = models.CharField(max_length=4, blank=True)
    bank_label = models.CharField(max_length=80, blank=True)
    color = models.CharField(max_length=16, blank=True)
    icon = models.CharField(max_length=64, blank=True)
    track_balance = models.BooleanField(default=True)
    is_archived = models.BooleanField(default=False)

    class Meta:
        indexes = [
            models.Index(fields=["user", "is_archived"]),
            models.Index(fields=["user", "currency"]),
        ]
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} ({self.currency})"


class Category(TimeStampedModel):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="categories")
    kind = models.CharField(max_length=16, choices=CategoryKind.choices)
    name = models.CharField(max_length=120)
    icon = models.CharField(max_length=64, blank=True)
    color = models.CharField(max_length=16, blank=True)
    parent = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="children",
    )
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name_plural = "categories"
        indexes = [
            models.Index(fields=["user", "kind"]),
            models.Index(fields=["user", "parent"]),
        ]
        ordering = ["sort_order", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "kind", "name", "parent"],
                name="uniq_category_per_parent",
            )
        ]

    def __str__(self):
        return self.name


class Transaction(TimeStampedModel):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="transactions")
    type = models.CharField(max_length=16, choices=TransactionType.choices)
    amount = models.DecimalField(max_digits=18, decimal_places=2)
    currency = models.CharField(max_length=3, choices=Currency.choices)
    account = models.ForeignKey(
        AccountBook,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="transactions",
    )
    from_account = models.ForeignKey(
        AccountBook,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="transfers_out",
    )
    to_account = models.ForeignKey(
        AccountBook,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="transfers_in",
    )
    category = models.ForeignKey(
        Category,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="transactions",
    )
    title = models.CharField(max_length=200, blank=True)
    note = models.TextField(blank=True)
    occurred_on = models.DateField(db_index=True)
    party = models.ForeignKey(
        "dues.Party",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="transactions",
    )
    # Opaque pointer to obligation/document that optionally spawned this cash txn
    # e.g. source_type="cheque"|"asset_txn"|"debt"|"installment"|"transfer_fee"
    source_type = models.CharField(max_length=32, blank=True, db_index=True)
    source_id = models.PositiveIntegerField(null=True, blank=True)
    # Cross-currency transfer: `amount` leaves in `currency`, `to_amount` arrives in to_account.currency
    to_amount = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    fx_rate = models.DecimalField(max_digits=24, decimal_places=10, null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["user", "occurred_on"]),
            models.Index(fields=["user", "type", "occurred_on"]),
            models.Index(fields=["account", "occurred_on"]),
            models.Index(fields=["category", "occurred_on"]),
            models.Index(fields=["user", "source_type", "source_id"]),
        ]
        ordering = ["-occurred_on", "-created_at"]


class FxRate(TimeStampedModel):
    """Daily exchange rate `1 base = rate quote` (provider feed or entered in admin)."""

    base = models.CharField(max_length=3, choices=Currency.choices)
    quote = models.CharField(max_length=3, choices=Currency.choices)
    rate = models.DecimalField(max_digits=24, decimal_places=10)
    as_of = models.DateField(db_index=True)
    source = models.CharField(max_length=32, default="manual")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["base", "quote", "as_of"], name="uniq_fx_rate_per_day")]
        ordering = ["-as_of", "base", "quote"]

    def __str__(self):
        return f"1 {self.base} = {self.rate} {self.quote} ({self.as_of})"
