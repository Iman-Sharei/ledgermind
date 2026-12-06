import datetime as dt
import uuid

import jwt
import pytest
from django.conf import settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.authn.models import DeviceSession
from apps.utils import error_codes

pytestmark = pytest.mark.usefixtures("refresh_in_body")  # rotation / reuse are tested through body-mode API clients

STRONG = "Str0ng-Ledger-Pass!"


def _register(client, email="sec@ledgermind.app", password=STRONG):
    return client.post("/api/auth/register/", {"email": email, "password": password}, format="json")


@pytest.mark.django_db
@pytest.mark.parametrize("password", ["password123", "12345678", "sec@ledgermind.app"])
def test_register_rejects_weak_passwords(password):
    resp = _register(APIClient(), password=password)
    assert resp.status_code == 400
    assert resp.json()["code"] in (error_codes.WEAK_PASSWORD, error_codes.VALIDATION_ERROR)
    assert not User.objects.exists()


@pytest.mark.django_db
def test_register_duplicate_email_case_insensitive_is_409():
    client = APIClient()
    assert _register(client, "Dup@LedgerMind.app").status_code == 201
    resp = _register(client, "dup@ledgermind.APP")
    assert resp.status_code == 409
    assert resp.json()["code"] == error_codes.EMAIL_TAKEN


@pytest.mark.django_db
def test_register_seeds_categories_and_lowercases_email():
    resp = _register(APIClient(), "MiXeD@LedgerMind.app")
    user = User.objects.get(id=resp.data["user_id"])
    assert user.email == "mixed@ledgermind.app"
    assert user.categories.count() > 0


@pytest.mark.django_db
def test_login_wrong_password_is_401_with_code():
    client = APIClient()
    _register(client)
    resp = client.post("/api/auth/login/", {"email": "sec@ledgermind.app", "password": "nope-nope-nope"}, format="json")
    assert resp.status_code == 401
    assert resp.json()["code"] == error_codes.INVALID_CREDENTIALS


@pytest.mark.django_db
def test_login_is_case_insensitive_even_for_admin_created_users():
    User.objects.create_user(email="Admin@Example.COM", password=STRONG)
    resp = APIClient().post("/api/auth/login/", {"email": "admin@example.com", "password": STRONG}, format="json")
    assert resp.status_code == 200


