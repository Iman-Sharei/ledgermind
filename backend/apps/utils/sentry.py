"""Error tracking (ADR 0006): on only with SENTRY_DSN; never ships PII, tokens or request bodies."""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

_SENSITIVE_HEADERS = {"authorization", "cookie", "x-csrf-token", "x-ledgermind-signature", "stripe-signature"}


def scrub_event(event: dict, hint: dict | None = None) -> dict:
    """Drop bodies, cookies, auth headers and user identity before anything leaves the server."""
    request = event.get("request") or {}
    request.pop("data", None)
    request.pop("cookies", None)
    request.pop("query_string", None)
    headers = request.get("headers") or {}
    for key in list(headers):
        if key.lower() in _SENSITIVE_HEADERS:
            headers[key] = "[filtered]"
    user = event.get("user") or {}
    event["user"] = {"id": user["id"]} if "id" in user else {}
    return event


def init_sentry(*, dsn: str, environment: str, traces_sample_rate: float) -> None:
    try:
        import sentry_sdk
        from sentry_sdk.integrations.celery import CeleryIntegration
        from sentry_sdk.integrations.django import DjangoIntegration
    except ImportError:  # pragma: no cover - optional dependency
        logger.warning("SENTRY_DSN is set but sentry-sdk is not installed; error tracking is off.")
        return
    sentry_sdk.init(
        dsn=dsn,
        environment=environment,
        integrations=[DjangoIntegration(), CeleryIntegration()],
        traces_sample_rate=traces_sample_rate,
        send_default_pii=False,
        before_send=scrub_event,
    )
