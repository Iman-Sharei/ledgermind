"""Web Push: RFC 8291 encryption, RFC 8292 VAPID, SSRF-safe subscriptions, delivery and pruning (ADR 0007)."""

import io
import json
from datetime import timedelta

import httpx
import jwt
import pytest
from actlog.models import ActLog
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.core.management import call_command
from django.utils import timezone

from apps.settings_app.models import PushSubscription
from apps.settings_app.services import webpush
from apps.settings_app.services.webpush import _hkdf, _public_bytes, b64u_decode, b64u_encode
from apps.utils import audit_constants, error_codes

ENDPOINT = "https://fcm.googleapis.com/fcm/send/abc123"


def _browser():
    """A fake browser subscription: (private key, p256dh, auth)."""
    key = ec.generate_private_key(ec.SECP256R1())
    return key, b64u_encode(_public_bytes(key)), b64u_encode(b"0123456789abcdef")


def _decrypt(body: bytes, ua_private, auth_secret: bytes) -> bytes:
    """The receiving side of RFC 8291 (what the browser does)."""
    salt, rs, idlen = body[:16], int.from_bytes(body[16:20], "big"), body[20]
    as_public, ciphertext = body[21 : 21 + idlen], body[21 + idlen :]
    assert rs == 4096 and idlen == 65
    secret = ua_private.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_public))
    ikm = _hkdf(auth_secret, secret, b"WebPush: info\x00" + _public_bytes(ua_private) + as_public, 32)
    cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    plain = AESGCM(cek).decrypt(nonce, ciphertext, None)
    assert plain.endswith(b"\x02")
    return plain[:-1]


@pytest.fixture
def push_on(settings):
    settings.WEBPUSH_VAPID_PRIVATE_KEY, _ = webpush.generate_vapid_keys()
    settings.WEBPUSH_VAPID_SUBJECT = "mailto:ops@ledgermind.test"
    return settings


# ---------------------------------------------------------------- crypto


def test_rfc8291_section5_example():
    as_private = ec.derive_private_key(int.from_bytes(b64u_decode("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big"), ec.SECP256R1())
    body = webpush.encrypt(
        b"When I grow up, I want to be a watermelon",
        b64u_decode("BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"),
        b64u_decode("BTBZMqHH6r4Tts7J_aSIgg"),
        salt=b64u_decode("DGv6ra1nlYgDCS1FRnbzlw"),
        as_private=as_private,
    )
    assert b64u_encode(body) == (
        "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8w"
        "EqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN"
    )


def test_round_trip_with_fresh_keys():
    key, p256dh, auth = _browser()
    body = webpush.encrypt(b'{"title":"hi"}', b64u_decode(p256dh), b64u_decode(auth))
    assert _decrypt(body, key, b64u_decode(auth)) == b'{"title":"hi"}'
    assert webpush.encrypt(b"x", b64u_decode(p256dh), b64u_decode(auth)) != webpush.encrypt(b"x", b64u_decode(p256dh), b64u_decode(auth))  # fresh salt + key


def test_vapid_header_is_a_short_lived_es256_jwt_for_the_push_origin(push_on):
    header = webpush.vapid_authorization(ENDPOINT)
    token = header.split("t=")[1].split(",")[0]
    k = header.split("k=")[1]
    assert k == webpush.public_key()
    pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), b64u_decode(k))
    claims = jwt.decode(token, pub, algorithms=["ES256"], audience="https://fcm.googleapis.com")
    assert claims["sub"] == "mailto:ops@ledgermind.test"
    assert 0 < claims["exp"] - timezone.now().timestamp() <= 24 * 3600  # RFC 8292: at most 24 h


def test_key_command_prints_a_usable_key(settings):
    out = io.StringIO()
    call_command("webpush_keys", stdout=out)
    private = out.getvalue().splitlines()[0].split("=", 1)[1]
    settings.WEBPUSH_VAPID_PRIVATE_KEY = private
    settings.WEBPUSH_VAPID_SUBJECT = "mailto:x@y.z"
    assert len(b64u_decode(webpush.public_key())) == 65


# ---------------------------------------------------------------- SSRF guard


