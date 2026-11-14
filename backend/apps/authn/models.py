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

    class Meta:
        indexes = [
            models.Index(fields=["user", "revoked_at"]),
        ]

    @property
    def is_active(self) -> bool:
        return self.revoked_at is None
