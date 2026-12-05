from django.conf import settings
from django.db import models

from apps.utils.models import TimeStampedModel


class Subscription(TimeStampedModel):
    """LedgerMind Plus. Written only by verified payment-provider webhooks (never by the client)."""

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        TRIALING = "trialing", "Trialing"
        PAST_DUE = "past_due", "Past due"
        CANCELED = "canceled", "Canceled"
        EXPIRED = "expired", "Expired"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="subscription")
    plan = models.CharField(max_length=32, default="plus")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)
    current_period_end = models.DateTimeField(null=True, blank=True)
    # The user asked to stop renewing: Plus stays until current_period_end, then the provider ends it.
    cancel_at_period_end = models.BooleanField(default=False)
    provider = models.CharField(max_length=16, blank=True)
    external_id = models.CharField(max_length=128, blank=True, db_index=True)  # provider's subscription id


class BillingEvent(TimeStampedModel):
    """Every processed webhook event id, so a provider retry is applied once (idempotency)."""

    provider = models.CharField(max_length=16)
    event_id = models.CharField(max_length=128)
    type = models.CharField(max_length=64)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["provider", "event_id"], name="uniq_billing_event")]
