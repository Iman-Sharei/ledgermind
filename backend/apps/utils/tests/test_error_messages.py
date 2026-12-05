"""Error `message` in the caller's language; codes and statuses never change (ADR 0004)."""

import pytest
from rest_framework.test import APIClient

from apps.utils import error_codes
from apps.utils.error_messages import MESSAGES, locale_from_accept_language, localized, normalize_locale

ALL_CODES = {v for k, v in vars(error_codes).items() if k.isupper() and isinstance(v, str)}


def test_every_error_code_has_every_language():
    assert set(MESSAGES) == ALL_CODES, {"missing": sorted(ALL_CODES - set(MESSAGES)), "unknown": sorted(set(MESSAGES) - ALL_CODES)}
    for code, texts in MESSAGES.items():
        assert len(texts) == 3 and all(t.strip() for t in texts), code
        fa, hy, ru = texts
        assert any("؀" <= ch <= "ۿ" for ch in fa), code  # Persian script
        assert any("԰" <= ch <= "֏" for ch in hy), code  # Armenian script
        assert any("Ѐ" <= ch <= "ӿ" for ch in ru), code  # Cyrillic


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("fa-IR,fa;q=0.9,en;q=0.8", "fa"),
        ("de-DE,ru;q=0.5,en;q=0.7", "en"),
        ("de, hy;q=0.4", "hy"),
        ("ru_RU", "ru"),
        ("en;q=0, fa;q=0.1", "fa"),
        ("*", None),
        ("", None),
        ("fa;q=abc", None),
    ],
)
def test_accept_language(header, expected):
    assert locale_from_accept_language(header) == expected


def test_locale_helpers():
    assert normalize_locale("FA-ir") == "fa" and normalize_locale("de") is None and normalize_locale(None) is None
    assert localized(error_codes.ACCOUNT_NOT_FOUND, "en") is None  # English keeps the service sentence
    assert localized("no_such_code", "fa") is None


@pytest.mark.django_db
def test_signed_in_user_gets_their_language(api, user):
    user.locale = "fa"
    user.save(update_fields=["locale"])
    res = api.get("/api/ledger/accounts/999999/", HTTP_ACCEPT_LANGUAGE="ru")  # the profile wins over the browser
    body = res.json()
    assert res.status_code == 404 and body["code"] == error_codes.ACCOUNT_NOT_FOUND
    assert body["message"] == MESSAGES[error_codes.ACCOUNT_NOT_FOUND][0]
    assert body["detail"] and "Accept-Language" in res["Vary"]


@pytest.mark.django_db
def test_anonymous_caller_gets_accept_language():
    res = APIClient().get("/api/ledger/accounts/", HTTP_ACCEPT_LANGUAGE="ru-RU,ru;q=0.9")
    assert res.status_code == 401
    assert res.json()["code"] == error_codes.NOT_AUTHENTICATED
    assert res.json()["message"] == MESSAGES[error_codes.NOT_AUTHENTICATED][2]


@pytest.mark.django_db
def test_validation_errors_keep_field_details(api, user):
    user.locale = "hy"
    user.save(update_fields=["locale"])
    res = api.post("/api/ledger/accounts/", {"name": ""}, format="json")
    body = res.json()
    assert res.status_code == 400 and body["code"] == error_codes.VALIDATION_ERROR
    assert body["message"] == MESSAGES[error_codes.VALIDATION_ERROR][1] and "name" in body["errors"]


@pytest.mark.django_db
def test_english_is_unchanged(api):
    body = api.get("/api/ledger/accounts/999999/").json()
    assert set(body) == {"code", "message"} and body["code"] == error_codes.ACCOUNT_NOT_FOUND
