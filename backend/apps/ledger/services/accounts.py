from decimal import Decimal

from django.db import transaction

from apps.ledger.models import AccountBook, Transaction, TransactionType
from apps.utils.exceptions import ResourceNotFoundError


@transaction.atomic
def create_account(*, user, kind: str, name: str, currency: str, initial_balance: Decimal = Decimal("0"), **extra) -> AccountBook:
    account = AccountBook.objects.create(
        user=user,
        kind=kind,
        name=name,
        currency=currency,
        balance=Decimal("0.00"),
        **extra,
    )
    if initial_balance and initial_balance != 0:
        from apps.ledger.services.transactions import post_initial_balance

        post_initial_balance(user=user, account=account, amount=initial_balance)
    return account


def get_user_account(*, user, account_id: int) -> AccountBook:
    try:
        return AccountBook.objects.get(id=account_id, user=user, is_archived=False)
    except AccountBook.DoesNotExist as exc:
        raise ResourceNotFoundError(detail="Account not found.") from exc


@transaction.atomic
def update_account(*, user, account_id: int, **fields) -> AccountBook:
    account = AccountBook.objects.select_for_update().get(id=account_id, user=user)
    for key, value in fields.items():
        if value is not None and hasattr(account, key):
            setattr(account, key, value)
    account.save()
    return account


@transaction.atomic
def archive_account(*, user, account_id: int) -> AccountBook:
    account = AccountBook.objects.select_for_update().get(id=account_id, user=user)
    account.is_archived = True
    account.save(update_fields=["is_archived", "updated_at"])
    return account


def total_balance_by_currency(*, user) -> dict[str, Decimal]:
    totals: dict[str, Decimal] = {}
    for acc in AccountBook.objects.filter(user=user, is_archived=False):
        totals[acc.currency] = totals.get(acc.currency, Decimal("0")) + acc.balance
    return totals
