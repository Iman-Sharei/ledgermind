from rest_framework import serializers

from apps.dues.models import DebtParty


class DebtSerializer(serializers.ModelSerializer):
    class Meta:
        model = DebtParty
        fields = (
            "id",
            "person_name",
            "party",
            "direction",
            "amount",
            "currency",
            "due_date",
            "status",
            "note",
            "linked_transaction",
            "created_at",
        )
        read_only_fields = fields


class LinkCashSerializer(serializers.Serializer):
    account_id = serializers.IntegerField()
    category_id = serializers.IntegerField(required=False, allow_null=True)
    title = serializers.CharField(required=False, allow_blank=True, max_length=200)
    occurred_on = serializers.DateField(required=False)


class DueHubUpcomingSerializer(serializers.Serializer):
    horizon_days = serializers.IntegerField()
    cheques_overdue = serializers.IntegerField()
    cheques_due = serializers.IntegerField()
    installments_overdue = serializers.IntegerField()
    installments_due = serializers.IntegerField()
    reminders_open = serializers.IntegerField()


class DueHubSerializer(serializers.Serializer):
    debts = serializers.IntegerField()
    notes = serializers.IntegerField()
    transactions = serializers.IntegerField()
    installments = serializers.IntegerField()
    cheques = serializers.IntegerField()
    accounts = serializers.IntegerField()
    parties = serializers.IntegerField()
    upcoming = DueHubUpcomingSerializer()
