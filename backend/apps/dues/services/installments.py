from datetime import date
from decimal import Decimal

from apps.dues.models import InstallmentPlan
from apps.dues.services import parties as party_services
from apps.utils.exceptions import AppError, ResourceNotFoundError


def create_installment(
    *,
    user,
    title: str,
    installment_amount: Decimal,
    count: int,
    start_date: date,
    currency: str = "AMD",
    direction: str = InstallmentPlan.Direction.PAYABLE,
    interval: str = InstallmentPlan.Interval.MONTHLY,
    party_id: int | None = None,
    bank_label: str = "",
    note: str = "",
    reminder_enabled: bool = False,
) -> InstallmentPlan:
    if installment_amount <= 0:
        raise AppError("Installment amount must be positive.")
    if count < 1:
        raise AppError("Count must be at least 1.")
    party = party_services.get_party(user=user, party_id=party_id) if party_id else None
    return InstallmentPlan.objects.create(
        user=user,
        title=title,
        installment_amount=installment_amount,
        currency=currency,
        direction=direction,
        count=count,
        interval=interval,
        start_date=start_date,
        party=party,
        bank_label=bank_label,
        note=note,
        reminder_enabled=reminder_enabled,
    )


def get_installment(*, user, plan_id: int) -> InstallmentPlan:
    try:
        return InstallmentPlan.objects.get(id=plan_id, user=user)
    except InstallmentPlan.DoesNotExist as exc:
        raise ResourceNotFoundError(detail="Installment plan not found.") from exc
