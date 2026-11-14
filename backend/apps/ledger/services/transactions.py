from datetime import date
from decimal import Decimal

from django.db import transaction
from django.db.models import F

from apps.ledger.models import AccountBook, Transaction, TransactionType
from apps.ledger.services.categories import get_user_category
from apps.utils import error_codes
from apps.utils.exceptions import AppError, ResourceNotFoundError


def _lock_account(account_id: int, user) -> AccountBook:
    try:
        return AccountBook.objects.select_for_update().get(id=account_id, user=user, is_archived=False)
    except AccountBook.DoesNotExist as exc:
        raise ResourceNotFoundError(detail="Account not found.") from exc


def _ensure_sufficient(account: AccountBook, amount: Decimal) -> None:
    """Reject outbound cash when track_balance is on and balance would go negative."""
    if account.track_balance and account.balance < amount:
        raise AppError("Insufficient balance.", code=error_codes.INSUFFICIENT_BALANCE)


@transaction.atomic
def post_initial_balance(*, user, account: AccountBook, amount: Decimal, occurred_on: date | None = None) -> Transaction:
    locked = _lock_account(account.id, user)
    locked.balance = F("balance") + amount
    locked.save(update_fields=["balance", "updated_at"])
    locked.refresh_from_db()
    return Transaction.objects.create(
        user=user,
        type=TransactionType.INITIAL,
        amount=amount,
        currency=locked.currency,
        account=locked,
        title="Initial balance",
        occurred_on=occurred_on or date.today(),
    )


@transaction.atomic
def create_expense_income(
    *,
    user,
    txn_type: str,
    amount: Decimal,
    account_id: int,
    occurred_on: date,
    category_id: int | None = None,
    party_id: int | None = None,
    title: str = "",
    note: str = "",
) -> Transaction:
    if amount <= 0:
        raise AppError("Amount must be positive.")
    if txn_type not in (TransactionType.EXPENSE, TransactionType.INCOME):
        raise AppError("Invalid transaction type.")
    account = _lock_account(account_id, user)
    category = None
    if category_id:
        from apps.ledger.models import CategoryKind

        category = get_user_category(user=user, category_id=category_id)
        expected = CategoryKind.EXPENSE if txn_type == TransactionType.EXPENSE else CategoryKind.INCOME
        if category.kind != expected:
            raise AppError("Category kind does not match transaction type.")

    party = None
    if party_id:
        from apps.dues.services import parties as party_services

        party = party_services.get_party(user=user, party_id=party_id)

    # Poolaki «پیگیری موجودی»: off → record txn but leave stored balance alone
    if account.track_balance:
        if txn_type == TransactionType.EXPENSE:
            _ensure_sufficient(account, amount)
            delta = -amount
        else:
            delta = amount
        account.balance = F("balance") + delta
        account.save(update_fields=["balance", "updated_at"])
        account.refresh_from_db()

    return Transaction.objects.create(
        user=user,
        type=txn_type,
        amount=amount,
        currency=account.currency,
        account=account,
        category=category,
        party=party,
        title=title,
        note=note,
        occurred_on=occurred_on,
    )


