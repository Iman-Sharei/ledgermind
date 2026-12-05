from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts.api.serializers import MeSerializer, MeUpdateSerializer
from apps.accounts.services.profile import update_profile
from apps.settings_app.api.serializers import PasswordConfirmSerializer
from apps.settings_app.services.data import delete_account
from apps.utils import error_codes
from apps.utils.api.schema import errors


class MeView(APIView):
    throttle_scope = "auth"

    def get_throttles(self):
        # Only DELETE checks the password, so only it is throttled like login.
        return [ScopedRateThrottle()] if self.request.method == "DELETE" else super().get_throttles()

    @extend_schema(summary="Get the current user's profile", responses={200: MeSerializer, **errors(401)})
    def get(self, request):
        return Response(MeSerializer(request.user).data)

    @extend_schema(
        summary="Update display name, locale or display currency",
        request=MeUpdateSerializer,
        responses={200: MeSerializer, **errors(400, 401)},
    )
    def patch(self, request):
        ser = MeUpdateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        user = update_profile(user=request.user, **ser.validated_data)
        return Response(MeSerializer(user).data)

    @extend_schema(
        summary="Delete my account and all its data (password required; cannot be undone)",
        request=PasswordConfirmSerializer,
        responses={204: None, **errors(400, 401, 403, 429, s403=error_codes.PASSWORD_CONFIRMATION_FAILED)},
    )
    def delete(self, request):
        ser = PasswordConfirmSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        delete_account(user=request.user, password=ser.validated_data["password"])
        return Response(status=status.HTTP_204_NO_CONTENT)
