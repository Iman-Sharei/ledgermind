from rest_framework import serializers

from apps.dues.api.serializers._money import MONEY, POSITIVE
from apps.dues.models import Party
from apps.ledger.api.serializers import TransactionSerializer
from apps.ledger.models import Currency


class PartySerializer(serializers.ModelSerializer):
    relation = serializers.CharField(read_only=True)

    class Meta:
        model = Party
        fields = ("id", "name", "icon", "note", "currency", "balance", "relation", "created_at")
        read_only_fields = fields


class PartyCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    icon = serializers.CharField(max_length=64, required=False, allow_blank=True)
    note = serializers.CharField(required=False, allow_blank=True, max_length=4000)
    currency = serializers.ChoiceField(choices=Currency.choices, required=False, default=Currency.AMD)


class PartyUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120, required=False)
    icon = serializers.CharField(max_length=64, required=False, allow_blank=True)
    note = serializers.CharField(required=False, allow_blank=True, max_length=4000)
    currency = serializers.ChoiceField(choices=Currency.choices, required=False)


class PartyListSerializer(serializers.Serializer):
    net_balance = serializers.CharField(allow_null=True)
    net_by_currency = serializers.DictField(child=serializers.CharField())
    relation = serializers.CharField()
    count = serializers.IntegerField()
    results = PartySerializer(many=True)


class PartyStatementSerializer(serializers.Serializer):
    party = PartySerializer()
    total_paid = serializers.DecimalField(**MONEY)
    total_received = serializers.DecimalField(**MONEY)
    transactions = TransactionSerializer(many=True)


class PartyTransferSerializer(serializers.Serializer):
    account_id = serializers.IntegerField()
    amount = serializers.DecimalField(**MONEY, **POSITIVE)
    occurred_on = serializers.DateField(required=False)
    title = serializers.CharField(required=False, allow_blank=True, max_length=200)
    note = serializers.CharField(required=False, allow_blank=True, max_length=4000)


class PartySettleSerializer(serializers.Serializer):
    account_id = serializers.IntegerField()
    occurred_on = serializers.DateField(required=False)
