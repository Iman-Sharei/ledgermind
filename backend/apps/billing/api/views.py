from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.billing.api.serializers import (
    CancelInputSerializer,
    CheckoutOutputSerializer,
    PortalOutputSerializer,
    SubscriptionStateSerializer,
    WebhookResultSerializer,
)
from apps.billing.services import subscriptions, webhooks
from apps.utils import error_codes
from apps.utils.api.schema import errors


class SubscriptionView(APIView):
    @extend_schema(summary="My LedgerMind Plus state and which features I can use", request=None, responses={200: SubscriptionStateSerializer, **errors(401)})
    def get(self, request):
        return Response(SubscriptionStateSerializer(subscriptions.subscription_state(request.user)).data)


class CheckoutView(APIView):
    @extend_schema(
        summary="Get the payment link for LedgerMind Plus",
        request=None,
        responses={200: CheckoutOutputSerializer, **errors(401, 503, s503=error_codes.BILLING_NOT_CONFIGURED)},
    )
    def post(self, request):
        return Response({"url": subscriptions.checkout_url(request.user)})


class PortalView(APIView):
    @extend_schema(
        summary="Get the link to manage my subscription (card, invoices, cancel)",
        request=None,
        responses={200: PortalOutputSerializer, **errors(401, 503, s503=error_codes.BILLING_NOT_CONFIGURED)},
    )
    def post(self, request):
        return Response({"url": subscriptions.portal_url(request.user)})


class CancelView(APIView):
    @extend_schema(
        summary="Stop or resume renewal (Plus stays until the paid period ends)",
        request=CancelInputSerializer,
        responses={
            200: SubscriptionStateSerializer,
            **errors(
                400, 401, 404, 503,
                s404=error_codes.BILLING_NO_SUBSCRIPTION,
                s503=f"{error_codes.BILLING_NOT_CONFIGURED} | {error_codes.BILLING_CANCEL_UNAVAILABLE} | {error_codes.BILLING_PROVIDER_ERROR}",
            ),
        },
    )
    def post(self, request):
        ser = CancelInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        state = subscriptions.set_cancel_at_period_end(user=request.user, cancel=ser.validated_data["cancel_at_period_end"])
        return Response(SubscriptionStateSerializer(state).data)


class BillingWebhookView(APIView):
    """Called by the payment provider; trust comes from the signature, not from a user session."""

    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        summary="Payment-provider webhook (signed; generic or Stripe format)",
        request={"application/json": OpenApiTypes.OBJECT},
        responses={
            200: WebhookResultSerializer,
            **errors(
                400, 503,
                s400=f"{error_codes.BILLING_SIGNATURE_INVALID} | {error_codes.BILLING_EVENT_INVALID}",
                s503=error_codes.BILLING_NOT_CONFIGURED,
            ),
        },
    )
    def post(self, request):
        return Response({"status": webhooks.handle_webhook(body=request.body, headers=request.headers)})
