"""
Cash ledger use cases. This module is the ONLY writer of AccountBook.balance (ADR 0001).

Every balance change goes through `_apply_delta`, which respects `track_balance`
(Poolaki «پیگیری موجودی»: off → transactions are recorded, stored balance untouched).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from actlog import log_event
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from apps.ledger.models import AccountBook, CategoryKind, Transaction, TransactionType
from apps.ledger.signals import category_changed
from apps.ledger.services.categories import get_user_category
from apps.utils import audit_constants, error_codes
from apps.utils.exceptions import AppError, ResourceNotFoundError
from apps.utils.money import positive_money, q2

TRANSFER_FEE = "transfer_fee"  # source_type of the expense that carries a transfer's fee

UNSET = object()

PARTY_PAY = "party_pay"
PARTY_RECEIVE = "party_receive"


# ---------------------------------------------------------------------------
# locking + balance primitives
# ---------------------------------------------------------------------------


def _not_found() -> ResourceNotFoundError:
    return ResourceNotFoundError(detail="Account not found.", code=error_codes.ACCOUNT_NOT_FOUND)


def _lock_account(account_id: int, user, *, allow_archived: bool = False) -> AccountBook:
    qs = AccountBook.objects.select_for_update().filter(id=account_id, user=user)
    if not allow_archived:
        qs = qs.filter(is_archived=False)
    account = qs.first()
    if account is None:
        raise _not_found()
    return account


def _lock_accounts(ids, user, *, allow_archived: bool = False) -> dict[int, AccountBook]:
    """Lock several accounts in ascending id order (deadlock-free across concurrent writers)."""
    wanted = sorted({i for i in ids if i is not None})
    qs = AccountBook.objects.select_for_update().filter(user=user, id__in=wanted).order_by("id")
    if not allow_archived:
        qs = qs.filter(is_archived=False)
    locked = {a.id: a for a in qs}
    if len(locked) != len(wanted):
        raise _not_found()
    return locked


def _apply_delta(account: AccountBook, delta: Decimal) -> None:
    if not account.track_balance or delta == 0:
        return
    AccountBook.objects.filter(id=account.id).update(balance=F("balance") + delta, updated_at=timezone.now())
    account.refresh_from_db(fields=["balance", "updated_at"])


def _ensure_sufficient(account: AccountBook, amount: Decimal) -> None:
    """Reject outbound cash when track_balance is on and balance would go negative."""
    if account.track_balance and account.balance < amount:
        raise AppError("Insufficient balance.", code=error_codes.INSUFFICIENT_BALANCE)


def _single_account_effect(txn_type: str, amount: Decimal, source_type: str = "") -> Decimal:
    """Signed balance effect of a non-transfer transaction on its account."""
    if txn_type == TransactionType.EXPENSE:
        return -amount
    if txn_type in (TransactionType.INCOME, TransactionType.INITIAL):
        return amount
    if txn_type == TransactionType.PARTY_TRANSFER:
        return -amount if source_type == PARTY_PAY else amount
    raise AppError("Invalid transaction type.", code=error_codes.INVALID_TRANSACTION_TYPE)


def _resolve_category(*, user, category_id, txn_type: str):
    if not category_id:
        return None
    category = get_user_category(user=user, category_id=category_id)
    expected = CategoryKind.EXPENSE if txn_type == TransactionType.EXPENSE else CategoryKind.INCOME
    if category.kind != expected:
        raise AppError("Category kind does not match transaction type.", code=error_codes.CATEGORY_KIND_MISMATCH)
    return category


def _resolve_party(*, user, party_id):
    if not party_id:
        return None
    from apps.dues.services import parties as party_services

    return party_services.get_party(user=user, party_id=party_id)


def _txn_audit_meta(txn: Transaction) -> dict:
    return {
        "transaction_id": txn.id,
        "type": txn.type,
        "account_id": txn.account_id,
        "source_type": txn.source_type or None,
    }


def _audit_txn(action: str, txn: Transaction, user) -> None:
    log_event(action, user=user, metadata=_txn_audit_meta(txn))


# ---------------------------------------------------------------------------
# create
# ---------------------------------------------------------------------------


@transaction.atomic
def post_initial_balance(*, user, account: AccountBook, amount, occurred_on: date | None = None) -> Transaction:
    amount = positive_money(amount, label="Initial balance")
    locked = _lock_account(account.id, user)
    _apply_delta(locked, amount)
    txn = Transaction.objects.create(
        user=user,
        type=TransactionType.INITIAL,
        amount=amount,
        currency=locked.currency,
        account=locked,
        title="Initial balance",
        occurred_on=occurred_on or timezone.localdate(),
    )
    _audit_txn(audit_constants.LEDGER_TXN_CREATED, txn, user)
    return txn


@transaction.atomic
def create_expense_income(
    *,
    user,
    txn_type: str,
    amount,
    account_id: int,
    occurred_on: date,
    category_id: int | None = None,
    party_id: int | None = None,
    title: str = "",
    note: str = "",
    source_type: str = "",
    source_id: int | None = None,
) -> Transaction:
    if txn_type not in (TransactionType.EXPENSE, TransactionType.INCOME):
        raise AppError("Invalid transaction type.", code=error_codes.INVALID_TRANSACTION_TYPE)
    amount = positive_money(amount)
    account = _lock_account(account_id, user)
    category = _resolve_category(user=user, category_id=category_id, txn_type=txn_type)
    party = _resolve_party(user=user, party_id=party_id)

    if txn_type == TransactionType.EXPENSE:
        _ensure_sufficient(account, amount)
    _apply_delta(account, _single_account_effect(txn_type, amount))

    txn = Transaction.objects.create(
        user=user,
        type=txn_type,
        amount=amount,
        currency=account.currency,
        account=account,
        category=category,
        party=party,
        title=(title or "")[:200],
        note=note or "",
        occurred_on=occurred_on,
        source_type=source_type,
        source_id=source_id,
    )
    _audit_txn(audit_constants.LEDGER_TXN_CREATED, txn, user)
    return txn


@transaction.atomic
def create_party_transfer(
    *,
    user,
    amount,
    account_id: int,
    party_id: int,
    direction: str,
    occurred_on: date,
    title: str = "",
    note: str = "",
) -> Transaction:
    """
    Poolaki جابجایی طرف‌حساب:
    - mutates AccountBook.balance
    - does NOT count as income/expense
    - direction: pay (account → party) | receive (party → account)
    """
    if direction not in ("pay", "receive"):
        raise AppError("direction must be pay or receive.", code=error_codes.INVALID_DIRECTION)
    amount = positive_money(amount)
    from apps.dues.models import Party

    account = _lock_account(account_id, user)  # lock order everywhere: account → party
    party = Party.objects.select_for_update().filter(id=party_id, user=user).first()
    if party is None:
        raise ResourceNotFoundError(detail="Party not found.", code=error_codes.PARTY_NOT_FOUND)
    if party.currency != account.currency:
        if party.balance != 0:
            raise AppError(
                "Party currency must match account currency while the party has an open balance.",
                code=error_codes.CURRENCY_MISMATCH,
            )
        # A settled party simply adopts the currency of its next movement.
        party.currency = account.currency

    source_type = PARTY_PAY if direction == "pay" else PARTY_RECEIVE
    if direction == "pay":
        _ensure_sufficient(account, amount)
    _apply_delta(account, _single_account_effect(TransactionType.PARTY_TRANSFER, amount, source_type))

    # party balance: pay increases (user becomes «طلبکار»); receive decreases
    party.balance = F("balance") + (amount if direction == "pay" else -amount)
    party.save(update_fields=["balance", "currency", "updated_at"])
    party.refresh_from_db()

    txn = Transaction.objects.create(
        user=user,
        type=TransactionType.PARTY_TRANSFER,
        amount=amount,
        currency=account.currency,
        account=account,
        party=party,
        title=(title or ("Party pay" if direction == "pay" else "Party receive"))[:200],
        note=note or "",
        occurred_on=occurred_on,
        source_type=source_type,
        source_id=party.id,
    )
    _audit_txn(audit_constants.LEDGER_PARTY_TRANSFER_CREATED, txn, user)
    return txn


def _cross_currency_leg(*, base: str, quote: str, amount: Decimal, to_amount, fx_rate, on: date) -> tuple[Decimal, Decimal]:
    """(amount arriving in `quote`, rate). The user's received amount wins, then their rate, then a stored rate."""
    from apps.ledger.services import fx

    if to_amount not in (None, ""):
        arrives = positive_money(to_amount, label="Received amount")
        return arrives, (arrives / amount).quantize(fx.RATE_Q)
    if fx_rate not in (None, ""):
        rate = Decimal(str(fx_rate))
        if not rate.is_finite() or rate <= 0:
            raise AppError("Exchange rate must be positive.", code=error_codes.INVALID_AMOUNT)
    else:
        found = fx.get_rate(base, quote, on=on)
        if found is None:
            raise AppError(
                "Enter the exchange rate or the amount received for a cross-currency transfer.",
                code=error_codes.FX_RATE_REQUIRED,
            )
        rate = found.rate
    return q2(amount * rate), rate.quantize(fx.RATE_Q)


