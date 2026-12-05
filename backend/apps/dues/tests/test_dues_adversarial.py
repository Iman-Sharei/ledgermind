from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.dues.models import Cheque, InstallmentPlan, Reminder
from apps.dues.services import cash_link, installments as installment_services, parties as party_services
from apps.dues.services.reminders import generate_due_reminders
from apps.ledger.models import AccountBook, Transaction
from apps.settings_app.models import UserSettings
from apps.utils import error_codes

TODAY = timezone.localdate()


def _bal(acc):
    return AccountBook.objects.get(id=acc.id).balance


def _cheque(api, **extra):
    body = {"amount": "100", "currency": "AMD", "due_date": TODAY.isoformat(), "direction": "receivable", **extra}
    return api.post("/api/dues/cheques/", body, format="json")


def _plan(api, **extra):
    body = {"title": "Phone", "installment_amount": "50", "count": 3, "start_date": TODAY.isoformat(), **extra}
    return api.post("/api/dues/installments/", body, format="json")


# ---------------------------------------------------------------- parties


@pytest.mark.django_db
def test_party_crud_rules(api, user, make_account):
    created = api.post("/api/dues/parties/", {"name": "Ani", "currency": "AMD"}, format="json")
    assert created.status_code == 201
    pid = created.json()["id"]
    assert api.post("/api/dues/parties/", {"name": " ani "}, format="json").status_code == 409
    assert api.post("/api/dues/parties/", {"name": "Bad", "currency": "BTC"}, format="json").status_code == 400
    assert api.post("/api/dues/parties/", {"name": "   "}, format="json").status_code == 400

    acc = make_account(user, balance="100")
    api.post(f"/api/dues/parties/{pid}/pay/", {"account_id": acc.id, "amount": "30"}, format="json")
    locked_ccy = api.patch(f"/api/dues/parties/{pid}/", {"currency": "EUR"}, format="json")
    assert locked_ccy.status_code == 409 and locked_ccy.json()["code"] == error_codes.PARTY_HAS_BALANCE
    delete_open = api.delete(f"/api/dues/parties/{pid}/")
    assert delete_open.status_code == 409

    statement = api.get(f"/api/dues/parties/{pid}/").json()
    assert statement["total_paid"] == "30.00" and len(statement["transactions"]) == 1

    settle = api.post(f"/api/dues/parties/{pid}/settle/", {"account_id": acc.id}, format="json")
    assert settle.json()["balance"] == "0.00" and settle.json()["relation"] == "settled"
    assert _bal(acc) == Decimal("100.00")
    assert api.delete(f"/api/dues/parties/{pid}/").status_code == 204
    # history survives with the party detached
    assert Transaction.objects.filter(user=user, party__isnull=True, type="party_transfer").count() == 2


@pytest.mark.django_db
def test_party_pay_insufficient_balance_changes_nothing(api, user, make_account):
    acc = make_account(user, balance="10")
    party = party_services.create_party(user=user, name="Ani")
    resp = api.post(f"/api/dues/parties/{party.id}/pay/", {"account_id": acc.id, "amount": "11"}, format="json")
    assert resp.status_code == 400 and resp.json()["code"] == error_codes.INSUFFICIENT_BALANCE
    party.refresh_from_db()
    assert party.balance == Decimal("0.00") and _bal(acc) == Decimal("10.00")


@pytest.mark.django_db
def test_party_list_never_mixes_currencies(api, user, make_account):
    amd = make_account(user, name="AMD", balance="100")
    eur = make_account(user, name="EUR", currency="EUR", balance="100")
    a = party_services.create_party(user=user, name="A")
    b = party_services.create_party(user=user, name="B", currency="EUR")
    api.post(f"/api/dues/parties/{a.id}/pay/", {"account_id": amd.id, "amount": "10"}, format="json")
    api.post(f"/api/dues/parties/{b.id}/receive/", {"account_id": eur.id, "amount": "4"}, format="json")
    body = api.get("/api/dues/parties/").json()
    assert body["net_balance"] is None and body["relation"] == "mixed"
    assert body["net_by_currency"] == {"AMD": "10.00", "EUR": "-4.00"}


# ---------------------------------------------------------------- cheques


