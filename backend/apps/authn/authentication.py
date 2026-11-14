from django.contrib.auth import get_user_model
from rest_framework.authentication import BaseAuthentication

from apps.authn.models import DeviceSession
from apps.authn.services import tokens
from apps.utils.exceptions import UnauthorizedError


class DeviceSessionJWTAuthentication(BaseAuthentication):
    keyword = "Bearer"

    def authenticate(self, request):
        header = request.META.get("HTTP_AUTHORIZATION", "")
        if not header.startswith(f"{self.keyword} "):
            return None
        raw = header[len(self.keyword) + 1 :].strip()
        try:
            payload = tokens.decode_token(raw)
        except Exception as exc:
            raise UnauthorizedError(detail="Invalid access token.") from exc
        if payload.get("typ") != "access":
            raise UnauthorizedError(detail="Invalid access token type.")
        session = DeviceSession.objects.filter(
            id=payload.get("sid"),
            access_jti=payload.get("jti"),
            revoked_at__isnull=True,
        ).select_related("user").first()
        if session is None:
            raise UnauthorizedError(detail="Session invalid.")
        user = session.user
        if not user.is_active:
            raise UnauthorizedError(detail="User inactive.")
        request.device_session = session
        return (user, payload)
