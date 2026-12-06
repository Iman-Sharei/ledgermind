"""ADR 0004 hardening: lockout, JWT rotation, refresh cookie + CSRF, TOTP two-step sign-in, e-mail flows, admin 2FA."""

import datetime as dt
import re
import time

import jwt
import pytest
from actlog.models import ActLog
from django.core import mail
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.authn.models import DeviceSession
from apps.authn.services import mfa, tokens
from apps.utils import audit_constants, error_codes

PASSWORD = "Str0ng-Ledger-Pass!"


def _register(client=None, email="owner@ledgermind.app"):
    client = client or APIClient()
    res = client.post("/api/auth/register/", {"email": email, "password": PASSWORD}, format="json")
    assert res.status_code == 201, res.content
    return client, res


def _login(client, email="owner@ledgermind.app", password=PASSWORD):
    return client.post("/api/auth/login/", {"email": email, "password": password}, format="json")


# ---------------------------------------------------------------- password guessing


@pytest.mark.django_db
def test_login_lock_grows_per_address_and_never_reveals_existence(settings):
    settings.LOGIN_MAX_FAILURES = 3
    settings.LOGIN_LOCK_BASE_SECONDS = 30
    client, _ = _register()
    for email in ("owner@ledgermind.app", "nobody@ledgermind.app"):
        codes = [_login(client, email, "wrong-password-1").status_code for _ in range(3)]
        assert codes == [401, 401, 401]
        locked = _login(client, email, PASSWORD)  # even the right password waits out the lock
        assert locked.status_code == 429 and locked.json()["code"] == error_codes.LOGIN_LOCKED
        assert 0 < int(locked["Retry-After"]) <= 30
    assert ActLog.objects.filter(action=audit_constants.AUTHN_LOGIN_LOCKED).count() == 2


@pytest.mark.django_db
def test_lock_expires_and_success_clears_the_counter(settings, monkeypatch):
    settings.LOGIN_MAX_FAILURES = 2
    client, _ = _register()
    for _ in range(2):
        _login(client, password="nope-nope-nope")
    assert _login(client).status_code == 429
    later = time.time() + 31
    monkeypatch.setattr("apps.authn.services.lockout.time.time", lambda: later)
    assert _login(client).status_code == 200
    assert _login(client, password="nope-nope-nope").status_code == 401  # counter was reset: no lock yet


# ---------------------------------------------------------------- JWT keys


@pytest.mark.django_db
def test_jwt_rotation_old_kid_still_verifies_unknown_kid_rejected(settings):
    settings.JWT_SIGNING_KEYS = {"old": "o" * 40, "new": "n" * 40}
    settings.JWT_ACTIVE_KID = "old"
    client, res = _register()
    old_access = res.data["access"]
    assert jwt.get_unverified_header(old_access)["kid"] == "old"
    settings.JWT_ACTIVE_KID = "new"
    assert client.get("/api/accounts/me/", HTTP_AUTHORIZATION=f"Bearer {old_access}").status_code == 200
    settings.JWT_SIGNING_KEYS = {"new": "n" * 40}  # old key retired
    assert client.get("/api/accounts/me/", HTTP_AUTHORIZATION=f"Bearer {old_access}").status_code == 401
    forged = jwt.encode(jwt.decode(old_access, options={"verify_signature": False}), "x" * 40, algorithm="HS256", headers={"kid": "evil"})
    assert client.get("/api/accounts/me/", HTTP_AUTHORIZATION=f"Bearer {forged}").status_code == 401


def test_jwt_leeway_tolerates_small_clock_skew(settings):
    settings.JWT_LEEWAY_SECONDS = 30
    now = int(timezone.now().timestamp())
    claims = {"typ": "access", "uid": 1, "sid": "00000000-0000-0000-0000-000000000001", "jti": "00000000-0000-0000-0000-000000000002", "iat": now - 900}
    kid, key = settings.JWT_ACTIVE_KID, settings.JWT_SIGNING_KEYS[settings.JWT_ACTIVE_KID]
    skewed = jwt.encode({**claims, "exp": now - 10}, key, algorithm="HS256", headers={"kid": kid})
    assert tokens.decode_token(skewed)["uid"] == 1
    expired = jwt.encode({**claims, "exp": now - 60}, key, algorithm="HS256", headers={"kid": kid})
    with pytest.raises(jwt.ExpiredSignatureError):
        tokens.decode_token(expired)