@pytest.mark.django_db
def test_cheque_validation(api):
    assert _cheque(api, amount="0").status_code == 400
    assert _cheque(api, currency="XYZ").status_code == 400
    assert _cheque(api, direction="sideways").status_code == 400
    assert _cheque(api, status="lost").status_code == 400
    ok = _cheque(api, party="Ani")
    assert ok.status_code == 201 and ok.json()["counterparty"] is not None


@pytest.mark.django_db
def test_cheque_link_cash_rules(api, user, make_account):
    amd = make_account(user, name="AMD", balance="0")
    eur = make_account(user, name="EUR", currency="EUR")
    cid = _cheque(api).json()["id"]

    mismatch = api.post(f"/api/dues/cheques/{cid}/link-cash/", {"account_id": eur.id}, format="json")
    assert mismatch.status_code == 400 and mismatch.json()["code"] == error_codes.CURRENCY_MISMATCH

    linked = api.post(f"/api/dues/cheques/{cid}/link-cash/", {"account_id": amd.id}, format="json")
    assert linked.status_code == 200 and linked.json()["status"] == "in_progress"
    assert _bal(amd) == Decimal("100.00")
    again = api.post(f"/api/dues/cheques/{cid}/link-cash/", {"account_id": amd.id}, format="json")
    assert again.status_code == 409 and again.json()["code"] == error_codes.CHEQUE_ALREADY_LINKED

    locked = api.patch(f"/api/dues/cheques/{cid}/", {"amount": "999"}, format="json")
    assert locked.status_code == 409
    assert api.patch(f"/api/dues/cheques/{cid}/", {"note": "fine"}, format="json").status_code == 200

    # bounced after posting → reverse the cash
    api.post(f"/api/dues/cheques/{cid}/status/", {"status": "bounced"}, format="json")
    unlinked = api.delete(f"/api/dues/cheques/{cid}/link-cash/")
    assert unlinked.status_code == 200 and unlinked.json()["linked_transaction"] is None
    assert _bal(amd) == Decimal("0.00")
    dead = api.post(f"/api/dues/cheques/{cid}/link-cash/", {"account_id": amd.id}, format="json")
    assert dead.status_code == 400 and dead.json()["code"] == error_codes.CHEQUE_NOT_CASHABLE
    assert api.delete(f"/api/dues/cheques/{cid}/link-cash/").status_code == 409


@pytest.mark.django_db
def test_payable_cheque_cash_needs_funds(api, user, make_account):
    acc = make_account(user, balance="50")
    cid = _cheque(api, direction="payable").json()["id"]
    resp = api.post(f"/api/dues/cheques/{cid}/link-cash/", {"account_id": acc.id}, format="json")
    assert resp.status_code == 400 and resp.json()["code"] == error_codes.INSUFFICIENT_BALANCE
    assert Cheque.objects.get(id=cid).linked_transaction_id is None


@pytest.mark.django_db
def test_cheque_delete_with_linked_cash(api, user, make_account):
    acc = make_account(user)
    cid = _cheque(api).json()["id"]
    api.post(f"/api/dues/cheques/{cid}/link-cash/", {"account_id": acc.id}, format="json")
    assert api.delete(f"/api/dues/cheques/{cid}/").status_code == 409
    assert api.delete(f"/api/dues/cheques/{cid}/?delete_linked_cash=true").status_code == 204
    assert _bal(acc) == Decimal("0.00")
    assert not Transaction.objects.filter(source_type="cheque").exists()


@pytest.mark.django_db
def test_deleting_linked_txn_from_ledger_unlinks_cheque(api, user, make_account):
    acc = make_account(user)
    cid = _cheque(api).json()["id"]
    txn_id = api.post(f"/api/dues/cheques/{cid}/link-cash/", {"account_id": acc.id}, format="json").json()["linked_transaction"]
    assert api.delete(f"/api/ledger/transactions/{txn_id}/").status_code == 204
    assert Cheque.objects.get(id=cid).linked_transaction_id is None


@pytest.mark.django_db
def test_cheque_filters(api):
    _cheque(api, due_date=(TODAY - timedelta(days=3)).isoformat())
    _cheque(api, status="cleared")
    assert len(api.get("/api/dues/cheques/?open_only=true").json()) == 1
    assert len(api.get("/api/dues/cheques/?status=cleared").json()) == 1
    assert api.get("/api/dues/cheques/?status=nope").status_code == 400


