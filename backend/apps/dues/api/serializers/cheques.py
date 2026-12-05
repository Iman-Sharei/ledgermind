from rest_framework import serializers

from apps.dues.api.serializers._money import MONEY, POSITIVE
from apps.dues.models import Cheque
from apps.ledger.models import Currency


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
        read_only_fields = fields


class ChequeCreateSerializer(serializers.Serializer):
    amount = serializers.DecimalField(**MONEY, **POSITIVE)
    currency = serializers.ChoiceField(choices=Currency.choices, required=False, default=Currency.AMD)
    due_date = serializers.DateField()
    direction = serializers.ChoiceField(choices=Cheque.Direction.choices)
    counterparty = serializers.IntegerField(required=False, allow_null=True, help_text="Party id")
    party = serializers.CharField(max_length=120, required=False, allow_blank=True, help_text="Free-text party name")
    bank_label = serializers.CharField(max_length=80, required=False, allow_blank=True)
    cheque_number = serializers.CharField(max_length=64, required=False, allow_blank=True)
    status = serializers.ChoiceField(choices=Cheque.Status.choices, required=False, default=Cheque.Status.IN_PROGRESS)
    note = serializers.CharField(required=False, allow_blank=True)


class ChequeUpdateSerializer(serializers.Serializer):
    amount = serializers.DecimalField(**MONEY, **POSITIVE, required=False)
    currency = serializers.ChoiceField(choices=Currency.choices, required=False)
    due_date = serializers.DateField(required=False)
    direction = serializers.ChoiceField(choices=Cheque.Direction.choices, required=False)
    party_id = serializers.IntegerField(required=False, allow_null=True, help_text="null detaches the party")
    party_name = serializers.CharField(max_length=120, required=False, allow_blank=True)
    bank_label = serializers.CharField(max_length=80, required=False, allow_blank=True)
    cheque_number = serializers.CharField(max_length=64, required=False, allow_blank=True)
    note = serializers.CharField(required=False, allow_blank=True)


class ChequeListQuerySerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Cheque.Status.choices, required=False)
    direction = serializers.ChoiceField(choices=Cheque.Direction.choices, required=False)
    due_from = serializers.DateField(required=False)
    due_to = serializers.DateField(required=False)
    open_only = serializers.BooleanField(required=False, default=False)


class ChequeDeleteQuerySerializer(serializers.Serializer):
    delete_linked_cash = serializers.BooleanField(required=False, default=False)


class ChequeStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Cheque.Status.choices)
