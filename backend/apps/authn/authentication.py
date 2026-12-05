import jwt
from rest_framework.authentication import BaseAuthentication

from apps.authn.models import DeviceSession
from apps.authn.services import tokens
from apps.utils import error_codes
from apps.utils.exceptions import UnauthorizedError
from apps.utils.logs import user_id_var


class DeviceSessionJWTAuthentication(BaseAuthentication):
    keyword = "Bearer"

    def authenticate_header(self, request):
        # Non-empty header keeps DRF from downgrading "not authenticated" to 403.
        return f'{self.keyword} realm="api"'

    def authenticate(self, request):
        header = request.META.get("HTTP_AUTHORIZATION", "")
        if not header.startswith(f"{self.keyword} "):
            return None
        raw = header[len(self.keyword) + 1 :].strip()
        try:
            payload = tokens.decode_token(raw)
        except jwt.PyJWTError as exc:
            raise UnauthorizedError(detail="Invalid access token.", code=error_codes.INVALID_TOKEN) from exc
        if payload.get("typ") != "access":
            raise UnauthorizedError(detail="Invalid access token type.", code=error_codes.INVALID_TOKEN)
        session = (
            DeviceSession.objects.filter(
                id=payload["sid"],
                access_jti=payload["jti"],
                revoked_at__isnull=True,
            )
            .select_related("user")
            .first()
        )
        if session is None:
            raise UnauthorizedError(detail="Session invalid.", code=error_codes.INVALID_TOKEN)
        user = session.user
        if not user.is_active:
            raise UnauthorizedError(detail="User inactive.")
        request.device_session = session
        user_id_var.set(user.id)  # log lines of this request carry the user id (never the e-mail)
        return (user, payload)
