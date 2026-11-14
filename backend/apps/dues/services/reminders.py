from datetime import datetime

from apps.dues.models import Reminder
from apps.utils.exceptions import AppError, ResourceNotFoundError


def list_reminders(*, user):
    return Reminder.objects.filter(user=user).order_by("due_at", "id")


def create_reminder(
    *,
    user,
    title: str,
    due_at: datetime,
    note: str = "",
    is_done: bool = False,
) -> Reminder:
    title = (title or "").strip()
    if not title:
        raise AppError("Reminder title is required.")
    return Reminder.objects.create(
        user=user,
        title=title,
        due_at=due_at,
        note=note or "",
        is_done=is_done,
    )


def get_reminder(*, user, reminder_id: int) -> Reminder:
    try:
        return Reminder.objects.get(id=reminder_id, user=user)
    except Reminder.DoesNotExist as exc:
        raise ResourceNotFoundError(detail="Reminder not found.") from exc


def mark_reminder_done(*, user, reminder_id: int, is_done: bool = True) -> Reminder:
    reminder = get_reminder(user=user, reminder_id=reminder_id)
    reminder.is_done = is_done
    reminder.save(update_fields=["is_done", "updated_at"])
    return reminder
