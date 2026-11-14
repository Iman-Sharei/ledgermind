from datetime import date
from decimal import Decimal

import pytest

from apps.accounts.models import User
from apps.assets.services import assets as asset_services
from apps.ledger.services.accounts import create_account
from apps.ledger.services.categories import seed_default_categories


@pytest.fixture
def user(db):
    u = User.objects.create_user(email="assetlink@ledgermind.app", password="password123")
    seed_default_categories(user=u)
    return u


@pytest.mark.django_db
def test_asset_buy_without_link_keeps_cash(user):
    acc = create_account(user=user, kind="other", name="Cash", currency="USD", initial_balance=Decimal("500"))
    asset = asset_services.create_asset(
        user=user, name="USD cash pile", asset_type="fx", currency="USD", current_value=Decimal("0")
    )
    asset_services.post_asset_txn(
        user=user,
        asset_id=asset.id,
        mode="buy",
        amount=Decimal("100"),
        occurred_on=date.today(),
    )
    acc.refresh_from_db()
    asset.refresh_from_db()
    assert acc.balance == Decimal("500")
    assert asset.current_value == Decimal("100")


@pytest.mark.django_db
def test_asset_buy_with_link_cash_spends_account(user):
    acc = create_account(user=user, kind="other", name="Cash", currency="USD", initial_balance=Decimal("500"))
    asset = asset_services.create_asset(
        user=user, name="Gold", asset_type="gold", currency="USD", current_value=Decimal("0")
    )
    txn = asset_services.post_asset_txn(
        user=user,
        asset_id=asset.id,
        mode="buy",
        amount=Decimal("100"),
        occurred_on=date.today(),
        link_cash=True,
        account_id=acc.id,
    )
    acc.refresh_from_db()
    asset.refresh_from_db()
    assert acc.balance == Decimal("400")
    assert asset.current_value == Decimal("100")
    assert txn.linked_transaction_id
    assert txn.linked_transaction.source_type == "asset_txn"
