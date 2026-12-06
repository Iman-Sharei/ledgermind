"""
OWASP API Top 10 sweeps (ADR 0004):
- API1 BOLA / IDOR: every route with an object id, every method, called by another signed-in user with the
  owner's ids → never 2xx, and the owner's data is unchanged;
- API3 mass assignment: privileged fields in write bodies are ignored;
- API4 resource consumption: heavy endpoints are throttled per user;
- logs / audit never carry secrets.
"""

import re
from datetime import timedelta
from decimal import Decimal

import pytest
from actlog.models import ActLog
from django.urls import URLPattern, URLResolver, get_resolver
from django.utils import timezone
from rest_framework.test import APIClient

from apps.agent_ui.models import AgentSuggestion
from apps.assets.models import NonCashAsset
from apps.authn.models import DeviceSession
from apps.budget.models import BudgetLimit
from apps.dues.models import Cheque, DebtParty, InstallmentPlan, Note, Party, Reminder
from apps.ledger.models import AccountBook, Category, Transaction
from apps.ledger.services.accounts import create_account
from apps.ledger.services.transactions import create_expense_income
from apps.settings_app.models import WebAuthnCredential


def _routes(patterns, prefix=""):
    for p in patterns:
        route = prefix + str(p.pattern)
        if isinstance(p, URLResolver):
            yield from _routes(p.url_patterns, route)
        elif isinstance(p, URLPattern) and route.startswith("api/") and "<" in route:
            yield "/" + route


OBJECT_ROUTES = sorted(set(_routes(get_resolver().url_patterns)))


@pytest.fixture
def victim(make_user):
    owner = make_user("victim@ledgermind.app")
    today = timezone.localdate()
    account = create_account(user=owner, kind="bank_card", name="Main", currency="AMD", initial_balance=Decimal("1000"))
    category = Category.objects.filter(user=owner, kind="expense").first()
    txn = create_expense_income(user=owner, txn_type="expense", amount=Decimal("10"), account_id=account.id, category_id=category.id, occurred_on=today, title="Coffee")
    party = Party.objects.create(user=owner, name="Aram")
    ids = {
        "account_id": account.id,
        "category_id": category.id,
        "txn_id": txn.id,
        "budget_id": BudgetLimit.objects.create(user=owner, category=category, year=today.year, month=today.month, limit_amount=Decimal("50")).id,
        "party_id": party.id,
        "note_id": Note.objects.create(user=owner, title="n", occurred_on=today).id,
        "cheque_id": Cheque.objects.create(user=owner, amount=Decimal("5"), due_date=today, direction="payable").id,
        "plan_id": InstallmentPlan.objects.create(user=owner, title="p", installment_amount=Decimal("5"), count=3, start_date=today).id,
        "debt_id": DebtParty.objects.create(user=owner, direction="payable", amount=Decimal("5")).id,
        "reminder_id": Reminder.objects.create(user=owner, title="r", due_at=timezone.now() + timedelta(days=1)).id,
        "asset_id": NonCashAsset.objects.create(user=owner, name="Gold", asset_type="gold").id,
        "suggestion_id": AgentSuggestion.objects.create(user=owner, message="m", expires_at=timezone.now() + timedelta(days=1)).id,
        "credential_id": WebAuthnCredential.objects.create(user=owner, credential_id="cred", public_key=b"k", alg=-7).id,
        "session_id": DeviceSession.objects.create(user=owner).id,
    }
    return owner, ids


def _snapshot(owner) -> dict:
    return {
        "balance": str(AccountBook.objects.get(user=owner).balance),
        "txns": list(Transaction.objects.filter(user=owner).values_list("id", "amount", "category_id", "title")),
        "budgets": list(BudgetLimit.objects.filter(user=owner).values_list("id", "limit_amount")),
        "cheques": list(Cheque.objects.filter(user=owner).values_list("id", "status", "linked_transaction_id")),
        "plans": list(InstallmentPlan.objects.filter(user=owner).values_list("id", "paid_count")),
        "parties": list(Party.objects.filter(user=owner).values_list("id", "name", "balance")),
        "notes": Note.objects.filter(user=owner).count(),
        "reminders": Reminder.objects.filter(user=owner).count(),
        "assets": NonCashAsset.objects.filter(user=owner).count(),
        "suggestions": list(AgentSuggestion.objects.filter(user=owner).values_list("id", "status")),
        "credentials": WebAuthnCredential.objects.filter(user=owner).count(),
        "sessions": DeviceSession.objects.filter(user=owner, revoked_at__isnull=True).count(),
    }


