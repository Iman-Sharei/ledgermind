"""Every non-public API route must reject anonymous callers with 401 (never 403/500)."""

import re

import pytest
from django.urls import URLPattern, URLResolver, get_resolver
from rest_framework.test import APIClient

PUBLIC = {
    "/api/health/", "/api/health/live/", "/api/health/ready/", "/api/schema/", "/api/docs/",
    "/api/auth/register/", "/api/auth/login/", "/api/auth/refresh/",
    # second sign-in step: the signed mfa_token from the password step is the credential
    "/api/auth/login/2fa/",
    # e-mailed links: the signed token is the credential
    "/api/auth/email/verify/", "/api/auth/email/change/confirm/",
    # Prometheus scrape: its own bearer METRICS_TOKEN, 404 otherwise (tested in apps.utils)
    "/api/metrics/",
    # signed-out password recovery: the token in the e-mailed link is the credential
    "/api/auth/password/reset/", "/api/auth/password/reset/confirm/",
    # payment provider → us: authenticated by the webhook signature, not a session (tested in apps.billing)
    "/api/billing/webhook/",
}


def _routes(patterns, prefix=""):
    for p in patterns:
        route = prefix + str(p.pattern)
        if isinstance(p, URLResolver):
            yield from _routes(p.url_patterns, route)
        elif isinstance(p, URLPattern):
            route = re.sub(r"<uuid:\w+>", "00000000-0000-0000-0000-000000000001", route)
            yield "/" + re.sub(r"<int:\w+>", "1", route)


API_ROUTES = sorted(r for r in _routes(get_resolver().url_patterns) if r.startswith("/api/") and r not in PUBLIC)


def test_route_inventory_is_large():
    assert len(API_ROUTES) > 60


@pytest.mark.django_db
@pytest.mark.parametrize("path", API_ROUTES)
@pytest.mark.parametrize("method", ["get", "post", "patch", "delete"])
def test_anonymous_is_401_everywhere(path, method):
    resp = getattr(APIClient(), method)(path, {}, format="json")
    assert resp.status_code == 401, (method, path, resp.status_code)
