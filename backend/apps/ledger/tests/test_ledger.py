import pytest
from decimal import Decimal
from datetime import date

from apps.accounts.models import User
from apps.ledger.models import AccountBook, TransactionType
from apps.ledger.services.accounts import create_account
from apps.ledger.services.categories import seed_default_categories
from apps.ledger.services.transactions import create_expense_income, create_transfer
from apps.utils.exceptions import AppError


@pytest.fixture
def user(db):
    u = User.objects.create_user(email="test@ledgermind.app", password="password123")
    seed_default_categories(user=u)
    return u


@pytest.mark.django_db
def test_initial_balance_and_expense(user):
    acc = create_account(
        user=user,
        kind="other",
        name="Cash",
        currency="AMD",
        initial_balance=Decimal("1000.00"),
    )
    acc.refresh_from_db()
    assert acc.balance == Decimal("1000.00")
    create_expense_income(
        user=user,
        txn_type=TransactionType.EXPENSE,
        amount=Decimal("250.00"),
        account_id=acc.id,
        occurred_on=date.today(),
        title="Coffee",
    )
    acc.refresh_from_db()
    assert acc.balance == Decimal("750.00")


@pytest.mark.django_db
def test_same_currency_transfer(user):
    a = create_account(user=user, kind="other", name="A", currency="EUR", initial_balance=Decimal("100"))
    b = create_account(user=user, kind="other", name="B", currency="EUR", initial_balance=Decimal("0"))
    create_transfer(
        user=user,
        amount=Decimal("40"),
        from_account_id=a.id,
        to_account_id=b.id,
        occurred_on=date.today(),
    )
    a.refresh_from_db()
    b.refresh_from_db()
    assert a.balance == Decimal("60")
    assert b.balance == Decimal("40")


@pytest.mark.django_db
def test_cross_currency_transfer_rejected(user):
    a = create_account(user=user, kind="other", name="AMD", currency="AMD", initial_balance=Decimal("100"))
    b = create_account(user=user, kind="other", name="EUR", currency="EUR", initial_balance=Decimal("0"))
    with pytest.raises(AppError):
        create_transfer(
            user=user,
            amount=Decimal("10"),
            from_account_id=a.id,
            to_account_id=b.id,
            occurred_on=date.today(),
        )
