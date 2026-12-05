from rest_framework import serializers

from apps.ledger.models import Currency
from apps.utils.api.params import CurrencyMonthQuerySerializer, RangeReportQuerySerializer, YearMonthQuerySerializer


class SearchQuerySerializer(serializers.Serializer):
    q = serializers.CharField(required=False, allow_blank=True, max_length=100)
    currency = serializers.ChoiceField(choices=Currency.choices, required=False)


class ExportRequestSerializer(YearMonthQuerySerializer):
    currency = serializers.ChoiceField(choices=Currency.choices, required=False)
    account_id = serializers.IntegerField(min_value=1, required=False, help_text="Statement of one account only")


class ExportQueuedSerializer(serializers.Serializer):
    task_id = serializers.CharField()


class BreakdownRowSerializer(serializers.Serializer):
    category_id = serializers.IntegerField(allow_null=True)
    name = serializers.CharField()
    amount = serializers.CharField()
    percent = serializers.FloatField()


class CompareMonthSerializer(serializers.Serializer):
    year = serializers.IntegerField()
    month = serializers.IntegerField()
    total = serializers.CharField()


class DailyRowSerializer(serializers.Serializer):
    day = serializers.IntegerField()
    total = serializers.CharField()


class RangeDailyRowSerializer(serializers.Serializer):
    date = serializers.DateField()
    total = serializers.CharField()


class PreviousPeriodSerializer(serializers.Serializer):
    date_from = serializers.DateField()
    date_to = serializers.DateField()
    total = serializers.CharField()


class MonthReportSerializer(serializers.Serializer):
    year = serializers.IntegerField()
    month = serializers.IntegerField()
    kind = serializers.CharField()
    currency = serializers.CharField()
    total = serializers.CharField()
    income_total = serializers.CharField()
    expense_total = serializers.CharField()
    account_id = serializers.IntegerField(allow_null=True)
    net = serializers.CharField()
    diff_vs_prev = serializers.CharField()
    transaction_count = serializers.IntegerField(help_text="Income + expense rows (what the totals add up)")
    daily = DailyRowSerializer(many=True, help_text="Per-day total of `kind` for the daily chart")
    daily_average = serializers.CharField()
    breakdown = BreakdownRowSerializer(many=True)
    compare_months = CompareMonthSerializer(many=True)
    totals_by_currency = serializers.DictField(child=serializers.DictField())


class DrillTxnSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    amount = serializers.CharField()
    currency = serializers.CharField()
    title = serializers.CharField(allow_blank=True)
    occurred_on = serializers.CharField()
    category_id = serializers.IntegerField(allow_null=True)


class DrillDaySerializer(serializers.Serializer):
    date = serializers.DateField()
    total = serializers.CharField()
    count = serializers.IntegerField()


class CategoryDrillSerializer(serializers.Serializer):
    category_id = serializers.IntegerField()
    name = serializers.CharField()
    kind = serializers.CharField()
    currency = serializers.CharField()
    account_id = serializers.IntegerField(allow_null=True)
    total = serializers.CharField()
    transactions = DrillTxnSerializer(many=True)
    by_day = DrillDaySerializer(many=True, help_text="The month's transactions grouped per day, newest first")
    compare_months = CompareMonthSerializer(many=True, help_text="This category over the last 3 months")


class RangeReportSerializer(serializers.Serializer):
    date_from = serializers.DateField()
    date_to = serializers.DateField()
    days = serializers.IntegerField()
    kind = serializers.CharField()
    currency = serializers.CharField()
    account_id = serializers.IntegerField(allow_null=True)
    total = serializers.CharField()
    income_total = serializers.CharField()
    expense_total = serializers.CharField()
    net = serializers.CharField()
    previous_period = PreviousPeriodSerializer(help_text="The equal-length period right before date_from")
    diff_vs_prev = serializers.CharField()
    transaction_count = serializers.IntegerField()
    daily = RangeDailyRowSerializer(many=True)
    daily_average = serializers.CharField()
    breakdown = BreakdownRowSerializer(many=True)
    totals_by_currency = serializers.DictField(child=serializers.DictField())


__all__ = [
    "CategoryDrillSerializer",
    "CurrencyMonthQuerySerializer",
    "ExportQueuedSerializer",
    "ExportRequestSerializer",
    "MonthReportSerializer",
    "RangeReportQuerySerializer",
    "RangeReportSerializer",
    "SearchQuerySerializer",
]
