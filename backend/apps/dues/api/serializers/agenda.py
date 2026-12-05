from rest_framework import serializers

from apps.dues.api.serializers.cheques import ChequeSerializer
from apps.dues.api.serializers.notes import NoteSerializer
from apps.dues.api.serializers.reminders import ReminderSerializer
from apps.ledger.api.serializers import TransactionSerializer


class DayAgendaQuerySerializer(serializers.Serializer):
    date = serializers.DateField()
    account_id = serializers.IntegerField(min_value=1, required=False, help_text="Only this account's transactions")


class InstallmentStepSerializer(serializers.Serializer):
    plan_id = serializers.IntegerField()
    title = serializers.CharField()
    step = serializers.IntegerField()
    count = serializers.IntegerField()
    amount = serializers.CharField()
    currency = serializers.CharField()
    direction = serializers.CharField()
    due_date = serializers.DateField()


class DayAgendaSerializer(serializers.Serializer):
    date = serializers.DateField()
    account_id = serializers.IntegerField(allow_null=True)
    transactions = TransactionSerializer(many=True)
    notes = NoteSerializer(many=True)
    reminders = ReminderSerializer(many=True)
    cheques = ChequeSerializer(many=True)
    installments = InstallmentStepSerializer(many=True)


class CalendarDaySerializer(serializers.Serializer):
    date = serializers.DateField()
    transactions = serializers.IntegerField()
    notes = serializers.IntegerField()
    reminders = serializers.IntegerField()
    cheques = serializers.IntegerField()
    installments = serializers.IntegerField()


class MonthCalendarSerializer(serializers.Serializer):
    year = serializers.IntegerField()
    month = serializers.IntegerField()
    days = CalendarDaySerializer(many=True, help_text="Only days with something on them")