@pytest.mark.parametrize(
    ("endpoint", "ok"),
    [
        (ENDPOINT, True),
        ("https://updates.push.services.mozilla.com/wpush/v2/gAAA", True),
        ("https://wns2-db5p.notify.windows.com/w/?token=x", True),
        ("https://web.push.apple.com/QGuQ", True),
        ("http://fcm.googleapis.com/fcm/send/x", False),  # not https
        ("https://fcm.googleapis.com.evil.example/x", False),  # suffix trick
        ("https://evil.example/fcm.googleapis.com", False),
        ("https://fcm.googleapis.com@evil.example/x", False),  # userinfo trick
        ("https://user:pw@fcm.googleapis.com/x", False),
        ("https://fcm.googleapis.com:8443/x", False),
        ("https://127.0.0.1/x", False),
        ("https://169.254.169.254/latest/meta-data", False),
        ("https://localhost/x", False),
        ("https://[::1]/x", False),
        ("https://fcm.googleapis.com:99999/x", False),  # bad port
    ],
)
def test_only_known_push_services_are_accepted(endpoint, ok):
    assert webpush.endpoint_allowed(endpoint) is ok


# ---------------------------------------------------------------- API


@pytest.mark.django_db
def test_push_is_off_without_a_key(api):
    state = api.get("/api/settings/push/").json()
    assert state == {"enabled": False, "public_key": None, "subscriptions": []}
    _, p256dh, auth = _browser()
    res = api.post("/api/settings/push/subscribe/", {"endpoint": ENDPOINT, "keys": {"p256dh": p256dh, "auth": auth}}, format="json")
    assert res.status_code == 503 and res.json()["code"] == error_codes.PUSH_NOT_CONFIGURED


@pytest.mark.django_db
def test_subscribe_list_unsubscribe(api, user, other_user, push_on):
    _, p256dh, auth = _browser()
    body = {"endpoint": ENDPOINT, "keys": {"p256dh": p256dh, "auth": auth}}
    res = api.post("/api/settings/push/subscribe/", body, format="json", HTTP_USER_AGENT="Firefox")
    assert res.status_code == 201 and res.json()["service"] == "fcm.googleapis.com"
    assert "endpoint" not in res.json()  # capability URL is not echoed back
    state = api.get("/api/settings/push/").json()
    assert state["enabled"] and state["public_key"] == webpush.public_key() and len(state["subscriptions"]) == 1
    assert ActLog.objects.filter(action=audit_constants.SETTINGS_PUSH_SUBSCRIBED, user=user).exists()

    from rest_framework.test import APIClient

    other = APIClient()
    other.force_authenticate(user=other_user)
    res = other.post("/api/settings/push/unsubscribe/", {"endpoint": ENDPOINT}, format="json")
    assert res.status_code == 404 and PushSubscription.objects.filter(user=user).count() == 1  # not theirs

    assert api.post("/api/settings/push/unsubscribe/", {"endpoint": ENDPOINT}, format="json").status_code == 204
    res = api.post("/api/settings/push/unsubscribe/", {"endpoint": ENDPOINT}, format="json")
    assert res.status_code == 404 and res.json()["code"] == error_codes.PUSH_SUBSCRIPTION_NOT_FOUND


@pytest.mark.django_db
def test_rejects_internal_endpoints_and_bad_keys(api, push_on):
    _, p256dh, auth = _browser()
    res = api.post("/api/settings/push/subscribe/", {"endpoint": "https://169.254.169.254/x", "keys": {"p256dh": p256dh, "auth": auth}}, format="json")
    assert res.status_code == 400 and res.json()["code"] == error_codes.PUSH_ENDPOINT_NOT_ALLOWED
    for keys in ({"p256dh": "AAAA", "auth": auth}, {"p256dh": p256dh, "auth": "c2hvcnQ"}, {"p256dh": "B" + "A" * 86, "auth": auth}):
        res = api.post("/api/settings/push/subscribe/", {"endpoint": ENDPOINT, "keys": keys}, format="json")
        assert res.status_code == 400 and res.json()["code"] == error_codes.VALIDATION_ERROR
    assert PushSubscription.objects.count() == 0


