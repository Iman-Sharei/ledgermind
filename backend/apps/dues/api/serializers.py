from rest_framework import serializers

from apps.dues.models import Cheque, DebtParty, InstallmentPlan, Note, Party, Reminder


class PartySerializer(serializers.ModelSerializer):
    relation = serializers.CharField(read_only=True)

    class Meta:
        model = Party
        fields = ("id", "name", "icon", "note", "currency", "balance", "relation", "created_at")
        read_only_fields = ("id", "balance", "relation", "created_at")


class PartyTransferSerializer(serializers.Serializer):
    account_id = serializers.IntegerField()
    amount = serializers.DecimalField(max_digits=18, decimal_places=2)
    occurred_on = serializers.DateField(required=False)
    title = serializers.CharField(required=False, allow_blank=True)
    note = serializers.CharField(required=False, allow_blank=True)


class PartySettleSerializer(serializers.Serializer):
    account_id = serializers.IntegerField()
    occurred_on = serializers.DateField(required=False)


class NoteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Note
        fields = ("id", "title", "body", "occurred_on", "reminder_on", "created_at")
        read_only_fields = ("id", "created_at")


class ChequeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Cheque
        fields = (
            "id",
            "amount",
            "currency",
            "due_date",
            "party",
            "counterparty",
            "bank_label",
            "cheque_number",
            "direction",
            "status",
            "note",
            "linked_transaction",
            "created_at",
        )
        read_only_fields = ("id", "linked_transaction", "created_at")


class ChequeStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=[
            "in_progress",
            "at_bank",
            "cleared",
            "rejected",
            "bounced",
            # legacy
            "pending",
            "paid",
            "returned",
        ]
    )


class InstallmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = InstallmentPlan
        fields = (
            "id",
            "title",
            "installment_amount",
            "currency",
            "direction",
            "count",
            "paid_count",
            "interval",
            "start_date",
            "party",
            "bank_label",
            "note",
            "reminder_enabled",
            "created_at",
        )
        read_only_fields = ("id", "created_at")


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
        read_only_fields = ("id", "linked_transaction", "created_at")


class ReminderSerializer(serializers.ModelSerializer):
    class Meta:
        model = Reminder
        fields = ("id", "title", "due_at", "is_done", "note", "created_at")
        read_only_fields = ("id", "created_at")


class LinkCashSerializer(serializers.Serializer):
    account_id = serializers.IntegerField()
    category_id = serializers.IntegerField(required=False, allow_null=True)
    title = serializers.CharField(required=False, allow_blank=True)
    occurred_on = serializers.DateField(required=False)