# ---------------------------------------------------------------- installments


def test_month_end_schedule_clamps_days():
    plan = InstallmentPlan(start_date=date(2024, 1, 31), interval="monthly", count=4, paid_count=0, installment_amount=Decimal("1"))
    assert [installment_services.due_date_for_step(plan, s) for s in (1, 2, 3, 4)] == [
        date(2024, 1, 31), date(2024, 2, 29), date(2024, 3, 31), date(2024, 4, 30)
    ]
    weekly = InstallmentPlan(start_date=date(2024, 1, 1), interval="weekly", count=3, paid_count=1, installment_amount=Decimal("1"))
    assert installment_services.next_due_date(weekly) == date(2024, 1, 8)
    yearly = InstallmentPlan(start_date=date(2024, 2, 29), interval="yearly", count=2, paid_count=1, installment_amount=Decimal("10"))
    assert installment_services.next_due_date(yearly) == date(2025, 2, 28)
    assert installment_services.monthly_equivalent(yearly) == Decimal("0.83")


@pytest.mark.django_db
def test_installment_lifecycle(api, user, make_account):
    acc = make_account(user, balance="100")
    eur = make_account(user, name="EUR", currency="EUR", balance="100")
    plan = _plan(api).json()
    assert plan["remaining_count"] == 3 and plan["next_due_date"] == TODAY.isoformat() and plan["remaining_amount"] == "150.00"
    pid = plan["id"]

    mismatch = api.post(f"/api/dues/installments/{pid}/pay-cash/", {"account_id": eur.id}, format="json")
    assert mismatch.status_code == 400 and mismatch.json()["code"] == error_codes.CURRENCY_MISMATCH

    paid = api.post(f"/api/dues/installments/{pid}/pay-cash/", {"account_id": acc.id}, format="json").json()
    assert paid["paid_count"] == 1 and paid["transaction"]["amount"] == "50.00"
    assert _bal(acc) == Decimal("50.00")

    api.post(f"/api/dues/installments/{pid}/mark-paid/")
    api.post(f"/api/dues/installments/{pid}/mark-paid/")
    full = api.post(f"/api/dues/installments/{pid}/mark-paid/")
    assert full.status_code == 409 and full.json()["code"] == error_codes.INSTALLMENT_FULLY_PAID
    done = api.get(f"/api/dues/installments/{pid}/").json()
    assert done["is_completed"] is True and done["next_due_date"] is None

    undo = api.post(f"/api/dues/installments/{pid}/unmark-paid/").json()
    assert undo["paid_count"] == 2
    shrink = api.patch(f"/api/dues/installments/{pid}/", {"count": 1}, format="json")
    assert shrink.status_code == 400 and shrink.json()["code"] == error_codes.INSTALLMENT_INVALID_COUNT

    assert api.delete(f"/api/dues/installments/{pid}/").status_code == 204
    txn = Transaction.objects.get(user=user, type="expense")
    assert (txn.source_type, txn.source_id) == ("", None)  # no dangling pointer
    assert _bal(acc) == Decimal("50.00")  # paid money stays paid


@pytest.mark.django_db
def test_installment_validation(api):
    assert _plan(api, count=0).status_code == 400
    assert _plan(api, count=601).status_code == 400
    assert _plan(api, installment_amount="-1").status_code == 400
    assert _plan(api, interval="daily").status_code == 400
    assert _plan(api, currency="BTC").status_code == 400
    assert api.post("/api/dues/installments/999/unmark-paid/").status_code == 404


# ---------------------------------------------------------------- notes / reminders / generator


@pytest.mark.django_db
def test_note_and_reminder_crud(api):
    note = api.post("/api/dues/notes/", {"title": "Rent", "occurred_on": TODAY.isoformat(), "reminder_on": TODAY.isoformat()}, format="json").json()
    assert api.patch(f"/api/dues/notes/{note['id']}/", {"reminder_on": None}, format="json").json()["reminder_on"] is None
    assert api.post("/api/dues/notes/", {"title": "   ", "occurred_on": TODAY.isoformat()}, format="json").status_code == 400
    assert api.delete(f"/api/dues/notes/{note['id']}/").status_code == 204

    rem = api.post("/api/dues/reminders/", {"title": "Call", "due_at": timezone.now().isoformat()}, format="json").json()
    done = api.patch(f"/api/dues/reminders/{rem['id']}/", {"is_done": True}, format="json").json()
    assert done["is_done"] is True
    assert len(api.get("/api/dues/reminders/?is_done=false").json()) == 0
    assert api.delete(f"/api/dues/reminders/{rem['id']}/").status_code == 204


