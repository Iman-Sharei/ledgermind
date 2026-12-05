from datetime import date

from actlog import log_event
from django.db import transaction
from django.db.models import Q

from apps.dues.models import Note
from apps.utils import audit_constants, error_codes
from apps.utils.exceptions import AppError, ResourceNotFoundError


def list_notes(*, user, q: str | None = None):
    qs = Note.objects.filter(user=user)
    if q:  # global search covers notes too (Poolaki «جستجو در تراکنش‌ها و یادداشت‌ها»)
        qs = qs.filter(Q(title__icontains=q) | Q(body__icontains=q))
    return qs.order_by("-occurred_on", "-created_at")


def _clean_title(title: str) -> str:
    title = (title or "").strip()
    if not title:
        raise AppError("Note title is required.", code=error_codes.NOTE_TITLE_REQUIRED)
    return title[:200]


def create_note(*, user, title: str, occurred_on: date, body: str = "", reminder_on: date | None = None) -> Note:
    note = Note.objects.create(
        user=user,
        title=_clean_title(title),
        body=body or "",
        occurred_on=occurred_on,
        reminder_on=reminder_on,
    )
    log_event(audit_constants.DUES_NOTE_CREATED, user=user, metadata={"note_id": note.id})
    return note


def get_note(*, user, note_id: int) -> Note:
    note = Note.objects.filter(id=note_id, user=user).first()
    if note is None:
        raise ResourceNotFoundError(detail="Note not found.", code=error_codes.NOTE_NOT_FOUND)
    return note


@transaction.atomic
def update_note(*, user, note_id: int, **fields) -> Note:
    note = get_note(user=user, note_id=note_id)
    changed = []
    if fields.get("title") is not None:
        note.title = _clean_title(fields["title"])
        changed.append("title")
    for key in ("body", "occurred_on"):
        if fields.get(key) is not None:
            setattr(note, key, fields[key])
            changed.append(key)
    if "reminder_on" in fields:  # explicit null clears the reminder
        note.reminder_on = fields["reminder_on"]
        changed.append("reminder_on")
    if changed:
        note.save(update_fields=[*changed, "updated_at"])
        log_event(audit_constants.DUES_NOTE_UPDATED, user=user, metadata={"note_id": note.id, "fields": changed})
    return note


def delete_note(*, user, note_id: int) -> None:
    note = get_note(user=user, note_id=note_id)
    nid = note.id
    note.delete()
    log_event(audit_constants.DUES_NOTE_DELETED, user=user, metadata={"note_id": nid})