@transaction.atomic
def create_transfer(
    *,
    user,
    amount,
    from_account_id: int,
    to_account_id: int,
    occurred_on: date,
    title: str = "",
    note: str = "",
    to_amount=None,
    fx_rate=None,
    fee=None,
) -> Transaction:
    """
    Move money between own accounts. Different currencies: `amount` leaves in the source currency and
    `to_amount` arrives in the destination currency. An optional `fee` (source currency) is recorded as
    an expense linked to the transfer, so reports count it.
    """
    amount = positive_money(amount)
    if from_account_id == to_account_id:
        raise AppError("Cannot transfer to the same account.", code=error_codes.SAME_ACCOUNT_TRANSFER)
    fee_amount = positive_money(fee, label="Fee") if fee not in (None, "") else None
    locked = _lock_accounts([from_account_id, to_account_id], user)
    src, dst = locked[from_account_id], locked[to_account_id]
    if src.currency == dst.currency:
        if to_amount not in (None, "") and positive_money(to_amount) != amount:
            raise AppError("A same-currency transfer moves the same amount.", code=error_codes.TRANSFER_AMOUNT_MISMATCH)
        arrives, rate = amount, None
    else:
        arrives, rate = _cross_currency_leg(
            base=src.currency, quote=dst.currency, amount=amount, to_amount=to_amount, fx_rate=fx_rate, on=occurred_on
        )
    _ensure_sufficient(src, amount + (fee_amount or Decimal("0")))
    _apply_delta(src, -amount)
    _apply_delta(dst, arrives)
    txn = Transaction.objects.create(
        user=user,
        type=TransactionType.TRANSFER,
        amount=amount,
        currency=src.currency,
        from_account=src,
        to_account=dst,
        to_amount=arrives if rate is not None else None,
        fx_rate=rate,
        title=(title or "Transfer")[:200],
        note=note or "",
        occurred_on=occurred_on,
    )
    _audit_txn(audit_constants.LEDGER_TRANSFER_CREATED, txn, user)
    if fee_amount:
        create_expense_income(
            user=user,
            txn_type=TransactionType.EXPENSE,
            amount=fee_amount,
            account_id=src.id,
            occurred_on=occurred_on,
            title="Transfer fee",
            source_type=TRANSFER_FEE,
            source_id=txn.id,
        )
    return txn


