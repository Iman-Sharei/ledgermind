from rest_framework import serializers

from apps.dues.api.serializers._money import MONEY, POSITIVE
from apps.dues.models import InstallmentPlan
from apps.dues.services import installments as installment_services
from apps.ledger.api.serializers import TransactionSerializer
from apps.ledger.models import Currency


class InstallmentSerializer(serializers.ModelSerializer):
    remaining_count = serializers.SerializerMethodField()
    remaining_amount = serializers.SerializerMethodField()
    next_due_date = serializers.SerializerMethodField()
    is_completed = serializers.SerializerMethodField()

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
            "remaining_count",
            "remaining_amount",
            "next_due_date",
            "is_completed",
            "interval",
            "start_date",
            "party",
            "bank_label",
            "note",
            "reminder_enabled",
            "created_at",
        )
        read_only_fields = fields

    def get_remaining_count(self, obj) -> int:
        return installment_services.remaining_count(obj)

    def get_remaining_amount(self, obj) -> str:
        return str(installment_services.remaining_amount(obj))

    def get_next_due_date(self, obj) -> str | None:
        due = installment_services.next_due_date(obj)
        return due.isoformat() if due else None

    def get_is_completed(self, obj) -> bool:
        return obj.paid_count >= obj.count


class InstallmentCreateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200)
    installment_amount = serializers.DecimalField(**MONEY, **POSITIVE)
    currency = serializers.ChoiceField(choices=Currency.choices, required=False, default=Currency.AMD)
    direction = serializers.ChoiceField(
        choices=InstallmentPlan.Direction.choices, required=False, default=InstallmentPlan.Direction.PAYABLE
    )
    count = serializers.IntegerField(min_value=1, max_value=installment_services.MAX_INSTALLMENT_COUNT)
    interval = serializers.ChoiceField(
        choices=InstallmentPlan.Interval.choices, required=False, default=InstallmentPlan.Interval.MONTHLY
    )
    start_date = serializers.DateField()
    party = serializers.IntegerField(required=False, allow_null=True, help_text="Party id")
    bank_label = serializers.CharField(max_length=80, required=False, allow_blank=True)
    note = serializers.CharField(required=False, allow_blank=True)
    reminder_enabled = serializers.BooleanField(required=False, default=False)


class InstallmentUpdateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200, required=False)
    installment_amount = serializers.DecimalField(**MONEY, **POSITIVE, required=False)
    count = serializers.IntegerField(min_value=1, max_value=installment_services.MAX_INSTALLMENT_COUNT, required=False)
    interval = serializers.ChoiceField(choices=InstallmentPlan.Interval.choices, required=False)
    start_date = serializers.DateField(required=False)
    party_id = serializers.IntegerField(required=False, allow_null=True, help_text="null detaches the party")
    bank_label = serializers.CharField(max_length=80, required=False, allow_blank=True)
    note = serializers.CharField(required=False, allow_blank=True)
    reminder_enabled = serializers.BooleanField(required=False)


class InstallmentListQuerySerializer(serializers.Serializer):
    open_only = serializers.BooleanField(required=False, default=False)


class InstallmentPayCashResultSerializer(InstallmentSerializer):
    transaction = TransactionSerializer(read_only=True)

    class Meta(InstallmentSerializer.Meta):
        fields = (*InstallmentSerializer.Meta.fields, "transaction")
        read_only_fields = fields
