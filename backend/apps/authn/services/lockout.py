"""
Password-guessing guard (ADR 0004): per-address progressive lock, on top of the per-IP `auth` throttle.

- Failures are counted per *typed* address (hashed, registered or not) inside LOGIN_FAILURE_WINDOW_SECONDS,
  so the lock never tells an attacker whether an account exists.
- From LOGIN_MAX_FAILURES on, each further failure locks the address for LOGIN_LOCK_BASE_SECONDS doubled
  per extra failure, capped at LOGIN_LOCK_MAX_SECONDS: a guesser gets a handful of tries per hour, while a
  victim whose address is being hammered waits minutes, never days (lockout is itself a DoS lever).
- A successful sign-in clears the counter. The same guard protects the TOTP step (keyed by user id).
"""

from __future__ import annotations

import hashlib
import time

from actlog import log_event
from django.conf import settings
from django.core.cache import cache

from apps.utils import audit_constants, error_codes, metrics
from apps.utils.exceptions import RateLimitError


def subject_key(value: str) -> str:
    return hashlib.sha256((value or "").strip().lower().encode()).hexdigest()[:32]


def _keys(subject: str) -> tuple[str, str]:
    return f"authn:fail:{subject}", f"authn:lock:{subject}"


def ensure_not_locked(subject: str) -> None:
    _fail_key, lock_key = _keys(subject)
    until = cache.get(lock_key)
    if until and until > time.time():
        retry = max(1, int(until - time.time()))
        exc = RateLimitError(detail="Too many failed attempts. Try again later.", code=error_codes.LOGIN_LOCKED)
        exc.wait = retry  # DRF turns `wait` into a Retry-After header
        raise exc


def register_failure(subject: str, *, scope: str = "password") -> int:
    """Count one failure; returns the lock length in seconds (0 = not locked yet)."""
    fail_key, lock_key = _keys(subject)
    if cache.add(fail_key, 1, timeout=settings.LOGIN_FAILURE_WINDOW_SECONDS):
        failures = 1
    else:
        try:
            failures = cache.incr(fail_key)
        except ValueError:  # the window expired between add and incr
            cache.set(fail_key, 1, timeout=settings.LOGIN_FAILURE_WINDOW_SECONDS)
            failures = 1
    metrics.inc("auth_events", event=f"{scope}_failure")
    extra = failures - settings.LOGIN_MAX_FAILURES
    if extra < 0:
        return 0
    seconds = min(settings.LOGIN_LOCK_BASE_SECONDS * (2**extra), settings.LOGIN_LOCK_MAX_SECONDS)
    cache.set(lock_key, time.time() + seconds, timeout=seconds)
    metrics.inc("auth_events", event=f"{scope}_lockout")
    log_event(
        audit_constants.AUTHN_LOGIN_LOCKED,
        metadata={"subject": subject[:12], "scope": scope, "failures": failures, "locked_seconds": seconds},
    )
    return seconds


def clear_failures(subject: str) -> None:
    cache.delete_many(list(_keys(subject)))
