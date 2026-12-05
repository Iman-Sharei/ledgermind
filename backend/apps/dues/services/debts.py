"""Legacy single-debt rows (read-only API). New flows use the party ledger."""

from apps.dues.models import DebtParty
from apps.utils import error_codes
from apps.utils.exceptions import ResourceNotFoundError


def list_debts(*, user):
    return DebtParty.objects.filter(user=user).order_by("-created_at")


def get_debt(*, user, debt_id: int) -> DebtParty:
    debt = DebtParty.objects.filter(id=debt_id, user=user).first()
    if debt is None:
        raise ResourceNotFoundError(detail="Debt not found.", code=error_codes.DEBT_NOT_FOUND)
    return debt
