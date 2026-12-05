"""
Prometheus metrics (ADR 0006) — off unless METRICS_ENABLED; every helper is a no-op otherwise.

- Labels are bounded: the URL *pattern* (never the raw path), the task name, route / engine / outcome.
  Never user ids or amounts (cardinality and privacy).
- gunicorn runs several workers: set PROMETHEUS_MULTIPROC_DIR (compose does) and the scrape endpoint
  merges every worker's numbers; without it each worker reports only its own.
- `GET /api/metrics/` needs `Authorization: Bearer <METRICS_TOKEN>`; with no token configured the endpoint
  answers 404, so a forgotten token never exposes the numbers.
"""

from __future__ import annotations

import logging
import os
from functools import cache

from django.conf import settings

logger = logging.getLogger(__name__)

LATENCY_BUCKETS = (0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30)


def _registry() -> dict | None:
    return _metrics() if getattr(settings, "METRICS_ENABLED", False) else None


@cache
def _metrics() -> dict | None:
    """Built once per process (prometheus_client refuses to register a name twice)."""
    try:
        from prometheus_client import Counter, Gauge, Histogram
    except ImportError:  # pragma: no cover - dependency missing
        logger.warning("METRICS_ENABLED but prometheus_client is not installed; metrics are off.")
        return None
    return {
        "http_requests": Counter("ledgermind_http_requests_total", "HTTP requests", ["method", "route", "status"]),
        "http_latency": Histogram(
            "ledgermind_http_request_seconds", "HTTP request latency", ["method", "route"], buckets=LATENCY_BUCKETS
        ),
        "agent_runs": Counter("ledgermind_agent_runs_total", "Agent runs", ["route", "engine", "fallback"]),
        "llm_calls": Counter("ledgermind_llm_calls_total", "LLM calls by outcome", ["outcome"]),
        "llm_tokens": Counter("ledgermind_llm_tokens_total", "LLM tokens", ["model", "kind"]),
        "llm_cost": Counter("ledgermind_llm_cost_usd_total", "Estimated LLM cost (USD)", ["model"]),
        "llm_circuit": Gauge("ledgermind_llm_circuit_open", "1 while the LLM circuit breaker is open", multiprocess_mode="max"),
        "celery_tasks": Counter("ledgermind_celery_tasks_total", "Celery task outcomes", ["task", "state"]),
        "auth_events": Counter("ledgermind_auth_events_total", "Sign-in security events", ["event"]),
        "notifications": Counter("ledgermind_notifications_total", "Reminder / push deliveries", ["channel", "outcome"]),
    }


def inc(name: str, amount: float = 1, **labels) -> None:
    reg = _registry()
    if reg is None:
        return
    metric = reg[name]
    (metric.labels(**labels) if labels else metric).inc(amount)


def observe(name: str, value: float, **labels) -> None:
    reg = _registry()
    if reg is not None:
        reg[name].labels(**labels).observe(value)


def set_gauge(name: str, value: float) -> None:
    reg = _registry()
    if reg is not None:
        reg[name].set(value)


def render() -> tuple[bytes, str]:
    """The exposition text (merged across gunicorn workers when PROMETHEUS_MULTIPROC_DIR is set)."""
    from prometheus_client import CONTENT_TYPE_LATEST, REGISTRY, CollectorRegistry, generate_latest

    _metrics()  # make sure this process registered its metrics
    if os.getenv("PROMETHEUS_MULTIPROC_DIR"):
        from prometheus_client import multiprocess

        registry = CollectorRegistry()
        multiprocess.MultiProcessCollector(registry)
        return generate_latest(registry), CONTENT_TYPE_LATEST
    return generate_latest(REGISTRY), CONTENT_TYPE_LATEST
