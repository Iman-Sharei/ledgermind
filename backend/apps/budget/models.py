from django.conf import settings
from django.db import models

from apps.ledger.models import AccountBook, Category
from apps.utils.models import TimeStampedModel


class BudgetLimit(TimeStampedModel):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="budgets")
    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name="budgets")
    # null = all accounts (Poolaki «همه حساب‌کتاب‌ها»)
    account = models.ForeignKey(
        AccountBook,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="budgets",
    )
    year = models.PositiveIntegerField()
    month = models.PositiveSmallIntegerField()
    limit_amount = models.DecimalField(max_digits=18, decimal_places=2)
    currency = models.CharField(max_length=3, default="AMD")

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "category", "account", "year", "month"],
                name="uniq_budget_month_category_account",
            )
        ]
        indexes = [models.Index(fields=["user", "year", "month"])]
