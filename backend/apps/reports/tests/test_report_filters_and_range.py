from datetime import timedelta
from decimal import Decimal
from io import BytesIO

import pytest
from django.utils import timezone
from openpyxl import load_workbook

from apps.ledger.services.transactions import create_expense_income, create_transfer
from apps.utils import error_codes

TODAY = timezone.localdate()
FIRST = TODAY.replace(day=1)
LAST_MONTH = FIRST - timedelta(days=1)


def _spend(user, acc, cat, amount, day, title=""):
    return create_expense_income(user=user, txn_type="expense", amount=Decimal(amount), account_id=acc.id, category_id=cat.id, occurred_on=day, title=title)


@pytest.fixture
def two_accounts(user, make_account, category):
    main = make_account(user, name="Main", balance="100000")
    card = make_account(user, name="Card", balance="100000")
    _spend(user, main, category("Groceries"), "3000", FIRST)
    _spend(user, card, category("Taxi"), "700", FIRST, "Bolt")
    _spend(user, card, category("Taxi"), "300", FIRST, "Yandex Go")
    _spend(user, card, category("Taxi"), "200", LAST_MONTH, "Bolt")
    return main, card


@pytest.mark.django_db
def test_month_report_for_one_account(api, user, other_user, make_account, two_accounts):
    main, card = two_accounts
    everything = api.get("/api/reports/month/").json()
    only_card = api.get(f"/api/reports/month/?account_id={card.id}").json()
    assert (everything["expense_total"], only_card["expense_total"]) == ("4000.00", "1000.00")
    assert only_card["account_id"] == card.id and [b["name"] for b in only_card["breakdown"]] == ["Transport"]
    assert only_card["diff_vs_prev"] == "800.00" and only_card["transaction_count"] == 2
    theirs = make_account(other_user, name="Theirs")
    res = api.get(f"/api/reports/month/?account_id={theirs.id}")
    assert res.status_code == 404 and res.json()["code"] == error_codes.ACCOUNT_NOT_FOUND
    euro = make_account(user, name="Euro", currency="EUR", balance="50")
    assert api.get(f"/api/reports/month/?account_id={euro.id}").json()["currency"] == "EUR"  # the account's currency


@pytest.mark.django_db
def test_range_report_totals_series_and_previous_period(api, user, two_accounts, category):
    main, card = two_accounts
    start = LAST_MONTH - timedelta(days=4)
    _spend(user, main, category("Café"), "100", start - timedelta(days=1))  # in the previous equal period
    body = api.get(f"/api/reports/range/?date_from={start}&date_to={FIRST}").json()
    assert body["days"] == 6 and len(body["daily"]) == 6 and body["daily"][0]["date"] == start.isoformat()
    assert body["expense_total"] == "4200.00" and body["transaction_count"] == 4
    assert body["previous_period"] == {"date_from": (start - timedelta(days=6)).isoformat(), "date_to": (start - timedelta(days=1)).isoformat(), "total": "100.00"}
    assert body["diff_vs_prev"] == "4100.00"
    by_day = {d["date"]: d["total"] for d in body["daily"]}
    assert (by_day[LAST_MONTH.isoformat()], by_day[FIRST.isoformat()]) == ("200.00", "4000.00")
    assert {b["name"] for b in body["breakdown"]} == {"Food & Dining", "Transport"}
    card_only = api.get(f"/api/reports/range/?date_from={start}&date_to={FIRST}&account_id={card.id}").json()
    assert card_only["expense_total"] == "1200.00"


@pytest.mark.django_db
def test_range_report_rejects_bad_ranges(api, user):
    backwards = api.get(f"/api/reports/range/?date_from={TODAY}&date_to={TODAY - timedelta(days=1)}")
    too_long = api.get(f"/api/reports/range/?date_from={TODAY - timedelta(days=366)}&date_to={TODAY}")
    missing = api.get(f"/api/reports/range/?date_from={TODAY}")
    assert backwards.json()["code"] == too_long.json()["code"] == error_codes.REPORT_RANGE_INVALID
    assert missing.status_code == 400
    assert api.get(f"/api/reports/range/?date_from={TODAY - timedelta(days=365)}&date_to={TODAY}").status_code == 200  # 366 days is fine


@pytest.mark.django_db
def test_category_drill_groups_by_day_and_compares_months(api, user, two_accounts, category):
    main, card = two_accounts
    transport = category("Transport")
    body = api.get(f"/api/reports/categories/{transport.id}/").json()
    assert body["total"] == "1000.00" and len(body["transactions"]) == 2
    assert body["by_day"] == [{"date": FIRST.isoformat(), "total": "1000.00", "count": 2}]
    assert [c["total"] for c in body["compare_months"]] == ["0.00", "200.00", "1000.00"]
    assert api.get(f"/api/reports/categories/{transport.id}/?account_id={main.id}").json()["total"] == "0.00"


@pytest.mark.django_db
def test_statement_export_for_one_account_includes_its_transfers(api, user, two_accounts, make_account):
    main, card = two_accounts
    create_transfer(user=user, amount=Decimal("500"), from_account_id=main.id, to_account_id=card.id, occurred_on=FIRST)
    res = api.get(f"/api/reports/export/xlsx/?account_id={card.id}")
    assert res.status_code == 200
    wb = load_workbook(BytesIO(res.content))
    assert [r[0] for r in wb["Accounts"].iter_rows(min_row=2, values_only=True)] == ["Card"]
    rows = list(wb["Transactions"].iter_rows(min_row=2, values_only=True))
    assert {r[1] for r in rows} >= {"expense", "transfer"} and all(r[5] != "−3000.00" for r in rows)  # Main's groceries excluded
    assert list(wb["Summary"].iter_rows(values_only=True))[6][1] == "1000.00"  # Expense line: Card only