# ---------------------------------------------------------------------------
# read
# ---------------------------------------------------------------------------


def get_transaction(*, user, txn_id: int) -> Transaction:
    txn = Transaction.objects.filter(id=txn_id, user=user).first()
    if txn is None:
        raise ResourceNotFoundError(detail="Transaction not found.", code=error_codes.TRANSACTION_NOT_FOUND)
    return txn


def _lock_transaction(*, user, txn_id: int) -> Transaction:
    txn = Transaction.objects.select_for_update().filter(id=txn_id, user=user).first()
    if txn is None:
        raise ResourceNotFoundError(detail="Transaction not found.", code=error_codes.TRANSACTION_NOT_FOUND)
    return txn


# ---------------------------------------------------------------------------
# delete / update
# ---------------------------------------------------------------------------


def _reverse_balances(txn: Transaction, user) -> None:
    """Undo a transaction's cash (and party) effect. Archived accounts may still be corrected."""
    if txn.type == TransactionType.TRANSFER:
        locked = _lock_accounts([txn.from_account_id, txn.to_account_id], user, allow_archived=True)
        _apply_delta(locked[txn.from_account_id], txn.amount)
        _apply_delta(locked[txn.to_account_id], -(txn.to_amount if txn.to_amount is not None else txn.amount))
        return

    account = _lock_account(txn.account_id, user, allow_archived=True)
    _apply_delta(account, -_single_account_effect(txn.type, txn.amount, txn.source_type))

    if txn.type == TransactionType.PARTY_TRANSFER and txn.party_id:
        from apps.dues.models import Party

        party = Party.objects.select_for_update().filter(id=txn.party_id, user=user).first()
        if party is not None:
            party.balance = F("balance") + (-txn.amount if txn.source_type == PARTY_PAY else txn.amount)
            party.save(update_fields=["balance", "updated_at"])


