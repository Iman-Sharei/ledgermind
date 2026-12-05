from __future__ import annotations

from datetime import datetime, time, timedelta

from actlog import log_event
from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.dues.models import Cheque, InstallmentPlan, Note, Reminder
from apps.utils import audit_constants, error_codes
from apps.utils.exceptions import AppError, ResourceNotFoundError


def list_reminders(*, user, is_done: bool | None = None):
    qs = Reminder.objects.filter(user=user).order_by("due_at", "id")
    if is_done is not None:
        qs = qs.filter(is_done=is_done)
    return qs


def _clean_title(title: str) -> str:
    title = (title or "").strip()
    if not title:
        raise AppError("Reminder title is required.", code=error_codes.REMINDER_TITLE_REQUIRED)
    return title[:200]


def create_reminder(
    *,
    user,
    title: str,
    due_at: datetime,
    note: str = "",
    is_done: bool = False,
    source_type: str = "",
    source_id: int | None = None,
    dedupe_key: str = "",
) -> Reminder:
    reminder = Reminder.objects.create(
        user=user,
        title=_clean_title(title),
        due_at=due_at,
        note=note or "",
        is_done=is_done,
        source_type=source_type,
        source_id=source_id,
        dedupe_key=dedupe_key,
    )
    log_event(
        audit_constants.DUES_REMINDER_CREATED,
        user=user,
        metadata={"reminder_id": reminder.id, "source_type": source_type or None},
    )
    return reminder


def get_reminder(*, user, reminder_id: int) -> Reminder:
    reminder = Reminder.objects.filter(id=reminder_id, user=user).first()
    if reminder is None:
        raise ResourceNotFoundError(detail="Reminder not found.", code=error_codes.REMINDER_NOT_FOUND)
    return reminder


def update_reminder(*, user, reminder_id: int, **fields) -> Reminder:
    reminder = get_reminder(user=user, reminder_id=reminder_id)
    changed = []
    if fields.get("title") is not None:
        reminder.title = _clean_title(fields["title"])
        changed.append("title")
    for key in ("due_at", "note", "is_done"):
        if fields.get(key) is not None:
            setattr(reminder, key, fields[key])
            changed.append(key)
    if changed:
        reminder.save(update_fields=[*changed, "updated_at"])
        log_event(
            audit_constants.DUES_REMINDER_UPDATED,
            user=user,
            metadata={"reminder_id": reminder.id, "fields": changed},
        )
    return reminder


def mark_reminder_done(*, user, reminder_id: int, is_done: bool = True) -> Reminder:
    return update_reminder(user=user, reminder_id=reminder_id, is_done=is_done)


def delete_reminder(*, user, reminder_id: int) -> None:
    reminder = get_reminder(user=user, reminder_id=reminder_id)
    rid = reminder.id
    reminder.delete()
    log_event(audit_constants.DUES_REMINDER_DELETED, user=user, metadata={"reminder_id": rid})


# ---------------------------------------------------------------------------
# Generator: turn UserSettings.remind_* toggles into concrete reminders.
# ---------------------------------------------------------------------------


def _morning(d) -> datetime:
    return timezone.make_aware(datetime.combine(d, time(9, 0)))


def ensure_reminder(*, user, dedupe_key: str, **kwargs) -> bool:
    """Create once per dedupe_key; returns True when a row was created."""
    if Reminder.objects.filter(user=user, dedupe_key=dedupe_key).exists():
        return False
    try:
        with transaction.atomic():
            Reminder.objects.create(user=user, dedupe_key=dedupe_key, **kwargs)
    except IntegrityError:  # concurrent generator run
        return False
    return True


def generate_due_reminders(*, user, today=None, lead_days: int | None = None) -> int:
    """
    Idempotent sweep: upcoming installments, open cheques, note reminders and (optionally) a
    daily "log today's spending" nudge. Respects each UserSettings toggle.
    """
    from apps.dues.services.cheques import OPEN_STATUSES
    from apps.dues.services.installments import next_due_date, remaining_count
    from apps.ledger.models import Transaction
    from apps.settings_app.models import UserSettings

    today = today or timezone.localdate()
    lead_days = settings.DUES_REMINDER_LEAD_DAYS if lead_days is None else lead_days
    horizon = today + timedelta(days=lead_days)
    prefs, _ = UserSettings.objects.get_or_create(user=user)
    created = 0

    if prefs.remind_installments:
        for plan in InstallmentPlan.objects.filter(user=user, reminder_enabled=True):
            due = next_due_date(plan)
            if due is None or due > horizon or remaining_count(plan) == 0:
                continue
            step = plan.paid_count + 1
            created += ensure_reminder(
                user=user,
                dedupe_key=f"installment:{plan.id}:step:{step}",
                title=f"Installment due: {plan.title} ({step}/{plan.count})"[:200],
                due_at=_morning(due),
                note=f"{plan.installment_amount} {plan.currency}",
                source_type="installment",
                source_id=plan.id,
            )

    if prefs.remind_cheques:
        for cheque in Cheque.objects.filter(user=user, status__in=OPEN_STATUSES, due_date__lte=horizon):
            created += ensure_reminder(
                user=user,
                dedupe_key=f"cheque:{cheque.id}:{cheque.due_date.isoformat()}",
                title=f"Cheque due: {cheque.party or cheque.cheque_number or cheque.id}"[:200],
                due_at=_morning(max(cheque.due_date, today)),
                note=f"{cheque.direction} · {cheque.amount} {cheque.currency}",
                source_type="cheque",
                source_id=cheque.id,
            )

    if prefs.remind_notes:
        for note in Note.objects.filter(user=user, reminder_on__isnull=False, reminder_on__gte=today, reminder_on__lte=horizon):
            created += ensure_reminder(
                user=user,
                dedupe_key=f"note:{note.id}:{note.reminder_on.isoformat()}",
                title=note.title[:200],
                due_at=_morning(note.reminder_on),
                note=note.body[:500],
                source_type="note",
                source_id=note.id,
            )

    if prefs.remind_daily_transactions and not Transaction.objects.filter(user=user, occurred_on=today).exists():
        created += ensure_reminder(
            user=user,
            dedupe_key=f"daily:{today.isoformat()}",
            title="Log today's transactions",
            due_at=timezone.make_aware(datetime.combine(today, time(20, 0))),
            source_type="daily",
        )

    if created:
        log_event(audit_constants.DUES_REMINDERS_GENERATED, user=user, metadata={"created": created})
    return created
