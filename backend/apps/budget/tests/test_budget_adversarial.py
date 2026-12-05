from datetime import date
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.ledger.services.transactions import create_expense_income
from apps.utils import error_codes

TODAY = timezone.localdate()


def _upsert(api, category_id, **extra):
    body = {"category_id": category_id, "year": TODAY.year, "month": TODAY.month, "limit_amount": "100", "currency": "AMD", **extra}
    return api.post("/api/budget/month/", body, format="json")


@pytest.mark.django_db
def test_budget_validation(api, user, other_user, make_account, category):
    eur = make_account(user, name="EUR", currency="EUR")
    income = _upsert(api, category("Salary", "income").id)
    assert income.status_code == 400 and income.json()["code"] == error_codes.BUDGET_CATEGORY_NOT_EXPENSE
    mismatch = _upsert(api, category("Café").id, account_id=eur.id)
    assert mismatch.status_code == 400 and mismatch.json()["code"] == error_codes.CURRENCY_MISMATCH
    assert _upsert(api, category("Café").id, limit_amount="0").status_code == 400
    assert _upsert(api, category("Café").id, month=13).status_code == 400
    theirs = other_user.categories.filter(kind="expense").first()
    assert _upsert(api, theirs.id).status_code == 404


@pytest.mark.django_db
def test_spend_counts_only_budget_currency_and_children(api, user, make_account, category):
    amd = make_account(user, name="AMD", balance="10000")
    eur = make_account(user, name="EUR", currency="EUR", balance="10000")
    food, cafe = category("Food & Dining"), category("Café")
    create_expense_income(user=user, txn_type="expense", amount=Decimal("30"), account_id=amd.id, category_id=cafe.id, occurred_on=TODAY)
    create_expense_income(user=user, txn_type="expense", amount=Decimal("999"), account_id=eur.id, category_id=cafe.id, occurred_on=TODAY)
    row = _upsert(api, food.id).json()
    assert (row["spent"], row["remaining"], row["over_limit"]) == ("30.00", "70.00", False)
    upsert_again = _upsert(api, food.id, limit_amount="20").json()
    assert upsert_again["id"] == row["id"] and upsert_again["over_limit"] is True


@pytest.mark.django_db
def test_month_view_defaults_and_bad_params(api):
    assert api.get("/api/budget/month/").status_code == 200
    assert api.get("/api/budget/month/?year=abc&month=1").status_code == 400
    assert api.get("/api/budget/month/?year=2026&month=0").status_code == 400


@pytest.mark.django_db
def test_budget_delete(api, user, other_user, category):
    bid = _upsert(api, category("Café").id).json()["id"]
    from apps.budget.models import BudgetLimit

    theirs = BudgetLimit.objects.create(user=other_user, category=other_user.categories.filter(kind="expense").first(), year=2026, month=1, limit_amount=Decimal("1"))
    assert api.delete(f"/api/budget/{theirs.id}/").status_code == 404
    assert api.delete(f"/api/budget/{bid}/").status_code == 204
    assert api.delete(f"/api/budget/{bid}/").status_code == 404


@pytest.mark.django_db
def test_projection_for_past_month_uses_full_month(api, user, make_account, category):
    acc = make_account(user, balance="1000")
    cafe = category("Café")
    create_expense_income(user=user, txn_type="expense", amount=Decimal("50"), account_id=acc.id, category_id=cafe.id, occurred_on=date(2025, 1, 10))
    row = _upsert(api, cafe.id, year=2025, month=1).json()
    assert row["projected_spent"] == "50.00" and row["projected_over_limit"] is False
