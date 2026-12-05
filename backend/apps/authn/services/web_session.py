"""Cookie-held refresh tokens (ADR 0004): double-submit CSRF + Origin check before a cookie is trusted."""

from __future__ import annotations

import hmac

from actlog import log_event
from django.conf import settings

from apps.utils import audit_constants, error_codes
from apps.utils.exceptions import ForbiddenError


def trusted_origin(origin: str, *, own_origin: str) -> bool:
    allowed = {o.rstrip("/") for o in (*settings.CSRF_TRUSTED_ORIGINS, *settings.CORS_ALLOWED_ORIGINS, own_origin)}
    return origin.rstrip("/") in allowed


def verify_csrf(*, cookie: str | None, header: str | None, origin: str | None, own_origin: str) -> None:
    """The browser sends the cookie on its own; only our page can read lm_csrf and copy it into the header."""
    reason = ""
    if not cookie or not header or not hmac.compare_digest(cookie, header):
        reason = "token"
    elif origin and not trusted_origin(origin, own_origin=own_origin):
        reason = "origin"
    if reason:
        log_event(audit_constants.AUTHN_CSRF_REJECTED, metadata={"reason": reason})
        raise ForbiddenError(detail="Cross-site request rejected.", code=error_codes.CSRF_FAILED)
