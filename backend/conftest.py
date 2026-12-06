import pytest

# Test settings come from pytest.ini (config.settings.test): pytest-django loads them before this file runs,
# so an os.environ default here would be too late and silently fall back to local settings.


@pytest.fixture(autouse=True)
def _isolate_backup_storage(settings):
    """Re-assigning STORAGES fires setting_changed, which drops Django's storage cache: a fresh InMemoryStorage per test."""
    settings.STORAGES = {**settings.STORAGES}


@pytest.fixture(autouse=True)
def _isolate_cache():
    """Rate-limit counters, PIN lockouts and agent strip cache must not leak between tests."""
    from django.core.cache import cache

    cache.clear()
    yield
    cache.clear()


# ---------------------------------------------------------------- shared factories


@pytest.fixture
def make_user(db):
    from apps.accounts.models import User
    from apps.ledger.services.categories import seed_default_categories

    counter = {"n": 0}

    def _make(email: str | None = None, **extra):
        counter["n"] += 1
        u = User.objects.create_user(email=email or f"user{counter['n']}@ledgermind.app", password="Str0ng-Ledger-Pass!", **extra)
        seed_default_categories(user=u)
        return u

    return _make


@pytest.fixture
def user(make_user):
    return make_user("owner@ledgermind.app")


@pytest.fixture
def other_user(make_user):
    return make_user("intruder@ledgermind.app")


@pytest.fixture
def api(user):
    from rest_framework.test import APIClient

    client = APIClient()
    client.force_authenticate(user=user)
    return client


@pytest.fixture
def make_account(db):
    from decimal import Decimal

    from apps.ledger.services.accounts import create_account

    def _make(user, *, name="Cash", currency="AMD", balance="0", track_balance=True, **extra):
        return create_account(
            user=user,
            kind=extra.pop("kind", "other"),
            name=name,
            currency=currency,
            initial_balance=Decimal(balance),
            track_balance=track_balance,
            **extra,
        )

    return _make


@pytest.fixture
def category(user):
    from apps.ledger.models import Category

    def _get(name: str, kind: str = "expense", owner=None):
        return Category.objects.get(user=owner or user, kind=kind, name=name)

    return _get


@pytest.fixture
def refresh_in_body(settings):
    """Opt in to the API-client mode (refresh token also in the JSON body) for token-lifecycle tests."""
    settings.AUTH_REFRESH_IN_BODY = True