# ---------------------------------------------------------------- refresh cookie


@pytest.mark.django_db
def test_login_sets_httponly_refresh_cookie_and_cookie_refresh_needs_csrf(settings):
    client, res = _register()
    refresh_cookie = res.cookies[settings.AUTH_REFRESH_COOKIE_NAME]
    assert refresh_cookie["httponly"] and refresh_cookie["path"] == "/api/auth/" and refresh_cookie["samesite"] == "Strict"
    csrf = res.cookies[settings.AUTH_CSRF_COOKIE_NAME]
    assert not csrf["httponly"] and "refresh" not in res.data  # default: the cookie only, never readable by page scripts

    no_header = client.post("/api/auth/refresh/", {}, format="json")
    assert no_header.status_code == 403 and no_header.json()["code"] == error_codes.CSRF_FAILED
    evil = client.post("/api/auth/refresh/", {}, format="json", HTTP_X_CSRF_TOKEN=csrf.value, HTTP_ORIGIN="https://evil.example")
    assert evil.status_code == 403
    ok = client.post("/api/auth/refresh/", {}, format="json", HTTP_X_CSRF_TOKEN=csrf.value)
    assert ok.status_code == 200 and ok.cookies[settings.AUTH_REFRESH_COOKIE_NAME].value != refresh_cookie.value
    assert ok.cookies[settings.AUTH_CSRF_COOKIE_NAME].value == csrf.value  # stable across refreshes (multi-tab)
    assert ActLog.objects.filter(action=audit_constants.AUTHN_CSRF_REJECTED).count() == 2


@pytest.mark.django_db
def test_body_mode_can_be_switched_on_for_api_clients(settings):
    settings.AUTH_REFRESH_IN_BODY = True
    _client, res = _register()
    assert res.data["refresh"] and res.cookies[settings.AUTH_REFRESH_COOKIE_NAME].value


@pytest.mark.django_db
@pytest.mark.usefixtures("refresh_in_body")
def test_concurrent_refresh_within_grace_gets_current_pair_not_revocation(settings):
    client, res = _register()
    first = client.post("/api/auth/refresh/", {"refresh": res.data["refresh"]}, format="json")
    racer = client.post("/api/auth/refresh/", {"refresh": res.data["refresh"]}, format="json")
    assert first.status_code == racer.status_code == 200
    assert DeviceSession.objects.get().revoked_at is None
    assert client.get("/api/accounts/me/", HTTP_AUTHORIZATION=f"Bearer {racer.data['access']}").status_code == 200


@pytest.mark.django_db
def test_logout_by_cookie_revokes_and_clears(settings):
    client, res = _register()
    csrf = res.cookies[settings.AUTH_CSRF_COOKIE_NAME].value
    out = client.post("/api/auth/logout/", {}, format="json", HTTP_X_CSRF_TOKEN=csrf)
    assert out.status_code == 204 and out.cookies[settings.AUTH_REFRESH_COOKIE_NAME].value == ""
    assert DeviceSession.objects.get().revoked_at is not None
    assert APIClient().post("/api/auth/logout/", {}, format="json").status_code == 401


# ---------------------------------------------------------------- TOTP


