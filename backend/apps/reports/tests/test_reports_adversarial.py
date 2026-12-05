from decimal import Decimal
from io import BytesIO

import pytest
from django.utils import timezone
from openpyxl import load_workbook

from apps.ledger.services.transactions import create_expense_income
from apps.reports.services.pdf_statement import STATEMENT_HTML, _deny_url_fetcher, build_statement_context

TODAY = timezone.localdate()
YM = f"year={TODAY.year}&month={TODAY.month}"


@pytest.fixture
def ledger(user, make_account, category):
    amd = make_account(user, name="AMD", balance="100000")
    eur = make_account(user, name="EUR", currency="EUR", balance="1000")
    cafe = category("Café")
    create_expense_income(user=user, txn_type="expense", amount=Decimal("3000"), account_id=amd.id, category_id=cafe.id, occurred_on=TODAY)
    create_expense_income(user=user, txn_type="expense", amount=Decimal("700"), account_id=amd.id, occurred_on=TODAY, title="=HYPERLINK(\"http://evil\")")
    create_expense_income(user=user, txn_type="expense", amount=Decimal("12"), account_id=eur.id, category_id=cafe.id, occurred_on=TODAY)
    create_expense_income(user=user, txn_type="income", amount=Decimal("50"), account_id=eur.id, occurred_on=TODAY)
    return {"amd": amd, "eur": eur, "cafe": cafe}


@pytest.mark.django_db
@pytest.mark.parametrize("query", ["year=abc&month=1", "year=2026&month=13", "year=1990&month=1", "kind=bogus", "currency=BTC"])
def test_month_report_bad_params_400(api, query):
    assert api.get(f"/api/reports/month/?{query}").status_code == 400


@pytest.mark.django_db
def test_month_report_separates_currencies(api, ledger):
    amd = api.get(f"/api/reports/month/?{YM}&currency=AMD").json()
    assert (amd["currency"], amd["expense_total"], amd["income_total"]) == ("AMD", "3700.00", "0.00")
    names = {b["name"]: b["amount"] for b in amd["breakdown"]}
    assert names == {"Food & Dining": "3000.00", "Uncategorized": "700.00"}
    assert amd["totals_by_currency"]["EUR"] == {"income": "50.00", "expense": "12.00", "net": "38.00", "count": 2}
    eur = api.get(f"/api/reports/month/?{YM}&currency=EUR&kind=income").json()
    assert (eur["total"], eur["net"]) == ("50.00", "38.00")


@pytest.mark.django_db
def test_default_currency_follows_activity_when_display_currency_unused(api, user, make_account):
    eur = make_account(user, name="EUR", currency="EUR", balance="100")
    create_expense_income(user=user, txn_type="expense", amount=Decimal("10"), account_id=eur.id, occurred_on=TODAY)
    body = api.get(f"/api/reports/month/?{YM}").json()
    assert (body["currency"], body["expense_total"]) == ("EUR", "10.00")


@pytest.mark.django_db
def test_category_drill(api, ledger, other_user):
    body = api.get(f"/api/reports/categories/{ledger['cafe'].id}/?{YM}&currency=AMD").json()
    assert body["total"] == "3000.00" and len(body["transactions"]) == 1
    theirs = other_user.categories.first()
    assert api.get(f"/api/reports/categories/{theirs.id}/?{YM}").status_code == 404


@pytest.mark.django_db
def test_search_matches_category_and_is_scoped(api, ledger, other_user, make_account):
    acc = make_account(other_user, balance="100")
    create_expense_income(user=other_user, txn_type="expense", amount=Decimal("1"), account_id=acc.id, occurred_on=TODAY, title="Café secret")
    body = api.get("/api/reports/search/?q=café").json()
    assert body["count"] == 2  # two Café-category rows of mine; never the other user's


@pytest.mark.django_db
def test_xlsx_neutralises_formula_injection(api, ledger):
    resp = api.get(f"/api/reports/export/xlsx/?{YM}&currency=AMD")
    assert resp.status_code == 200
    wb = load_workbook(BytesIO(resp.content))
    titles = [row[2] for row in wb["Transactions"].iter_rows(min_row=2, values_only=True)]
    assert any(str(t).startswith("'=HYPERLINK") for t in titles)
    assert not any(str(t).startswith("=") for t in titles)


@pytest.mark.django_db
def test_pdf_context_escapes_markup_and_blocks_fetches(user, make_account):
    from django.template import Context, Template

    acc = make_account(user, balance="100")
    create_expense_income(user=user, txn_type="expense", amount=Decimal("1"), account_id=acc.id, occurred_on=TODAY, title='<img src="file:///etc/passwd">')
    html = Template(STATEMENT_HTML).render(Context(build_statement_context(user=user, year=TODAY.year, month=TODAY.month)))
    assert "<img" not in html and "&lt;img" in html
    with pytest.raises(ValueError):
        _deny_url_fetcher("file:///etc/passwd")


@pytest.mark.django_db
def test_exports_validate_params_and_are_audited(api, ledger, user):
    from actlog.models import ActLog

    assert api.get("/api/reports/export/pdf/?year=abc").status_code == 400
    assert api.post("/api/reports/export/", {"year": "x"}, format="json").status_code == 400
    api.get(f"/api/reports/export/xlsx/?{YM}")
    assert ActLog.objects.filter(user=user, action="REPORTS_STATEMENT_EXPORTED").exists()
