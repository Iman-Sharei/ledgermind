from datetime import date
from decimal import Decimal

import pytest

from apps.accounts.models import User
from apps.dues.models import Cheque, InstallmentPlan
from apps.dues.services import cash_link, cheques as cheque_services
from apps.dues.services import installments as installment_services
from apps.ledger.models import TransactionType
from apps.ledger.services.accounts import create_account
from apps.ledger.services.categories import seed_default_categories
from apps.ledger.services.transactions import create_expense_income


@pytest.fixture
def user(db):
    u = User.objects.create_user(email="cashlink@ledgermind.app", password="password123")
    seed_default_categories(user=u)
    return u


@pytest.mark.django_db
def test_cheque_alone_does_not_change_balance(user):
    acc = create_account(
        user=user,
        kind="other",
        name="Cash",
        currency="AMD",
        initial_balance=Decimal("1000"),
    )
    cheque_services.create_cheque(
        user=user,
        amount=Decimal("200"),
        currency="AMD",
        due_date=date.today(),
        direction=Cheque.Direction.PAYABLE,
        party_name="Ali",
    )
    acc.refresh_from_db()
    assert acc.balance == Decimal("1000")


@pytest.mark.django_db
def test_link_cheque_posts_expense_without_changing_status(user):
    """Poolaki: status is independent «تغییر وضعیت»; link-cash only posts P&L."""
    acc = create_account(
        user=user,
        kind="other",
        name="Cash",
        currency="AMD",
        initial_balance=Decimal("1000"),
    )
    cheque = cheque_services.create_cheque(
        user=user,
        amount=Decimal("200"),
        currency="AMD",
        due_date=date.today(),
        direction=Cheque.Direction.PAYABLE,
        party_name="Ali",
        status=Cheque.Status.IN_PROGRESS,
    )
    linked = cash_link.link_cheque_to_cash(user=user, cheque_id=cheque.id, account_id=acc.id)
    acc.refresh_from_db()
    assert acc.balance == Decimal("800")
    assert linked.status == Cheque.Status.IN_PROGRESS
    assert linked.linked_transaction_id
    assert linked.linked_transaction.type == TransactionType.EXPENSE
    assert linked.linked_transaction.source_type == "cheque"
    assert linked.linked_transaction.source_id == cheque.id


@pytest.mark.django_db
def test_installment_pay_cash_increments_and_posts(user):
    acc = create_account(
        user=user,
        kind="other",
        name="Cash",
        currency="AMD",
        initial_balance=Decimal("1000"),
    )
    plan = installment_services.create_installment(
        user=user,
        title="Phone",
        installment_amount=Decimal("100"),
        count=3,
        start_date=date.today(),
        direction=InstallmentPlan.Direction.PAYABLE,
    )
    plan, txn = cash_link.pay_installment_with_cash(user=user, plan_id=plan.id, account_id=acc.id)
    acc.refresh_from_db()
    assert plan.paid_count == 1
    assert acc.balance == Decimal("900")
    assert txn.source_type == "installment"
    assert txn.type == TransactionType.EXPENSE


@pytest.mark.django_db
def test_track_balance_false_records_without_mutating(user):
    acc = create_account(
        user=user,
        kind="other",
        name="Off-books",
        currency="AMD",
        initial_balance=Decimal("0"),
        track_balance=False,
    )
    create_expense_income(
        user=user,
        txn_type=TransactionType.EXPENSE,
        amount=Decimal("50"),
        account_id=acc.id,
        occurred_on=date.today(),
        title="ghost",
    )
    acc.refresh_from_db()
    assert acc.balance == Decimal("0")
