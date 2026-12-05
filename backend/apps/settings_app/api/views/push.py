from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.settings_app.api.serializers import (
    PushDeviceSerializer,
    PushStateSerializer,
    PushSubscribeInputSerializer,
    PushTestResultSerializer,
    PushUnsubscribeInputSerializer,
)
from apps.settings_app.services import webpush
from apps.utils import error_codes
from apps.utils.api.schema import errors
from apps.utils.api.throttling import HeavyThrottleMixin


class PushStateView(APIView):
    @extend_schema(summary="Web Push: is it on, the public key, and my subscribed devices", request=None, responses={200: PushStateSerializer, **errors(401)})
    def get(self, request):
        return Response(PushStateSerializer(webpush.push_state(user=request.user)).data)


class PushSubscribeView(APIView):
    @extend_schema(
        summary="Subscribe this browser to notifications (body = PushSubscription.toJSON())",
        request=PushSubscribeInputSerializer,
        responses={
            201: PushDeviceSerializer,
            **errors(
                400, 401, 503,
                s400=f"{error_codes.VALIDATION_ERROR} | {error_codes.PUSH_ENDPOINT_NOT_ALLOWED}",
                s503=error_codes.PUSH_NOT_CONFIGURED,
            ),
        },
    )
    def post(self, request):
        ser = PushSubscribeInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        sub = webpush.subscribe(
            user=request.user,
            endpoint=ser.validated_data["endpoint"],
            p256dh=ser.validated_data["keys"]["p256dh"],
            auth=ser.validated_data["keys"]["auth"],
            user_agent=request.META.get("HTTP_USER_AGENT", ""),
        )
        return Response(PushDeviceSerializer(sub).data, status=status.HTTP_201_CREATED)


class PushUnsubscribeView(APIView):
    @extend_schema(
        summary="Stop notifications on this browser",
        request=PushUnsubscribeInputSerializer,
        responses={204: None, **errors(400, 401, 404, s404=error_codes.PUSH_SUBSCRIPTION_NOT_FOUND)},
    )
    def post(self, request):
        ser = PushUnsubscribeInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        webpush.unsubscribe(user=request.user, endpoint=ser.validated_data["endpoint"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class PushTestView(HeavyThrottleMixin, APIView):
    @extend_schema(
        summary="Send a test notification to my devices",
        request=None,
        responses={
            200: PushTestResultSerializer,
            **errors(401, 404, 429, 503, s404=error_codes.PUSH_SUBSCRIPTION_NOT_FOUND, s503=error_codes.PUSH_NOT_CONFIGURED),
        },
    )
    def post(self, request):
        return Response(PushTestResultSerializer(webpush.send_test(user=request.user)).data)
