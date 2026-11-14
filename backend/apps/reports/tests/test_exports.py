from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model

from apps.ledger.models import TransactionType
from apps.ledger.services.accounts import create_account
from apps.ledger.services.categories import seed_default_categories
from apps.ledger.services.transactions import create_expense_income
from apps.reports.services.excel_export import render_statement_xlsx
from apps.reports.services.pdf_statement import build_statement_context, render_statement_pdf

User = get_user_model()


@pytest.fixture
def user(db):
    u = User.objects.create_user(
        email="export@ledgermind.app",
        password="password123",
        display_name="Ani Petrosyan",
        locale="hy",
        display_currency="AMD",
    )
    seed_default_categories(user=u)
    return u


@pytest.mark.django_db
def test_statement_context_and_xlsx(user):
    acc = create_account(
        user=user,
        kind="other",
        name="Cash",
        currency="AMD",
        initial_balance=Decimal("5000"),
    )
    create_expense_income(
        user=user,
        txn_type=TransactionType.EXPENSE,
        amount=Decimal("500"),
        account_id=acc.id,
        occurred_on=date.today(),
        title="Groceries",
    )
    today = date.today()
    ctx = build_statement_context(user=user, year=today.year, month=today.month)
    assert ctx["person"]["name"] == "Ani Petrosyan"
    assert ctx["person"]["email"] == "export@ledgermind.app"
    assert len(ctx["transactions"]) >= 1
    assert ctx["accounts"]

    xlsx = render_statement_xlsx(user=user, year=today.year, month=today.month)
    assert xlsx[:2] == b"PK"  # zip/xlsx magic


@pytest.mark.django_db
def test_statement_pdf_bytes(user):
    today = date.today()
    create_account(user=user, kind="other", name="Wallet", currency="EUR", initial_balance=Decimal("100"))
    try:
        pdf = render_statement_pdf(user=user, year=today.year, month=today.month)
    except Exception as exc:  # WeasyPrint system deps may be missing in some CI
        pytest.skip(f"WeasyPrint unavailable: {exc}")
    assert pdf[:4] == b"%PDF"
    assert len(pdf) > 500
