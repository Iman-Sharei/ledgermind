import datetime as dt
import uuid

import jwt
from django.conf import settings
from django.utils import timezone


def _encode(payload: dict) -> str:
    return jwt.encode(payload, settings.JWT_SECRET, algorithm="HS256")


def issue_access_token(*, user_id: int, session_id: str, jti: uuid.UUID) -> str:
    now = timezone.now()
    exp = now + dt.timedelta(seconds=settings.JWT_ACCESS_TTL_SECONDS)
    return _encode(
        {
            "typ": "access",
            "uid": user_id,
            "sid": str(session_id),
            "jti": str(jti),
            "iat": int(now.timestamp()),
            "exp": int(exp.timestamp()),
        }
    )


def issue_refresh_token(*, user_id: int, session_id: str, jti: uuid.UUID) -> str:
    now = timezone.now()
    exp = now + dt.timedelta(seconds=settings.JWT_REFRESH_TTL_SECONDS)
    return _encode(
        {
            "typ": "refresh",
            "uid": user_id,
            "sid": str(session_id),
            "jti": str(jti),
            "iat": int(now.timestamp()),
            "exp": int(exp.timestamp()),
        }
    )


def decode_token(token: str) -> dict:
    return jwt.decode(token, settings.JWT_SECRET, algorithms=["HS256"])
