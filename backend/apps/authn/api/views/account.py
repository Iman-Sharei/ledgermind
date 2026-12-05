from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.authn.api.serializers import (
    DetailOutputSerializer,
    PasswordChangeInputSerializer,
    PasswordChangeOutputSerializer,
    PasswordResetConfirmInputSerializer,
    PasswordResetRequestInputSerializer,
    SessionOutputSerializer,
    SessionsRevokedOutputSerializer,
)
from apps.authn.api.views.session import _PublicAuthView
from apps.authn.services import password as password_services
from apps.authn.services import sessions as session_services
from apps.utils import error_codes
from apps.utils.api.schema import errors


class PasswordChangeView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"  # it checks a password, like login

    @extend_schema(
        summary="Change my password (signs out every other device)",
        request=PasswordChangeInputSerializer,
        responses={
            200: PasswordChangeOutputSerializer,
            **errors(400, 401, 403, 429, s400=error_codes.WEAK_PASSWORD, s403=error_codes.PASSWORD_CONFIRMATION_FAILED),
        },
    )
    def post(self, request):
        ser = PasswordChangeInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        revoked = password_services.change_password(
            user=request.user,
            current_password=ser.validated_data["current_password"],
            new_password=ser.validated_data["new_password"],
            current_session=getattr(request, "device_session", None),
        )
        return Response({"detail": "Password changed.", "sessions_revoked": revoked})


class PasswordResetRequestView(_PublicAuthView):
    @extend_schema(
        summary="E-mail a password reset link (same answer whether or not the address is registered)",
        request=PasswordResetRequestInputSerializer,
        responses={202: DetailOutputSerializer, **errors(400, 429)},
    )
    def post(self, request):
        ser = PasswordResetRequestInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        password_services.request_password_reset(email=ser.validated_data["email"], locale=ser.validated_data.get("locale"))
        return Response({"detail": "If the address is registered, a reset link is on its way."}, status=202)


class PasswordResetConfirmView(_PublicAuthView):
    @extend_schema(
        summary="Set a new password from a reset link (signs out every device)",
        request=PasswordResetConfirmInputSerializer,
        responses={
            200: DetailOutputSerializer,
            **errors(400, 429, s400=f"{error_codes.PASSWORD_RESET_INVALID} | {error_codes.WEAK_PASSWORD}"),
        },
    )
    def post(self, request):
        ser = PasswordResetConfirmInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        password_services.reset_password(**ser.validated_data)
        return Response({"detail": "Password updated; sign in again."})


class SessionListView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(summary="List my signed-in devices", responses={200: SessionOutputSerializer(many=True), **errors(401)})
    def get(self, request):
        rows = session_services.list_sessions(user=request.user, current=getattr(request, "device_session", None))
        return Response(SessionOutputSerializer(rows, many=True).data)


class SessionDetailView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Sign out one of my devices",
        request=None,
        responses={204: None, **errors(401, 404, s404=error_codes.SESSION_NOT_FOUND)},
    )
    def delete(self, request, session_id):
        session_services.revoke_session(user=request.user, session_id=session_id)
        return Response(status=204)


class SessionRevokeOthersView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Sign out every device except this one",
        request=None,
        responses={200: SessionsRevokedOutputSerializer, **errors(401)},
    )
    def post(self, request):
        revoked = session_services.revoke_other_sessions(user=request.user, current=getattr(request, "device_session", None))
        return Response({"revoked": revoked})
