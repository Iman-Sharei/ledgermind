"""
Web Push to the user's browsers (ADR 0007): reminders and test messages as real browser notifications.

- Off until WEBPUSH_VAPID_PRIVATE_KEY is set (ADR 0003); reminders stay in-app / e-mail / webhook as before.
- Message encryption: RFC 8291 (aes128gcm content coding, one record); sender identity: RFC 8292 VAPID (ES256
  JWT, 12 h). Both with `cryptography` / PyJWT — no extra dependency.
- A subscription endpoint comes from the browser, and the server will POST to it: only https endpoints on
  WEBPUSH_ALLOWED_HOSTS (the browsers' push services) are accepted — never an internal address.
- 404 / 410 from the push service = the browser unsubscribed: the row is deleted. Other failures count up and
  the row is dropped after WEBPUSH_MAX_FAILURES in a row.
- Payloads carry only what the notification shows (title, short body, a link path); keep them small (< 3 KB).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import time
from urllib.parse import urlsplit

from actlog import log_event
from django.conf import settings
from django.db.models import F
from django.utils import timezone

from apps.settings_app.models import PushSubscription
from apps.utils import audit_constants, error_codes, metrics
from apps.utils.exceptions import AppError, ResourceNotFoundError, ServiceUnavailableError

logger = logging.getLogger(__name__)

RECORD_SIZE = 4096
MAX_PAYLOAD = 3000
JWT_TTL_SECONDS = 12 * 60 * 60


def b64u_decode(value: str) -> bytes:
    value = (value or "").strip()
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def b64u_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


# ---------------------------------------------------------------- keys


def _vapid_private_key():
    from cryptography.hazmat.primitives.asymmetric import ec

    raw = b64u_decode(settings.WEBPUSH_VAPID_PRIVATE_KEY)
    return ec.derive_private_key(int.from_bytes(raw, "big"), ec.SECP256R1())


def _public_bytes(key) -> bytes:
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    return key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)


def enabled() -> bool:
    return bool(settings.WEBPUSH_VAPID_PRIVATE_KEY and settings.WEBPUSH_VAPID_SUBJECT)


def public_key() -> str | None:
    """The applicationServerKey the browser subscribes with (derived from the private key)."""
    return b64u_encode(_public_bytes(_vapid_private_key())) if enabled() else None


def generate_vapid_keys() -> tuple[str, str]:
    """(private, public) base64url — for `manage.py webpush_keys`."""
    from cryptography.hazmat.primitives.asymmetric import ec

    key = ec.generate_private_key(ec.SECP256R1())
    return b64u_encode(key.private_numbers().private_value.to_bytes(32, "big")), b64u_encode(_public_bytes(key))


# ---------------------------------------------------------------- RFC 8291 encryption


def _hkdf(salt: bytes, ikm: bytes, info: bytes, length: int) -> bytes:
    """HKDF-SHA256 with a single expand block (length ≤ 32)."""
    prk = hmac.new(salt, ikm, hashlib.sha256).digest()
    return hmac.new(prk, info + b"\x01", hashlib.sha256).digest()[:length]


def encrypt(plaintext: bytes, ua_public: bytes, auth_secret: bytes, *, salt: bytes | None = None, as_private=None) -> bytes:
    """aes128gcm body for one push message (salt / as_private are fixed only by the RFC test vector)."""
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    salt = salt or os.urandom(16)
    as_private = as_private or ec.generate_private_key(ec.SECP256R1())
    as_public = _public_bytes(as_private)
    ua_key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public)
    ecdh_secret = as_private.exchange(ec.ECDH(), ua_key)
    ikm = _hkdf(auth_secret, ecdh_secret, b"WebPush: info\x00" + ua_public + as_public, 32)
    cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    ciphertext = AESGCM(cek).encrypt(nonce, plaintext + b"\x02", None)  # 0x02: last (only) record
    header = salt + RECORD_SIZE.to_bytes(4, "big") + bytes([len(as_public)]) + as_public
    return header + ciphertext


def vapid_authorization(endpoint: str) -> str:
    import jwt

    parts = urlsplit(endpoint)
    claims = {"aud": f"{parts.scheme}://{parts.netloc}", "exp": int(time.time()) + JWT_TTL_SECONDS, "sub": settings.WEBPUSH_VAPID_SUBJECT}
    key = _vapid_private_key()
    token = jwt.encode(claims, key, algorithm="ES256")
    return f"vapid t={token}, k={b64u_encode(_public_bytes(key))}"


# ---------------------------------------------------------------- subscriptions


def _require_enabled() -> None:
    if not enabled():
        raise ServiceUnavailableError(detail="Web Push is not configured.", code=error_codes.PUSH_NOT_CONFIGURED)


def endpoint_allowed(endpoint: str) -> bool:
    try:
        parts = urlsplit(endpoint)
        port = parts.port
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or parts.username or parts.password or port not in (None, 443) or not host:
        return False
    return any(host == allowed or host.endswith("." + allowed) for allowed in settings.WEBPUSH_ALLOWED_HOSTS)


def _valid_keys(p256dh: str, auth: str) -> bool:
    from cryptography.hazmat.primitives.asymmetric import ec

    try:
        ua_public, secret = b64u_decode(p256dh), b64u_decode(auth)
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public)
    except (ValueError, TypeError):
        return False
    return len(ua_public) == 65 and len(secret) == 16


def subscribe(*, user, endpoint: str, p256dh: str, auth: str, user_agent: str = "") -> PushSubscription:
    _require_enabled()
    if not endpoint_allowed(endpoint):
        raise AppError("This push service is not allowed.", code=error_codes.PUSH_ENDPOINT_NOT_ALLOWED)
    if not _valid_keys(p256dh, auth):
        raise AppError("Invalid push subscription keys.", code=error_codes.VALIDATION_ERROR)
    sub, created = PushSubscription.objects.update_or_create(
        endpoint=endpoint,
        defaults={"user": user, "p256dh": p256dh, "auth": auth, "user_agent": (user_agent or "")[:200], "failures": 0},
    )
    log_event(audit_constants.SETTINGS_PUSH_SUBSCRIBED, user=user, metadata={"subscription_id": sub.id, "created": created})
    return sub


def unsubscribe(*, user, endpoint: str) -> None:
    deleted, _ = PushSubscription.objects.filter(user=user, endpoint=endpoint).delete()
    if not deleted:
        raise ResourceNotFoundError(detail="This device is not subscribed.", code=error_codes.PUSH_SUBSCRIPTION_NOT_FOUND)
    log_event(audit_constants.SETTINGS_PUSH_UNSUBSCRIBED, user=user, metadata={})


def push_state(*, user) -> dict:
    return {
        "enabled": enabled(),
        "public_key": public_key(),
        "subscriptions": list(PushSubscription.objects.filter(user=user).order_by("-created_at")),
    }


# ---------------------------------------------------------------- delivery


def send(sub: PushSubscription, payload: dict, *, ttl: int = 24 * 60 * 60, urgency: str = "normal") -> str:
    """'sent' | 'gone' (row deleted) | 'failed'. Never raises for a delivery problem."""
    import httpx

    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()[:MAX_PAYLOAD]
    try:
        data = encrypt(body, b64u_decode(sub.p256dh), b64u_decode(sub.auth))
        res = httpx.post(
            sub.endpoint,
            content=data,
            headers={
                "Content-Encoding": "aes128gcm",
                "Content-Type": "application/octet-stream",
                "TTL": str(ttl),
                "Urgency": urgency,
                "Authorization": vapid_authorization(sub.endpoint),
            },
            timeout=settings.WEBPUSH_TIMEOUT_SECONDS,
            follow_redirects=False,
        )
        status = res.status_code
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("web push failed: %s", type(exc).__name__)
        status = None
    if status is not None and 200 <= status < 300:
        PushSubscription.objects.filter(id=sub.id).update(failures=0, last_success_at=timezone.now())
        metrics.inc("notifications", channel="push", outcome="sent")
        return "sent"
    if status in (404, 410):
        PushSubscription.objects.filter(id=sub.id).delete()
        log_event(audit_constants.SETTINGS_PUSH_PRUNED, user=sub.user, metadata={"subscription_id": sub.id, "status": status})
        metrics.inc("notifications", channel="push", outcome="gone")
        return "gone"
    PushSubscription.objects.filter(id=sub.id).update(failures=F("failures") + 1)
    if sub.failures + 1 >= settings.WEBPUSH_MAX_FAILURES:
        PushSubscription.objects.filter(id=sub.id).delete()
        log_event(audit_constants.SETTINGS_PUSH_PRUNED, user=sub.user, metadata={"subscription_id": sub.id, "status": status or 0})
    metrics.inc("notifications", channel="push", outcome="failed")
    return "failed"


def notify_user(user, payload: dict) -> dict[str, int]:
    """Send to every device of the user → counts by outcome."""
    counts = {"sent": 0, "gone": 0, "failed": 0}
    if not enabled():
        return counts
    for sub in PushSubscription.objects.filter(user=user).select_related("user"):
        counts[send(sub, payload)] += 1
    return counts


def send_test(*, user) -> dict[str, int]:
    _require_enabled()
    if not PushSubscription.objects.filter(user=user).exists():
        raise ResourceNotFoundError(detail="No device is subscribed.", code=error_codes.PUSH_SUBSCRIPTION_NOT_FOUND)
    counts = notify_user(user, {"title": "LedgerMind", "body": "Notifications are on.", "url": "/settings"})
    log_event(audit_constants.SETTINGS_PUSH_TEST_SENT, user=user, metadata=counts)
    return counts
