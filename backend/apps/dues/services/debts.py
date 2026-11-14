from datetime import date
from decimal import Decimal

from apps.dues.models import DebtParty
from apps.dues.services import parties as party_services
from apps.utils.exceptions import AppError, ResourceNotFoundError


def create_debt(
    *,
    user,
    direction: str,
    amount: Decimal,
    currency: str = "AMD",
    party_id: int | None = None,
    person_name: str = "",
    due_date: date | None = None,
    note: str = "",
) -> DebtParty:
    if amount <= 0:
        raise AppError("Amount must be positive.")
    if direction not in DebtParty.Direction.values:
        raise AppError("Invalid debt direction.")
    party = None
    if party_id:
        party = party_services.get_party(user=user, party_id=party_id)
        person_name = person_name or party.name
    elif person_name.strip():
        party = party_services.ensure_party_name(user=user, name=person_name)
    return DebtParty.objects.create(
        user=user,
        party=party,
        person_name=person_name or (party.name if party else ""),
        direction=direction,
        amount=amount,
        currency=currency,
        due_date=due_date,
        note=note,
    )


def get_debt(*, user, debt_id: int) -> DebtParty:
    try:
        return DebtParty.objects.get(id=debt_id, user=user)
    except DebtParty.DoesNotExist as exc:
        raise ResourceNotFoundError(detail="Debt not found.") from exc