@pytest.mark.django_db
def test_due_reminder_generator_is_idempotent_and_respects_toggles(user, make_account):
    plan = installment_services.create_installment(
        user=user, title="Loan", installment_amount=Decimal("10"), count=2, start_date=TODAY + timedelta(days=1), reminder_enabled=True
    )
    Cheque.objects.create(user=user, amount=Decimal("5"), due_date=TODAY + timedelta(days=2), direction="payable")
    Cheque.objects.create(user=user, amount=Decimal("5"), due_date=TODAY, direction="payable", status="cleared")
    from apps.dues.services.notes import create_note

    create_note(user=user, title="Insurance", occurred_on=TODAY, reminder_on=TODAY + timedelta(days=1))
    assert generate_due_reminders(user=user) == 3
    assert generate_due_reminders(user=user) == 0
    assert set(Reminder.objects.filter(user=user).values_list("source_type", flat=True)) == {"installment", "cheque", "note"}

    cash_link.mark_installment_paid(user=user, plan_id=plan.id)
    UserSettings.objects.filter(user=user).update(remind_installments=False, remind_cheques=False, remind_notes=False, remind_daily_transactions=True)
    assert generate_due_reminders(user=user) == 1  # only the daily nudge (no txn today)
    assert Reminder.objects.filter(user=user, source_type="daily").count() == 1


@pytest.mark.django_db
def test_hub_upcoming_counts(api, user):
    Cheque.objects.create(user=user, amount=Decimal("5"), due_date=TODAY - timedelta(days=1), direction="payable")
    Cheque.objects.create(user=user, amount=Decimal("5"), due_date=TODAY + timedelta(days=2), direction="receivable")
    installment_services.create_installment(user=user, title="L", installment_amount=Decimal("1"), count=2, start_date=TODAY - timedelta(days=40))
    up = api.get("/api/dues/hub/").json()["upcoming"]
    assert up["cheques_overdue"] == 1 and up["cheques_due"] == 1 and up["installments_overdue"] == 1


# ---------------------------------------------------------------- IDOR sweep


@pytest.mark.django_db
def test_dues_idor(api, user, other_user, make_account):
    mine = make_account(user, balance="100")
    party = party_services.create_party(user=other_user, name="X")
    cheque = Cheque.objects.create(user=other_user, amount=Decimal("5"), due_date=TODAY, direction="receivable")
    plan = installment_services.create_installment(user=other_user, title="L", installment_amount=Decimal("1"), count=2, start_date=TODAY)
    reminder = Reminder.objects.create(user=other_user, title="r", due_at=timezone.now())
    checks = [
        api.get(f"/api/dues/parties/{party.id}/"),
        api.patch(f"/api/dues/parties/{party.id}/", {"name": "p"}, format="json"),
        api.post(f"/api/dues/parties/{party.id}/pay/", {"account_id": mine.id, "amount": "1"}, format="json"),
        api.get(f"/api/dues/cheques/{cheque.id}/"),
        api.post(f"/api/dues/cheques/{cheque.id}/status/", {"status": "cleared"}, format="json"),
        api.post(f"/api/dues/cheques/{cheque.id}/link-cash/", {"account_id": mine.id}, format="json"),
        api.delete(f"/api/dues/cheques/{cheque.id}/"),
        api.post(f"/api/dues/installments/{plan.id}/mark-paid/"),
        api.post(f"/api/dues/installments/{plan.id}/pay-cash/", {"account_id": mine.id}, format="json"),
        api.patch(f"/api/dues/reminders/{reminder.id}/", {"is_done": True}, format="json"),
        _cheque(api, counterparty=party.id),
        _plan(api, party=party.id),
    ]
    assert [r.status_code for r in checks] == [404] * len(checks)
    assert _bal(mine) == Decimal("100.00")
    cheque.refresh_from_db()
    assert cheque.status == "in_progress"
