from django.conf import settings
from django.db import models

from apps.utils.models import TimeStampedModel


class UserSettings(TimeStampedModel):
    class Theme(models.TextChoices):
        LIGHT = "light", "Light"
        DARK = "dark", "Dark"
        SYSTEM = "system", "System"

    class InsightAlerts(models.TextChoices):
        OFF = "off", "Off"
        HIGH = "high", "High priority only"
        MEDIUM = "medium", "High and medium priority"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="app_settings")
    theme = models.CharField(max_length=16, choices=Theme.choices, default=Theme.LIGHT)
    lock_enabled = models.BooleanField(default=False)
    pin_hash = models.CharField(max_length=128, blank=True)
    # Reminder prefs (Poolaki settings → یادآور)
    remind_daily_transactions = models.BooleanField(default=False)
    remind_notes = models.BooleanField(default=True)
    remind_installments = models.BooleanField(default=True)
    remind_cheques = models.BooleanField(default=True)
    # Delivery + data safety (channels / storage are configured by the operator via env)
    notify_email = models.BooleanField(default=True)
    cloud_backup_enabled = models.BooleanField(default=False)
    # Proactive agent: which background insights become a reminder (in-app + configured channels)
    insight_alerts = models.CharField(max_length=8, choices=InsightAlerts.choices, default=InsightAlerts.HIGH)


class WebAuthnCredential(TimeStampedModel):
    """A platform authenticator (Touch ID, Face ID, Windows Hello, Android) that can open the app lock."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="webauthn_credentials")
    credential_id = models.CharField(max_length=1400, unique=True)  # base64url, as the browser reports it
    public_key = models.BinaryField()  # DER SubjectPublicKeyInfo
    alg = models.IntegerField()  # COSE algorithm: -7 ES256, -8 EdDSA, -257 RS256
    sign_count = models.PositiveBigIntegerField(default=0)
    name = models.CharField(max_length=80, blank=True)
    transports = models.JSONField(default=list, blank=True)
    last_used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class PushSubscription(TimeStampedModel):
    """One browser / device that accepts Web Push for a user (the PushSubscription the browser gave us)."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="push_subscriptions")
    endpoint = models.CharField(max_length=1024, unique=True)  # one device belongs to one user at a time
    p256dh = models.CharField(max_length=128)  # base64url P-256 public key of the browser
    auth = models.CharField(max_length=64)  # base64url 16-byte auth secret
    user_agent = models.CharField(max_length=200, blank=True)
    failures = models.PositiveSmallIntegerField(default=0)  # consecutive delivery failures
    last_success_at = models.DateTimeField(null=True, blank=True)
