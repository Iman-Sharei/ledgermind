import hashlib
import hmac
import json
import time
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.billing.models import BillingEvent, Subscription
from apps.billing.services.subscriptions import feature_allowed, has_plus
from apps.utils import error_codes

SECRET = "whsec_test_" + "x" * 24


def _generic(body: dict, *, ts=None, secret=SECRET):
    raw = json.dumps(body).encode()
    ts = str(int(ts if ts is not None else time.time()))
    sig = hmac.new(secret.encode(), ts.encode() + b"." + raw, hashlib.sha256).hexdigest()
    return APIClient().post(
        "/api/billing/webhook/", raw, content_type="application/json",
        HTTP_X_LEDGERMIND_TIMESTAMP=ts, HTTP_X_LEDGERMIND_SIGNATURE=f"sha256={sig}",
    )


def _stripe(body: dict, *, ts=None, secret=SECRET):
    raw = json.dumps(body).encode()
    ts = str(int(ts if ts is not None else time.time()))
    sig = hmac.new(secret.encode(), ts.encode() + b"." + raw, hashlib.sha256).hexdigest()
    return APIClient().post("/api/billing/webhook/", raw, content_type="application/json", HTTP_STRIPE_SIGNATURE=f"t={ts},v1={sig}")


@pytest.mark.django_db
def test_billing_off_by_default_means_everything_is_free(api, user, make_account):
    state = api.get("/api/billing/subscription/").json()
    assert state["billing_enabled"] is False and state["active"] is True
    assert all(state["features"].values())
    assert api.get("/api/reports/export/xlsx/").status_code == 200
    res = api.post("/api/billing/checkout/")
    assert res.status_code == 503 and res.json()["code"] == error_codes.BILLING_NOT_CONFIGURED
    assert _generic({"id": "evt_1", "type": "subscription.activated", "user_id": user.id}).status_code == 503


@pytest.mark.django_db
def test_listed_features_need_plus_until_a_signed_webhook_grants_it(api, user, make_account, billing_on):
    acc = make_account(user, balance="10")
    state = api.get("/api/billing/subscription/").json()
    assert state["active"] is False and state["features"] == {"agent": False, "cloud_backup": False, "export": False, "import": False}
    for res in (
        api.get("/api/reports/export/xlsx/"),
        api.post("/api/imports/csv/", {"account_id": acc.id, "csv_text": "date,amount,type\n2026-01-01,1,income\n"}, format="json"),
        api.post("/api/agent/ask/", {"message": "what's my balance?"}, format="json"),
        api.post("/api/settings/backups/"),
    ):
        assert res.status_code == 403 and res.json()["code"] == error_codes.PLUS_REQUIRED
    assert api.get("/api/reports/month/").status_code == 200  # not listed → still free

    url = api.post("/api/billing/checkout/").json()["url"]
    assert url == f"https://pay.example/plus?ref={user.id}&email=owner%40ledgermind.app"

    end = (timezone.now() + timedelta(days=30)).replace(microsecond=0)
    ok = _generic({"id": "evt_1", "type": "subscription.activated", "user_id": user.id, "current_period_end": end.isoformat(), "external_id": "sub_9"})
    assert ok.status_code == 200 and ok.json() == {"status": "processed"}
    assert api.get("/api/billing/subscription/").json()["active"] is True
    assert api.get("/api/reports/export/xlsx/").status_code == 200

    assert _generic({"id": "evt_1", "type": "subscription.activated", "user_id": user.id}).json() == {"status": "duplicate"}
    _generic({"id": "evt_2", "type": "subscription.canceled", "email": user.email})
    assert has_plus(user) is False and Subscription.objects.get(user=user).external_id == "sub_9"


@pytest.mark.django_db
def test_webhook_rejects_forged_stale_and_malformed_calls(user, billing_on):
    body = {"id": "evt_x", "type": "subscription.activated", "user_id": user.id}
    for res in (
        _generic(body, secret="wrong-secret"),
        _generic(body, ts=time.time() - 3600),  # replayed an hour later
        APIClient().post("/api/billing/webhook/", json.dumps(body), content_type="application/json"),  # unsigned
    ):
        assert res.status_code == 400 and res.json()["code"] == error_codes.BILLING_SIGNATURE_INVALID
    assert _generic({"type": "subscription.activated", "user_id": user.id}).json()["code"] == error_codes.BILLING_EVENT_INVALID  # no id
    assert not Subscription.objects.exists() and not BillingEvent.objects.exists()
    unknown = _generic({"id": "evt_y", "type": "subscription.activated", "user_id": 999999})
    assert unknown.json() == {"status": "ignored"} and not Subscription.objects.exists()


@pytest.mark.django_db
def test_stripe_checkout_then_subscription_updates(user, billing_on):
    billing_on.BILLING_PROVIDER = "stripe"
    done = _stripe({"id": "evt_a", "type": "checkout.session.completed", "data": {"object": {"client_reference_id": str(user.id), "subscription": "sub_42"}}})
    assert done.json() == {"status": "processed"}
    sub = Subscription.objects.get(user=user)
    assert (sub.provider, sub.external_id, sub.status) == ("stripe", "sub_42", "active")
    period_end = int(time.time()) + 86400 * 30
    _stripe({"id": "evt_b", "type": "customer.subscription.updated", "data": {"object": {"id": "sub_42", "status": "past_due", "current_period_end": period_end}}})
    sub.refresh_from_db()
    assert sub.status == "past_due" and int(sub.current_period_end.timestamp()) == period_end
    assert feature_allowed(user, "export") is False
    _stripe({"id": "evt_c", "type": "customer.subscription.deleted", "data": {"object": {"id": "sub_42", "status": "canceled"}}})
    sub.refresh_from_db()
    assert sub.status == "canceled"
    bad = _stripe({"id": "evt_d", "type": "customer.subscription.updated"}, secret="nope")
    assert bad.status_code == 400 and bad.json()["code"] == error_codes.BILLING_SIGNATURE_INVALID


@pytest.mark.django_db
def test_expired_period_ends_plus_and_daily_backup_skips_unentitled_users(user, billing_on):
    from apps.settings_app.models import UserSettings
    from apps.settings_app.tasks import cloud_backup_all

    Subscription.objects.create(user=user, status="active", current_period_end=timezone.now() - timedelta(minutes=1))
    assert has_plus(user) is False
    UserSettings.objects.update_or_create(user=user, defaults={"cloud_backup_enabled": True})
    assert cloud_backup_all() == 0  # skipped quietly, not an error
    Subscription.objects.filter(user=user).update(current_period_end=timezone.now() + timedelta(days=1))
    assert cloud_backup_all() == 1
