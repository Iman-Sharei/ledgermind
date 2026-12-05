from datetime import date
from decimal import Decimal

import pytest

from apps.assets.models import AssetTransaction, NonCashAsset
from apps.ledger.models import AccountBook, Transaction
from apps.utils import error_codes

TODAY = date.today().isoformat()


def _asset(api, **extra):
    return api.post("/api/assets/", {"name": "Gold", "asset_type": "gold", "currency": "AMD", "current_value": "1000", **extra}, format="json")


def _txn(api, asset_id, **extra):
    return api.post("/api/assets/transactions/", {"asset_id": asset_id, "mode": "buy", "amount": "100", "occurred_on": TODAY, **extra}, format="json")


@pytest.mark.django_db
def test_sell_more_than_value_rejected_atomically(api):
    aid = _asset(api).json()["id"]
    resp = _txn(api, aid, mode="sell", amount="1000.01")
    assert resp.status_code == 400 and resp.json()["code"] == error_codes.ASSET_SELL_EXCEEDS_VALUE
    assert NonCashAsset.objects.get(id=aid).current_value == Decimal("1000.00")
    assert not AssetTransaction.objects.exists()


@pytest.mark.django_db
def test_link_cash_guards_roll_back_value(api, user, make_account):
    eur = make_account(user, name="EUR", currency="EUR", balance="5000")
    aid = _asset(api).json()["id"]
    no_account = _txn(api, aid, link_cash=True)
    assert no_account.status_code == 400 and no_account.json()["code"] == error_codes.ACCOUNT_REQUIRED_FOR_CASH_LINK
    mismatch = _txn(api, aid, link_cash=True, account_id=eur.id)
    assert mismatch.status_code == 400 and mismatch.json()["code"] == error_codes.CURRENCY_MISMATCH
    assert NonCashAsset.objects.get(id=aid).current_value == Decimal("1000.00")
    assert AccountBook.objects.get(id=eur.id).balance == Decimal("5000.00")


@pytest.mark.django_db
def test_buy_with_cash_needs_funds(api, user, make_account):
    acc = make_account(user, balance="50")
    aid = _asset(api).json()["id"]
    resp = _txn(api, aid, link_cash=True, account_id=acc.id)
    assert resp.status_code == 400 and resp.json()["code"] == error_codes.INSUFFICIENT_BALANCE
    assert NonCashAsset.objects.get(id=aid).current_value == Decimal("1000.00")


@pytest.mark.django_db
def test_summary_is_per_currency(api, user):
    _asset(api)
    _asset(api, name="Car", currency="EUR", current_value="20000")
    body = api.get("/api/assets/summary/").json()
    assert body["total_by_currency"] == {"AMD": "1000.00", "EUR": "20000.00"}
    assert (body["total_currency"], body["total_value"]) == ("AMD", "1000.00")  # display currency, not 21000


@pytest.mark.django_db
def test_revalue_delete_and_validation(api, user, make_account):
    acc = make_account(user, balance="1000")
    assert _asset(api, current_value="-1").status_code == 400
    assert _asset(api, currency="BTC").status_code == 400
    aid = _asset(api).json()["id"]
    assert api.patch(f"/api/assets/{aid}/", {"current_value": "1500"}, format="json").json()["current_value"] == "1500.00"
    assert api.patch(f"/api/assets/{aid}/", {"current_value": "-5"}, format="json").status_code == 400
    _txn(api, aid, mode="sell", amount="500", link_cash=True, account_id=acc.id)
    assert AccountBook.objects.get(id=acc.id).balance == Decimal("1500.00")
    assert len(api.get(f"/api/assets/transactions/?asset_id={aid}").json()) == 1
    assert api.delete(f"/api/assets/{aid}/").status_code == 204
    cash = Transaction.objects.get(user=user, type="income")
    assert (cash.source_type, cash.source_id) == ("", None)


@pytest.mark.django_db
def test_assets_idor(api, other_user):
    theirs = NonCashAsset.objects.create(user=other_user, name="X", asset_type="x", current_value=Decimal("10"))
    assert api.get(f"/api/assets/{theirs.id}/").status_code == 404
    assert api.patch(f"/api/assets/{theirs.id}/", {"name": "pwn"}, format="json").status_code == 404
    assert api.delete(f"/api/assets/{theirs.id}/").status_code == 404
    assert _txn(api, theirs.id).status_code == 404
    assert api.get("/api/assets/summary/").json()["total_by_currency"] == {}
