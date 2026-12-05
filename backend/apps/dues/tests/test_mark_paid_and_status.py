from datetime import date
from decimal import Decimal

import pytest

from apps.accounts.models import User
from apps.dues.models import Cheque, InstallmentPlan
from apps.dues.services import cash_link, cheques as cheque_services
from apps.dues.services import installments as installment_services
from apps.ledger.services.accounts import create_account
from apps.ledger.services.categories import seed_default_categories
from apps.reports.services import aggregates


@pytest.fixture
def user(db):
    u = User.objects.create_user(email="markpaid@ledgermind.app", password="password123")
    seed_default_categories(user=u)
    return u


@pytest.mark.django_db
def test_mark_installment_paid_no_cash_move(user):
    acc = create_account(
        user=user, kind="other", name="Cash", currency="AMD", initial_balance=Decimal("5000")
    )
    plan = installment_services.create_installment(
        user=user,
        title="Rent",
        installment_amount=Decimal("100"),
        count=3,
        start_date=date.today(),
        direction=InstallmentPlan.Direction.PAYABLE,
    )
    cash_link.mark_installment_paid(user=user, plan_id=plan.id)
    plan.refresh_from_db()
    acc.refresh_from_db()
    assert plan.paid_count == 1
    assert acc.balance == Decimal("5000")


@pytest.mark.django_db
def test_cheque_status_update(user):
    cheque = cheque_services.create_cheque(
        user=user,
        amount=Decimal("50"),
        currency="AMD",
        due_date=date.today(),
        direction=Cheque.Direction.PAYABLE,
        party_name="Ali",
    )
    updated = cheque_services.update_cheque_status(
        user=user, cheque_id=cheque.id, status=Cheque.Status.AT_BANK
    )
    assert updated.status == Cheque.Status.AT_BANK


@pytest.mark.django_db
def test_party_transfer_excluded_from_pnl(user):
    from apps.dues.services import parties as party_services
    from apps.dues.services import party_ledger

    acc = create_account(
        user=user, kind="other", name="Cash", currency="AMD", initial_balance=Decimal("5000")
    )
    party = party_services.create_party(user=user, name="Hossein", currency="AMD")
    party_ledger.pay_party(
        user=user,
        party_id=party.id,
        account_id=acc.id,
        amount=Decimal("200"),
        occurred_on=date.today(),
    )
    # expense total for today should not include party_transfer
    today = date.today()
    report = aggregates.month_report(user=user, year=today.year, month=today.month, kind="expense", currency="AMD")
    assert Decimal(report["expense_total"]) == Decimal("0") and report["transaction_count"] == 0