@pytest.mark.django_db
def test_inactive_user_cannot_login_or_use_tokens():
    client = APIClient()
    tokens = _register(client).data
    User.objects.filter(email="sec@ledgermind.app").update(is_active=False)
    assert client.post("/api/auth/login/", {"email": "sec@ledgermind.app", "password": STRONG}, format="json").status_code == 401
    me = client.get("/api/accounts/me/", HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
    assert me.status_code == 401
    assert client.post("/api/auth/refresh/", {"refresh": tokens["refresh"]}, format="json").status_code == 401


@pytest.mark.django_db
def test_refresh_rotates_and_old_access_dies():
    client = APIClient()
    first = _register(client).data
    second = client.post("/api/auth/refresh/", {"refresh": first["refresh"]}, format="json")
    assert second.status_code == 200
    assert client.get("/api/accounts/me/", HTTP_AUTHORIZATION=f"Bearer {first['access']}").status_code == 401
    assert client.get("/api/accounts/me/", HTTP_AUTHORIZATION=f"Bearer {second.data['access']}").status_code == 200


@pytest.mark.django_db
def test_refresh_token_reuse_revokes_whole_session(settings):
    settings.AUTH_REFRESH_REUSE_GRACE_SECONDS = 0  # a replay after the concurrency grace window
    client = APIClient()
    first = _register(client).data
    second = client.post("/api/auth/refresh/", {"refresh": first["refresh"]}, format="json").data
    replay = client.post("/api/auth/refresh/", {"refresh": first["refresh"]}, format="json")
    assert replay.status_code == 401
    assert replay.json()["code"] == error_codes.TOKEN_REUSED
    # the legitimate (rotated) pair is dead too: the session was revoked
    assert client.get("/api/accounts/me/", HTTP_AUTHORIZATION=f"Bearer {second['access']}").status_code == 401
    assert client.post("/api/auth/refresh/", {"refresh": second["refresh"]}, format="json").status_code == 401
    assert DeviceSession.objects.get().revoked_at is not None


@pytest.mark.django_db
def test_token_type_confusion_rejected():
    client = APIClient()
    tokens = _register(client).data
    assert client.get("/api/accounts/me/", HTTP_AUTHORIZATION=f"Bearer {tokens['refresh']}").status_code == 401
    assert client.post("/api/auth/refresh/", {"refresh": tokens["access"]}, format="json").status_code == 401


@pytest.mark.django_db
def test_forged_expired_and_malformed_tokens_rejected():
    client = APIClient()
    tokens = _register(client).data
    payload = jwt.decode(tokens["access"], options={"verify_signature": False})
    forged = jwt.encode(payload, "x" * 40, algorithm="HS256")
    expired = jwt.encode({**payload, "exp": int((timezone.now() - dt.timedelta(minutes=1)).timestamp())}, settings.JWT_SECRET, algorithm="HS256")
    malformed_sid = jwt.encode({**payload, "sid": "not-a-uuid"}, settings.JWT_SECRET, algorithm="HS256")
    missing_claims = jwt.encode({"typ": "access"}, settings.JWT_SECRET, algorithm="HS256")
    none_alg = jwt.encode(payload, None, algorithm="none") if hasattr(jwt, "encode") else ""
    for bad in (forged, expired, malformed_sid, missing_claims, none_alg, "garbage"):
        resp = client.get("/api/accounts/me/", HTTP_AUTHORIZATION=f"Bearer {bad}")
        assert resp.status_code == 401, bad
    unknown_session = jwt.encode({**payload, "sid": str(uuid.uuid4())}, settings.JWT_SECRET, algorithm="HS256")
    assert client.get("/api/accounts/me/", HTTP_AUTHORIZATION=f"Bearer {unknown_session}").status_code == 401


@pytest.mark.django_db
def test_logout_revokes_session():
    client = APIClient()
    tokens = _register(client).data
    auth = {"HTTP_AUTHORIZATION": f"Bearer {tokens['access']}"}
    assert client.post("/api/auth/logout/", **auth).status_code == 204
    assert client.get("/api/accounts/me/", **auth).status_code == 401
    assert client.post("/api/auth/refresh/", {"refresh": tokens["refresh"]}, format="json").status_code == 401


@pytest.mark.django_db
def test_auth_endpoints_are_throttled(monkeypatch):
    from rest_framework.throttling import ScopedRateThrottle

    monkeypatch.setattr(ScopedRateThrottle, "THROTTLE_RATES", {"auth": "3/min", "pin": "3/min"})
    client = APIClient()
    codes = [
        client.post("/api/auth/login/", {"email": "x@y.zz", "password": "wrong-wrong"}, format="json").status_code
        for _ in range(5)
    ]
    assert codes[:3] == [401, 401, 401]
    assert codes[-1] == 429


@pytest.mark.django_db
def test_me_update_validates_choices(api, user):
    assert api.patch("/api/accounts/me/", {"locale": "xx"}, format="json").status_code == 400
    assert api.patch("/api/accounts/me/", {"display_currency": "BTC"}, format="json").status_code == 400
    ok = api.patch("/api/accounts/me/", {"locale": "fa", "display_currency": "EUR", "display_name": "Iman"}, format="json")
    assert ok.status_code == 200
    user.refresh_from_db()
    assert (user.locale, user.display_currency) == ("fa", "EUR")
    # email / is_plus are not writable
    api.patch("/api/accounts/me/", {"email": "hijack@x.io", "is_plus": True}, format="json")
    user.refresh_from_db()
    assert user.email == "owner@ledgermind.app" and user.is_plus is False
