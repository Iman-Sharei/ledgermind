"""
LedgerMind Plus — entitlements (ADR 0003: env-driven, graceful when unset).

Billing off (BILLING_ENABLED unset, the default) → everyone has every feature, exactly as before.
Billing on → the features listed in PLUS_FEATURES (e.g. "agent,cloud_backup,export") need an active
subscription; everything else stays free. Subscriptions change only through verified webhooks, except the
user's own "cancel at period end" switch, which goes to the provider first (Stripe API) and is confirmed
by its webhook.

Who has Plus:
- active / trialing, until current_period_end;
- canceled with cancel_at_period_end, until current_period_end (they paid for it);
- past due (card failed, provider retrying), for BILLING_GRACE_DAYS after current_period_end (0 = off).
"""

from __future__ import annotations

import re
from datetime import timedelta
from urllib.parse import quote

from actlog import log_event
from django.conf import settings
from django.utils import timezone

from apps.billing.models import Subscription
from apps.utils import audit_constants, error_codes
from apps.utils.exceptions import ForbiddenError, ResourceNotFoundError, ServiceUnavailableError

FEATURES = ("agent", "cloud_backup", "export", "import")  # names PLUS_FEATURES may list
LIVE_STATUSES = (Subscription.Status.ACTIVE, Subscription.Status.TRIALING)


def plus_features() -> list[str]:
    return [f for f in settings.PLUS_FEATURES if f in FEATURES]


def grace_until(sub: Subscription | None):
    """End of the past-due grace window, or None (not past due / grace off)."""
    if sub is None or sub.status != Subscription.Status.PAST_DUE or settings.BILLING_GRACE_DAYS <= 0:
        return None
    return (sub.current_period_end or sub.updated_at) + timedelta(days=settings.BILLING_GRACE_DAYS)


def _entitled(sub: Subscription | None) -> bool:
    if sub is None:
        return False
    now, end = timezone.now(), sub.current_period_end
    if sub.status in LIVE_STATUSES:
        return end is None or end >= now
    if sub.status == Subscription.Status.CANCELED:
        return sub.cancel_at_period_end and end is not None and end >= now
    if sub.status == Subscription.Status.PAST_DUE:
        grace = grace_until(sub)
        return grace is not None and grace >= now
    return False


def has_plus(user) -> bool:
    return not settings.BILLING_ENABLED or _entitled(Subscription.objects.filter(user=user).first())


def feature_allowed(user, feature: str) -> bool:
    return not settings.BILLING_ENABLED or feature not in plus_features() or has_plus(user)


def require_feature(user, feature: str) -> None:
    """Call at the entry of a Plus-able use case; a no-op unless billing is on and the feature is listed."""
    if not feature_allowed(user, feature):
        raise ForbiddenError(detail="This feature is part of LedgerMind Plus.", code=error_codes.PLUS_REQUIRED)


def subscription_state(user) -> dict:
    sub = Subscription.objects.filter(user=user).first()
    return {
        "billing_enabled": settings.BILLING_ENABLED,
        "plan": sub.plan if sub else None,
        "status": sub.status if sub else None,
        "current_period_end": sub.current_period_end if sub else None,
        "cancel_at_period_end": bool(sub and sub.cancel_at_period_end),
        "grace_until": grace_until(sub),
        "active": has_plus(user),
        "checkout_available": bool(settings.BILLING_ENABLED and settings.BILLING_CHECKOUT_URL),
        "portal_available": bool(settings.BILLING_ENABLED and settings.BILLING_PORTAL_URL),
        "cancel_available": _api_cancel_possible(sub),
        "features": {f: feature_allowed(user, f) for f in FEATURES},
    }


def _fill(template: str, user) -> str:
    return template.replace("{user_id}", str(user.id)).replace("{email}", quote(user.email))


def checkout_url(user) -> str:
    """The provider's hosted checkout / payment link, tagged with the user (no card data ever touches us)."""
    if not (settings.BILLING_ENABLED and settings.BILLING_CHECKOUT_URL):
        raise ServiceUnavailableError(detail="Subscriptions are not available yet.", code=error_codes.BILLING_NOT_CONFIGURED)
    url = _fill(settings.BILLING_CHECKOUT_URL, user)
    log_event(audit_constants.BILLING_CHECKOUT_STARTED, user=user, metadata={})
    return url


def portal_url(user) -> str:
    """The provider's customer portal (card, invoices, cancel) — the provider authenticates the user there."""
    if not (settings.BILLING_ENABLED and settings.BILLING_PORTAL_URL):
        raise ServiceUnavailableError(detail="The subscription portal is not available.", code=error_codes.BILLING_NOT_CONFIGURED)
    log_event(audit_constants.BILLING_PORTAL_OPENED, user=user, metadata={})
    return _fill(settings.BILLING_PORTAL_URL, user)


_STRIPE_SUB_ID = re.compile(r"^sub_[A-Za-z0-9]{6,120}$")
CANCELABLE = (*LIVE_STATUSES, Subscription.Status.PAST_DUE)


def _api_cancel_possible(sub: Subscription | None) -> bool:
    return bool(
        settings.BILLING_ENABLED
        and settings.BILLING_API_KEY
        and sub is not None
        and sub.provider == "stripe"
        and sub.status in CANCELABLE
        and _STRIPE_SUB_ID.match(sub.external_id or "")
    )


def _stripe_set_cancel(external_id: str, cancel: bool) -> None:
    """One bounded call, no retry in the request path (the user can press again; the change is idempotent)."""
    import httpx

    try:
        res = httpx.post(
            f"https://api.stripe.com/v1/subscriptions/{external_id}",
            data={"cancel_at_period_end": "true" if cancel else "false"},
            auth=(settings.BILLING_API_KEY, ""),
            headers={"Idempotency-Key": f"lm-cancel-{external_id}-{int(cancel)}-{timezone.now():%Y%m%d%H%M}"},
            timeout=settings.BILLING_API_TIMEOUT_SECONDS,
        )
        res.raise_for_status()
    except httpx.HTTPError as exc:
        raise ServiceUnavailableError(detail="The payment provider did not accept the change.", code=error_codes.BILLING_PROVIDER_ERROR) from exc


def set_cancel_at_period_end(*, user, cancel: bool) -> dict:
    """Stop (or resume) renewal; Plus stays until the paid period ends. Provider first, then our row."""
    if not settings.BILLING_ENABLED:
        raise ServiceUnavailableError(detail="Subscriptions are not available yet.", code=error_codes.BILLING_NOT_CONFIGURED)
    sub = Subscription.objects.filter(user=user, status__in=CANCELABLE).first()
    if sub is None:
        raise ResourceNotFoundError(detail="No running subscription.", code=error_codes.BILLING_NO_SUBSCRIPTION)
    if not _api_cancel_possible(sub):
        raise ServiceUnavailableError(detail="Cancel from the subscription portal.", code=error_codes.BILLING_CANCEL_UNAVAILABLE)
    if sub.cancel_at_period_end != cancel:
        _stripe_set_cancel(sub.external_id, cancel)
        Subscription.objects.filter(id=sub.id).update(cancel_at_period_end=cancel, updated_at=timezone.now())
    log_event(
        audit_constants.BILLING_CANCEL_SCHEDULED if cancel else audit_constants.BILLING_CANCEL_REVERTED,
        user=user,
        metadata={"subscription_id": sub.id},
    )
    return subscription_state(user)
