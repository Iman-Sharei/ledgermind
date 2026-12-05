"""HTTP cross-cutting concerns: request ids + access log + metrics, and the security headers Django lacks."""

from __future__ import annotations

import logging
import re
import time
import uuid

from django.conf import settings
from django.utils.csp import CSP

from apps.utils import metrics
from apps.utils.logs import request_id_var, user_id_var

access_log = logging.getLogger("ledgermind.request")

_SAFE_ID = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")

# The admin needs its own static files plus inline bits (the JSON widget); the API docs load Swagger UI
# from jsDelivr. Everything else is JSON and keeps the deny-all SECURE_CSP.
ADMIN_CSP = {
    "default-src": [CSP.SELF],
    "script-src": [CSP.SELF, CSP.UNSAFE_INLINE],
    "style-src": [CSP.SELF, CSP.UNSAFE_INLINE],
    "img-src": [CSP.SELF, "data:"],
    "frame-ancestors": [CSP.NONE],
    "base-uri": [CSP.NONE],
    "form-action": [CSP.SELF],
    "object-src": [CSP.NONE],
}
DOCS_CDN = "https://cdn.jsdelivr.net"
DOCS_CSP = {
    "default-src": [CSP.SELF],
    "script-src": [CSP.SELF, CSP.UNSAFE_INLINE, DOCS_CDN],
    "style-src": [CSP.SELF, CSP.UNSAFE_INLINE, DOCS_CDN],
    "img-src": [CSP.SELF, "data:", DOCS_CDN],
    "connect-src": [CSP.SELF],
    "frame-ancestors": [CSP.NONE],
    "base-uri": [CSP.NONE],
    "object-src": [CSP.NONE],
}


class RequestIDMiddleware:
    """Accept a sane incoming X-Request-ID (nginx / the web client) or mint one; echo it back; log + count."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        incoming = request.META.get("HTTP_X_REQUEST_ID", "")
        rid = incoming if _SAFE_ID.match(incoming) else uuid.uuid4().hex
        request.request_id = rid
        token = request_id_var.set(rid)
        user_token = user_id_var.set(None)
        started = time.perf_counter()
        try:
            response = self.get_response(request)
        finally:
            request_id_var.reset(token)
        try:
            duration = time.perf_counter() - started
            match = getattr(request, "resolver_match", None)
            route = match.route if match is not None else "unmatched"
            user = getattr(request, "user", None)
            uid = user.id if getattr(user, "is_authenticated", False) else None
            metrics.inc("http_requests", method=request.method, route=route, status=str(response.status_code))
            metrics.observe("http_latency", duration, method=request.method, route=route)
            if getattr(settings, "ACCESS_LOG_ENABLED", True):
                access_log.info(
                    "%s %s %s",
                    request.method,
                    route,
                    response.status_code,
                    extra={
                        "fields": {
                            "request_id": rid,
                            "method": request.method,
                            "route": route,
                            "status": response.status_code,
                            "duration_ms": round(duration * 1000, 1),
                            "user_id": uid,
                        }
                    },
                )
        finally:
            user_id_var.reset(user_token)
        response["X-Request-ID"] = rid
        return response


class SecurityHeadersMiddleware:
    """Permissions-Policy, no-store for API answers (financial data), and per-area CSP (admin, docs)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        path = request.path
        if getattr(settings, "PERMISSIONS_POLICY", ""):
            response.headers.setdefault("Permissions-Policy", settings.PERMISSIONS_POLICY)
        if path.startswith("/api/") and "Cache-Control" not in response:
            response["Cache-Control"] = "no-store"
        if path.startswith("/" + settings.ADMIN_URL_PATH):
            response._csp_config = ADMIN_CSP
        elif path.startswith("/api/docs/"):
            response._csp_config = DOCS_CSP
        return response
