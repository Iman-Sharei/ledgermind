from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.dues.api.serializers import (
    ChequeCreateSerializer,
    ChequeDeleteQuerySerializer,
    ChequeListQuerySerializer,
    ChequeSerializer,
    ChequeStatusSerializer,
    ChequeUpdateSerializer,
    LinkCashSerializer,
)
from apps.dues.services import cash_link
from apps.dues.services import cheques as cheque_services
from apps.utils import error_codes
from apps.utils.api.params import validate_query
from apps.utils.api.schema import errors

_CHEQUE_404 = {"s404": error_codes.CHEQUE_NOT_FOUND}


class ChequeListCreateView(APIView):
    @extend_schema(
        summary="List cheques",
        parameters=[ChequeListQuerySerializer],
        responses={200: ChequeSerializer(many=True), **errors(400, 401)},
    )
    def get(self, request):
        filters = validate_query(ChequeListQuerySerializer, request)
        return Response(ChequeSerializer(cheque_services.list_cheques(user=request.user, filters=filters), many=True).data)

    @extend_schema(
        summary="Register a cheque (no cash effect until linked)",
        request=ChequeCreateSerializer,
        responses={201: ChequeSerializer, **errors(400, 401, 404, s404=error_codes.PARTY_NOT_FOUND)},
    )
    def post(self, request):
        ser = ChequeCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        cheque = cheque_services.create_cheque(
            user=request.user,
            amount=data["amount"],
            currency=data["currency"],
            due_date=data["due_date"],
            direction=data["direction"],
            party_id=data.get("counterparty"),
            party_name=data.get("party", ""),
            bank_label=data.get("bank_label", ""),
            cheque_number=data.get("cheque_number", ""),
            status=data["status"],
            note=data.get("note", ""),
        )
        return Response(ChequeSerializer(cheque).data, status=201)


class ChequeDetailView(APIView):
    @extend_schema(summary="Get a cheque", responses={200: ChequeSerializer, **errors(401, 404, **_CHEQUE_404)})
    def get(self, request, cheque_id: int):
        return Response(ChequeSerializer(cheque_services.get_cheque(user=request.user, cheque_id=cheque_id)).data)

    @extend_schema(
        summary="Edit a cheque (amount/currency/direction locked while cash is linked)",
        request=ChequeUpdateSerializer,
        responses={200: ChequeSerializer, **errors(400, 401, 404, 409, s409=error_codes.CHEQUE_ALREADY_LINKED, **_CHEQUE_404)},
    )
    def patch(self, request, cheque_id: int):
        ser = ChequeUpdateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        cheque = cheque_services.update_cheque(user=request.user, cheque_id=cheque_id, **ser.validated_data)
        return Response(ChequeSerializer(cheque).data)

    @extend_schema(
        summary="Delete a cheque (optionally reversing its linked cash)",
        parameters=[ChequeDeleteQuerySerializer],
        request=None,
        responses={204: None, **errors(401, 404, 409, s409=error_codes.CHEQUE_ALREADY_LINKED, **_CHEQUE_404)},
    )
    def delete(self, request, cheque_id: int):
        params = validate_query(ChequeDeleteQuerySerializer, request)
        cheque_services.delete_cheque(
            user=request.user, cheque_id=cheque_id, delete_linked_cash=params["delete_linked_cash"]
        )
        return Response(status=204)


class ChequeLinkCashView(APIView):
    """Poolaki dialog: ثبت تراکنش مرتبط با چک"""

    @extend_schema(
        summary="Post the cheque's cash (income/expense) without touching its status",
        request=LinkCashSerializer,
        responses={
            200: ChequeSerializer,
            **errors(400, 401, 404, 409, s400=error_codes.CURRENCY_MISMATCH, s409=error_codes.CHEQUE_ALREADY_LINKED, **_CHEQUE_404),
        },
    )
    def post(self, request, cheque_id: int):
        ser = LinkCashSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        cheque = cash_link.link_cheque_to_cash(user=request.user, cheque_id=cheque_id, **ser.validated_data)
        return Response(ChequeSerializer(cheque).data)

    @extend_schema(
        summary="Reverse the cheque's linked cash transaction",
        request=None,
        responses={200: ChequeSerializer, **errors(401, 404, 409, s409=error_codes.CHEQUE_NOT_LINKED, **_CHEQUE_404)},
    )
    def delete(self, request, cheque_id: int):
        cheque = cash_link.unlink_cheque_cash(user=request.user, cheque_id=cheque_id)
        return Response(ChequeSerializer(cheque).data)


class ChequeStatusView(APIView):
    @extend_schema(
        summary="Change cheque status (تغییر وضعیت)",
        request=ChequeStatusSerializer,
        responses={200: ChequeSerializer, **errors(400, 401, 404, s400=error_codes.INVALID_CHEQUE_STATUS, **_CHEQUE_404)},
    )
    def post(self, request, cheque_id: int):
        ser = ChequeStatusSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        cheque = cheque_services.update_cheque_status(
            user=request.user, cheque_id=cheque_id, status=ser.validated_data["status"]
        )
        return Response(ChequeSerializer(cheque).data)
