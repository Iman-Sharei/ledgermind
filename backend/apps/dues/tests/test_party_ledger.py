from datetime import date
from decimal import Decimal

import pytest

from apps.accounts.models import User
from apps.dues.models import Party
from apps.dues.services import parties as party_services
from apps.dues.services import party_ledger
from apps.ledger.models import TransactionType
from apps.ledger.services.accounts import create_account
from apps.ledger.services.categories import seed_default_categories


@pytest.fixture
def user(db):
    u = User.objects.create_user(email="partyled@ledgermind.app", password="password123")
    seed_default_categories(user=u)
    return u


@pytest.mark.django_db
def test_party_pay_decreases_cash_and_marks_creditor(user):
    acc = create_account(
        user=user, kind="other", name="Cash", currency="AMD", initial_balance=Decimal("5000")
    )
    party = party_services.create_party(user=user, name="Hossein", currency="AMD")
    txn = party_ledger.pay_party(
        user=user,
        party_id=party.id,
        account_id=acc.id,
        amount=Decimal("1000"),
        occurred_on=date.today(),
    )
    acc.refresh_from_db()
    party.refresh_from_db()
    assert acc.balance == Decimal("4000")
    assert party.balance == Decimal("1000")
    assert party.relation == Party.Relation.CREDITOR
    assert txn.type == TransactionType.PARTY_TRANSFER
    assert txn.source_type == "party_pay"


@pytest.mark.django_db
def test_settle_zeros_via_receive(user):
    acc = create_account(
        user=user, kind="other", name="Cash", currency="AMD", initial_balance=Decimal("5000")
    )
    party = party_services.create_party(user=user, name="Hossein", currency="AMD")
    party_ledger.pay_party(
        user=user, party_id=party.id, account_id=acc.id, amount=Decimal("1000"), occurred_on=date.today()
    )
    party_ledger.settle_party(user=user, party_id=party.id, account_id=acc.id)
    acc.refresh_from_db()
    party.refresh_from_db()
    assert party.balance == Decimal("0")
    assert party.relation == Party.Relation.SETTLED
    assert acc.balance == Decimal("5000")
