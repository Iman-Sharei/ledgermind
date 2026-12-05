"""FX pipeline: stored / fed rates, cross-currency transfers with fees, net worth, the agent's FX tip."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.agent_ui.services.insights import refresh_insights
from apps.dues.models import Cheque
from apps.ledger.models import AccountBook, FxRate, Transaction
from apps.ledger.services import fx
from apps.ledger.services import transactions as txn_services
from apps.utils import error_codes
from apps.utils.exceptions import AppError

TODAY = timezone.localdate()


def _rate(base, quote, value, days_ago=0):
    return FxRate.objects.create(base=base, quote=quote, rate=Decimal(value), as_of=TODAY - timedelta(days=days_ago))


def _bal(account):
    return AccountBook.objects.get(id=account.id).balance


@pytest.mark.django_db
def test_get_rate_direct_inverse_stale_and_identity(settings):
    settings.FX_RATE_MAX_AGE_DAYS = 7
    _rate("EUR", "AMD", "420", days_ago=1)
    _rate("USD", "AMD", "390", days_ago=30)  # too old
    assert fx.get_rate("EUR", "AMD").rate == Decimal("420")
    assert fx.get_rate("AMD", "EUR").rate == (Decimal("1") / Decimal("420")).quantize(fx.RATE_Q)
    assert fx.get_rate("USD", "AMD") is None
    assert fx.get_rate("AMD", "AMD").rate == Decimal("1")
    assert fx.convert(Decimal("10"), "EUR", "AMD") == Decimal("4200.00")


@pytest.mark.django_db
def test_refresh_rates_reads_any_json_feed(settings, monkeypatch):
    assert fx.refresh_rates() == 0  # no feed configured → no-op
    settings.FX_RATES_URL = "https://fx.example.test/latest/{base}"
    settings.FX_RATES_JSON_PATH = "data.rates"
    seen = []

    class Resp:
        def __init__(self, base):
            self.base = base

        def raise_for_status(self):
            return None

        def json(self):
            table = {"AMD": {"EUR": 0.0024, "USD": "0.0026", "XYZ": 9}, "EUR": {"AMD": 418.5, "USD": -1}}
            return {"data": {"rates": table.get(self.base, {})}}

    def fake_get(url, headers, timeout):
        seen.append(url)
        return Resp(url.rsplit("/", 1)[-1])

    monkeypatch.setattr("httpx.get", fake_get)
    assert fx.refresh_rates() == 3  # unsupported currency and a negative rate are ignored
    assert "https://fx.example.test/latest/AMD" in seen
    assert fx.get_rate("EUR", "AMD").rate == Decimal("418.5")


@pytest.mark.django_db
def test_cross_currency_transfer_received_amount_rate_or_stored_rate(user, make_account):
    eur = make_account(user, name="Euro", currency="EUR", balance="100")
    amd = make_account(user, name="Main", currency="AMD", balance="0")
    by_amount = txn_services.create_transfer(user=user, amount=Decimal("10"), from_account_id=eur.id, to_account_id=amd.id, occurred_on=TODAY, to_amount=Decimal("4150"))
    assert (by_amount.to_amount, by_amount.fx_rate) == (Decimal("4150.00"), Decimal("415.0000000000"))
    txn_services.create_transfer(user=user, amount=Decimal("10"), from_account_id=eur.id, to_account_id=amd.id, occurred_on=TODAY, fx_rate=Decimal("420"))
    _rate("EUR", "AMD", "410")
    stored = txn_services.create_transfer(user=user, amount=Decimal("10"), from_account_id=eur.id, to_account_id=amd.id, occurred_on=TODAY)
    assert stored.to_amount == Decimal("4100.00")
    assert (_bal(eur), _bal(amd)) == (Decimal("70.00"), Decimal("12450.00"))
    with pytest.raises(AppError) as bad_rate:
        txn_services.create_transfer(user=user, amount=Decimal("1"), from_account_id=eur.id, to_account_id=amd.id, occurred_on=TODAY, fx_rate=Decimal("-2"))
    assert bad_rate.value.code == error_codes.INVALID_AMOUNT


@pytest.mark.django_db
def test_transfer_fee_is_an_expense_and_deleting_the_transfer_reverses_everything(api, user, make_account):
    eur = make_account(user, name="Euro", currency="EUR", balance="100")
    amd = make_account(user, name="Main", currency="AMD", balance="0")
    resp = api.post(
        "/api/ledger/transfers/",
        {"amount": "50", "from_account_id": eur.id, "to_account_id": amd.id, "occurred_on": str(TODAY), "fx_rate": "420", "fee": "2"},
        format="json",
    )
    assert resp.status_code == 201 and resp.json()["to_amount"] == "21000.00"
    fee = Transaction.objects.get(user=user, source_type="transfer_fee")
    assert (fee.type, fee.amount, fee.source_id) == ("expense", Decimal("2.00"), resp.json()["id"])
    assert (_bal(eur), _bal(amd)) == (Decimal("48.00"), Decimal("21000.00"))
    poor = api.post(
        "/api/ledger/transfers/",
        {"amount": "48", "from_account_id": eur.id, "to_account_id": amd.id, "occurred_on": str(TODAY), "fx_rate": "420", "fee": "1"},
        format="json",
    )
    assert poor.status_code == 400 and poor.json()["code"] == error_codes.INSUFFICIENT_BALANCE  # amount + fee
    assert api.delete(f"/api/ledger/transactions/{resp.json()['id']}/").status_code == 204
    assert (_bal(eur), _bal(amd)) == (Decimal("100.00"), Decimal("0.00"))
    assert not Transaction.objects.filter(user=user, source_type="transfer_fee").exists()


@pytest.mark.django_db
def test_fx_rate_endpoint_and_net_worth(api, user, make_account):
    make_account(user, name="Main", currency="AMD", balance="100000")
    make_account(user, name="Euro", currency="EUR", balance="100")
    assert api.get("/api/ledger/fx-rate/?base=EUR&quote=AMD").json()["code"] == error_codes.FX_RATE_UNAVAILABLE
    assert api.get("/api/ledger/home/").json()["net_worth"] is None  # no rate → no made-up total
    _rate("EUR", "AMD", "420")
    body = api.get("/api/ledger/fx-rate/?base=AMD&quote=EUR").json()
    assert (body["base"], body["quote"]) == ("AMD", "EUR")
    assert api.get("/api/ledger/home/").json()["net_worth"] == {"currency": "AMD", "amount": "142000.00", "as_of": str(TODAY)}


@pytest.mark.django_db
def test_agent_fx_tip_covers_a_shortfall_from_another_currency(api, user, make_account):  # agent is on in test settings
    amd = make_account(user, name="Main", currency="AMD", balance="1000")
    eur = make_account(user, name="Euro", currency="EUR", balance="100")
    Cheque.objects.create(user=user, amount=Decimal("5200"), due_date=TODAY + timedelta(days=5), direction="payable", party="Rent")
    _rate("EUR", "AMD", "400")
    [s] = [x for x in refresh_insights(user=user, locale="en") if x.insight_key.startswith("cash_shortfall")]
    cover = next(a for a in s.proposed_actions if a["type"] == "create_transfer")
    assert cover["payload"] == {**cover["payload"], "from_account_id": eur.id, "to_account_id": amd.id, "amount": "10.50"}
    index = s.proposed_actions.index(cover)
    assert api.post(f"/api/agent/suggestions/{s.id}/confirm/", {"action_indexes": [index]}, format="json").status_code == 200
    assert (_bal(eur), _bal(amd)) == (Decimal("89.50"), Decimal("5200.00"))
