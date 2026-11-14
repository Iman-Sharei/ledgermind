from decimal import Decimal

from django.db import transaction
from django.db.models import Sum

from apps.assets.models import AssetTransaction, NonCashAsset
from apps.ledger.models import TransactionType
from apps.ledger.services import transactions as txn_services
from apps.utils.exceptions import AppError, ResourceNotFoundError


def total_asset_value(*, user) -> Decimal:
    agg = NonCashAsset.objects.filter(user=user).aggregate(total=Sum("current_value"))
    return agg["total"] or Decimal("0")


@transaction.atomic
def create_asset(*, user, name: str, asset_type: str, currency: str, current_value: Decimal, note: str = "") -> NonCashAsset:
    return NonCashAsset.objects.create(
        user=user,
        name=name,
        asset_type=asset_type,
        currency=currency,
        current_value=current_value,
        note=note,
    )


@transaction.atomic
def post_asset_txn(
    *,
    user,
    asset_id: int,
    mode: str,
    amount: Decimal,
    occurred_on,
    note: str = "",
    link_cash: bool = False,
    account_id: int | None = None,
    category_id: int | None = None,
) -> AssetTransaction:
    """Buy/sell updates asset value only. Optional link_cash posts ledger expense/income."""
    if amount <= 0:
        raise AppError("Amount must be positive.")
    try:
        asset = NonCashAsset.objects.select_for_update().get(id=asset_id, user=user)
    except NonCashAsset.DoesNotExist as exc:
        raise ResourceNotFoundError(detail="Asset not found.") from exc
    if mode == AssetTransaction.Mode.BUY:
        asset.current_value += amount
    else:
        asset.current_value -= amount
    asset.save(update_fields=["current_value", "updated_at"])
    asset_txn = AssetTransaction.objects.create(
        user=user,
        asset=asset,
        mode=mode,
        amount=amount,
        occurred_on=occurred_on,
        note=note,
    )
    if link_cash:
        if not account_id:
            raise AppError("account_id is required when link_cash=True.")
        # buy spends cash (expense); sell receives cash (income)
        txn_type = TransactionType.EXPENSE if mode == AssetTransaction.Mode.BUY else TransactionType.INCOME
        cash = txn_services.create_expense_income(
            user=user,
            txn_type=txn_type,
            amount=amount,
            account_id=account_id,
            category_id=category_id,
            title=f"Asset {mode}: {asset.name}",
            note=note,
            occurred_on=occurred_on,
        )
        cash.source_type = "asset_txn"
        cash.source_id = asset_txn.id
        cash.save(update_fields=["source_type", "source_id", "updated_at"])
        asset_txn.linked_transaction = cash
        asset_txn.save(update_fields=["linked_transaction", "updated_at"])
    return asset_txn
