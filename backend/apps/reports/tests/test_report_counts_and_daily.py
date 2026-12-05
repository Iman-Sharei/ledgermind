from datetime import date
from decimal import Decimal

import pytest

from apps.ledger.services import transactions as txn_services
from apps.reports.services.aggregates import month_report

MONTH = date(2026, 3, 1)


@pytest.mark.django_db
def test_count_matches_totals_and_daily_series(user, make_account, category):
    main = make_account(user, name="Main", balance="1000")  # initial balance row: not income
    spare = make_account(user, name="Spare")
    cafe = category("Café")
    for day, amount in ((2, "10"), (2, "5"), (20, "7")):
        txn_services.create_expense_income(
            user=user, txn_type="expense", amount=Decimal(amount), account_id=main.id, category_id=cafe.id, occurred_on=MONTH.replace(day=day)
        )
    txn_services.create_transfer(user=user, amount=Decimal("1"), from_account_id=main.id, to_account_id=spare.id, occurred_on=MONTH.replace(day=3))
    report = month_report(user=user, year=2026, month=3, kind="expense", currency="AMD")
    assert report["transaction_count"] == 3  # the transfer and the opening balance are not counted
    assert len(report["daily"]) == 31
    assert (report["daily"][1]["total"], report["daily"][19]["total"], report["daily"][0]["total"]) == ("15.00", "7.00", "0.00")
