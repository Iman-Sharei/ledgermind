"""ADR 0006: request ids, security headers, health probes, metrics endpoint, JSON logs, Sentry scrubbing."""

import json
import logging

import pytest
from rest_framework.test import APIClient

from apps.utils.logs import JsonFormatter, RequestContextFilter, request_id_var
from apps.utils.sentry import scrub_event


@pytest.mark.django_db
def test_request_id_is_echoed_or_minted():
    client = APIClient()
    assert client.get("/api/health/", HTTP_X_REQUEST_ID="abc-123").headers["X-Request-ID"] == "abc-123"
    minted = client.get("/api/health/", HTTP_X_REQUEST_ID="bad id\nwith newline").headers["X-Request-ID"]
    assert len(minted) == 32 and "\n" not in minted


@pytest.mark.django_db
def test_api_answers_carry_strict_security_headers():
    res = APIClient().get("/api/health/")
    assert res["Content-Security-Policy"] == "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    assert res["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert res["Cross-Origin-Opener-Policy"] == "same-origin"
    assert res["X-Content-Type-Options"] == "nosniff"
    assert "camera=()" in res["Permissions-Policy"]
    assert res["Cache-Control"] == "no-store"
    assert res["X-Frame-Options"] == "DENY"


@pytest.mark.django_db
def test_admin_and_docs_get_their_own_policies(settings):
    admin = APIClient().get(f"/{settings.ADMIN_URL_PATH}login/")
    assert "script-src 'self' 'unsafe-inline'" in admin["Content-Security-Policy"]
    docs = APIClient().get("/api/docs/")
    assert "https://cdn.jsdelivr.net" in docs["Content-Security-Policy"]


@pytest.mark.django_db
def test_liveness_and_readiness():
    assert APIClient().get("/api/health/live/").json()["status"] == "ok"
    ready = APIClient().get("/api/health/ready/")
    assert ready.status_code == 200 and ready.json()["checks"] == {"database": "ok", "cache": "ok", "broker": "skipped"}


@pytest.mark.django_db
def test_readiness_reports_503_without_leaking_errors(monkeypatch):
    def boom():
        raise RuntimeError("password=hunter2 host=db")

    monkeypatch.setattr("apps.utils.api.health._check_db", boom)
    res = APIClient().get("/api/health/ready/")
    assert res.status_code == 503 and res.json()["checks"]["database"] == "fail" and "hunter2" not in res.content.decode()


@pytest.mark.django_db
def test_metrics_endpoint_needs_flag_and_token(settings):
    assert APIClient().get("/api/metrics/").status_code == 404
    settings.METRICS_ENABLED = True
    assert APIClient().get("/api/metrics/").status_code == 404  # no token configured → still hidden
    settings.METRICS_TOKEN = "scrape-secret"
    assert APIClient().get("/api/metrics/", HTTP_AUTHORIZATION="Bearer nope").status_code == 404
    APIClient().get("/api/health/")
    res = APIClient().get("/api/metrics/", HTTP_AUTHORIZATION="Bearer scrape-secret")
    assert res.status_code == 200 and b"ledgermind_http_requests_total" in res.content
    assert b'route="api/health/"' in res.content  # the URL pattern, never a raw path


def test_json_formatter_carries_request_id_and_fields():
    record = logging.makeLogRecord({"name": "x", "levelname": "INFO", "msg": "hello %s", "args": ("you",)})
    record.fields = {"route": "ask", "tokens": 12}
    token = request_id_var.set("rid-1")
    try:
        RequestContextFilter().filter(record)
    finally:
        request_id_var.reset(token)
    line = json.loads(JsonFormatter().format(record))
    assert line["msg"] == "hello you" and line["request_id"] == "rid-1" and line["tokens"] == 12


def test_sentry_events_are_scrubbed():
    event = {
        "request": {"data": {"password": "x"}, "cookies": {"lm_refresh": "t"}, "headers": {"Authorization": "Bearer t", "Accept": "json"}, "query_string": "token=t"},
        "user": {"id": 7, "email": "a@b.c", "ip_address": "1.2.3.4"},
    }
    out = scrub_event(event)
    assert "data" not in out["request"] and "cookies" not in out["request"] and "query_string" not in out["request"]
    assert out["request"]["headers"] == {"Authorization": "[filtered]", "Accept": "json"}
    assert out["user"] == {"id": 7}
