from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.authn.api.serializers import EmailChangeInputSerializer, EmailTokenInputSerializer, EmailVerifiedOutputSerializer, SentOutputSerializer
from apps.authn.api.views.session import _PublicAuthView
from apps.authn.services import email_verification as email_services
from apps.utils import error_codes
from apps.utils.api.schema import errors


def _verified(user, detail: str) -> Response:
    return Response({"detail": detail, "email": user.email, "email_verified": user.email_verified})


class EmailVerifyView(_PublicAuthView):
    @extend_schema(
        summary="Confirm my e-mail address from the link in the sign-up e-mail",
        request=EmailTokenInputSerializer,
        responses={200: EmailVerifiedOutputSerializer, **errors(400, 429, s400=error_codes.EMAIL_VERIFY_INVALID)},
    )
    def post(self, request):
        ser = EmailTokenInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        return _verified(email_services.verify_email(token=ser.validated_data["token"]), "E-mail confirmed.")


class EmailVerifyResendView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"

    @extend_schema(
        summary="Send the confirmation link again",
        request=None,
        responses={
            202: SentOutputSerializer,
            **errors(401, 409, 429, 503, s409=error_codes.EMAIL_ALREADY_VERIFIED, s503=error_codes.EMAIL_DELIVERY_UNAVAILABLE),
        },
    )
    def post(self, request):
        sent = email_services.resend_verification(user=request.user)
        return Response({"detail": "Confirmation link sent." if sent else "Could not send the e-mail.", "sent": sent}, status=202)


class EmailChangeView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"  # checks the password

    @extend_schema(
        summary="Change my e-mail: a confirmation link goes to the new address (password required)",
        request=EmailChangeInputSerializer,
        responses={
            202: SentOutputSerializer,
            **errors(
                400, 401, 403, 409, 429, 503,
                s400=error_codes.EMAIL_UNCHANGED,
                s403=error_codes.PASSWORD_CONFIRMATION_FAILED,
                s409=error_codes.EMAIL_TAKEN,
                s503=error_codes.EMAIL_DELIVERY_UNAVAILABLE,
            ),
        },
    )
    def post(self, request):
        ser = EmailChangeInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        email_services.request_email_change(user=request.user, **ser.validated_data)
        return Response({"detail": "Check the new address for a confirmation link.", "sent": True}, status=202)


class EmailChangeConfirmView(_PublicAuthView):
    @extend_schema(
        summary="Apply an e-mail change from the link sent to the new address (signs out every device)",
        request=EmailTokenInputSerializer,
        responses={200: EmailVerifiedOutputSerializer, **errors(400, 409, 429, s400=error_codes.EMAIL_VERIFY_INVALID, s409=error_codes.EMAIL_TAKEN)},
    )
    def post(self, request):
        ser = EmailTokenInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        return _verified(email_services.confirm_email_change(token=ser.validated_data["token"]), "E-mail changed; sign in again.")
