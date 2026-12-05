"""
Health probes (ADR 0006).

- `/api/health/live/`  — the process answers; no dependency is checked, so a database outage never makes
  the orchestrator restart healthy API containers (restarting would not help).
- `/api/health/ready/` — database, cache and broker answer → 200, else 503 so the load balancer stops sending
  traffic. `?deep=1` also asks the Celery workers (slower; for dashboards, not for probes).
- `/api/health/` — the old combined probe, kept for existing healthchecks.
Bodies never carry error text (it could leak hosts / credentials): only ok / fail / skipped per check.
"""

import hmac
import logging

from django.conf import settings
from django.core.cache import cache
from django.db import connection
from django.http import Http404, HttpResponse
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.utils import metrics

logger = logging.getLogger(__name__)

_STATUS = inline_serializer("HealthStatus", fields={"status": serializers.CharField(), "service": serializers.CharField()})
_READY = inline_serializer(
    "ReadinessStatus",
    fields={"status": serializers.CharField(), "checks": serializers.DictField(child=serializers.CharField())},
)


def _check_db() -> str:
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
        cursor.fetchone()
    return "ok"


def _check_cache() -> str:
    cache.set("health:probe", "1", timeout=10)
    return "ok" if cache.get("health:probe") == "1" else "fail"


def _check_broker() -> str:
    if settings.CELERY_TASK_ALWAYS_EAGER:
        return "skipped"
    from config.celery import app

    with app.connection_for_write() as conn:
        conn.ensure_connection(max_retries=1, interval_start=0, timeout=2)
    return "ok"


def _check_workers() -> str:
    if settings.CELERY_TASK_ALWAYS_EAGER:
        return "skipped"
    from config.celery import app

    replies = app.control.inspect(timeout=1.0).ping() or {}
    return "ok" if replies else "fail"


def run_checks(*, deep: bool = False) -> dict[str, str]:
    probes = {"database": _check_db, "cache": _check_cache, "broker": _check_broker}
    if deep:
        probes["workers"] = _check_workers
    results = {}
    for name, probe in probes.items():
        try:
            results[name] = probe()
        except Exception as exc:  # report the failure, never its text
            logger.warning("Readiness check %s failed: %s", name, type(exc).__name__)
            results[name] = "fail"
    return results


class _Public(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]


class HealthView(_Public):
    @extend_schema(summary="Legacy health probe (process up)", responses={200: _STATUS})
    def get(self, request):
        return Response({"status": "ok", "service": "ledgermind-api"})


class LivenessView(_Public):
    @extend_schema(summary="Liveness probe: the process answers (no dependencies checked)", responses={200: _STATUS})
    def get(self, request):
        return Response({"status": "ok", "service": "ledgermind-api"})


class ReadinessView(_Public):
    @extend_schema(
        summary="Readiness probe: database, cache and broker answer",
        parameters=[OpenApiParameter("deep", bool, description="Also ping the Celery workers (slower).")],
        responses={200: _READY, 503: OpenApiResponse(response=_READY, description="A dependency is down.")},
    )
    def get(self, request):
        checks = run_checks(deep=request.query_params.get("deep") in ("1", "true"))
        ok = all(v in ("ok", "skipped") for v in checks.values())
        return Response({"status": "ok" if ok else "fail", "checks": checks}, status=200 if ok else 503)


class MetricsView(_Public):
    """Prometheus scrape endpoint; bearer METRICS_TOKEN, 404 while metrics are off or no token is set."""

    @extend_schema(
        summary="Prometheus metrics (bearer METRICS_TOKEN)",
        responses={200: OpenApiResponse(description="Prometheus text format"), 404: OpenApiResponse(description="Metrics are off.")},
    )
    def get(self, request):
        token = settings.METRICS_TOKEN
        if not (settings.METRICS_ENABLED and token):
            raise Http404
        given = request.META.get("HTTP_AUTHORIZATION", "").removeprefix("Bearer ").strip()
        if not hmac.compare_digest(given.encode(), token.encode()):
            raise Http404  # same answer as "off": the endpoint does not advertise itself
        body, content_type = metrics.render()
        return HttpResponse(body, content_type=content_type)
