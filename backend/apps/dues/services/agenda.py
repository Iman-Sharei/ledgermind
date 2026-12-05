"""
Day agenda + month calendar — the home date strip and the سررسید hub (Poolaki: ← day →, calendar marks).

A day = its transactions (optionally of one account), its notes (written or reminding that day), and the
reminders, cheques and open installment steps due that day. The calendar marks every day of a month that
has any of those, with counts, so the client can dot the days without loading them.
"""

from __future__ import annotations

from calendar import monthrange
from collections import defaultdict
from datetime import date, datetime, time, timedelta

from django.db.models import Count, F, Q
from django.utils import timezone

from apps.dues.models import Cheque, InstallmentPlan, Note, Reminder
from apps.dues.services.installments import due_date_for_step
from apps.ledger.models import AccountBook, Transaction
from apps.ledger.services.queries import filter_transactions
from apps.utils import error_codes
from apps.utils.exceptions import ResourceNotFoundError

MARK_KEYS = ("transactions", "notes", "reminders", "cheques", "installments")


def _local_bounds(first: date, last: date) -> tuple[datetime, datetime]:
    """Aware [start of `first`, start of the day after `last`) in the local zone."""
    start = timezone.make_aware(datetime.combine(first, time.min))
    return start, timezone.make_aware(datetime.combine(last + timedelta(days=1), time.min))


def installment_steps(*, user, start: date, end: date) -> list[dict]:
    """Open (unpaid) installment steps due within [start, end], earliest first."""
    out = []
    for plan in InstallmentPlan.objects.filter(user=user, paid_count__lt=F("count")):
        for step in range(plan.paid_count + 1, plan.count + 1):
            due = due_date_for_step(plan, step)
            if due > end:
                break
            if due >= start:
                out.append(
                    {
                        "plan_id": plan.id,
                        "title": plan.title,
                        "step": step,
                        "count": plan.count,
                        "amount": str(plan.installment_amount),
                        "currency": plan.currency,
                        "direction": plan.direction,
                        "due_date": due.isoformat(),
                    }
                )
    out.sort(key=lambda i: (i["due_date"], i["plan_id"], i["step"]))
    return out


def day_agenda(*, user, day: date, account_id: int | None = None) -> dict:
    if account_id is not None and not AccountBook.objects.filter(id=account_id, user=user).exists():
        raise ResourceNotFoundError(detail="Account not found.", code=error_codes.ACCOUNT_NOT_FOUND)
    start, end = _local_bounds(day, day)
    return {
        "date": day,
        "account_id": account_id,
        "transactions": filter_transactions(user=user, filters={"occurred_on": day, "account_id": account_id}).order_by("-id"),
        "notes": Note.objects.filter(user=user).filter(Q(occurred_on=day) | Q(reminder_on=day)).order_by("-id"),
        "reminders": Reminder.objects.filter(user=user, due_at__gte=start, due_at__lt=end).order_by("due_at", "id"),
        "cheques": Cheque.objects.filter(user=user, due_date=day).order_by("id"),
        "installments": installment_steps(user=user, start=day, end=day),
    }


def month_calendar(*, user, year: int, month: int) -> dict:
    first, last = date(year, month, 1), date(year, month, monthrange(year, month)[1])
    marks: dict[date, dict] = defaultdict(lambda: dict.fromkeys(MARK_KEYS, 0))
    rows = Transaction.objects.filter(user=user, occurred_on__gte=first, occurred_on__lte=last).values("occurred_on").annotate(n=Count("id"))
    for row in rows:
        marks[row["occurred_on"]]["transactions"] = row["n"]
    notes = Note.objects.filter(user=user).filter(Q(occurred_on__range=(first, last)) | Q(reminder_on__range=(first, last)))
    for written, remind in notes.values_list("occurred_on", "reminder_on"):
        for d in {written, remind} - {None}:  # a note written and reminding the same day counts once
            if first <= d <= last:
                marks[d]["notes"] += 1
    start, end = _local_bounds(first, last)
    for due_at in Reminder.objects.filter(user=user, due_at__gte=start, due_at__lt=end).values_list("due_at", flat=True):
        marks[timezone.localtime(due_at).date()]["reminders"] += 1
    for row in Cheque.objects.filter(user=user, due_date__range=(first, last)).values("due_date").annotate(n=Count("id")):
        marks[row["due_date"]]["cheques"] = row["n"]
    for step in installment_steps(user=user, start=first, end=last):
        marks[date.fromisoformat(step["due_date"])]["installments"] += 1
    return {"year": year, "month": month, "days": [{"date": d, **counts} for d, counts in sorted(marks.items())]}
