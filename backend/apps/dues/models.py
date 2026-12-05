from decimal import Decimal

from django.conf import settings
from django.db import models

from apps.utils.models import TimeStampedModel


class Party(TimeStampedModel):
    """
    طرف‌حساب — running counterparty ledger (Poolaki).

    balance sign (verified live 2026-11-09):
      after پرداخت from cash → balance increases, UI «طلبکار»
      balance == 0 → «بی‌حساب»
    """

    class Relation(models.TextChoices):
        SETTLED = "settled", "Settled"  # بی‌حساب
        CREDITOR = "creditor", "Creditor"  # طلبکار
        DEBTOR = "debtor", "Debtor"  # بدهکار

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="parties")
    name = models.CharField(max_length=120)
    icon = models.CharField(max_length=64, blank=True)
    note = models.TextField(blank=True)
    currency = models.CharField(max_length=3, default="AMD")
    # signed running balance in `currency`
    balance = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))

    class Meta:
        verbose_name_plural = "parties"
        indexes = [models.Index(fields=["user", "name"])]
        constraints = [
            models.UniqueConstraint(fields=["user", "name"], name="uniq_party_name_per_user"),
        ]

    def __str__(self) -> str:
        return self.name

    @property
    def relation(self) -> str:
        if self.balance == 0:
            return self.Relation.SETTLED
        if self.balance > 0:
            return self.Relation.CREDITOR
        return self.Relation.DEBTOR


class Note(TimeStampedModel):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notes")
    title = models.CharField(max_length=200)
    body = models.TextField(blank=True)
    occurred_on = models.DateField(db_index=True)
    reminder_on = models.DateField(null=True, blank=True, db_index=True)

    class Meta:
        # per-user lists sorted / ranged by date: owner (equality) first, then the date (range)
        indexes = [models.Index(fields=["user", "occurred_on"], name="dues_note_user_date_idx")]


class Cheque(TimeStampedModel):
    class Direction(models.TextChoices):
        PAYABLE = "payable", "Payable"  # پرداختی
        RECEIVABLE = "receivable", "Receivable"  # دریافتی

    class Status(models.TextChoices):
        # Poolaki live enum (verify sheet 2026-11-09)
        IN_PROGRESS = "in_progress", "In progress"  # در جریان
        AT_BANK = "at_bank", "At bank"  # خوابیده در بانک
        CLEARED = "cleared", "Cleared"  # وصول شده
        REJECTED = "rejected", "Rejected"  # مسترد شده
        BOUNCED = "bounced", "Bounced"  # برگشت خورده
        # legacy aliases kept for old rows
        PENDING = "pending", "Pending"
        PAID = "paid", "Paid"
        RETURNED = "returned", "Returned"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="cheques")
    amount = models.DecimalField(max_digits=18, decimal_places=2)
    currency = models.CharField(max_length=3, default="AMD")
    due_date = models.DateField(db_index=True)
    party = models.CharField(max_length=120, blank=True)
    counterparty = models.ForeignKey(
        Party,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="cheques",
    )
    bank_label = models.CharField(max_length=80, blank=True)
    cheque_number = models.CharField(max_length=64, blank=True)
    direction = models.CharField(max_length=16, choices=Direction.choices)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.IN_PROGRESS)
    note = models.TextField(blank=True)
    linked_transaction = models.ForeignKey(
        "ledger.Transaction",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="source_cheques",
    )

    class Meta:
        indexes = [models.Index(fields=["user", "due_date"], name="dues_cheque_user_due_idx")]


class InstallmentPlan(TimeStampedModel):
    class Direction(models.TextChoices):
        PAYABLE = "payable", "Payable"
        RECEIVABLE = "receivable", "Receivable"

    class Interval(models.TextChoices):
        WEEKLY = "weekly", "Weekly"
        MONTHLY = "monthly", "Monthly"
        YEARLY = "yearly", "Yearly"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="installments")
    title = models.CharField(max_length=200)
    installment_amount = models.DecimalField(max_digits=18, decimal_places=2)
    currency = models.CharField(max_length=3, default="AMD")
    direction = models.CharField(max_length=16, choices=Direction.choices, default=Direction.PAYABLE)
    count = models.PositiveIntegerField()
    paid_count = models.PositiveIntegerField(default=0)
    interval = models.CharField(max_length=16, choices=Interval.choices, default=Interval.MONTHLY)
    start_date = models.DateField()
    party = models.ForeignKey(
        Party,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="installments",
    )
    bank_label = models.CharField(max_length=80, blank=True)
    note = models.TextField(blank=True)
    reminder_enabled = models.BooleanField(default=False)


class DebtParty(TimeStampedModel):
    """
    Legacy single-debt row. Prefer Party.balance + party_transfer movements.
    Kept for older API clients until fully migrated.
    """

    class Direction(models.TextChoices):
        I_OWE = "i_owe", "I owe"
        THEY_OWE = "they_owe", "They owe"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        PARTIAL = "partial", "Partial"
        SETTLED = "settled", "Settled"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="debts")
    party = models.ForeignKey(
        Party,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="debts",
    )
    person_name = models.CharField(max_length=120, blank=True)
    direction = models.CharField(max_length=16, choices=Direction.choices)
    amount = models.DecimalField(max_digits=18, decimal_places=2)
    currency = models.CharField(max_length=3, default="AMD")
    due_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.OPEN)
    note = models.TextField(blank=True)
    linked_transaction = models.ForeignKey(
        "ledger.Transaction",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="source_debts",
    )


class Reminder(TimeStampedModel):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reminders")
    title = models.CharField(max_length=200)
    due_at = models.DateTimeField(db_index=True)
    is_done = models.BooleanField(default=False)
    note = models.TextField(blank=True)
    # Generated reminders point back at their document (cheque / installment / note / daily / agent)
    source_type = models.CharField(max_length=32, blank=True)
    source_id = models.PositiveBigIntegerField(null=True, blank=True)
    # Idempotency for generators, e.g. "installment:5:step:3"; blank for manual reminders
    dedupe_key = models.CharField(max_length=96, blank=True, db_index=True)
    # Delivery pipeline (email / webhook); in-app display needs neither
    notified_at = models.DateTimeField(null=True, blank=True, db_index=True)
    notify_attempts = models.PositiveSmallIntegerField(default=0)

    class Meta:
        indexes = [models.Index(fields=["user", "due_at"], name="dues_reminder_user_due_idx")]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "dedupe_key"],
                condition=~models.Q(dedupe_key=""),
                name="uniq_reminder_dedupe_key_per_user",
            )
        ]
