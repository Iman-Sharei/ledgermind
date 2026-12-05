from datetime import datetime, time, timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.dues.models import Cheque, Note, Reminder
from apps.dues.services.installments import create_installment
from apps.ledger.services.transactions import create_expense_income, create_transfer
from apps.utils import error_codes

TODAY = timezone.localdate()
FIRST = TODAY.replace(day=1)


def _aware(day, hour=9):
    return timezone.make_aware(datetime.combine(day, time(hour, 0)))


@pytest.fixture
def busy_day(user, make_account, category):
    main = make_account(user, name="Main", balance="10000")
    card = make_account(user, name="Card", balance="10000")
    create_expense_income(user=user, txn_type="expense", amount=Decimal("100"), account_id=main.id, category_id=category("Café").id, occurred_on=FIRST, title="Coffee")
    create_expense_income(user=user, txn_type="expense", amount=Decimal("50"), account_id=card.id, occurred_on=FIRST, title="Snack")
    create_transfer(user=user, amount=Decimal("10"), from_account_id=main.id, to_account_id=card.id, occurred_on=FIRST)
    create_expense_income(user=user, txn_type="expense", amount=Decimal("70"), account_id=main.id, occurred_on=FIRST + timedelta(days=1), title="Other day")
    Note.objects.create(user=user, title="Written that day", occurred_on=FIRST)
    Note.objects.create(user=user, title="Reminds that day", occurred_on=FIRST - timedelta(days=40), reminder_on=FIRST)
    Note.objects.create(user=user, title="Both", occurred_on=FIRST + timedelta(days=2), reminder_on=FIRST + timedelta(days=2))
    Reminder.objects.create(user=user, title="Call bank", due_at=_aware(FIRST, 23))
    Reminder.objects.create(user=user, title="Tomorrow", due_at=_aware(FIRST + timedelta(days=1), 0))
    Cheque.objects.create(user=user, amount=Decimal("300"), due_date=FIRST, direction="payable", party="Landlord")
    plan = create_installment(user=user, title="Phone", installment_amount=Decimal("200"), count=3, start_date=FIRST)
    return main, card, plan


@pytest.mark.django_db
def test_day_agenda_has_everything_on_that_day(api, busy_day):
    main, card, plan = busy_day
    body = api.get(f"/api/dues/day/?date={FIRST}").json()
    assert {t["title"] for t in body["transactions"] if t["type"] != "initial"} >= {"Coffee", "Snack"}
    assert "Other day" not in {t["title"] for t in body["transactions"]}
    assert {n["title"] for n in body["notes"]} == {"Written that day", "Reminds that day"}
    assert [r["title"] for r in body["reminders"]] == ["Call bank"]  # local day boundaries: 23:00 in, next 00:00 out
    assert [c["party"] for c in body["cheques"]] == ["Landlord"]
    assert [(i["plan_id"], i["step"], i["due_date"]) for i in body["installments"]] == [(plan.id, 1, FIRST.isoformat())]


@pytest.mark.django_db
def test_day_agenda_for_one_account_and_ownership(api, busy_day, other_user, make_account):
    main, card, _ = busy_day
    body = api.get(f"/api/dues/day/?date={FIRST}&account_id={card.id}").json()
    expenses = {t["title"] for t in body["transactions"] if t["type"] == "expense"}
    assert expenses == {"Snack"} and any(t["type"] == "transfer" for t in body["transactions"])  # the transfer into Card counts
    theirs = make_account(other_user, name="Theirs")
    res = api.get(f"/api/dues/day/?date={FIRST}&account_id={theirs.id}")
    assert res.status_code == 404 and res.json()["code"] == error_codes.ACCOUNT_NOT_FOUND
    assert api.get("/api/dues/day/").status_code == 400  # date is required


@pytest.mark.django_db
def test_month_calendar_marks_busy_days(api, busy_day):
    body = api.get(f"/api/dues/calendar/?year={FIRST.year}&month={FIRST.month}").json()
    days = {d["date"]: d for d in body["days"]}
    first = days[FIRST.isoformat()]
    assert (first["notes"], first["reminders"], first["cheques"], first["installments"]) == (2, 1, 1, 1)
    assert first["transactions"] >= 3  # coffee, snack, transfer (+ opening balances when created today)
    assert days[(FIRST + timedelta(days=2)).isoformat()]["notes"] == 1  # written and reminding that day: once
    assert days[(FIRST + timedelta(days=1)).isoformat()]["reminders"] == 1
    next_month = (FIRST + timedelta(days=32)).replace(day=1)
    later = api.get(f"/api/dues/calendar/?year={next_month.year}&month={next_month.month}").json()
    assert [d["installments"] for d in later["days"] if d["installments"]] == [1]  # step 2 of the plan


@pytest.mark.django_db
def test_home_recent_list_for_one_account(api, busy_day, other_user, make_account):
    main, card, _ = busy_day
    recent = api.get(f"/api/ledger/home/?account_id={card.id}").json()["recent_transactions"]
    assert {t["title"] for t in recent if t["type"] == "expense"} == {"Snack"} and any(t["type"] == "transfer" for t in recent)
    theirs = make_account(other_user, name="Theirs")
    assert api.get(f"/api/ledger/home/?account_id={theirs.id}").status_code == 404
    assert len(api.get("/api/ledger/home/").json()["recent_transactions"]) >= 5
