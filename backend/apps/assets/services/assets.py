from __future__ import annotations

from decimal import Decimal

from actlog import log_event
from django.db import transaction
from django.db.models import Sum

from apps.assets.models import AssetTransaction, NonCashAsset
from apps.ledger.models import AccountBook, Currency, TransactionType
from apps.ledger.services import transactions as txn_services
from apps.utils import audit_constants, error_codes
from apps.utils.exceptions import AppError, ResourceNotFoundError
from apps.utils.money import positive_money, q2, to_money

UPDATABLE_FIELDS = ("name", "asset_type", "note", "current_value")


def _not_found() -> ResourceNotFoundError:
    return ResourceNotFoundError(detail="Asset not found.", code=error_codes.ASSET_NOT_FOUND)


def _non_negative(value) -> Decimal:
    amount = to_money(value)
    if amount < 0:
        raise AppError("Asset value cannot be negative.", code=error_codes.INVALID_AMOUNT)
    return amount


def list_assets(*, user):
    return NonCashAsset.objects.filter(user=user).order_by("-created_at")


def get_asset(*, user, asset_id: int) -> NonCashAsset:
    asset = NonCashAsset.objects.filter(id=asset_id, user=user).first()
    if asset is None:
        raise _not_found()
    return asset


def total_value_by_currency(*, user) -> dict[str, Decimal]:
    rows = NonCashAsset.objects.filter(user=user).values("currency").annotate(total=Sum("current_value"))
    return {r["currency"]: q2(r["total"]) for r in rows}


def asset_summary(*, user) -> dict:
    """
    Never sums across currencies. `total_value` is the total in `total_currency`
    (the user's display currency when held, else the largest holding currency).
    """
    by_ccy = total_value_by_currency(user=user)
    if not by_ccy:
        currency = user.display_currency
    elif user.display_currency in by_ccy:
        currency = user.display_currency
    else:
        currency = max(by_ccy, key=lambda c: by_ccy[c])
    return {
        "total_value": str(by_ccy.get(currency, Decimal("0.00"))),
        "total_currency": currency,
        "total_by_currency": {c: str(v) for c, v in sorted(by_ccy.items())},
        "assets": list_assets(user=user),
    }


def total_asset_value(*, user) -> Decimal:
    """Backward-compatible helper: total in the summary currency (never a cross-currency sum)."""
    return Decimal(asset_summary(user=user)["total_value"])


@transaction.atomic
def create_asset(*, user, name: str, asset_type: str, currency: str, current_value=Decimal("0"), note: str = "") -> NonCashAsset:
    if currency not in Currency.values:
        raise AppError("Unsupported currency.", code=error_codes.VALIDATION_ERROR)
    asset = NonCashAsset.objects.create(
        user=user,
        name=(name or "").strip()[:120],
        asset_type=(asset_type or "").strip()[:64],
        currency=currency,
        current_value=_non_negative(current_value),
        note=note or "",
    )
    log_event(audit_constants.ASSETS_ASSET_CREATED, user=user, metadata={"asset_id": asset.id})
    return asset


@transaction.atomic
def update_asset(*, user, asset_id: int, **fields) -> NonCashAsset:
    """Rename or revalue (e.g. gold price moved). Currency is fixed once created."""
    asset = NonCashAsset.objects.select_for_update().filter(id=asset_id, user=user).first()
    if asset is None:
        raise _not_found()
    changed = []
    for key in UPDATABLE_FIELDS:
        if fields.get(key) is None:
            continue
        value = _non_negative(fields[key]) if key == "current_value" else fields[key]
        if getattr(asset, key) != value:
            setattr(asset, key, value)
            changed.append(key)
    if changed:
        asset.save(update_fields=[*changed, "updated_at"])
        log_event(audit_constants.ASSETS_ASSET_UPDATED, user=user, metadata={"asset_id": asset.id, "fields": changed})
    return asset


@transaction.atomic
def delete_asset(*, user, asset_id: int) -> None:
    """Asset txns cascade; linked cash stays in the ledger with its document pointer cleared."""
    asset = NonCashAsset.objects.select_for_update().filter(id=asset_id, user=user).first()
    if asset is None:
        raise _not_found()
    from apps.ledger.models import Transaction

    txn_ids = list(asset.transactions.values_list("id", flat=True))
    Transaction.objects.filter(user=user, source_type="asset_txn", source_id__in=txn_ids).update(
        source_type="", source_id=None
    )
    aid = asset.id
    asset.delete()
    log_event(audit_constants.ASSETS_ASSET_DELETED, user=user, metadata={"asset_id": aid})


def list_asset_transactions(*, user, asset_id: int | None = None):
    qs = AssetTransaction.objects.filter(user=user).select_related("asset").order_by("-occurred_on", "-id")
    if asset_id:
        qs = qs.filter(asset_id=asset_id)
    return qs


@transaction.atomic
def post_asset_txn(
    *,
    user,
    asset_id: int,
    mode: str,
    amount,
    occurred_on,
    note: str = "",
    link_cash: bool = False,
    account_id: int | None = None,
    category_id: int | None = None,
) -> AssetTransaction:
    """Buy/sell updates asset value only. Optional link_cash posts ledger expense/income."""
    amount = positive_money(amount)
    if mode not in AssetTransaction.Mode.values:
        raise AppError("mode must be buy or sell.", code=error_codes.VALIDATION_ERROR)
    asset = NonCashAsset.objects.select_for_update().filter(id=asset_id, user=user).first()
    if asset is None:
        raise _not_found()
    if link_cash:
        if not account_id:
            raise AppError("account_id is required when link_cash=True.", code=error_codes.ACCOUNT_REQUIRED_FOR_CASH_LINK)
        account = AccountBook.objects.filter(id=account_id, user=user, is_archived=False).first()
        if account is None:
            raise ResourceNotFoundError(detail="Account not found.", code=error_codes.ACCOUNT_NOT_FOUND)
        if account.currency != asset.currency:
            raise AppError("Account currency must match asset currency.", code=error_codes.CURRENCY_MISMATCH)

    if mode == AssetTransaction.Mode.BUY:
        asset.current_value += amount
    else:
        if amount > asset.current_value:
            raise AppError(
                "Sell amount exceeds the asset's current value; revalue the asset first.",
                code=error_codes.ASSET_SELL_EXCEEDS_VALUE,
            )
        asset.current_value -= amount
    asset.save(update_fields=["current_value", "updated_at"])
    asset_txn = AssetTransaction.objects.create(
        user=user,
        asset=asset,
        mode=mode,
        amount=amount,
        occurred_on=occurred_on,
        note=note or "",
    )
    if link_cash:
        # buy spends cash (expense); sell receives cash (income)
        txn_type = TransactionType.EXPENSE if mode == AssetTransaction.Mode.BUY else TransactionType.INCOME
        cash = txn_services.create_expense_income(
            user=user,
            txn_type=txn_type,
            amount=amount,
            account_id=account_id,
            category_id=category_id,
            title=f"Asset {mode}: {asset.name}"[:200],
            note=note,
            occurred_on=occurred_on,
            source_type="asset_txn",
            source_id=asset_txn.id,
        )
        asset_txn.linked_transaction = cash
        asset_txn.save(update_fields=["linked_transaction", "updated_at"])
    log_event(
        audit_constants.ASSETS_TXN_CREATED,
        user=user,
        metadata={"asset_id": asset.id, "asset_txn_id": asset_txn.id, "mode": mode, "linked": bool(link_cash)},
    )
    return asset_txn
