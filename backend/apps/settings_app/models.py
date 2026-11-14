from django.conf import settings
from django.db import models

from apps.utils.models import TimeStampedModel


class UserSettings(TimeStampedModel):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="app_settings")
    theme = models.CharField(max_length=16, default="light")  # light|dark
    lock_enabled = models.BooleanField(default=False)
    pin_hash = models.CharField(max_length=128, blank=True)
    # Reminder prefs (Poolaki settings → یادآور)
    remind_daily_transactions = models.BooleanField(default=False)
    remind_notes = models.BooleanField(default=True)
    remind_installments = models.BooleanField(default=True)
