from celery import shared_task
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage

from apps.reports.services.excel_export import render_statement_xlsx


@shared_task
def export_month_excel(user_id: int, year: int, month: int) -> str:
    User = get_user_model()
    user = User.objects.get(id=user_id)
    data = render_statement_xlsx(user=user, year=year, month=month)
    path = f"exports/user-{user_id}-{year}-{month:02d}.xlsx"
    if default_storage.exists(path):
        default_storage.delete(path)
    saved = default_storage.save(path, ContentFile(data))
    return saved
