import uuid

from django.conf import settings
from django.db import models

from apps.utils.models import TimeStampedModel


class DeviceSession(TimeStampedModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sessions")
    refresh_jti = models.UUIDField(default=uuid.uuid4, unique=True, db_index=True)
    access_jti = models.UUIDField(default=uuid.uuid4, unique=True, db_index=True)
    user_agent = models.CharField(max_length=255, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    # The refresh jti that was current before the last rotation: a concurrent refresh (two tabs) presenting it
    # within AUTH_REFRESH_REUSE_GRACE_SECONDS gets the current pair instead of tripping reuse detection.
    previous_refresh_jti = models.UUIDField(null=True, blank=True)
    rotated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["user", "revoked_at"]),
        ]

    @property
    def is_active(self) -> bool:
        return self.revoked_at is None


class TOTPDevice(TimeStampedModel):
    """Authenticator-app second factor (RFC 6238). Opt-in for users, required for the admin site."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="totp_device")
    secret = models.CharField(max_length=64)  # base32; like any session secret, only as safe as the database
    confirmed_at = models.DateTimeField(null=True, blank=True)  # set once the first code was verified
    last_used_step = models.BigIntegerField(default=0)  # a code (time step) is accepted once: no replay
    recovery_codes = models.JSONField(default=list, blank=True)  # salted hashes of unused one-time codes

    @property
    def is_active(self) -> bool:
        return self.confirmed_at is not None
