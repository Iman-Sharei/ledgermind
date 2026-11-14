"""Party ledger: دریافت / پرداخت as cash↔party transfers (Poolaki-aligned)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.db import transaction

from apps.dues.models import Party
from apps.dues.services import parties as party_services
from apps.ledger.services import transactions as txn_services
@transaction.atomic
def pay_party(
    *,
    user,
    party_id: int,
    account_id: int,
    amount: Decimal,
    occurred_on: date | None = None,
    title: str = "",
    note: str = "",
):
    return txn_services.create_party_transfer(
        user=user,
        amount=amount,
        account_id=account_id,
        party_id=party_id,
        direction="pay",
        occurred_on=occurred_on or date.today(),
        title=title,
        note=note,
    )


@transaction.atomic
def receive_from_party(
    *,
    user,
    party_id: int,
    account_id: int,
    amount: Decimal,
    occurred_on: date | None = None,
    title: str = "",
    note: str = "",
):
    return txn_services.create_party_transfer(
        user=user,
        amount=amount,
        account_id=account_id,
        party_id=party_id,
        direction="receive",
        occurred_on=occurred_on or date.today(),
        title=title,
        note=note,
    )


@transaction.atomic
def settle_party(*, user, party_id: int, account_id: int, occurred_on: date | None = None) -> Party:
    """
    تسویه حساب — close party balance via offsetting cash↔party movement.
    Positive balance (طلبکار after pay) → receive; negative → pay.
    """
    party = party_services.get_party(user=user, party_id=party_id)
    locked = Party.objects.select_for_update().get(id=party.id, user=user)
    if locked.balance == 0:
        return locked
    amt = abs(locked.balance)
    if locked.balance > 0:
        receive_from_party(
            user=user,
            party_id=party_id,
            account_id=account_id,
            amount=amt,
            occurred_on=occurred_on,
            title="Settlement",
        )
    else:
        pay_party(
            user=user,
            party_id=party_id,
            account_id=account_id,
            amount=amt,
            occurred_on=occurred_on,
            title="Settlement",
        )
    locked.refresh_from_db()
    return locked


def party_list_summary(*, user) -> dict:
    """
    Aggregate party balances without mixing currencies.
    net_balance is set only when a single currency is present (or all empty).
    """
    parties = list(Party.objects.filter(user=user).order_by("name"))
    by_currency: dict[str, Decimal] = {}
    for p in parties:
        cur = p.currency or "AMD"
        by_currency[cur] = by_currency.get(cur, Decimal("0.00")) + p.balance

    currencies = list(by_currency.keys())
    if len(currencies) <= 1:
        net = by_currency[currencies[0]] if currencies else Decimal("0.00")
        relation = (
            Party.Relation.SETTLED
            if net == 0
            else Party.Relation.CREDITOR
            if net > 0
            else Party.Relation.DEBTOR
        )
        return {
            "net_balance": net,
            "net_by_currency": {c: str(v) for c, v in by_currency.items()},
            "relation": relation,
            "count": len(parties),
            "parties": parties,
        }

    all_zero = all(v == 0 for v in by_currency.values())
    return {
        "net_balance": None,
        "net_by_currency": {c: str(v) for c, v in by_currency.items()},
        "relation": Party.Relation.SETTLED if all_zero else "mixed",
        "count": len(parties),
        "parties": parties,
    }
