from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from apps.utils import error_codes
from apps.utils.exceptions import AppError
from apps.utils.money import MAX_AMOUNT, positive_money, to_money


@pytest.mark.parametrize(
    "raw,expected",
    [("10", Decimal("10.00")), ("0.005", Decimal("0.01")), ("1.004", Decimal("1.00")), (Decimal("2.5"), Decimal("2.50")), (" 7 ", Decimal("7.00"))],
)
def test_to_money_quantizes_half_up(raw, expected):
    assert to_money(raw) == expected


@pytest.mark.parametrize("raw", ["NaN", "inf", "-Infinity", "abc", "", None, "1e999", str(MAX_AMOUNT + 1)])
def test_to_money_rejects_garbage(raw):
    with pytest.raises(AppError) as exc:
        to_money(raw)
    assert exc.value.code == error_codes.INVALID_AMOUNT


@pytest.mark.parametrize("raw", ["0", "-1", "0.004"])
def test_positive_money_rejects_non_positive(raw):
    with pytest.raises(AppError):
        positive_money(raw)


@pytest.mark.django_db
def test_anonymous_gets_401_with_code_not_403():
    resp = APIClient().get("/api/ledger/home/")
    assert resp.status_code == 401
    assert resp.json()["code"] == error_codes.NOT_AUTHENTICATED
    assert "Bearer" in resp["WWW-Authenticate"]


@pytest.mark.django_db
def test_error_shapes(api):
    not_found = api.get("/api/ledger/accounts/999999/")
    assert not_found.status_code == 404
    assert not_found.json()["code"] == error_codes.ACCOUNT_NOT_FOUND

    bad_method = api.put("/api/ledger/home/", {}, format="json")
    assert bad_method.status_code == 405
    assert bad_method.json()["code"] == error_codes.METHOD_NOT_ALLOWED

    parse = api.generic("POST", "/api/ledger/transactions/", "{not json", content_type="application/json")
    assert parse.status_code == 400
    assert parse.json()["code"] == error_codes.PARSE_ERROR

    invalid = api.post("/api/ledger/transactions/", {"type": "expense"}, format="json")
    assert invalid.status_code == 400
    body = invalid.json()
    assert body["code"] == error_codes.VALIDATION_ERROR and "amount" in body["errors"]


@pytest.mark.django_db
def test_health_is_public():
    assert APIClient().get("/api/health/").status_code == 200


@pytest.mark.django_db
def test_openapi_schema_generates(api):
    resp = api.get("/api/schema/")
    assert resp.status_code == 200
    assert b"/api/agent/ask/" in resp.content and b"/api/agent/capture/" in resp.content
