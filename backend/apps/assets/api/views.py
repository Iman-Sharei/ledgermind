from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.assets.api.serializers import (
    AssetCreateSerializer,
    AssetSerializer,
    AssetSummarySerializer,
    AssetTxnCreateSerializer,
    AssetTxnListQuerySerializer,
    AssetTxnSerializer,
    AssetUpdateSerializer,
)
from apps.assets.services import assets as asset_services
from apps.utils import error_codes
from apps.utils.api.params import validate_query
from apps.utils.api.schema import errors

_ASSET_404 = {"s404": error_codes.ASSET_NOT_FOUND}


class AssetSummaryView(APIView):
    @extend_schema(summary="Non-cash asset value per currency", responses={200: AssetSummarySerializer, **errors(401)})
    def get(self, request):
        return Response(AssetSummarySerializer(asset_services.asset_summary(user=request.user)).data)


class AssetListCreateView(APIView):
    @extend_schema(summary="List non-cash assets", responses={200: AssetSerializer(many=True), **errors(401)})
    def get(self, request):
        return Response(AssetSerializer(asset_services.list_assets(user=request.user), many=True).data)

    @extend_schema(summary="Create a non-cash asset", request=AssetCreateSerializer, responses={201: AssetSerializer, **errors(400, 401)})
    def post(self, request):
        ser = AssetCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        asset = asset_services.create_asset(user=request.user, **ser.validated_data)
        return Response(AssetSerializer(asset).data, status=201)


class AssetDetailView(APIView):
    @extend_schema(summary="Get an asset", responses={200: AssetSerializer, **errors(401, 404, **_ASSET_404)})
    def get(self, request, asset_id: int):
        return Response(AssetSerializer(asset_services.get_asset(user=request.user, asset_id=asset_id)).data)

    @extend_schema(
        summary="Rename or revalue an asset",
        request=AssetUpdateSerializer,
        responses={200: AssetSerializer, **errors(400, 401, 404, **_ASSET_404)},
    )
    def patch(self, request, asset_id: int):
        ser = AssetUpdateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        asset = asset_services.update_asset(user=request.user, asset_id=asset_id, **ser.validated_data)
        return Response(AssetSerializer(asset).data)

    @extend_schema(summary="Delete an asset", request=None, responses={204: None, **errors(401, 404, **_ASSET_404)})
    def delete(self, request, asset_id: int):
        asset_services.delete_asset(user=request.user, asset_id=asset_id)
        return Response(status=204)


class AssetTxnCreateView(APIView):
    @extend_schema(
        summary="List asset buy/sell movements",
        parameters=[AssetTxnListQuerySerializer],
        responses={200: AssetTxnSerializer(many=True), **errors(400, 401)},
    )
    def get(self, request):
        params = validate_query(AssetTxnListQuerySerializer, request)
        qs = asset_services.list_asset_transactions(user=request.user, asset_id=params.get("asset_id"))
        return Response(AssetTxnSerializer(qs, many=True).data)

    @extend_schema(
        summary="Buy/sell an asset (optional linked cash transaction)",
        request=AssetTxnCreateSerializer,
        responses={
            201: AssetTxnSerializer,
            **errors(400, 401, 404, s400=error_codes.ASSET_SELL_EXCEEDS_VALUE, **_ASSET_404),
        },
    )
    def post(self, request):
        ser = AssetTxnCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        txn = asset_services.post_asset_txn(user=request.user, **ser.validated_data)
        return Response(AssetTxnSerializer(txn).data, status=201)