def test_totp_matches_rfc6238_vectors():
    key = b"12345678901234567890"
    assert mfa.hotp(key, 59 // 30, digits=8) == "94287082"
    assert mfa.hotp(key, 1111111109 // 30, digits=8) == "07081804"
    assert mfa.hotp(key, 20000000000 // 30, digits=8) == "65353130"


@pytest.mark.django_db
def test_two_step_sign_in_end_to_end(settings):
    client, res = _register()
    api = APIClient()
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['access']}")
    setup = api.post("/api/auth/2fa/setup/", {}, format="json").data
    assert setup["otpauth_uri"].startswith("otpauth://totp/LedgerMind:")
    now = time.time()
    bad = api.post("/api/auth/2fa/confirm/", {"code": "000000"}, format="json")
    assert bad.status_code == 400 and bad.json()["code"] == error_codes.MFA_INVALID_CODE
    confirm = api.post("/api/auth/2fa/confirm/", {"code": mfa.code_at(setup["secret"], now)}, format="json")
    codes = confirm.data["recovery_codes"]
    assert len(codes) == 10 and api.get("/api/auth/2fa/").data["enabled"]

    challenge = _login(APIClient())
    assert challenge.status_code == 202 and challenge.data["mfa_required"] and "access" not in challenge.data
    token = challenge.data["mfa_token"]
    reused = APIClient().post("/api/auth/login/2fa/", {"mfa_token": token, "code": mfa.code_at(setup["secret"], now)}, format="json")
    assert reused.status_code == 401  # the confirm already burned that time step (no replay)
    later = mfa.code_at(setup["secret"], now + 30)
    ok = APIClient().post("/api/auth/login/2fa/", {"mfa_token": token, "code": later}, format="json")
    assert ok.status_code == 200 and ok.data["access"]
    recovery = APIClient().post("/api/auth/login/2fa/", {"mfa_token": token, "code": codes[0].upper()}, format="json")
    assert recovery.status_code == 200 and api.get("/api/auth/2fa/").data["recovery_codes_left"] == 9
    again = APIClient().post("/api/auth/login/2fa/", {"mfa_token": token, "code": codes[0]}, format="json")
    assert again.status_code == 401
    tampered = APIClient().post("/api/auth/login/2fa/", {"mfa_token": token + "x", "code": later}, format="json")
    assert tampered.json()["code"] == error_codes.MFA_TOKEN_INVALID

    off = api.post("/api/auth/2fa/disable/", {"password": PASSWORD, "code": codes[1]}, format="json")
    assert off.status_code == 204 and _login(APIClient()).status_code == 200
    assert ActLog.objects.filter(action=audit_constants.AUTHN_MFA_ENABLED).exists()
    assert ActLog.objects.filter(action=audit_constants.AUTHN_MFA_DISABLED).exists()


@pytest.mark.django_db
def test_mfa_codes_are_rate_locked(settings):
    settings.LOGIN_MAX_FAILURES = 2
    client, res = _register()
    user = User.objects.get()
    secret = mfa.begin_setup(user=user)["secret"]
    mfa.confirm_setup(user=user, code=mfa.code_at(secret, time.time()))
    token = _login(APIClient()).data["mfa_token"]
    for _ in range(2):
        assert APIClient().post("/api/auth/login/2fa/", {"mfa_token": token, "code": "123456"}, format="json").status_code == 401
    locked = APIClient().post("/api/auth/login/2fa/", {"mfa_token": token, "code": mfa.code_at(secret, time.time() + 30)}, format="json")
    assert locked.status_code == 429


@pytest.mark.django_db
def test_admin_requires_a_totp_code(settings, client):
    settings.ADMIN_REQUIRE_2FA = True
    staff = User.objects.create_superuser("staff@ledgermind.app", PASSWORD)
    url = f"/{settings.ADMIN_URL_PATH}login/"
    no_device = client.post(url, {"username": staff.email, "password": PASSWORD})
    assert no_device.status_code == 200 and b"totp_setup" in no_device.content
    secret = mfa.begin_setup(user=staff)["secret"]
    mfa.confirm_setup(user=staff, code=mfa.code_at(secret, time.time() - 30))
    wrong = client.post(url, {"username": staff.email, "password": PASSWORD, "otp_code": "000000"})
    assert wrong.status_code == 200 and b"not valid" in wrong.content
    ok = client.post(url, {"username": staff.email, "password": PASSWORD, "otp_code": mfa.code_at(secret, time.time())})
    assert ok.status_code == 302
    assert client.get(f"/{settings.ADMIN_URL_PATH}").status_code == 200
    assert APIClient().get("/admin/").status_code == 404  # the default path is gone


# ---------------------------------------------------------------- e-mail verification / change


def _link_token(message) -> str:
    return re.search(r"token=(\S+)", message.body).group(1)


@pytest.mark.django_db
def test_signup_sends_a_verification_link_that_confirms_once():
    client, res = _register()
    assert res.data["verification_sent"] is True and len(mail.outbox) == 1
    me = client.get("/api/accounts/me/", HTTP_AUTHORIZATION=f"Bearer {res.data['access']}").data
    assert me["email_verified"] is False
    token = _link_token(mail.outbox[0])
    ok = APIClient().post("/api/auth/email/verify/", {"token": token}, format="json")
    assert ok.status_code == 200 and ok.data["email_verified"]
    bad = APIClient().post("/api/auth/email/verify/", {"token": token[:-2] + "xx"}, format="json")
    assert bad.status_code == 400 and bad.json()["code"] == error_codes.EMAIL_VERIFY_INVALID


@pytest.mark.django_db
def test_signup_with_email_off_still_works(settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    settings.NOTIFY_EMAIL_ENABLED = False
    _client, res = _register()
    assert res.data["verification_sent"] is False and mail.outbox == []


@pytest.mark.django_db
def test_email_change_goes_to_new_address_and_signs_out(settings):
    client, res = _register()
    other_device = _login(APIClient()).data
    api = APIClient()
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['access']}")
    _register(email="taken@ledgermind.app")
    mail.outbox.clear()
    assert api.post("/api/auth/email/change/", {"new_email": "taken@ledgermind.app", "password": PASSWORD}, format="json").status_code == 409
    assert api.post("/api/auth/email/change/", {"new_email": "new@ledgermind.app", "password": "wrong"}, format="json").status_code == 403
    ok = api.post("/api/auth/email/change/", {"new_email": "New@LedgerMind.app", "password": PASSWORD}, format="json")
    assert ok.status_code == 202 and mail.outbox[0].to == ["new@ledgermind.app"]
    token = _link_token(mail.outbox[0])
    done = APIClient().post("/api/auth/email/change/confirm/", {"token": token}, format="json")
    assert done.status_code == 200 and done.data["email"] == "new@ledgermind.app" and done.data["email_verified"]
    assert mail.outbox[-1].to == ["owner@ledgermind.app"]  # the old address is told
    again = APIClient().post("/api/auth/email/change/confirm/", {"token": token}, format="json")
    assert again.status_code == 400  # bound to the address it replaced
    assert APIClient().get("/api/accounts/me/", HTTP_AUTHORIZATION=f"Bearer {other_device['access']}").status_code == 401


@pytest.mark.django_db
def test_email_change_refused_while_email_is_off(settings):
    _client, res = _register()
    settings.EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    settings.NOTIFY_EMAIL_ENABLED = False
    api = APIClient()
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['access']}")
    res = api.post("/api/auth/email/change/", {"new_email": "new@ledgermind.app", "password": PASSWORD}, format="json")
    assert res.status_code == 503 and res.json()["code"] == error_codes.EMAIL_DELIVERY_UNAVAILABLE


@pytest.mark.django_db
def test_verification_required_keeps_reset_mail_from_unverified_addresses(settings):
    settings.EMAIL_VERIFICATION_REQUIRED = True
    _register()
    mail.outbox.clear()
    APIClient().post("/api/auth/password/reset/", {"email": "owner@ledgermind.app"}, format="json")
    assert mail.outbox == []
    User.objects.update(email_verified_at=timezone.now() - dt.timedelta(days=1))
    APIClient().post("/api/auth/password/reset/", {"email": "owner@ledgermind.app"}, format="json")
    assert len(mail.outbox) == 1
