from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.agent_ui.models import AgentSuggestion, SpendProfile
from apps.agent_ui.services.graph import classify_intent
from apps.agent_ui.services.profile_builder import build_spend_profile
from apps.ledger.models import AccountBook, Category, CategoryKind, Transaction, TransactionType


@pytest.fixture
def user(db):
    User = get_user_model()
    return User.objects.create_user(email="agent@example.com", password="pass12345")


@pytest.fixture
def seeded_user(user):
    acct = AccountBook.objects.create(
        user=user,
        name="Cash",
        currency="AMD",
        balance=Decimal("500000"),
    )
    cat = Category.objects.create(user=user, kind=CategoryKind.EXPENSE, name="Food")
    today = date.today()
    for i in range(8):
        Transaction.objects.create(
            user=user,
            type=TransactionType.EXPENSE,
            amount=Decimal("10000"),
            currency="AMD",
            account=acct,
            category=cat,
            title=f"lunch {i}",
            note="غذا",
            occurred_on=today - timedelta(days=i * 3),
        )
        Transaction.objects.create(
            user=user,
            type=TransactionType.INCOME,
            amount=Decimal("200000"),
            currency="AMD",
            account=acct,
            title="salary",
            occurred_on=today - timedelta(days=i * 7),
        )
    return user


@pytest.mark.django_db
def test_classify_intent_persian():
    assert classify_intent("می‌خوام وام بگیرم") == "loan"
    assert classify_intent("قسط ماشین") == "installment"
    assert classify_intent("می‌خوام گوشی بخرم") == "purchase"


@pytest.mark.django_db
def test_build_spend_profile_ready(seeded_user):
    profile = build_spend_profile(user=seeded_user)
    assert isinstance(profile, SpendProfile)
    assert profile.months_covered >= 1
    assert profile.ready is True
    assert "avg_expense" in profile.profile_json


@pytest.mark.django_db
def test_advise_api_rule_based(seeded_user, settings):
    settings.AGENT_ENABLED = True
    settings.OPENAI_API_KEY = ""
    client = APIClient()
    client.force_authenticate(user=seeded_user)
    resp = client.post(
        "/api/agent/advise/",
        {"message": "می‌خوام یک خرید بزرگ انجام بدم", "intent": "purchase", "amount": "900000", "currency": "AMD"},
        format="json",
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["intent"] == "purchase"
    assert body["affordability"] in ("yes", "stretch", "no", "unknown")
    assert AgentSuggestion.objects.filter(user=seeded_user).exists()


@pytest.mark.django_db
def test_strip_when_disabled(user, settings):
    settings.AGENT_ENABLED = False
    client = APIClient()
    client.force_authenticate(user=user)
    resp = client.get("/api/agent/strip/")
    assert resp.status_code == 200
    assert resp.json()["enabled"] is False


@pytest.mark.django_db
def test_feedback_flow(seeded_user, settings):
    settings.AGENT_ENABLED = True
    settings.OPENAI_API_KEY = ""
    client = APIClient()
    client.force_authenticate(user=seeded_user)
    created = client.post("/api/agent/advise/", {"message": "خرج روزمره"}, format="json")
    sid = created.json()["id"]
    fb = client.post(f"/api/agent/suggestions/{sid}/feedback/", {"action": "dismiss"}, format="json")
    assert fb.status_code == 200
    assert fb.json()["status"] == "dismissed"
