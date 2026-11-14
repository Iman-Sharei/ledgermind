from datetime import date
from decimal import Decimal

import pytest

from apps.accounts.models import User
from apps.ledger.models import TransactionType
from apps.ledger.services.accounts import create_account
from apps.ledger.services.categories import seed_default_categories
from apps.ledger.services.transactions import create_expense_income, update_expense_income


@pytest.fixture
def user(db):
    u = User.objects.create_user(email="upd@ledgermind.app", password="password123")
    seed_default_categories(user=u)
    return u


@pytest.mark.django_db
def test_update_expense_rebalances(user):
    acc = create_account(
        user=user,
        kind="other",
        name="Cash",
        currency="AMD",
        initial_balance=Decimal("1000"),
    )
    txn = create_expense_income(
        user=user,
        txn_type=TransactionType.EXPENSE,
        amount=Decimal("100"),
        account_id=acc.id,
        occurred_on=date.today(),
        title="A",
    )
    acc.refresh_from_db()
    assert acc.balance == Decimal("900")

    new_txn = update_expense_income(user=user, txn_id=txn.id, amount=Decimal("250"), title="B")
    acc.refresh_from_db()
    assert acc.balance == Decimal("750")
    assert new_txn.title == "B"
    assert new_txn.amount == Decimal("250")
