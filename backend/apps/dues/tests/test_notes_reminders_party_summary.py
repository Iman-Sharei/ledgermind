from datetime import date, datetime, UTC
from decimal import Decimal

import pytest

from apps.accounts.models import User
from apps.dues.services import notes as note_services
from apps.dues.services import parties as party_services
from apps.dues.services import party_ledger
from apps.dues.services import reminders as reminder_services
from apps.ledger.services.categories import seed_default_categories
from apps.utils.exceptions import AppError


@pytest.fixture
def user(db):
    u = User.objects.create_user(email="notesum@ledgermind.app", password="password123")
    seed_default_categories(user=u)
    return u


@pytest.mark.django_db
def test_create_note_requires_title(user):
    with pytest.raises(AppError):
        note_services.create_note(user=user, title="  ", occurred_on=date.today())


@pytest.mark.django_db
def test_create_note_and_list(user):
    note = note_services.create_note(
        user=user, title="Buy milk", occurred_on=date.today(), body="store"
    )
    rows = list(note_services.list_notes(user=user))
    assert rows[0].id == note.id
    assert rows[0].title == "Buy milk"


@pytest.mark.django_db
def test_create_reminder(user):
    rem = reminder_services.create_reminder(
        user=user,
        title="Pay rent",
        due_at=datetime(2026, 12, 1, 9, 0, tzinfo=UTC),
    )
    assert rem.is_done is False
    done = reminder_services.mark_reminder_done(user=user, reminder_id=rem.id)
    assert done.is_done is True


@pytest.mark.django_db
def test_party_summary_does_not_mix_currencies(user):
    party_services.create_party(user=user, name="AMD guy", currency="AMD")
    party_services.create_party(user=user, name="EUR gal", currency="EUR")
    # force balances without cash accounts (direct model for summary math)
    from apps.dues.models import Party

    Party.objects.filter(user=user, name="AMD guy").update(balance=Decimal("100"))
    Party.objects.filter(user=user, name="EUR gal").update(balance=Decimal("-40"))
    summary = party_ledger.party_list_summary(user=user)
    assert summary["net_balance"] is None
    assert summary["relation"] == "mixed"
    assert summary["net_by_currency"]["AMD"] == "100.00"
    assert summary["net_by_currency"]["EUR"] == "-40.00"


@pytest.mark.django_db
def test_notes_search_title_and_body_only_own(api, user, other_user):
    from apps.dues.services.notes import create_note

    create_note(user=user, title="Landlord", occurred_on=date(2026, 1, 1), body="call about rent")
    create_note(user=user, title="Gym", occurred_on=date(2026, 1, 2))
    create_note(user=other_user, title="Rent secrets", occurred_on=date(2026, 1, 3))
    assert [n["title"] for n in api.get("/api/dues/notes/?q=rent").json()] == ["Landlord"]
    assert len(api.get("/api/dues/notes/").json()) == 2
