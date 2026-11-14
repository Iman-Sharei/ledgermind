from datetime import date
from decimal import Decimal

from apps.dues.models import Cheque
from apps.dues.services import parties as party_services
from apps.utils.exceptions import AppError, ResourceNotFoundError


def create_cheque(
    *,
    user,
    amount: Decimal,
    currency: str,
    due_date: date,
    direction: str,
    party_id: int | None = None,
    party_name: str = "",
    bank_label: str = "",
    cheque_number: str = "",
    status: str = Cheque.Status.IN_PROGRESS,
    note: str = "",
) -> Cheque:
    if amount <= 0:
        raise AppError("Amount must be positive.")
    counterparty = None
    if party_id:
        counterparty = party_services.get_party(user=user, party_id=party_id)
        party_name = party_name or counterparty.name
    elif party_name.strip():
        counterparty = party_services.ensure_party_name(user=user, name=party_name)
    return Cheque.objects.create(
        user=user,
        amount=amount,
        currency=currency,
        due_date=due_date,
        direction=direction,
        party=party_name or (counterparty.name if counterparty else ""),
        counterparty=counterparty,
        bank_label=bank_label,
        cheque_number=cheque_number,
        status=status,
        note=note,
    )


def get_cheque(*, user, cheque_id: int) -> Cheque:
    try:
        return Cheque.objects.get(id=cheque_id, user=user)
    except Cheque.DoesNotExist as exc:
        raise ResourceNotFoundError(detail="Cheque not found.") from exc


def update_cheque_status(*, user, cheque_id: int, status: str) -> Cheque:
    from apps.utils import error_codes

    cheque = get_cheque(user=user, cheque_id=cheque_id)
    allowed = set(Cheque.Status.values)
    if status not in allowed:
        raise AppError("Invalid cheque status.", code=error_codes.INVALID_CHEQUE_STATUS)
    cheque.status = status
    cheque.save(update_fields=["status", "updated_at"])
    return cheque
