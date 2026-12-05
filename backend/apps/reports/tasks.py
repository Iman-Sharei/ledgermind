from celery import shared_task
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage

from apps.reports.services.exports import export_statement


@shared_task
def export_month_excel(user_id: int, year: int, month: int, currency: str | None = None, account_id: int | None = None) -> str:
    user = get_user_model().objects.get(id=user_id)
    data, _content_type, _name = export_statement(user=user, year=year, month=month, fmt="xlsx", currency=currency, account_id=account_id)
    path = f"exports/user-{user_id}-{year}-{month:02d}.xlsx"
    if default_storage.exists(path):
        default_storage.delete(path)
    return default_storage.save(path, ContentFile(data))
