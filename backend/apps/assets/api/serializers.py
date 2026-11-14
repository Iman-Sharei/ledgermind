from rest_framework import serializers

from apps.assets.models import AssetTransaction, NonCashAsset
from apps.ledger.models import Currency


class AssetSerializer(serializers.ModelSerializer):
    class Meta:
        model = NonCashAsset
        fields = ("id", "name", "asset_type", "currency", "current_value", "note", "created_at")


class AssetCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    asset_type = serializers.CharField(max_length=64)
    currency = serializers.ChoiceField(choices=Currency.choices)
    current_value = serializers.DecimalField(max_digits=18, decimal_places=2, default=0)
    note = serializers.CharField(required=False, allow_blank=True)


class AssetTxnCreateSerializer(serializers.Serializer):
    asset_id = serializers.IntegerField()
    mode = serializers.ChoiceField(choices=["buy", "sell"])
    amount = serializers.DecimalField(max_digits=18, decimal_places=2)
    occurred_on = serializers.DateField()
    note = serializers.CharField(required=False, allow_blank=True)
    link_cash = serializers.BooleanField(required=False, default=False)
    account_id = serializers.IntegerField(required=False, allow_null=True)
    category_id = serializers.IntegerField(required=False, allow_null=True)


class AssetTxnSerializer(serializers.ModelSerializer):
    class Meta:
        model = AssetTransaction
        fields = ("id", "asset", "mode", "amount", "occurred_on", "note", "linked_transaction", "created_at")
