"""Shared throttle mixins (rates in REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"])."""

from rest_framework.throttling import ScopedRateThrottle


class HeavyThrottleMixin:
    """CPU / storage heavy endpoints (PDF/XLSX exports, CSV import, backups): per-user `heavy` budget."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "heavy"
