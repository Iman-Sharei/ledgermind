from drf_spectacular.utils import extend_schema
from django.conf import settings
from rest_framework.permissions import AllowAny, BasePermission
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.authn.api.serializers import (
    LoginSerializer,
    MfaChallengeSerializer,
    MfaLoginInputSerializer,
    RefreshSerializer,
    RegisterOutputSerializer,
    RegisterSerializer,
    TokenPairSerializer,
)
from apps.authn.api.views.cookies import attach_session_cookies, clear_session_cookies, cookie_refresh_token, refresh_token_from, session_body
from apps.authn.services import auth as auth_services
from apps.authn.services import mfa as mfa_services
from apps.utils import error_codes
from apps.utils.api.schema import errors
from apps.utils.exceptions import UnauthorizedError


class _PublicAuthView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"


def _session_response(request, result: dict, *, status: int = 200) -> Response:
    return attach_session_cookies(request, Response(session_body(result), status=status), result)


class RegisterView(_PublicAuthView):
    @extend_schema(
        summary="Register a new user and open a device session (sets the refresh cookie; e-mails a confirmation link)",
        request=RegisterSerializer,
        responses={201: RegisterOutputSerializer, **errors(400, 409, 429, s400=error_codes.WEAK_PASSWORD, s409=error_codes.EMAIL_TAKEN)},
    )
    def post(self, request):
        ser = RegisterSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        result = auth_services.register_user(
            email=ser.validated_data["email"],
            password=ser.validated_data["password"],
            display_name=ser.validated_data.get("display_name", ""),
            user_agent=request.META.get("HTTP_USER_AGENT", ""),
        )
        return _session_response(request, result, status=201)


class LoginView(_PublicAuthView):
    @extend_schema(
        summary="Log in with email and password (202 + mfa_token when two-step sign-in is on)",
        request=LoginSerializer,
        responses={
            200: TokenPairSerializer,
            202: MfaChallengeSerializer,
            **errors(400, 401, 429, s401=error_codes.INVALID_CREDENTIALS, s429=f"{error_codes.LOGIN_LOCKED} | {error_codes.TOO_MANY_REQUESTS}"),
        },
    )
    def post(self, request):
        ser = LoginSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        result = auth_services.login_user(
            email=ser.validated_data["email"],
            password=ser.validated_data["password"],
            user_agent=request.META.get("HTTP_USER_AGENT", ""),
        )
        if result.get("mfa_required"):
            return Response(MfaChallengeSerializer(result).data, status=202)
        return _session_response(request, result)


class MfaLoginView(_PublicAuthView):
    @extend_schema(
        summary="Finish a two-step sign-in with an authenticator or recovery code",
        request=MfaLoginInputSerializer,
        responses={
            200: TokenPairSerializer,
            **errors(400, 401, 429, s401=f"{error_codes.MFA_INVALID_CODE} | {error_codes.MFA_TOKEN_INVALID}", s429=error_codes.LOGIN_LOCKED),
        },
    )
    def post(self, request):
        ser = MfaLoginInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        result = mfa_services.complete_login(**ser.validated_data, user_agent=request.META.get("HTTP_USER_AGENT", ""))
        return _session_response(request, result)


class RefreshView(_PublicAuthView):
    @extend_schema(
        summary="Rotate the access/refresh token pair (body `refresh`, or the lm_refresh cookie + X-CSRF-Token)",
        request=RefreshSerializer,
        responses={
            200: TokenPairSerializer,
            **errors(400, 401, 403, 429, s401=f"{error_codes.INVALID_TOKEN} | {error_codes.TOKEN_REUSED}", s403=error_codes.CSRF_FAILED),
        },
    )
    def post(self, request):
        ser = RefreshSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        token = refresh_token_from(request, ser.validated_data.get("refresh"))
        try:
            result = auth_services.refresh_session(refresh_token=token)
        except UnauthorizedError as exc:  # a dead cookie must not keep the browser retrying it
            response = Response({"code": exc.code, "message": str(exc.detail)}, status=exc.status_code)
            return clear_session_cookies(response)
        return _session_response(request, result)


class BearerOrRefreshCookie(BasePermission):
    """Signed in, or holding the refresh cookie (sign-out after the access token expired)."""

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated) or settings.AUTH_REFRESH_COOKIE_NAME in request.COOKIES


class LogoutView(APIView):
    permission_classes = [BearerOrRefreshCookie]

    @extend_schema(
        summary="Revoke the current device session and clear the session cookies",
        request=None,
        responses={204: None, **errors(401, 403, s403=error_codes.CSRF_FAILED)},
    )
    def post(self, request):
        session = getattr(request, "device_session", None) if request.user.is_authenticated else None
        if session is None:
            token = cookie_refresh_token(request)
            session = auth_services.session_from_refresh(refresh_token=token) if token else None
        if session is not None:
            auth_services.logout_session(session=session)
        return clear_session_cookies(Response(status=204))


__all__ = ["LoginView", "LogoutView", "MfaLoginView", "RefreshView", "RegisterView"]
