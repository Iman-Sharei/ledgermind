"""
Background-job runtime (ADR 0006): one place for what every Celery task gets.

- Delivery is at-least-once (acks_late + reject on worker loss, see CELERY_* settings), so tasks must be safe
  to run twice; the beat jobs that sweep all users also take a single-instance lock so two overlapping runs
  (slow run + next tick, two beat processes) never work on the same data at once.
- `RETRY_IO`: kwargs for tasks that talk to the network — exponential backoff with jitter, capped, bounded.
- Signals: the request id travels from the API into the task (a header), task outcomes become metrics and
  structured logs, and a failure (after the last retry) is logged at ERROR — Sentry picks it up when
  configured — and posted to OPS_ALERT_WEBHOOK_URL at most once per task per OPS_ALERT_COOLDOWN_SECONDS.
"""

from __future__ import annotations

import functools
import logging
import time
import uuid

from django.conf import settings
from django.core.cache import cache

from apps.utils import metrics
from apps.utils.logs import request_id_var

logger = logging.getLogger("apps.tasks")

RETRY_IO = {
    "autoretry_for": (ConnectionError, TimeoutError, OSError),
    "retry_backoff": 5,
    "retry_backoff_max": 600,
    "retry_jitter": True,
    "max_retries": 5,
}


def single_instance(ttl: int):
    """Skip (return None) when another run of the same task still holds the lock; the lock expires after `ttl`."""

    def wrap(fn):
        @functools.wraps(fn)
        def inner(*args, **kwargs):
            key = f"task-lock:{fn.__module__}.{fn.__name__}"
            token = uuid.uuid4().hex
            if not cache.add(key, token, timeout=ttl):
                logger.info("task skipped: already running", extra={"fields": {"task": fn.__name__}})
                metrics.inc("celery_tasks", task=fn.__name__, state="skipped")
                return None
            try:
                return fn(*args, **kwargs)
            finally:
                if cache.get(key) == token:  # ponytail: get+delete is not atomic; worst case the next run starts a little early
                    cache.delete(key)

        return inner

    return wrap


def once_per_window(key: str, seconds: int) -> bool:
    """True for the first caller in the window (dedupe enqueues / alerts)."""
    return cache.add(key, 1, timeout=seconds)


# ---------------------------------------------------------------- celery signals


def _before_publish(headers=None, **kwargs):
    rid = request_id_var.get()
    if headers is not None and rid:
        headers.setdefault("request_id", rid)


def _prerun(task_id=None, task=None, **kwargs):
    req = getattr(task, "request", None)
    rid = (getattr(req, "request_id", None) or (getattr(req, "headers", None) or {}).get("request_id")) if req else None
    request_id_var.set(rid or f"task-{(task_id or '')[:12]}")
    if task is not None:
        task.request._lm_started = time.monotonic()


def _postrun(task_id=None, task=None, state=None, **kwargs):
    started = getattr(getattr(task, "request", None), "_lm_started", None)
    name = getattr(task, "name", "unknown")
    seconds = round(time.monotonic() - started, 3) if started else None
    metrics.inc("celery_tasks", task=name, state=(state or "unknown").lower())
    logger.info("task finished", extra={"fields": {"task": name, "state": state, "seconds": seconds}})
    request_id_var.set(None)


def _retry(request=None, reason=None, **kwargs):
    name = getattr(request, "task", "unknown")
    metrics.inc("celery_tasks", task=name, state="retry")
    logger.warning("task retry", extra={"fields": {"task": name, "reason": type(reason).__name__ if reason else ""}})


def _failure(sender=None, task_id=None, exception=None, **kwargs):
    name = getattr(sender, "name", "unknown")
    logger.error("task failed", extra={"fields": {"task": name, "task_id": task_id, "error": type(exception).__name__}})
    alert_ops(f"task:{name}", {"task": name, "error": type(exception).__name__, "task_id": task_id})


def alert_ops(topic: str, payload: dict) -> bool:
    """POST a small JSON alert to OPS_ALERT_WEBHOOK_URL (off when unset); rate-limited per topic."""
    url = getattr(settings, "OPS_ALERT_WEBHOOK_URL", "")
    if not url or not once_per_window(f"ops-alert:{topic}", settings.OPS_ALERT_COOLDOWN_SECONDS):
        return False
    try:
        import httpx

        httpx.post(url, json={"source": "ledgermind", "topic": topic, **payload}, timeout=5)
        return True
    except Exception as exc:  # alerting must never break the task path
        logger.warning("ops alert failed: %s", type(exc).__name__)
        return False


def connect() -> None:
    from celery.signals import before_task_publish, task_failure, task_postrun, task_prerun, task_retry

    before_task_publish.connect(_before_publish, dispatch_uid="lm_before_publish", weak=False)
    task_prerun.connect(_prerun, dispatch_uid="lm_prerun", weak=False)
    task_postrun.connect(_postrun, dispatch_uid="lm_postrun", weak=False)
    task_retry.connect(_retry, dispatch_uid="lm_retry", weak=False)
    task_failure.connect(_failure, dispatch_uid="lm_failure", weak=False)
