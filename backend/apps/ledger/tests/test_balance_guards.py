from datetime import date
from decimal import Decimal

import pytest

from apps.accounts.models import User
from apps.ledger.models import TransactionType
from apps.ledger.services.accounts import create_account
from apps.ledger.services.categories import seed_default_categories
from apps.ledger.services.transactions import create_expense_income, create_transfer
from apps.utils import error_codes
from apps.utils.exceptions import AppError


@pytest.fixture
def user(db):
    u = User.objects.create_user(email="guards@ledgermind.app", password="password123")
    seed_default_categories(user=u)
    return u


@pytest.mark.django_db
def test_expense_rejects_insufficient_balance(user):
    acc = create_account(
        user=user, kind="other", name="Cash", currency="AMD", initial_balance=Decimal("50")
    )
    with pytest.raises(AppError) as exc:
        create_expense_income(
            user=user,
            txn_type=TransactionType.EXPENSE,
            amount=Decimal("100"),
            account_id=acc.id,
            occurred_on=date.today(),
        )
    assert exc.value.code == error_codes.INSUFFICIENT_BALANCE
    acc.refresh_from_db()
    assert acc.balance == Decimal("50")


@pytest.mark.django_db
def test_transfer_respects_track_balance_false(user):
    src = create_account(
        user=user,
        kind="other",
        name="Off",
        currency="AMD",
        initial_balance=Decimal("0"),
        track_balance=False,
    )
    dst = create_account(
        user=user, kind="other", name="On", currency="AMD", initial_balance=Decimal("10")
    )
    create_transfer(
        user=user,
        amount=Decimal("25"),
        from_account_id=src.id,
        to_account_id=dst.id,
        occurred_on=date.today(),
    )
    src.refresh_from_db()
    dst.refresh_from_db()
    assert src.balance == Decimal("0")
    assert dst.balance == Decimal("35")


@pytest.mark.django_db
def test_transfer_rejects_insufficient_on_tracked_source(user):
    a = create_account(
        user=user, kind="other", name="A", currency="AMD", initial_balance=Decimal("10")
    )
    b = create_account(
        user=user, kind="other", name="B", currency="AMD", initial_balance=Decimal("0")
    )
    with pytest.raises(AppError) as exc:
        create_transfer(
            user=user,
            amount=Decimal("40"),
            from_account_id=a.id,
            to_account_id=b.id,
            occurred_on=date.today(),
        )
    assert exc.value.code == error_codes.INSUFFICIENT_BALANCE
