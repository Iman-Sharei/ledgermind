import importlib
import sys

import pytest
from django.core.exceptions import ImproperlyConfigured

STRONG = "k3Y-" + "x9Qz" * 15  # 64 characters, 8 distinct


def _load_prod(monkeypatch, **env):
    """Import config.settings.prod afresh with the given env (its guards run at import time)."""
    for key in ("DJANGO_SECRET_KEY", "JWT_SECRET"):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    sys.modules.pop("config.settings.prod", None)
    return importlib.import_module("config.settings.prod")


@pytest.mark.parametrize(
    "key",
    [
        "",
        "change-me-in-prod",  # the old docker-compose default
        "dev-insecure-change-me-ledgermind-32b-min",  # the base.py dev default
        "short-random-Qx81",
        "a" * 64,
        "django-insecure-" + "Zq7" * 20,
        "CHANGE-ME" + "Q1w2E3r4" * 6,
    ],
)
def test_prod_refuses_weak_or_placeholder_secret_keys(monkeypatch, key):
    with pytest.raises(ImproperlyConfigured, match="DJANGO_SECRET_KEY"):
        _load_prod(monkeypatch, DJANGO_SECRET_KEY=key)


def test_prod_accepts_a_strong_key_and_checks_an_explicit_jwt_secret(monkeypatch):
    assert _load_prod(monkeypatch, DJANGO_SECRET_KEY=STRONG).DEBUG is False
    with pytest.raises(ImproperlyConfigured, match="JWT_SECRET"):
        _load_prod(monkeypatch, DJANGO_SECRET_KEY=STRONG, JWT_SECRET="dev-jwt-secret")
    assert _load_prod(monkeypatch, DJANGO_SECRET_KEY=STRONG, JWT_SECRET=STRONG[::-1]).DEBUG is False
