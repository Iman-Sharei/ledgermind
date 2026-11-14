from rest_framework import serializers

from apps.ledger.models import Currency


class BudgetUpsertSerializer(serializers.Serializer):
    category_id = serializers.IntegerField()
    year = serializers.IntegerField(min_value=2000, max_value=2100)
    month = serializers.IntegerField(min_value=1, max_value=12)
    limit_amount = serializers.DecimalField(max_digits=18, decimal_places=2)
    currency = serializers.ChoiceField(choices=Currency.choices)
    account_id = serializers.IntegerField(required=False, allow_null=True)
