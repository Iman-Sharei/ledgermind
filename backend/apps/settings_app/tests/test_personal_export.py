"""Personal data export: complete, no secrets, step-up password, audited, owner-only."""

import json
from decimal import Decimal

import pytest
from actlog.models import ActLog
from django.utils import timezone

from apps.utils import audit_constants, error_codes

PASSWORD = "Str0ng-passw0rd!"


@pytest.fixture
def owner(user):
    user.set_password(PASSWORD)
    user.save(update_fields=["password"])
    return user


@pytest.mark.django_db
def test_export_contains_everything_about_me_and_nothing_secret(api, owner, other_user, make_account, category):
    from apps.agent_ui.models import AgentRun, AgentSuggestion
    from apps.authn.models import TOTPDevice
    from apps.ledger.services.transactions import create_expense_income
    from apps.settings_app.models import PushSubscription
    from apps.settings_app.services.preferences import set_pin

    acc = make_account(owner, balance="1000")
    create_expense_income(user=owner, txn_type="expense", amount=Decimal("10"), account_id=acc.id, occurred_on=timezone.localdate(), category_id=category("Café").id, title="espresso")
    other_acc = make_account(other_user, name="Theirs", balance="500")
    create_expense_income(user=other_user, txn_type="expense", amount=Decimal("99"), account_id=other_acc.id, occurred_on=timezone.localdate(), title="not mine")
    AgentSuggestion.objects.create(user=owner, message="can I afford a bike?", status="dismissed")
    AgentRun.objects.create(user=owner, entry="advise", input_tokens=10, cost_usd=Decimal("0.000123"))
    TOTPDevice.objects.create(user=owner, secret="JBSWY3DPEHPK3PXP", confirmed_at=timezone.now(), recovery_codes=["hash-1"])
    PushSubscription.objects.create(user=owner, endpoint="https://fcm.googleapis.com/fcm/send/SECRET-ENDPOINT", p256dh="P256DH-KEY", auth="AUTH-SECRET")
    set_pin(user=owner, pin="1234")

    res = api.post("/api/settings/export/", {"password": PASSWORD}, format="json")
    assert res.status_code == 200
    assert res["Content-Disposition"].startswith('attachment; filename="ledgermind-personal-data-') and res["Cache-Control"] == "no-store"
    body = res.json()
    assert body["format"] == "ledgermind-personal-data-export" and body["profile"]["email"] == owner.email
    assert [t["title"] for t in body["data"]["transactions"]] == ["Initial balance", "espresso"]  # only mine
    assert body["security"]["two_step_sign_in"] is True
    assert body["security"]["push_devices"] == [{"service": "fcm.googleapis.com", "user_agent": "", "created_at": body["security"]["push_devices"][0]["created_at"], "last_success_at": None}]
    assert body["assistant"]["suggestions"][0]["message"] == "can I afford a bike?" and body["assistant"]["runs"][0]["input_tokens"] == 10
    actions = {e["action"] for e in body["audit_log"]}
    assert {audit_constants.LEDGER_TXN_CREATED, audit_constants.SETTINGS_PIN_SET} <= actions
    assert all(e["action"] != audit_constants.LEDGER_TXN_CREATED or e["metadata"] for e in body["audit_log"])

    raw = json.dumps(body)
    for secret in ("JBSWY3DPEHPK3PXP", "hash-1", "SECRET-ENDPOINT", "P256DH-KEY", "AUTH-SECRET", owner.password, "pin_hash", "refresh_jti", "not mine"):
        assert secret not in raw, secret
    event = ActLog.objects.filter(user=owner, action=audit_constants.SETTINGS_PERSONAL_DATA_EXPORTED).get()
    assert event.metadata["transactions"] == 2


@pytest.mark.django_db
def test_export_requires_the_password_again(api, owner):
    for body in ({}, {"password": "wrong"}):
        res = api.post("/api/settings/export/", body, format="json")
        assert res.status_code in (400, 403)
    res = api.post("/api/settings/export/", {"password": "wrong"}, format="json")
    assert res.json()["code"] == error_codes.PASSWORD_CONFIRMATION_FAILED
    assert not ActLog.objects.filter(action=audit_constants.SETTINGS_PERSONAL_DATA_EXPORTED).exists()


@pytest.mark.django_db
def test_export_needs_a_session():
    from rest_framework.test import APIClient

    assert APIClient().post("/api/settings/export/", {"password": PASSWORD}, format="json").status_code == 401
