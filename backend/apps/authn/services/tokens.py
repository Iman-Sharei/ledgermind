"""
Device-session JWTs (HS256).

- Key rotation: tokens are signed with JWT_SIGNING_KEYS[JWT_ACTIVE_KID] and carry `kid` in the header;
  any key still listed verifies. Rotate by adding a new kid, switching JWT_ACTIVE_KID, and removing the old
  kid once JWT_REFRESH_TTL_SECONDS has passed. Tokens from before rotation support (no `kid`) verify with
  the active key.
- Clock skew: JWT_LEEWAY_SECONDS on exp / iat.
"""

import datetime as dt
import uuid

import jwt
from django.conf import settings
from django.utils import timezone

_REQUIRED_CLAIMS = ["typ", "uid", "sid", "jti", "exp", "iat"]
ALGORITHM = "HS256"


def _active_key() -> tuple[str, str]:
    kid = settings.JWT_ACTIVE_KID
    try:
        return kid, settings.JWT_SIGNING_KEYS[kid]
    except KeyError as exc:  # misconfiguration must fail loudly, never fall back to a guessable key
        raise jwt.InvalidKeyError(f"JWT_ACTIVE_KID {kid!r} is not in JWT_SIGNING_KEYS") from exc


def _encode(payload: dict) -> str:
    kid, key = _active_key()
    return jwt.encode(payload, key, algorithm=ALGORITHM, headers={"kid": kid})


def _issue(*, typ: str, ttl_seconds: int, user_id: int, session_id, jti: uuid.UUID) -> str:
    now = timezone.now()
    exp = now + dt.timedelta(seconds=ttl_seconds)
    return _encode(
        {
            "typ": typ,
            "uid": user_id,
            "sid": str(session_id),
            "jti": str(jti),
            "iat": int(now.timestamp()),
            "exp": int(exp.timestamp()),
        }
    )


def issue_access_token(*, user_id: int, session_id, jti: uuid.UUID) -> str:
    return _issue(
        typ="access",
        ttl_seconds=settings.JWT_ACCESS_TTL_SECONDS,
        user_id=user_id,
        session_id=session_id,
        jti=jti,
    )


def issue_refresh_token(*, user_id: int, session_id, jti: uuid.UUID) -> str:
    return _issue(
        typ="refresh",
        ttl_seconds=settings.JWT_REFRESH_TTL_SECONDS,
        user_id=user_id,
        session_id=session_id,
        jti=jti,
    )


def _verification_key(token: str) -> str:
    header = jwt.get_unverified_header(token)
    if header.get("alg") != ALGORITHM:
        raise jwt.InvalidAlgorithmError("Unexpected JWT algorithm.")
    kid = header.get("kid")
    if kid is None:
        return _active_key()[1]
    key = settings.JWT_SIGNING_KEYS.get(kid) if isinstance(kid, str) else None
    if key is None:
        raise jwt.InvalidTokenError("Unknown signing key.")
    return key


def decode_token(token: str) -> dict:
    """Verify signature + expiry; raises jwt.PyJWTError on any problem."""
    payload = jwt.decode(
        token,
        _verification_key(token),
        algorithms=[ALGORITHM],
        options={"require": _REQUIRED_CLAIMS},
        leeway=settings.JWT_LEEWAY_SECONDS,
    )
    # sid/jti must be UUIDs; a malformed value would otherwise 500 inside the ORM lookup.
    try:
        uuid.UUID(str(payload["sid"]))
        uuid.UUID(str(payload["jti"]))
    except ValueError as exc:
        raise jwt.InvalidTokenError("Malformed session claims.") from exc
    return payload
