from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.assets.api.serializers import (
    AssetCreateSerializer,
    AssetSerializer,
    AssetTxnCreateSerializer,
    AssetTxnSerializer,
)
from apps.assets.models import NonCashAsset
from apps.assets.services import assets as asset_services


class AssetSummaryView(APIView):
    @extend_schema(responses={200: dict})
    def get(self, request):
        assets = NonCashAsset.objects.filter(user=request.user)
        return Response(
            {
                "total_value": str(asset_services.total_asset_value(user=request.user)),
                "assets": AssetSerializer(assets, many=True).data,
            }
        )


class AssetListCreateView(APIView):
    @extend_schema(request=AssetCreateSerializer, responses=AssetSerializer)
    def post(self, request):
        ser = AssetCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        asset = asset_services.create_asset(user=request.user, **data)
        return Response(AssetSerializer(asset).data, status=201)


class AssetTxnCreateView(APIView):
    @extend_schema(request=AssetTxnCreateSerializer, responses=AssetTxnSerializer)
    def post(self, request):
        ser = AssetTxnCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        txn = asset_services.post_asset_txn(
            user=request.user,
            asset_id=data["asset_id"],
            mode=data["mode"],
            amount=data["amount"],
            occurred_on=data["occurred_on"],
            note=data.get("note", ""),
            link_cash=data.get("link_cash", False),
            account_id=data.get("account_id"),
            category_id=data.get("category_id"),
        )
        return Response(AssetTxnSerializer(txn).data, status=201)
