import os

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403

DEBUG = False
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
AUTH_COOKIE_SECURE = os.getenv("AUTH_COOKIE_SECURE", "true").lower() in ("1", "true", "yes")
# Enable both once TLS terminates in front of nginx (compose serves plain HTTP on :8080 for local use).
SECURE_HSTS_SECONDS = int(os.getenv("SECURE_HSTS_SECONDS", "0"))
SECURE_SSL_REDIRECT = os.getenv("SECURE_SSL_REDIRECT", "false").lower() in ("1", "true", "yes")

GENERATE_HINT = 'generate one with: python -c "import secrets; print(secrets.token_urlsafe(64))"'


def require_strong_secret(name: str, value: str, min_length: int) -> None:
    """Refuse empty, short or placeholder keys: a known key lets anyone forge sessions and JWTs.

    Same thresholds as Django's security.W009 (50+ chars, 5+ distinct), plus the placeholders shipped in
    the env templates / compose defaults ("change-me…", "…insecure…").
    """
    weak = (
        len(value) < min_length
        or len(set(value)) < 5
        or value.startswith("django-insecure-")
        or any(marker in value.lower() for marker in ("change-me", "changeme", "insecure"))
    )
    if weak:
        raise ImproperlyConfigured(f"{name} must be a long random value in prod ({min_length}+ characters, not a placeholder); {GENERATE_HINT}")


require_strong_secret("DJANGO_SECRET_KEY", os.getenv("DJANGO_SECRET_KEY", ""), 50)
if os.getenv("JWT_SECRET"):  # optional: defaults to DJANGO_SECRET_KEY
    require_strong_secret("JWT_SECRET", os.environ["JWT_SECRET"], 32)
if os.getenv("JWT_SIGNING_KEYS"):  # rotation keys: every one of them signs or verifies sessions
    for _kid, _secret in JWT_SIGNING_KEYS.items():  # noqa: F405
        require_strong_secret(f"JWT_SIGNING_KEYS[{_kid}]", str(_secret), 32)
