from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.dues.api.serializers import (
    PartyCreateSerializer,
    PartyListSerializer,
    PartySerializer,
    PartySettleSerializer,
    PartyStatementSerializer,
    PartyTransferSerializer,
    PartyUpdateSerializer,
)
from apps.dues.services import parties as party_services
from apps.dues.services import party_ledger
from apps.ledger.api.serializers import TransactionSerializer
from apps.utils import error_codes
from apps.utils.api.schema import errors

_PARTY_404 = {"s404": error_codes.PARTY_NOT_FOUND}


class PartyListCreateView(APIView):
    @extend_schema(
        summary="List parties with per-currency net balance",
        operation_id="dues_parties_list",
        responses={200: PartyListSerializer, **errors(401)},
    )
    def get(self, request):
        summary = party_ledger.party_list_summary(user=request.user)
        net = summary["net_balance"]
        return Response(
            {
                "net_balance": None if net is None else str(net),
                "net_by_currency": summary["net_by_currency"],
                "relation": summary["relation"],
                "count": summary["count"],
                "results": PartySerializer(summary["parties"], many=True).data,
            }
        )

    @extend_schema(
        summary="Create a party (counterparty)",
        request=PartyCreateSerializer,
        responses={201: PartySerializer, **errors(400, 401, 409, s409=error_codes.PARTY_EXISTS)},
    )
    def post(self, request):
        ser = PartyCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        party = party_services.create_party(user=request.user, **ser.validated_data)
        return Response(PartySerializer(party).data, status=201)


class PartyDetailView(APIView):
    @extend_schema(summary="Party statement (balance + movements)", responses={200: PartyStatementSerializer, **errors(401, 404, **_PARTY_404)})
    def get(self, request, party_id: int):
        data = party_ledger.party_statement(user=request.user, party_id=party_id)
        return Response(PartyStatementSerializer(data).data)

    @extend_schema(
        summary="Rename / restyle a party (currency only while settled)",
        request=PartyUpdateSerializer,
        responses={200: PartySerializer, **errors(400, 401, 404, 409, s404=error_codes.PARTY_NOT_FOUND, s409=error_codes.PARTY_HAS_BALANCE)},
    )
    def patch(self, request, party_id: int):
        ser = PartyUpdateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        party = party_services.update_party(user=request.user, party_id=party_id, **ser.validated_data)
        return Response(PartySerializer(party).data)

    @extend_schema(
        summary="Delete a settled party",
        request=None,
        responses={204: None, **errors(401, 404, 409, s404=error_codes.PARTY_NOT_FOUND, s409=error_codes.PARTY_HAS_BALANCE)},
    )
    def delete(self, request, party_id: int):
        party_services.delete_party(user=request.user, party_id=party_id)
        return Response(status=204)


class PartyPayView(APIView):
    @extend_schema(
        summary="Pay a party from an account (پرداخت)",
        request=PartyTransferSerializer,
        responses={201: TransactionSerializer, **errors(400, 401, 404, s400=error_codes.INSUFFICIENT_BALANCE, **_PARTY_404)},
    )
    def post(self, request, party_id: int):
        ser = PartyTransferSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        txn = party_ledger.pay_party(user=request.user, party_id=party_id, **ser.validated_data)
        return Response(TransactionSerializer(txn).data, status=201)


class PartyReceiveView(APIView):
    @extend_schema(
        summary="Receive money from a party into an account (دریافت)",
        request=PartyTransferSerializer,
        responses={201: TransactionSerializer, **errors(400, 401, 404, s400=error_codes.CURRENCY_MISMATCH, **_PARTY_404)},
    )
    def post(self, request, party_id: int):
        ser = PartyTransferSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        txn = party_ledger.receive_from_party(user=request.user, party_id=party_id, **ser.validated_data)
        return Response(TransactionSerializer(txn).data, status=201)


class PartySettleView(APIView):
    @extend_schema(
        summary="Settle a party balance to zero (تسویه)",
        request=PartySettleSerializer,
        responses={200: PartySerializer, **errors(400, 401, 404, s400=error_codes.INSUFFICIENT_BALANCE, **_PARTY_404)},
    )
    def post(self, request, party_id: int):
        ser = PartySettleSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        party = party_ledger.settle_party(user=request.user, party_id=party_id, **ser.validated_data)
        return Response(PartySerializer(party).data)
