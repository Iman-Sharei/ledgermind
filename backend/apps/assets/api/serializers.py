from decimal import Decimal

from rest_framework import serializers

from apps.assets.models import AssetTransaction, NonCashAsset
from apps.ledger.models import Currency

MONEY = {"max_digits": 18, "decimal_places": 2}


class AssetSerializer(serializers.ModelSerializer):
    class Meta:
        model = NonCashAsset
        fields = ("id", "name", "asset_type", "currency", "current_value", "note", "created_at")
        read_only_fields = fields


class AssetSummarySerializer(serializers.Serializer):
    total_value = serializers.CharField(help_text="Total in total_currency; never a cross-currency sum")
    total_currency = serializers.CharField()
    total_by_currency = serializers.DictField(child=serializers.CharField())
    assets = AssetSerializer(many=True)


class AssetCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    asset_type = serializers.CharField(max_length=64)
    currency = serializers.ChoiceField(choices=Currency.choices)
    current_value = serializers.DecimalField(**MONEY, default=0, min_value=0)
    note = serializers.CharField(required=False, allow_blank=True)


class AssetUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120, required=False)
    asset_type = serializers.CharField(max_length=64, required=False)
    current_value = serializers.DecimalField(**MONEY, required=False, min_value=0, help_text="Revalue the asset")
    note = serializers.CharField(required=False, allow_blank=True)


class AssetTxnCreateSerializer(serializers.Serializer):
    asset_id = serializers.IntegerField()
    mode = serializers.ChoiceField(choices=AssetTransaction.Mode.choices)
    amount = serializers.DecimalField(**MONEY, min_value=Decimal("0.01"))
    occurred_on = serializers.DateField()
    note = serializers.CharField(required=False, allow_blank=True)
    link_cash = serializers.BooleanField(required=False, default=False)
    account_id = serializers.IntegerField(required=False, allow_null=True)
    category_id = serializers.IntegerField(required=False, allow_null=True)


class AssetTxnListQuerySerializer(serializers.Serializer):
    asset_id = serializers.IntegerField(required=False, min_value=1)


class AssetTxnSerializer(serializers.ModelSerializer):
    class Meta:
        model = AssetTransaction
        fields = ("id", "asset", "mode", "amount", "occurred_on", "note", "linked_transaction", "created_at")
        read_only_fields = fields
