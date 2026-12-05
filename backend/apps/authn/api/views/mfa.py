from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.authn.api.serializers import (
    MfaCodeInputSerializer,
    MfaDisableInputSerializer,
    MfaRecoveryCodesSerializer,
    MfaSetupOutputSerializer,
    MfaStatusSerializer,
)
from apps.authn.services import mfa as mfa_services
from apps.utils import error_codes
from apps.utils.api.schema import errors


class _MfaView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"  # codes are guessable: same budget as passwords


class MfaStatusView(_MfaView):
    @extend_schema(summary="Is two-step sign-in on for my account?", responses={200: MfaStatusSerializer, **errors(401, 429)})
    def get(self, request):
        return Response(MfaStatusSerializer(mfa_services.status(request.user)).data)


class MfaSetupView(_MfaView):
    @extend_schema(
        summary="Start two-step sign-in: a new authenticator secret (QR via otpauth_uri)",
        request=None,
        responses={200: MfaSetupOutputSerializer, **errors(401, 409, 429, s409=error_codes.MFA_ALREADY_ENABLED)},
    )
    def post(self, request):
        return Response(MfaSetupOutputSerializer(mfa_services.begin_setup(user=request.user)).data)


class MfaConfirmView(_MfaView):
    @extend_schema(
        summary="Confirm the authenticator with a first code; returns one-time recovery codes (shown once)",
        request=MfaCodeInputSerializer,
        responses={
            200: MfaRecoveryCodesSerializer,
            **errors(400, 401, 409, 429, s400=f"{error_codes.MFA_INVALID_CODE} | {error_codes.MFA_SETUP_REQUIRED}", s409=error_codes.MFA_ALREADY_ENABLED),
        },
    )
    def post(self, request):
        ser = MfaCodeInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        codes = mfa_services.confirm_setup(user=request.user, code=ser.validated_data["code"])
        return Response({"recovery_codes": codes})


class MfaDisableView(_MfaView):
    @extend_schema(
        summary="Turn two-step sign-in off (password + a current code)",
        request=MfaDisableInputSerializer,
        responses={
            204: None,
            **errors(
                400, 401, 403, 429,
                s400=f"{error_codes.MFA_INVALID_CODE} | {error_codes.MFA_NOT_ENABLED}",
                s403=error_codes.PASSWORD_CONFIRMATION_FAILED,
            ),
        },
    )
    def post(self, request):
        ser = MfaDisableInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        mfa_services.disable(user=request.user, **ser.validated_data)
        return Response(status=204)
