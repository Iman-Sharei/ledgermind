"""Party ledger: دریافت / پرداخت as cash↔party transfers (Poolaki-aligned)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from actlog import log_event
from django.db import transaction
from django.utils import timezone

from apps.dues.models import Party
from apps.dues.services import parties as party_services
from apps.ledger.models import AccountBook, Transaction, TransactionType
from apps.ledger.services import transactions as txn_services
from apps.utils import audit_constants, error_codes
from apps.utils.exceptions import ResourceNotFoundError


def pay_party(
    *,
    user,
    party_id: int,
    account_id: int,
    amount,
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
        occurred_on=occurred_on or timezone.localdate(),
        title=title,
        note=note,
    )


def receive_from_party(
    *,
    user,
    party_id: int,
    account_id: int,
    amount,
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
        occurred_on=occurred_on or timezone.localdate(),
        title=title,
        note=note,
    )


@transaction.atomic
def settle_party(*, user, party_id: int, account_id: int, occurred_on: date | None = None) -> Party:
    """
    تسویه حساب — close party balance via offsetting cash↔party movement.
    Positive balance (طلبکار after pay) → receive; negative → pay.
    Locks account before party (same order as create_party_transfer) to avoid deadlocks.
    """
    if not AccountBook.objects.select_for_update().filter(id=account_id, user=user, is_archived=False).exists():
        raise ResourceNotFoundError(detail="Account not found.", code=error_codes.ACCOUNT_NOT_FOUND)
    party = Party.objects.select_for_update().filter(id=party_id, user=user).first()
    if party is None:
        raise ResourceNotFoundError(detail="Party not found.", code=error_codes.PARTY_NOT_FOUND)
    if party.balance == 0:
        return party
    amount = abs(party.balance)
    mover = receive_from_party if party.balance > 0 else pay_party
    mover(
        user=user,
        party_id=party.id,
        account_id=account_id,
        amount=amount,
        occurred_on=occurred_on,
        title="Settlement",
    )
    party.refresh_from_db()
    log_event(
        audit_constants.DUES_PARTY_SETTLED,
        user=user,
        metadata={"party_id": party.id, "account_id": account_id},
    )
    return party


def party_statement(*, user, party_id: int) -> dict:
    party = party_services.get_party(user=user, party_id=party_id)
    txns = (
        Transaction.objects.filter(user=user, party=party)
        .select_related("account", "category", "party")
        .order_by("-occurred_on", "-id")
    )
    paid = Decimal("0.00")
    received = Decimal("0.00")
    for t in txns:
        if t.type != TransactionType.PARTY_TRANSFER:
            continue
        if t.source_type == txn_services.PARTY_PAY:
            paid += t.amount
        else:
            received += t.amount
    return {"party": party, "transactions": txns, "total_paid": paid, "total_received": received}


def _relation(net: Decimal) -> str:
    if net == 0:
        return Party.Relation.SETTLED
    return Party.Relation.CREDITOR if net > 0 else Party.Relation.DEBTOR


def party_list_summary(*, user) -> dict:
    """
    Aggregate party balances without mixing currencies.
    net_balance is set only when a single currency is present (or none).
    """
    parties = list(party_services.list_parties(user=user))
    by_currency: dict[str, Decimal] = {}
    for p in parties:
        cur = p.currency or "AMD"
        by_currency[cur] = by_currency.get(cur, Decimal("0.00")) + p.balance

    currencies = list(by_currency.keys())
    if len(currencies) <= 1:
        net = by_currency[currencies[0]] if currencies else Decimal("0.00")
        return {
            "net_balance": net,
            "net_by_currency": {c: str(v) for c, v in by_currency.items()},
            "relation": _relation(net),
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
