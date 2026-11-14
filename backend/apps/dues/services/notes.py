from datetime import date

from apps.dues.models import Note
from apps.utils.exceptions import AppError, ResourceNotFoundError


def list_notes(*, user):
    return Note.objects.filter(user=user).order_by("-occurred_on", "-created_at")


def create_note(
    *,
    user,
    title: str,
    occurred_on: date,
    body: str = "",
    reminder_on: date | None = None,
) -> Note:
    title = (title or "").strip()
    if not title:
        raise AppError("Note title is required.")
    return Note.objects.create(
        user=user,
        title=title,
        body=body or "",
        occurred_on=occurred_on,
        reminder_on=reminder_on,
    )


def get_note(*, user, note_id: int) -> Note:
    try:
        return Note.objects.get(id=note_id, user=user)
    except Note.DoesNotExist as exc:
        raise ResourceNotFoundError(detail="Note not found.") from exc
