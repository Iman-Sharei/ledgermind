from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.dues.api.serializers import (
    InstallmentCreateSerializer,
    InstallmentListQuerySerializer,
    InstallmentPayCashResultSerializer,
    InstallmentSerializer,
    InstallmentUpdateSerializer,
    LinkCashSerializer,
)
from apps.dues.services import cash_link
from apps.dues.services import installments as installment_services
from apps.utils import error_codes
from apps.utils.api.params import validate_query
from apps.utils.api.schema import errors

_PLAN_404 = {"s404": error_codes.INSTALLMENT_NOT_FOUND}


class InstallmentListCreateView(APIView):
    @extend_schema(
        summary="List installment plans",
        parameters=[InstallmentListQuerySerializer],
        responses={200: InstallmentSerializer(many=True), **errors(400, 401)},
    )
    def get(self, request):
        params = validate_query(InstallmentListQuerySerializer, request)
        plans = installment_services.list_installments(user=request.user, open_only=params["open_only"])
        return Response(InstallmentSerializer(plans, many=True).data)

    @extend_schema(
        summary="Create an installment plan",
        request=InstallmentCreateSerializer,
        responses={201: InstallmentSerializer, **errors(400, 401, 404, s404=error_codes.PARTY_NOT_FOUND)},
    )
    def post(self, request):
        ser = InstallmentCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = dict(ser.validated_data)
        party_id = data.pop("party", None)
        plan = installment_services.create_installment(user=request.user, party_id=party_id, **data)
        return Response(InstallmentSerializer(plan).data, status=201)


class InstallmentDetailView(APIView):
    @extend_schema(summary="Get an installment plan", responses={200: InstallmentSerializer, **errors(401, 404, **_PLAN_404)})
    def get(self, request, plan_id: int):
        return Response(InstallmentSerializer(installment_services.get_installment(user=request.user, plan_id=plan_id)).data)

    @extend_schema(
        summary="Edit an installment plan",
        request=InstallmentUpdateSerializer,
        responses={200: InstallmentSerializer, **errors(400, 401, 404, s400=error_codes.INSTALLMENT_INVALID_COUNT, **_PLAN_404)},
    )
    def patch(self, request, plan_id: int):
        ser = InstallmentUpdateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        plan = installment_services.update_installment(user=request.user, plan_id=plan_id, **ser.validated_data)
        return Response(InstallmentSerializer(plan).data)

    @extend_schema(
        summary="Delete an installment plan (paid cash stays in the ledger)",
        request=None,
        responses={204: None, **errors(401, 404, **_PLAN_404)},
    )
    def delete(self, request, plan_id: int):
        installment_services.delete_installment(user=request.user, plan_id=plan_id)
        return Response(status=204)


class InstallmentMarkPaidView(APIView):
    """Poolaki «پرداخت کردم» — mark step paid without cash/P&L."""

    @extend_schema(
        summary="Mark the next installment paid (no cash)",
        request=None,
        responses={200: InstallmentSerializer, **errors(401, 404, 409, s409=error_codes.INSTALLMENT_FULLY_PAID, **_PLAN_404)},
    )
    def post(self, request, plan_id: int):
        plan = cash_link.mark_installment_paid(user=request.user, plan_id=plan_id)
        return Response(InstallmentSerializer(plan).data)


class InstallmentUnmarkPaidView(APIView):
    @extend_schema(
        summary="Undo the latest paid step",
        request=None,
        responses={200: InstallmentSerializer, **errors(401, 404, 409, s409=error_codes.INSTALLMENT_NOTHING_PAID, **_PLAN_404)},
    )
    def post(self, request, plan_id: int):
        plan = cash_link.unmark_installment_paid(user=request.user, plan_id=plan_id)
        return Response(InstallmentSerializer(plan).data)


class InstallmentPayCashView(APIView):
    """Poolaki «افزودن تراکنش مرتبط» — mark paid + post expense/income."""

    @extend_schema(
        summary="Pay the next installment with cash (marks paid + posts P&L)",
        request=LinkCashSerializer,
        responses={
            200: InstallmentPayCashResultSerializer,
            **errors(400, 401, 404, 409, s400=error_codes.CURRENCY_MISMATCH, s409=error_codes.INSTALLMENT_FULLY_PAID, **_PLAN_404),
        },
    )
    def post(self, request, plan_id: int):
        ser = LinkCashSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        plan, txn = cash_link.pay_installment_with_cash(user=request.user, plan_id=plan_id, **ser.validated_data)
        plan.transaction = txn
        return Response(InstallmentPayCashResultSerializer(plan).data)
