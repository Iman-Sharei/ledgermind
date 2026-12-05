from rest_framework import serializers

from apps.billing.services.subscriptions import FEATURES


class SubscriptionStateSerializer(serializers.Serializer):
    billing_enabled = serializers.BooleanField(help_text="False: every feature is free")
    plan = serializers.CharField(allow_null=True)
    status = serializers.CharField(allow_null=True)
    current_period_end = serializers.DateTimeField(allow_null=True)
    cancel_at_period_end = serializers.BooleanField(help_text="Renewal is off: Plus ends at current_period_end")
    grace_until = serializers.DateTimeField(allow_null=True, help_text="Past due: Plus is kept until this moment")
    active = serializers.BooleanField(help_text="Has LedgerMind Plus (always true while billing is off)")
    checkout_available = serializers.BooleanField()
    portal_available = serializers.BooleanField(help_text="POST /api/billing/portal/ gives a link")
    cancel_available = serializers.BooleanField(help_text="POST /api/billing/cancel/ works (else: use the portal)")
    features = serializers.DictField(child=serializers.BooleanField(), help_text=f"Allowed now, for: {', '.join(FEATURES)}")


class CheckoutOutputSerializer(serializers.Serializer):
    url = serializers.URLField(help_text="The provider's hosted checkout; card data never touches LedgerMind")


class WebhookResultSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["processed", "duplicate", "ignored"])


class PortalOutputSerializer(serializers.Serializer):
    url = serializers.URLField(help_text="The provider's customer portal (card, invoices, cancel)")


class CancelInputSerializer(serializers.Serializer):
    cancel_at_period_end = serializers.BooleanField(help_text="true: stop renewing; false: keep renewing")
