"""Customer portal, cancel at period end, past-due grace (all off unless configured)."""

from datetime import timedelta

import httpx
import pytest
from actlog.models import ActLog
from django.utils import timezone

from apps.billing.models import Subscription
from apps.billing.services.subscriptions import has_plus
from apps.billing.tests.test_billing import _generic, _stripe
from apps.utils import audit_constants, error_codes


def _sub(user, **kw):
    defaults = {"status": "active", "current_period_end": timezone.now() + timedelta(days=10), "provider": "stripe", "external_id": "sub_ABC123xyz"}
    return Subscription.objects.create(user=user, **{**defaults, **kw})


@pytest.mark.django_db
def test_entitlement_rules(user, billing_on):
    now = timezone.now()
    sub = _sub(user)
    assert has_plus(user)
    Subscription.objects.filter(id=sub.id).update(status="canceled", cancel_at_period_end=True)
    assert has_plus(user)  # paid until the period ends
    Subscription.objects.filter(id=sub.id).update(cancel_at_period_end=False)
    assert not has_plus(user)  # canceled outright
    Subscription.objects.filter(id=sub.id).update(status="canceled", cancel_at_period_end=True, current_period_end=now - timedelta(minutes=1))
    assert not has_plus(user)
    Subscription.objects.filter(id=sub.id).update(status="expired", current_period_end=now + timedelta(days=5))
    assert not has_plus(user)


@pytest.mark.django_db
def test_past_due_grace_is_off_by_default_and_bounded(user, billing_on):
    sub = _sub(user, status="past_due", current_period_end=timezone.now() - timedelta(days=2))
    assert billing_on.BILLING_GRACE_DAYS == 0 and not has_plus(user)
    billing_on.BILLING_GRACE_DAYS = 3
    assert has_plus(user)
    Subscription.objects.filter(id=sub.id).update(current_period_end=timezone.now() - timedelta(days=4))
    assert not has_plus(user)


@pytest.mark.django_db
def test_state_exposes_cancel_and_grace(api, user, billing_on):
    billing_on.BILLING_GRACE_DAYS = 7
    end = timezone.now() - timedelta(days=1)
    _sub(user, status="past_due", current_period_end=end)
    state = api.get("/api/billing/subscription/").json()
    assert state["active"] is True and state["cancel_at_period_end"] is False
    assert state["grace_until"].startswith((end + timedelta(days=7)).date().isoformat())
    assert state["portal_available"] is False and state["cancel_available"] is False


@pytest.mark.django_db
def test_portal_link(api, user, billing_on):
    res = api.post("/api/billing/portal/")
    assert res.status_code == 503 and res.json()["code"] == error_codes.BILLING_NOT_CONFIGURED
    billing_on.BILLING_PORTAL_URL = "https://billing.example/p/login/abc?prefilled_email={email}"
    res = api.post("/api/billing/portal/")
    assert res.status_code == 200 and res.json()["url"] == "https://billing.example/p/login/abc?prefilled_email=owner%40ledgermind.app"
    assert ActLog.objects.filter(action=audit_constants.BILLING_PORTAL_OPENED, user=user).exists()


@pytest.mark.django_db
def test_cancel_goes_to_stripe_first_then_keeps_plus_until_period_end(api, user, billing_on, monkeypatch):
    calls = []

    def fake_post(url, data, auth, headers, timeout):
        calls.append((url, data, auth[0]))
        return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", fake_post)
    billing_on.BILLING_API_KEY = "sk_test_x"
    _sub(user)
    res = api.post("/api/billing/cancel/", {"cancel_at_period_end": True}, format="json")
    assert res.status_code == 200 and res.json()["cancel_at_period_end"] is True and res.json()["active"] is True
    assert calls == [("https://api.stripe.com/v1/subscriptions/sub_ABC123xyz", {"cancel_at_period_end": "true"}, "sk_test_x")]
    api.post("/api/billing/cancel/", {"cancel_at_period_end": True}, format="json")
    assert len(calls) == 1  # already scheduled: no second provider call
    res = api.post("/api/billing/cancel/", {"cancel_at_period_end": False}, format="json")
    assert res.json()["cancel_at_period_end"] is False and calls[-1][1] == {"cancel_at_period_end": "false"}
    actions = list(ActLog.objects.filter(user=user, action__startswith="BILLING_CANCEL").values_list("action", flat=True))
    assert audit_constants.BILLING_CANCEL_SCHEDULED in actions and audit_constants.BILLING_CANCEL_REVERTED in actions


@pytest.mark.django_db
def test_cancel_failures_are_explicit(api, user, other_user, billing_on, monkeypatch):
    res = api.post("/api/billing/cancel/", {"cancel_at_period_end": True}, format="json")
    assert res.status_code == 404 and res.json()["code"] == error_codes.BILLING_NO_SUBSCRIPTION
    _sub(other_user)  # someone else's subscription is never touched
    res = api.post("/api/billing/cancel/", {"cancel_at_period_end": True}, format="json")
    assert res.status_code == 404
    sub = _sub(user, provider="generic", external_id="x")
    res = api.post("/api/billing/cancel/", {"cancel_at_period_end": True}, format="json")
    assert res.status_code == 503 and res.json()["code"] == error_codes.BILLING_CANCEL_UNAVAILABLE

    billing_on.BILLING_API_KEY = "sk_test_x"
    Subscription.objects.filter(id=sub.id).update(provider="stripe", external_id="sub_../../v1/customers")  # tampered id
    assert api.post("/api/billing/cancel/", {"cancel_at_period_end": True}, format="json").json()["code"] == error_codes.BILLING_CANCEL_UNAVAILABLE

    Subscription.objects.filter(id=sub.id).update(external_id="sub_ABC123xyz")

    def down(*a, **k):
        raise httpx.ConnectTimeout("timeout")

    monkeypatch.setattr(httpx, "post", down)
    res = api.post("/api/billing/cancel/", {"cancel_at_period_end": True}, format="json")
    assert res.status_code == 503 and res.json()["code"] == error_codes.BILLING_PROVIDER_ERROR
    assert Subscription.objects.get(id=sub.id).cancel_at_period_end is False  # nothing changed locally


@pytest.mark.django_db
def test_webhooks_carry_the_cancel_flag(user, billing_on):
    assert _generic({"id": "e1", "type": "subscription.activated", "user_id": user.id, "cancel_at_period_end": True}).status_code == 200
    assert Subscription.objects.get(user=user).cancel_at_period_end is True
    assert _generic({"id": "e2", "type": "subscription.renewed", "user_id": user.id}).status_code == 200
    assert Subscription.objects.get(user=user).cancel_at_period_end is False

    billing_on.BILLING_PROVIDER = "stripe"
    Subscription.objects.filter(user=user).update(provider="stripe", external_id="sub_S1abcdef")
    end = int((timezone.now() + timedelta(days=20)).timestamp())
    body = {
        "id": "evt_s1",
        "type": "customer.subscription.updated",
        "data": {"object": {"id": "sub_S1abcdef", "status": "active", "cancel_at_period_end": True, "items": {"data": [{"current_period_end": end}]}}},
    }
    assert _stripe(body).status_code == 200
    sub = Subscription.objects.get(user=user)
    assert sub.cancel_at_period_end is True and int(sub.current_period_end.timestamp()) == end  # period end read from items