@pytest.mark.django_db
def test_same_browser_moves_to_the_new_signed_in_user(user, other_user, push_on):
    _, p256dh, auth = _browser()
    webpush.subscribe(user=user, endpoint=ENDPOINT, p256dh=p256dh, auth=auth)
    webpush.subscribe(user=other_user, endpoint=ENDPOINT, p256dh=p256dh, auth=auth)
    assert list(PushSubscription.objects.values_list("user_id", flat=True)) == [other_user.id]


# ---------------------------------------------------------------- delivery


def _capture(monkeypatch, status: int):
    sent = []

    def fake_post(url, content, headers, timeout, follow_redirects):
        sent.append({"url": url, "content": content, "headers": headers})
        return httpx.Response(status, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", fake_post)
    return sent


@pytest.mark.django_db
def test_send_encrypts_for_the_device(user, push_on, monkeypatch):
    key, p256dh, auth = _browser()
    sub = webpush.subscribe(user=user, endpoint=ENDPOINT, p256dh=p256dh, auth=auth)
    sent = _capture(monkeypatch, 201)
    assert webpush.send(sub, {"title": "Rent", "body": "tomorrow"}) == "sent"
    req = sent[0]
    assert req["url"] == ENDPOINT and req["headers"]["Content-Encoding"] == "aes128gcm" and req["headers"]["TTL"] == "86400"
    assert req["headers"]["Authorization"].startswith("vapid t=")
    assert json.loads(_decrypt(req["content"], key, b64u_decode(auth))) == {"title": "Rent", "body": "tomorrow"}
    assert PushSubscription.objects.get(id=sub.id).last_success_at is not None


@pytest.mark.django_db
def test_gone_devices_are_pruned_and_flaky_ones_dropped_after_max(user, push_on, monkeypatch):
    _, p256dh, auth = _browser()
    sub = webpush.subscribe(user=user, endpoint=ENDPOINT, p256dh=p256dh, auth=auth)
    _capture(monkeypatch, 410)
    assert webpush.send(sub, {"title": "x"}) == "gone" and not PushSubscription.objects.exists()
    assert ActLog.objects.filter(action=audit_constants.SETTINGS_PUSH_PRUNED).exists()

    push_on.WEBPUSH_MAX_FAILURES = 2
    sub = webpush.subscribe(user=user, endpoint=ENDPOINT, p256dh=p256dh, auth=auth)
    _capture(monkeypatch, 500)
    assert webpush.send(sub, {"title": "x"}) == "failed"
    sub.refresh_from_db()
    assert sub.failures == 1
    assert webpush.send(sub, {"title": "x"}) == "failed" and not PushSubscription.objects.exists()


@pytest.mark.django_db
def test_test_push_endpoint(api, user, push_on, monkeypatch):
    res = api.post("/api/settings/push/test/")
    assert res.status_code == 404 and res.json()["code"] == error_codes.PUSH_SUBSCRIPTION_NOT_FOUND
    _, p256dh, auth = _browser()
    webpush.subscribe(user=user, endpoint=ENDPOINT, p256dh=p256dh, auth=auth)
    _capture(monkeypatch, 201)
    assert api.post("/api/settings/push/test/").json() == {"sent": 1, "gone": 0, "failed": 0}


@pytest.mark.django_db
def test_due_reminders_go_out_as_push(user, other_user, push_on, monkeypatch):
    from apps.dues.services.notifications import configured_channels, deliver_due_reminders
    from apps.dues.services.reminders import create_reminder

    key, p256dh, auth = _browser()
    webpush.subscribe(user=user, endpoint=ENDPOINT, p256dh=p256dh, auth=auth)
    create_reminder(user=user, title="Pay rent", due_at=timezone.now() - timedelta(minutes=1))
    create_reminder(user=other_user, title="No device", due_at=timezone.now() - timedelta(minutes=1))
    sent = _capture(monkeypatch, 201)
    assert "push" in configured_channels()
    stats = deliver_due_reminders()
    assert len(sent) == 1 and json.loads(_decrypt(sent[0]["content"], key, b64u_decode(auth)))["title"] == "Pay rent"
    assert stats["delivered"] == 1
