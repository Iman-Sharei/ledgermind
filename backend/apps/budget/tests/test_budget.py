from datetime import date
from decimal import Decimal

import pytest

from apps.accounts.models import User
from apps.budget.services import budget as budget_services
from apps.ledger.models import Category, CategoryKind, TransactionType
from apps.ledger.services.accounts import create_account
from apps.ledger.services.categories import create_category, seed_default_categories
from apps.ledger.services.transactions import create_expense_income
from apps.utils.exceptions import AppError


@pytest.fixture
def user(db):
    u = User.objects.create_user(email="budget@ledgermind.app", password="password123")
    seed_default_categories(user=u)
    return u


@pytest.mark.django_db
def test_budget_progress_includes_child_category_spend(user):
    today = date.today()
    parent = Category.objects.filter(user=user, kind=CategoryKind.EXPENSE, parent__isnull=True).first()
    child = create_category(
        user=user, kind=CategoryKind.EXPENSE, name="Cafe sub", parent_id=parent.id
    )
    acc = create_account(
        user=user, kind="other", name="Cash", currency="AMD", initial_balance=Decimal("1000")
    )
    budget_services.upsert_budget(
        user=user,
        category_id=parent.id,
        year=today.year,
        month=today.month,
        limit_amount=Decimal("200"),
        currency="AMD",
    )
    create_expense_income(
        user=user,
        txn_type=TransactionType.EXPENSE,
        amount=Decimal("50"),
        account_id=acc.id,
        category_id=child.id,
        occurred_on=today,
        title="Latte",
    )
    rows = budget_services.month_budget_progress(user=user, year=today.year, month=today.month)
    assert len(rows) == 1
    assert rows[0]["spent"] == "50.00"
    assert rows[0]["remaining"] == "150.00"
    assert rows[0]["progress"] == 0.25


@pytest.mark.django_db
def test_budget_account_scope(user):
    today = date.today()
    parent = Category.objects.filter(user=user, kind=CategoryKind.EXPENSE, parent__isnull=True).first()
    a = create_account(
        user=user, kind="other", name="A", currency="AMD", initial_balance=Decimal("500")
    )
    b = create_account(
        user=user, kind="other", name="B", currency="AMD", initial_balance=Decimal("500")
    )
    budget_services.upsert_budget(
        user=user,
        category_id=parent.id,
        year=today.year,
        month=today.month,
        limit_amount=Decimal("100"),
        currency="AMD",
        account_id=a.id,
    )
    create_expense_income(
        user=user,
        txn_type=TransactionType.EXPENSE,
        amount=Decimal("30"),
        account_id=a.id,
        category_id=parent.id,
        occurred_on=today,
    )
    create_expense_income(
        user=user,
        txn_type=TransactionType.EXPENSE,
        amount=Decimal("40"),
        account_id=b.id,
        category_id=parent.id,
        occurred_on=today,
    )
    rows = budget_services.month_budget_progress(user=user, year=today.year, month=today.month)
    assert rows[0]["spent"] == "30.00"


@pytest.mark.django_db
def test_budget_rejects_non_positive_limit(user):
    parent = Category.objects.filter(user=user, kind=CategoryKind.EXPENSE, parent__isnull=True).first()
    with pytest.raises(AppError):
        budget_services.upsert_budget(
            user=user,
            category_id=parent.id,
            year=2026,
            month=11,
            limit_amount=Decimal("0"),
            currency="AMD",
        )
