"""
Payment-provider webhooks → Subscription. Signature first, then idempotency, then the state change.

Providers (BILLING_PROVIDER):
- "generic": any gateway or a small relay posts our JSON with
  `X-LedgerMind-Timestamp: <unix>` and `X-LedgerMind-Signature: sha256=HMAC(secret, "<ts>.<raw body>")`;
  body {"id", "type": subscription.activated|renewed|past_due|canceled|expired, "user_id" | "email",
  "plan"?, "current_period_end"? (ISO or unix), "external_id"?, "cancel_at_period_end"? (true = renewal off)}.
- "stripe": Stripe's own `Stripe-Signature: t=…,v1=…` scheme; handles checkout.session.completed
  (client_reference_id = our user id, from the payment link) and customer.subscription.*.
Timestamps older than BILLING_WEBHOOK_TOLERANCE_SECONDS are rejected (replay protection).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from datetime import datetime, UTC

from actlog import log_event
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.utils.dateparse import parse_datetime

from apps.billing.models import BillingEvent, Subscription
from apps.utils import audit_constants, error_codes
from apps.utils.exceptions import AppError, ServiceUnavailableError

GENERIC_STATUS = {
    "subscription.activated": Subscription.Status.ACTIVE,
    "subscription.renewed": Subscription.Status.ACTIVE,
    "subscription.trialing": Subscription.Status.TRIALING,
    "subscription.past_due": Subscription.Status.PAST_DUE,
    "subscription.canceled": Subscription.Status.CANCELED,
    "subscription.expired": Subscription.Status.EXPIRED,
}
STRIPE_STATUS = {
    "active": Subscription.Status.ACTIVE,
    "trialing": Subscription.Status.TRIALING,
    "past_due": Subscription.Status.PAST_DUE,
    "unpaid": Subscription.Status.PAST_DUE,
    "canceled": Subscription.Status.CANCELED,
    "incomplete_expired": Subscription.Status.EXPIRED,
}


def _invalid(detail: str) -> AppError:
    return AppError(detail, code=error_codes.BILLING_SIGNATURE_INVALID)


def _fresh(ts: str) -> None:
    try:
        age = abs(time.time() - int(ts))
    except (TypeError, ValueError) as exc:
        raise _invalid("Missing or bad webhook timestamp.") from exc
    if age > settings.BILLING_WEBHOOK_TOLERANCE_SECONDS:
        raise _invalid("Webhook timestamp is outside the tolerance window.")


def _mac(secret: str, ts: str, body: bytes) -> str:
    return hmac.new(secret.encode(), ts.encode() + b"." + body, hashlib.sha256).hexdigest()


def verify_generic(body: bytes, headers) -> None:
    ts = headers.get("X-LedgerMind-Timestamp", "")
    _fresh(ts)
    given = headers.get("X-LedgerMind-Signature", "").removeprefix("sha256=")
    if not hmac.compare_digest(given, _mac(settings.BILLING_WEBHOOK_SECRET, ts, body)):
        raise _invalid("Bad webhook signature.")


def verify_stripe(body: bytes, headers) -> None:
    parts: dict[str, list[str]] = {}
    for item in headers.get("Stripe-Signature", "").split(","):
        key, _, value = item.strip().partition("=")
        parts.setdefault(key, []).append(value)
    ts = (parts.get("t") or [""])[0]
    _fresh(ts)
    expected = _mac(settings.BILLING_WEBHOOK_SECRET, ts, body)
    if not any(hmac.compare_digest(v, expected) for v in parts.get("v1", [])):
        raise _invalid("Bad Stripe signature.")


def _when(value) -> datetime | None:
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)) or str(value).isdigit():
        return datetime.fromtimestamp(int(value), tz=UTC)
    parsed = parse_datetime(str(value))
    if parsed is None:
        raise AppError("Bad current_period_end.", code=error_codes.BILLING_EVENT_INVALID)
    return parsed


def _find_user(*, user_id=None, email=None):
    users = get_user_model().objects
    if user_id not in (None, ""):
        try:
            return users.filter(id=int(user_id)).first()
        except (TypeError, ValueError):
            return None
    return users.filter(email__iexact=str(email or "").strip()).first() if email else None


def _apply(*, provider: str, event_id: str, event_type: str, user, changes: dict) -> str:
    try:
        with transaction.atomic():
            BillingEvent.objects.create(provider=provider, event_id=event_id, type=event_type, user=user)
            if user is None or not changes:
                return "ignored"
            sub, _ = Subscription.objects.select_for_update().get_or_create(user=user, defaults={"provider": provider})
            for field, value in changes.items():
                setattr(sub, field, value)
            sub.provider = provider
            sub.save()
    except IntegrityError:  # the provider retried an event we already applied
        return "duplicate"
    log_event(
        audit_constants.BILLING_SUBSCRIPTION_UPDATED,
        user=user,
        metadata={"provider": provider, "event": event_type, "status": changes.get("status", "")},
    )
    return "processed"


def _generic_event(payload: dict) -> tuple[str, str, object, dict]:
    event_type = str(payload.get("type", ""))
    user = _find_user(user_id=payload.get("user_id"), email=payload.get("email"))
    changes: dict = {}
    if event_type in GENERIC_STATUS:
        changes["status"] = GENERIC_STATUS[event_type]
        if "current_period_end" in payload:
            changes["current_period_end"] = _when(payload.get("current_period_end"))
        if payload.get("plan"):
            changes["plan"] = str(payload["plan"])[:32]
        if payload.get("external_id"):
            changes["external_id"] = str(payload["external_id"])[:128]
        changes["cancel_at_period_end"] = payload.get("cancel_at_period_end") is True
    return str(payload.get("id", "")), event_type, user, changes


def _stripe_period_end(obj: dict):
    """Newer Stripe API versions moved current_period_end from the subscription to its items."""
    if obj.get("current_period_end"):
        return obj["current_period_end"]
    items = ((obj.get("items") or {}).get("data")) or []
    ends = [i.get("current_period_end") for i in items if isinstance(i, dict) and i.get("current_period_end")]
    return max(ends) if ends else None


def _stripe_event(payload: dict) -> tuple[str, str, object, dict]:
    event_type = str(payload.get("type", ""))
    obj = (payload.get("data") or {}).get("object") or {}
    user, changes = None, {}
    if event_type == "checkout.session.completed":
        user = _find_user(user_id=obj.get("client_reference_id"), email=(obj.get("customer_details") or {}).get("email"))
        changes = {"status": Subscription.Status.ACTIVE, "external_id": str(obj.get("subscription") or "")[:128], "cancel_at_period_end": False}
    elif event_type.startswith("customer.subscription."):
        sub = Subscription.objects.filter(provider="stripe", external_id=str(obj.get("id", ""))).first() if obj.get("id") else None
        user = sub.user if sub else _find_user(user_id=(obj.get("metadata") or {}).get("user_id"))
        status = Subscription.Status.CANCELED if event_type.endswith(".deleted") else STRIPE_STATUS.get(str(obj.get("status")))
        if status:
            changes = {
                "status": status,
                "current_period_end": _when(_stripe_period_end(obj)),
                "external_id": str(obj.get("id", ""))[:128],
                "cancel_at_period_end": bool(obj.get("cancel_at_period_end")),
            }
    return str(payload.get("id", "")), event_type, user, changes


def handle_webhook(*, body: bytes, headers) -> str:
    if not (settings.BILLING_ENABLED and settings.BILLING_WEBHOOK_SECRET):
        raise ServiceUnavailableError(detail="Billing is not configured.", code=error_codes.BILLING_NOT_CONFIGURED)
    provider = settings.BILLING_PROVIDER
    (verify_stripe if provider == "stripe" else verify_generic)(body, headers)
    try:
        payload = json.loads(body)
    except (ValueError, UnicodeDecodeError) as exc:
        raise AppError("Webhook body is not JSON.", code=error_codes.BILLING_EVENT_INVALID) from exc
    if not isinstance(payload, dict):
        raise AppError("Webhook body must be a JSON object.", code=error_codes.BILLING_EVENT_INVALID)
    event_id, event_type, user, changes = (_stripe_event if provider == "stripe" else _generic_event)(payload)
    if not event_id:
        raise AppError("Webhook event has no id.", code=error_codes.BILLING_EVENT_INVALID)
    return _apply(provider=provider, event_id=event_id[:128], event_type=event_type[:64], user=user, changes=changes)
