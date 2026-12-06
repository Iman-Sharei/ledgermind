import re
from datetime import timedelta

import pytest
from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from rest_framework.test import APIClient

from apps.utils import error_codes

EMAIL = "owner@ledgermind.app"
OLD = "Str0ng-Ledger-Pass!"
NEW = "An0ther-Str0ng-Pass?"


def _login(password=OLD, email=EMAIL):
    return APIClient().post("/api/auth/login/", {"email": email, "password": password}, format="json")


def _client(access):
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
    return c


@pytest.fixture
def two_devices(db, refresh_in_body):
    reg = APIClient().post("/api/auth/register/", {"email": EMAIL, "password": OLD}, format="json")
    assert reg.status_code == 201
    other = _login()
    assert other.status_code == 200
    mail.outbox.clear()  # the sign-up confirmation e-mail is not what these tests look at
    return reg.data, other.data  # this device, another device


def test_change_password_keeps_this_device_and_signs_out_the_others(two_devices):
    me, other = two_devices
    api = _client(me["access"])
    wrong = api.post("/api/auth/password/change/", {"current_password": "nope-nope-nope", "new_password": NEW}, format="json")
    assert wrong.status_code == 403 and wrong.json()["code"] == error_codes.PASSWORD_CONFIRMATION_FAILED
    weak = api.post("/api/auth/password/change/", {"current_password": OLD, "new_password": "12345678"}, format="json")
    assert weak.status_code == 400 and weak.json()["code"] == error_codes.WEAK_PASSWORD

    ok = api.post("/api/auth/password/change/", {"current_password": OLD, "new_password": NEW}, format="json")
    assert ok.status_code == 200 and ok.json()["sessions_revoked"] == 1
    assert api.get("/api/accounts/me/").status_code == 200  # this device stays signed in
    assert _client(other["access"]).get("/api/accounts/me/").status_code == 401
    assert APIClient().post("/api/auth/refresh/", {"refresh": other["refresh"]}, format="json").status_code == 401
    assert _login(OLD).status_code == 401 and _login(NEW).status_code == 200


def test_password_reset_mails_a_single_use_link_and_signs_everyone_out(two_devices, settings):
    me, other = two_devices
    settings.FRONTEND_URL = "https://app.ledgermind.test"
    public = APIClient()
    unknown = public.post("/api/auth/password/reset/", {"email": "nobody@ledgermind.app"}, format="json")
    known = public.post("/api/auth/password/reset/", {"email": EMAIL.upper(), "locale": "ru"}, format="json")
    assert unknown.status_code == known.status_code == 202 and unknown.json() == known.json()  # no enumeration
    assert len(mail.outbox) == 1 and mail.outbox[0].to == [EMAIL] and mail.outbox[0].subject == "Сброс пароля LedgerMind"
    link = re.search(r"https://app\.ledgermind\.test/ru/reset-password\?uid=(\S+)&token=(\S+)", mail.outbox[0].body)
    uid, token = link.groups()

    weak = public.post("/api/auth/password/reset/confirm/", {"uid": uid, "token": token, "new_password": "12345678"}, format="json")
    assert weak.status_code == 400 and weak.json()["code"] == error_codes.WEAK_PASSWORD
    done = public.post("/api/auth/password/reset/confirm/", {"uid": uid, "token": token, "new_password": NEW}, format="json")
    assert done.status_code == 200
    for device in (me, other):
        assert _client(device["access"]).get("/api/accounts/me/").status_code == 401
    assert _login(NEW).status_code == 200
    again = public.post("/api/auth/password/reset/confirm/", {"uid": uid, "token": token, "new_password": "Third-Str0ng-Pass#"}, format="json")
    assert again.status_code == 400 and again.json()["code"] == error_codes.PASSWORD_RESET_INVALID  # single use


def test_password_reset_rejects_bad_or_expired_links(two_devices, monkeypatch):
    from apps.accounts.models import User

    user = User.objects.get(email=EMAIL)
    public = APIClient()
    for uid, token in (("@@@", "x"), ("MTIzNDU2Nzg5", "x"), ("", "")):
        res = public.post("/api/auth/password/reset/confirm/", {"uid": uid or "x", "token": token or "x", "new_password": NEW}, format="json")
        assert res.status_code == 400 and res.json()["code"] == error_codes.PASSWORD_RESET_INVALID
    from django.utils.encoding import force_bytes
    from django.utils.http import urlsafe_base64_encode

    uid, token = urlsafe_base64_encode(force_bytes(user.pk)), default_token_generator.make_token(user)
    later = default_token_generator._now() + timedelta(hours=2)
    monkeypatch.setattr(default_token_generator, "_now", lambda: later)  # past PASSWORD_RESET_TIMEOUT (1 h)
    res = public.post("/api/auth/password/reset/confirm/", {"uid": uid, "token": token, "new_password": NEW}, format="json")
    assert res.status_code == 400 and res.json()["code"] == error_codes.PASSWORD_RESET_INVALID
    assert _login(OLD).status_code == 200


def test_password_reset_without_configured_email_sends_nothing(two_devices, settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    settings.NOTIFY_EMAIL_ENABLED = False
    res = APIClient().post("/api/auth/password/reset/", {"email": EMAIL}, format="json")
    assert res.status_code == 202 and mail.outbox == []


def test_sessions_list_revoke_one_and_revoke_others(two_devices):
    me, other = two_devices
    third = _login().data
    api = _client(me["access"])
    rows = api.get("/api/auth/sessions/").json()
    assert len(rows) == 3 and [r["current"] for r in rows].count(True) == 1

    other_id = next(r["id"] for r in rows if not r["current"])
    assert api.delete(f"/api/auth/sessions/{other_id}/").status_code == 204
    assert api.delete(f"/api/auth/sessions/{other_id}/").status_code == 404  # already gone
    assert len(api.get("/api/auth/sessions/").json()) == 2
    assert api.post("/api/auth/sessions/revoke-others/").json() == {"revoked": 1}
    assert [r["current"] for r in api.get("/api/auth/sessions/").json()] == [True]
    for device in (other, third):  # one revoked by id, the other by revoke-others
        assert _client(device["access"]).get("/api/accounts/me/").status_code == 401
    assert api.get("/api/accounts/me/").status_code == 200


def test_sessions_are_private(two_devices):
    me, _ = two_devices
    stranger = APIClient().post("/api/auth/register/", {"email": "intruder@ledgermind.app", "password": OLD}, format="json").data
    mine = _client(me["access"]).get("/api/auth/sessions/").json()
    res = _client(stranger["access"]).delete(f"/api/auth/sessions/{mine[0]['id']}/")
    assert res.status_code == 404 and res.json()["code"] == error_codes.SESSION_NOT_FOUND
    assert len(_client(me["access"]).get("/api/auth/sessions/").json()) == 2
    assert APIClient().get("/api/auth/sessions/").status_code == 401