@transaction.atomic
def delete_transaction(*, user, txn_id: int) -> None:
    txn = _lock_transaction(user=user, txn_id=txn_id)
    if txn.type == TransactionType.TRANSFER:  # its fee goes with it
        for fee in Transaction.objects.select_for_update().filter(user=user, source_type=TRANSFER_FEE, source_id=txn.id):
            _reverse_balances(fee, user)
            fee_meta = _txn_audit_meta(fee)
            fee.delete()
            log_event(audit_constants.LEDGER_TXN_DELETED, user=user, metadata=fee_meta)
    _reverse_balances(txn, user)
    meta = _txn_audit_meta(txn)
    txn.delete()  # documents pointing here (cheque/asset txn) are unlinked via SET_NULL
    log_event(audit_constants.LEDGER_TXN_DELETED, user=user, metadata=meta)


@transaction.atomic
def update_expense_income(
    *,
    user,
    txn_id: int,
    amount=UNSET,
    account_id=UNSET,
    category_id=UNSET,
    party_id=UNSET,
    title=UNSET,
    note=UNSET,
    occurred_on=UNSET,
) -> Transaction:
    """
    Edit an expense/income in place (id, links and created_at survive).
    Omitted fields keep their value; `category_id=None` / `party_id=None` clear the link.
    """
    txn = _lock_transaction(user=user, txn_id=txn_id)
    if txn.type not in (TransactionType.EXPENSE, TransactionType.INCOME):
        raise AppError("Only expense/income can be updated this way.", code=error_codes.TRANSACTION_NOT_EDITABLE)

    new_amount = txn.amount if amount is UNSET else positive_money(amount)
    new_account_id = txn.account_id if account_id is UNSET else account_id
    locked = _lock_accounts([txn.account_id, new_account_id], user, allow_archived=True)
    old_account = locked[txn.account_id]
    new_account = locked[new_account_id]
    if new_account.id != old_account.id and new_account.is_archived:
        raise _not_found()
    if txn.source_type and new_account.currency != txn.currency:
        raise AppError(
            "A transaction linked to a document cannot move to another currency.",
            code=error_codes.CURRENCY_MISMATCH,
        )

    previous_category_id = txn.category_id
    if category_id is not UNSET:
        txn.category = _resolve_category(user=user, category_id=category_id, txn_type=txn.type)
    if party_id is not UNSET:
        txn.party = _resolve_party(user=user, party_id=party_id)

    # same id → same locked object, so the reversal below is visible to the sufficiency check
    _apply_delta(old_account, -_single_account_effect(txn.type, txn.amount))
    if txn.type == TransactionType.EXPENSE:
        _ensure_sufficient(new_account, new_amount)
    _apply_delta(new_account, _single_account_effect(txn.type, new_amount))

    txn.amount = new_amount
    txn.account = new_account
    txn.currency = new_account.currency
    if title is not UNSET:
        txn.title = (title or "")[:200]
    if note is not UNSET:
        txn.note = note or ""
    if occurred_on is not UNSET:
        txn.occurred_on = occurred_on
    txn.save()
    _audit_txn(audit_constants.LEDGER_TXN_UPDATED, txn, user)
    if txn.category_id != previous_category_id:
        category_changed.send(sender=Transaction, user=user, transaction=txn, from_category_id=previous_category_id, to_category_id=txn.category_id)
    return txn
