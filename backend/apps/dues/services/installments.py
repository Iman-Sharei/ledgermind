from __future__ import annotations

import calendar
from datetime import date, timedelta
from decimal import Decimal

from actlog import log_event
from django.db import transaction

from apps.dues.models import InstallmentPlan
from apps.dues.services import parties as party_services
from apps.ledger.models import Currency, Transaction
from apps.utils import audit_constants, error_codes
from apps.utils.exceptions import AppError, ResourceNotFoundError
from apps.utils.money import positive_money

MAX_INSTALLMENT_COUNT = 600  # 50 years of monthly payments


def _not_found() -> ResourceNotFoundError:
    return ResourceNotFoundError(detail="Installment plan not found.", code=error_codes.INSTALLMENT_NOT_FOUND)


def add_months(start: date, months: int) -> date:
    """Calendar-aware month shift that clamps the day (Jan 31 + 1 → Feb 28/29)."""
    idx = start.year * 12 + (start.month - 1) + months
    year, month = divmod(idx, 12)
    month += 1
    day = min(start.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def due_date_for_step(plan: InstallmentPlan, step: int) -> date:
    """Due date of the 1-based `step` (step 1 is due on start_date)."""
    offset = step - 1
    if plan.interval == InstallmentPlan.Interval.WEEKLY:
        return plan.start_date + timedelta(weeks=offset)
    if plan.interval == InstallmentPlan.Interval.YEARLY:
        return add_months(plan.start_date, 12 * offset)
    return add_months(plan.start_date, offset)


def remaining_count(plan: InstallmentPlan) -> int:
    return max(plan.count - plan.paid_count, 0)


def next_due_date(plan: InstallmentPlan) -> date | None:
    if remaining_count(plan) == 0:
        return None
    return due_date_for_step(plan, plan.paid_count + 1)


def remaining_amount(plan: InstallmentPlan) -> Decimal:
    return (plan.installment_amount * remaining_count(plan)).quantize(Decimal("0.01"))


def monthly_equivalent(plan: InstallmentPlan) -> Decimal:
    """Normalise one installment to a monthly burden (weekly × 52/12, yearly ÷ 12)."""
    if plan.interval == InstallmentPlan.Interval.WEEKLY:
        return (plan.installment_amount * Decimal(52) / Decimal(12)).quantize(Decimal("0.01"))
    if plan.interval == InstallmentPlan.Interval.YEARLY:
        return (plan.installment_amount / Decimal(12)).quantize(Decimal("0.01"))
    return plan.installment_amount


def _validate_count(count: int, paid_count: int = 0) -> None:
    if count < 1 or count > MAX_INSTALLMENT_COUNT:
        raise AppError(
            f"Count must be between 1 and {MAX_INSTALLMENT_COUNT}.", code=error_codes.INSTALLMENT_INVALID_COUNT
        )
    if count < paid_count:
        raise AppError("Count cannot be below the number already paid.", code=error_codes.INSTALLMENT_INVALID_COUNT)


def create_installment(
    *,
    user,
    title: str,
    installment_amount,
    count: int,
    start_date: date,
    currency: str = Currency.AMD,
    direction: str = InstallmentPlan.Direction.PAYABLE,
    interval: str = InstallmentPlan.Interval.MONTHLY,
    party_id: int | None = None,
    bank_label: str = "",
    note: str = "",
    reminder_enabled: bool = False,
) -> InstallmentPlan:
    title = (title or "").strip()
    if not title:
        raise AppError("Installment title is required.", code=error_codes.VALIDATION_ERROR)
    installment_amount = positive_money(installment_amount, label="Installment amount")
    _validate_count(count)
    if direction not in InstallmentPlan.Direction.values:
        raise AppError("Invalid installment direction.", code=error_codes.INVALID_DIRECTION)
    if interval not in InstallmentPlan.Interval.values:
        raise AppError("Invalid installment interval.", code=error_codes.VALIDATION_ERROR)
    if currency not in Currency.values:
        raise AppError("Unsupported currency.", code=error_codes.VALIDATION_ERROR)
    party = party_services.get_party(user=user, party_id=party_id) if party_id else None
    plan = InstallmentPlan.objects.create(
        user=user,
        title=title[:200],
        installment_amount=installment_amount,
        currency=currency,
        direction=direction,
        count=count,
        interval=interval,
        start_date=start_date,
        party=party,
        bank_label=bank_label or "",
        note=note or "",
        reminder_enabled=reminder_enabled,
    )
    log_event(audit_constants.DUES_INSTALLMENT_CREATED, user=user, metadata={"plan_id": plan.id})
    return plan


def get_installment(*, user, plan_id: int) -> InstallmentPlan:
    plan = InstallmentPlan.objects.filter(id=plan_id, user=user).select_related("party").first()
    if plan is None:
        raise _not_found()
    return plan


def list_installments(*, user, open_only: bool = False):
    qs = InstallmentPlan.objects.filter(user=user).select_related("party").order_by("start_date", "id")
    if open_only:
        from django.db.models import F

        qs = qs.filter(paid_count__lt=F("count"))
    return qs


@transaction.atomic
def update_installment(*, user, plan_id: int, **fields) -> InstallmentPlan:
    plan = InstallmentPlan.objects.select_for_update().filter(id=plan_id, user=user).first()
    if plan is None:
        raise _not_found()
    changed = []
    if fields.get("title") is not None:
        title = fields["title"].strip()
        if not title:
            raise AppError("Installment title is required.", code=error_codes.VALIDATION_ERROR)
        plan.title = title[:200]
        changed.append("title")
    if fields.get("installment_amount") is not None:
        plan.installment_amount = positive_money(fields["installment_amount"], label="Installment amount")
        changed.append("installment_amount")
    if fields.get("count") is not None:
        _validate_count(fields["count"], plan.paid_count)
        plan.count = fields["count"]
        changed.append("count")
    if fields.get("interval") is not None:
        if fields["interval"] not in InstallmentPlan.Interval.values:
            raise AppError("Invalid installment interval.", code=error_codes.VALIDATION_ERROR)
        plan.interval = fields["interval"]
        changed.append("interval")
    for key in ("start_date", "bank_label", "note", "reminder_enabled"):
        if fields.get(key) is not None:
            setattr(plan, key, fields[key])
            changed.append(key)
    if "party_id" in fields:
        plan.party = party_services.get_party(user=user, party_id=fields["party_id"]) if fields["party_id"] else None
        changed.append("party")
    if changed:
        plan.save(update_fields=[*changed, "updated_at"])
        log_event(audit_constants.DUES_INSTALLMENT_UPDATED, user=user, metadata={"plan_id": plan.id, "fields": changed})
    return plan


@transaction.atomic
def delete_installment(*, user, plan_id: int) -> None:
    """Cash already paid stays in the ledger; its document pointer is cleared (no dangling source)."""
    plan = InstallmentPlan.objects.select_for_update().filter(id=plan_id, user=user).first()
    if plan is None:
        raise _not_found()
    Transaction.objects.filter(user=user, source_type="installment", source_id=plan.id).update(
        source_type="", source_id=None
    )
    pid = plan.id
    plan.delete()
    log_event(audit_constants.DUES_INSTALLMENT_DELETED, user=user, metadata={"plan_id": pid})
