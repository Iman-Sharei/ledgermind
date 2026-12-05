from celery import shared_task
from django.contrib.auth import get_user_model

from apps.dues.services.reminders import generate_due_reminders
from apps.utils.tasks_runtime import single_instance


@shared_task
def generate_due_reminders_for_user(user_id: int) -> int:
    user = get_user_model().objects.filter(id=user_id, is_active=True).first()
    return generate_due_reminders(user=user) if user else 0


@shared_task
@single_instance(ttl=3 * 60 * 60)
def generate_due_reminders_all() -> int:
    total = 0
    for user in get_user_model().objects.filter(is_active=True).iterator():
        total += generate_due_reminders(user=user)
    return total


@shared_task
@single_instance(ttl=4 * 60)  # runs every 5 minutes; never two deliveries of the same reminders at once
def deliver_due_reminders() -> dict:
    from apps.dues.services.notifications import deliver_due_reminders as deliver

    return deliver()