def test_object_route_inventory_is_covered():
    kwargs = {k for r in OBJECT_ROUTES for k in re.findall(r"<\w+:(\w+)>", r)}
    known = {
        "account_id", "category_id", "txn_id", "budget_id", "party_id", "note_id", "cheque_id", "plan_id",
        "debt_id", "reminder_id", "asset_id", "suggestion_id", "credential_id", "session_id",
    }
    assert kwargs <= known, f"new object routes need a victim object: {kwargs - known}"
    assert len(OBJECT_ROUTES) >= 20


@pytest.mark.django_db
def test_no_route_reaches_another_users_objects(victim, make_user):
    owner, ids = victim
    attacker = make_user("attacker@ledgermind.app")
    # the attacker owns objects too, so "pick my own account" payload fields point somewhere valid
    mine = create_account(user=attacker, kind="other", name="Mine", currency="AMD", initial_balance=Decimal("1000"))
    client = APIClient()
    client.force_authenticate(attacker)
    before = _snapshot(owner)
    body = {
        "account_id": mine.id, "amount": "1.00", "status": "cleared", "title": "pwned", "name": "pwned",
        "limit_amount": "1.00", "category_id": ids["category_id"], "feedback": "accept", "password": "Str0ng-Ledger-Pass!",
    }
    leaks = []
    for route in OBJECT_ROUTES:
        path = re.sub(r"<\w+:(\w+)>", lambda m: str(ids[m.group(1)]), route)
        for method in ("get", "post", "patch", "put", "delete"):
            res = getattr(client, method)(path, body, format="json")
            if 200 <= res.status_code < 300:
                leaks.append((method, path, res.status_code))
    assert leaks == []
    assert _snapshot(owner) == before


@pytest.mark.django_db
def test_mass_assignment_of_privileged_fields_is_ignored(user):
    client = APIClient()
    client.force_authenticate(user)
    res = client.patch(
        "/api/accounts/me/",
        {"display_name": "Me", "is_staff": True, "is_superuser": True, "is_plus": True, "email": "x@y.z", "email_verified_at": "2020-01-01T00:00:00Z"},
        format="json",
    )
    assert res.status_code == 200
    user.refresh_from_db()
    assert (user.display_name, user.is_staff, user.is_superuser, user.is_plus, user.email, user.email_verified_at) == (
        "Me", False, False, False, "owner@ledgermind.app", None,
    )
    acc = client.post("/api/ledger/accounts/", {"kind": "other", "name": "A", "currency": "AMD", "balance": "999999", "user": 999}, format="json")
    assert acc.status_code == 201 and AccountBook.objects.get(id=acc.data["id"]).user_id == user.id
    assert AccountBook.objects.get(id=acc.data["id"]).balance == Decimal("0")


@pytest.mark.django_db
@pytest.mark.parametrize("method,path", [("get", "/api/reports/export/xlsx/?year=2026&month=1"), ("get", "/api/settings/backup/")])
def test_heavy_endpoints_are_throttled_per_user(user, monkeypatch, method, path):
    from rest_framework.throttling import ScopedRateThrottle

    monkeypatch.setattr(ScopedRateThrottle, "THROTTLE_RATES", {"auth": "1000/min", "pin": "1000/min", "heavy": "2/hour"})
    client = APIClient()
    client.force_authenticate(user)
    codes = [getattr(client, method)(path).status_code for _ in range(3)]
    assert codes[:2] == [200, 200] and codes[2] == 429


SECRET_KEYS = re.compile(r"password|token|secret|otp|code_value|refresh|access|pin\b|recovery", re.I)


@pytest.mark.django_db
@pytest.mark.usefixtures("refresh_in_body")
def test_audit_metadata_never_carries_secrets(settings):
    client = APIClient()
    reg = client.post("/api/auth/register/", {"email": "a@ledgermind.app", "password": "Str0ng-Ledger-Pass!"}, format="json").data
    client.post("/api/auth/login/", {"email": "a@ledgermind.app", "password": "wrong-wrong-1"}, format="json")
    client.post("/api/auth/refresh/", {"refresh": reg["refresh"]}, format="json")
    api = APIClient()
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {reg['access']}")
    api.post("/api/auth/password/change/", {"current_password": "Str0ng-Ledger-Pass!", "new_password": "An0ther-Str0ng-Pass?"}, format="json")
    api.post("/api/settings/pin/", {"pin": "1234"}, format="json")
    api.post("/api/auth/2fa/setup/", {}, format="json")
    assert ActLog.objects.count() >= 5
    for entry in ActLog.objects.all():
        flat = repr(entry.metadata)
        assert "Str0ng-Ledger-Pass!" not in flat and "An0ther-Str0ng-Pass?" not in flat and reg["refresh"] not in flat
        assert not [k for k in entry.metadata if SECRET_KEYS.search(k) and k not in ("sessions_revoked", "recovery_codes")], entry.action
