from celery import shared_task

from apps.utils.tasks_runtime import RETRY_IO, single_instance


@shared_task
@single_instance(ttl=3 * 60 * 60)
def purge_expired_data() -> dict:
    from apps.utils.services.retention import purge_expired_data as purge

    return purge()


@shared_task(**RETRY_IO)
@single_instance(ttl=3 * 60 * 60)
def db_backup() -> dict | None:
    """Daily encrypted pg_dump to the backups storage (DB_BACKUP_ENABLED); retention is applied after it."""
    from django.conf import settings

    from apps.utils.services.db_backup import create_db_backup

    return create_db_backup() if settings.DB_BACKUP_ENABLED else None
