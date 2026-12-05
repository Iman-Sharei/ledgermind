from collections import Counter
from decimal import Decimal

from actlog import log_event
from django.db import transaction

from apps.ledger.models import AccountBook, AccountKind, Currency
from apps.utils import audit_constants, error_codes
from apps.utils.exceptions import AppError, ResourceNotFoundError
from apps.utils.money import to_money

UPDATABLE_FIELDS = ("name", "card_number_last4", "bank_label", "color", "icon", "track_balance", "is_archived")


def _not_found() -> ResourceNotFoundError:
    return ResourceNotFoundError(detail="Account not found.", code=error_codes.ACCOUNT_NOT_FOUND)


@transaction.atomic
def create_account(
    *,
    user,
    kind: str,
    name: str,
    currency: str,
    initial_balance=Decimal("0"),
    track_balance: bool = True,
    **extra,
) -> AccountBook:
    if kind not in AccountKind.values or currency not in Currency.values:
        # The API serializer checks this too; other callers (agent, scripts) must not store unknown values.
        raise AppError("Unsupported account kind or currency.", code=error_codes.VALIDATION_ERROR)
    initial_balance = to_money(initial_balance or 0)
    if initial_balance < 0:
        raise AppError("Initial balance cannot be negative.", code=error_codes.INVALID_AMOUNT)
    if initial_balance > 0 and not track_balance:
        raise AppError(
            "Initial balance needs balance tracking turned on.",
            code=error_codes.INITIAL_BALANCE_REQUIRES_TRACKING,
        )
    extra = {k: v for k, v in extra.items() if k in UPDATABLE_FIELDS and k != "is_archived"}
    account = AccountBook.objects.create(
        user=user,
        kind=kind,
        name=name.strip(),
        currency=currency,
        balance=Decimal("0.00"),
        track_balance=track_balance,
        **extra,
    )
    log_event(
        audit_constants.LEDGER_ACCOUNT_CREATED,
        user=user,
        metadata={"account_id": account.id, "currency": currency},
    )
    if initial_balance > 0:
        from apps.ledger.services.transactions import post_initial_balance

        post_initial_balance(user=user, account=account, amount=initial_balance)
        account.refresh_from_db()
    return account


def get_user_account(*, user, account_id: int, include_archived: bool = False) -> AccountBook:
    qs = AccountBook.objects.filter(id=account_id, user=user)
    if not include_archived:
        qs = qs.filter(is_archived=False)
    account = qs.first()
    if account is None:
        raise _not_found()
    return account


def list_accounts(*, user, include_archived: bool = False):
    qs = AccountBook.objects.filter(user=user)
    if not include_archived:
        qs = qs.filter(is_archived=False)
    return qs


@transaction.atomic
def update_account(*, user, account_id: int, **fields) -> AccountBook:
    account = AccountBook.objects.select_for_update().filter(id=account_id, user=user).first()
    if account is None:
        raise _not_found()
    changed = []
    for key, value in fields.items():
        if key in UPDATABLE_FIELDS and value is not None and getattr(account, key) != value:
            setattr(account, key, value.strip() if key == "name" else value)
            changed.append(key)
    if changed:
        # ponytail: toggling track_balance does not recompute history; balance resumes from its stored value.
        account.save(update_fields=[*changed, "updated_at"])
        log_event(
            audit_constants.LEDGER_ACCOUNT_UPDATED,
            user=user,
            metadata={"account_id": account.id, "fields": changed},
        )
    return account


@transaction.atomic
def archive_account(*, user, account_id: int) -> AccountBook:
    account = AccountBook.objects.select_for_update().filter(id=account_id, user=user).first()
    if account is None:
        raise _not_found()
    if not account.is_archived:
        account.is_archived = True
        account.save(update_fields=["is_archived", "updated_at"])
        log_event(audit_constants.LEDGER_ACCOUNT_ARCHIVED, user=user, metadata={"account_id": account.id})
    return account


def total_balance_by_currency(*, user) -> dict[str, Decimal]:
    """Σ stored balances per currency; untracked accounts have no meaningful balance."""
    totals: dict[str, Decimal] = {}
    for acc in AccountBook.objects.filter(user=user, is_archived=False, track_balance=True):
        totals[acc.currency] = totals.get(acc.currency, Decimal("0.00")) + acc.balance
    return dict(sorted(totals.items()))


def home_currency(*, user, totals: dict) -> str | None:
    """Currency of the home hero total: the display currency when held, else the most-used account currency.

    Balances in different currencies are never added together, so the hero shows one of them.
    """
    if not totals:
        return None
    if user.display_currency in totals:
        return user.display_currency
    held = Counter(
        AccountBook.objects.filter(user=user, is_archived=False, track_balance=True).values_list("currency", flat=True)
    )
    return held.most_common(1)[0][0]
