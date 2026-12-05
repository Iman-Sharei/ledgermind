from decimal import Decimal

from rest_framework import serializers

from apps.ledger.models import Currency


class BudgetUpsertSerializer(serializers.Serializer):
    category_id = serializers.IntegerField()
    year = serializers.IntegerField(min_value=2000, max_value=2100)
    month = serializers.IntegerField(min_value=1, max_value=12)
    limit_amount = serializers.DecimalField(max_digits=18, decimal_places=2, min_value=Decimal("0.01"))
    currency = serializers.ChoiceField(choices=Currency.choices)
    account_id = serializers.IntegerField(required=False, allow_null=True)


class BudgetRowSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    category_id = serializers.IntegerField()
    category_name = serializers.CharField()
    account_id = serializers.IntegerField(allow_null=True)
    account_name = serializers.CharField(allow_null=True)
    year = serializers.IntegerField()
    month = serializers.IntegerField()
    limit_amount = serializers.CharField()
    spent = serializers.CharField()
    remaining = serializers.CharField()
    currency = serializers.CharField()
    progress = serializers.FloatField()
    projected_spent = serializers.CharField()
    over_limit = serializers.BooleanField()
    projected_over_limit = serializers.BooleanField()
