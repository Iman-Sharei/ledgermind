"""Query-string validation shared by read endpoints (bad params → 400, never 500)."""

from django.utils import timezone
from rest_framework import serializers

from apps.ledger.models import Currency


class YearMonthQuerySerializer(serializers.Serializer):
    """`year`/`month` default to the current local month when omitted."""

    year = serializers.IntegerField(min_value=2000, max_value=2100, required=False)
    month = serializers.IntegerField(min_value=1, max_value=12, required=False)

    def validate(self, attrs):
        today = timezone.localdate()
        attrs.setdefault("year", today.year)
        attrs.setdefault("month", today.month)
        return attrs


class MonthReportQuerySerializer(YearMonthQuerySerializer):
    kind = serializers.ChoiceField(choices=["expense", "income"], required=False, default="expense")
    currency = serializers.ChoiceField(choices=Currency.choices, required=False)
    account_id = serializers.IntegerField(min_value=1, required=False, help_text="Only this account's transactions")


class CurrencyMonthQuerySerializer(YearMonthQuerySerializer):
    currency = serializers.ChoiceField(choices=Currency.choices, required=False)
    account_id = serializers.IntegerField(min_value=1, required=False, help_text="Only this account's transactions")


class RangeReportQuerySerializer(serializers.Serializer):
    date_from = serializers.DateField()
    date_to = serializers.DateField()
    kind = serializers.ChoiceField(choices=["expense", "income"], required=False, default="expense")
    currency = serializers.ChoiceField(choices=Currency.choices, required=False)
    account_id = serializers.IntegerField(min_value=1, required=False, help_text="Only this account's transactions")


def validate_query(serializer_class, request) -> dict:
    ser = serializer_class(data=request.query_params)
    ser.is_valid(raise_exception=True)
    return ser.validated_data