@transaction.atomic
def create_party_transfer(
    *,
    user,
    amount: Decimal,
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
    if amount <= 0:
        raise AppError("Amount must be positive.")
    if direction not in ("pay", "receive"):
        raise AppError("direction must be pay or receive.")
    from apps.dues.services import parties as party_services

    account = _lock_account(account_id, user)
    party = party_services.get_party(user=user, party_id=party_id)
    if party.currency and party.currency != account.currency:
        # keep simple: require same currency for now
        if party.balance != 0:
            raise AppError("Party currency must match account currency.", code=error_codes.CURRENCY_MISMATCH)

    if account.track_balance:
        if direction == "pay":
            _ensure_sufficient(account, amount)
            delta = -amount
        else:
            delta = amount
        account.balance = F("balance") + delta
        account.save(update_fields=["balance", "updated_at"])
        account.refresh_from_db()

    # party balance: pay increases (طلبکار observed); receive decreases
    party_delta = amount if direction == "pay" else -amount
    from apps.dues.models import Party

    locked_party = Party.objects.select_for_update().get(id=party.id, user=user)
    if not locked_party.currency:
        locked_party.currency = account.currency
    locked_party.balance = F("balance") + party_delta
    locked_party.save(update_fields=["balance", "currency", "updated_at"])
    locked_party.refresh_from_db()

    return Transaction.objects.create(
        user=user,
        type=TransactionType.PARTY_TRANSFER,
        amount=amount,
        currency=account.currency,
        account=account,
        party=locked_party,
        title=title or ("Party pay" if direction == "pay" else "Party receive"),
        note=note,
        occurred_on=occurred_on,
        source_type="party_pay" if direction == "pay" else "party_receive",
        source_id=locked_party.id,
    )


@transaction.atomic
def create_transfer(
    *,
    user,
    amount: Decimal,
    from_account_id: int,
    to_account_id: int,
    occurred_on: date,
    title: str = "",
    note: str = "",
) -> Transaction:
    if amount <= 0:
        raise AppError("Amount must be positive.")
    if from_account_id == to_account_id:
        raise AppError("Cannot transfer to the same account.")
    # Lock in deterministic order to avoid deadlocks
    ids = sorted([from_account_id, to_account_id])
    locked = {
        a.id: a
        for a in AccountBook.objects.select_for_update().filter(user=user, id__in=ids, is_archived=False)
    }
    if from_account_id not in locked or to_account_id not in locked:
        raise ResourceNotFoundError(detail="Account not found.")
    src, dst = locked[from_account_id], locked[to_account_id]
    if src.currency != dst.currency:
        raise AppError("Cross-currency transfer is not supported.", code=error_codes.CURRENCY_MISMATCH)
    # Same track_balance rule as expense/income (Poolaki «پیگیری موجودی»)
    if src.track_balance:
        _ensure_sufficient(src, amount)
        src.balance = F("balance") - amount
        src.save(update_fields=["balance", "updated_at"])
    if dst.track_balance:
        dst.balance = F("balance") + amount
        dst.save(update_fields=["balance", "updated_at"])
    return Transaction.objects.create(
        user=user,
        type=TransactionType.TRANSFER,
        amount=amount,
        currency=src.currency,
        from_account=src,
        to_account=dst,
        title=title or "Transfer",
        note=note,
        occurred_on=occurred_on,
    )


def _reverse_balances(txn: Transaction, user) -> None:
    if txn.type == TransactionType.TRANSFER:
        src = _lock_account(txn.from_account_id, user)
        dst = _lock_account(txn.to_account_id, user)
        if src.track_balance:
            src.balance = F("balance") + txn.amount
            src.save(update_fields=["balance", "updated_at"])
        if dst.track_balance:
            dst.balance = F("balance") - txn.amount
            dst.save(update_fields=["balance", "updated_at"])
    elif txn.type == TransactionType.EXPENSE:
        acc = _lock_account(txn.account_id, user)
        if not acc.track_balance:
            return
        acc.balance = F("balance") + txn.amount
        acc.save(update_fields=["balance", "updated_at"])
    elif txn.type in (TransactionType.INCOME, TransactionType.INITIAL):
        acc = _lock_account(txn.account_id, user)
        if not acc.track_balance:
            return
        acc.balance = F("balance") - txn.amount
        acc.save(update_fields=["balance", "updated_at"])
    elif txn.type == TransactionType.PARTY_TRANSFER:
        acc = _lock_account(txn.account_id, user)
        was_pay = txn.source_type == "party_pay"
        if acc.track_balance:
            delta = txn.amount if was_pay else -txn.amount
            acc.balance = F("balance") + delta
            acc.save(update_fields=["balance", "updated_at"])
        if txn.party_id:
            from apps.dues.models import Party

            p = Party.objects.select_for_update().get(id=txn.party_id, user=user)
            pdelta = -txn.amount if was_pay else txn.amount
            p.balance = F("balance") + pdelta
            p.save(update_fields=["balance", "updated_at"])


@transaction.atomic
def delete_transaction(*, user, txn_id: int) -> None:
    try:
        txn = Transaction.objects.select_for_update().get(id=txn_id, user=user)
    except Transaction.DoesNotExist as exc:
        raise ResourceNotFoundError(detail="Transaction not found.") from exc
    _reverse_balances(txn, user)
    txn.delete()


@transaction.atomic
def update_expense_income(
    *,
    user,
    txn_id: int,
    amount: Decimal | None = None,
    account_id: int | None = None,
    category_id: int | None = None,
    title: str | None = None,
    note: str | None = None,
    occurred_on: date | None = None,
) -> Transaction:
    try:
        txn = Transaction.objects.select_for_update().get(id=txn_id, user=user)
    except Transaction.DoesNotExist as exc:
        raise ResourceNotFoundError(detail="Transaction not found.") from exc
    if txn.type not in (TransactionType.EXPENSE, TransactionType.INCOME):
        raise AppError("Only expense/income can be updated this way.")
    _reverse_balances(txn, user)
    new_amount = amount if amount is not None else txn.amount
    new_account_id = account_id if account_id is not None else txn.account_id
    new_cat = category_id if category_id is not None else txn.category_id
    new_title = title if title is not None else txn.title
    new_note = note if note is not None else txn.note
    new_date = occurred_on if occurred_on is not None else txn.occurred_on
    txn.delete()
    return create_expense_income(
        user=user,
        txn_type=txn.type,
        amount=new_amount,
        account_id=new_account_id,
        category_id=new_cat,
        title=new_title,
        note=new_note,
        occurred_on=new_date,
    )