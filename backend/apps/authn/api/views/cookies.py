"""HTTP side of the refresh cookie (ADR 0004): set / clear it, and read a refresh token from body or cookie."""

from __future__ import annotations

import secrets

from django.conf import settings

from apps.authn.services.web_session import verify_csrf
from apps.utils import error_codes
from apps.utils.exceptions import UnauthorizedError


def _cookie_kwargs(*, path: str) -> dict:
    return {"secure": settings.AUTH_COOKIE_SECURE, "samesite": settings.AUTH_COOKIE_SAMESITE, "path": path, "domain": settings.AUTH_COOKIE_DOMAIN}


def session_body(result: dict) -> dict:
    """What the JSON body carries: the refresh token only while the body mode is on (transition)."""
    data = dict(result)
    if not settings.AUTH_REFRESH_IN_BODY:
        data.pop("refresh", None)
    return data


def attach_session_cookies(request, response, result: dict):
    refresh = result.get("refresh")
    if not refresh:
        return response
    max_age = settings.JWT_REFRESH_TTL_SECONDS
    response.set_cookie(settings.AUTH_REFRESH_COOKIE_NAME, refresh, max_age=max_age, httponly=True, **_cookie_kwargs(path=settings.AUTH_COOKIE_PATH))
    # Readable by our page only (same-site); kept across refreshes so concurrent tabs never disagree on it.
    csrf = request.COOKIES.get(settings.AUTH_CSRF_COOKIE_NAME) or secrets.token_urlsafe(32)
    response.set_cookie(settings.AUTH_CSRF_COOKIE_NAME, csrf, max_age=max_age, httponly=False, **_cookie_kwargs(path="/"))
    return response


def clear_session_cookies(response):
    response.delete_cookie(settings.AUTH_REFRESH_COOKIE_NAME, path=settings.AUTH_COOKIE_PATH, domain=settings.AUTH_COOKIE_DOMAIN, samesite=settings.AUTH_COOKIE_SAMESITE)
    response.delete_cookie(settings.AUTH_CSRF_COOKIE_NAME, path="/", domain=settings.AUTH_COOKIE_DOMAIN, samesite=settings.AUTH_COOKIE_SAMESITE)
    return response


def cookie_refresh_token(request) -> str | None:
    """The cookie's refresh token after the CSRF checks, or None when there is no cookie."""
    token = request.COOKIES.get(settings.AUTH_REFRESH_COOKIE_NAME)
    if not token:
        return None
    verify_csrf(
        cookie=request.COOKIES.get(settings.AUTH_CSRF_COOKIE_NAME),
        header=request.META.get(settings.AUTH_CSRF_HEADER),
        origin=request.META.get("HTTP_ORIGIN"),
        own_origin=f"{request.scheme}://{request.get_host()}",
    )
    return token


def refresh_token_from(request, body_value: str | None) -> str:
    # Body mode needs no CSRF check: the token is not ambient, the caller had to read it from storage.
    token = body_value or cookie_refresh_token(request)
    if not token:
        raise UnauthorizedError(detail="No refresh token.", code=error_codes.INVALID_TOKEN)
    return token
