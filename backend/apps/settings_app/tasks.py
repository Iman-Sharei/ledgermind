import logging

from celery import shared_task
from django.contrib.auth import get_user_model

from apps.utils.tasks_runtime import single_instance

logger = logging.getLogger(__name__)


@shared_task
@single_instance(ttl=6 * 60 * 60)
def cloud_backup_all() -> int:
    """Daily: back up every user who switched cloud backups on (one failure never stops the batch)."""
    from apps.billing.services.subscriptions import feature_allowed
    from apps.settings_app.services.cloud_backup import create_cloud_backup

    done = 0
    users = get_user_model().objects.filter(is_active=True, app_settings__cloud_backup_enabled=True)
    for user in users.iterator():
        if not feature_allowed(user, "cloud_backup"):  # Plus-only once billing lists it; skipped quietly
            continue
        try:
            create_cloud_backup(user=user)
            done += 1
        except Exception:
            logger.exception("Cloud backup failed for user %s", user.id)
    return done
