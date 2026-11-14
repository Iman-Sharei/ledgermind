from rest_framework import serializers

from apps.ledger.models import AccountBook, Category, Currency, Transaction


class AccountSerializer(serializers.ModelSerializer):
    class Meta:
        model = AccountBook
        fields = (
            "id",
            "kind",
            "name",
            "currency",
            "balance",
            "card_number_last4",
            "bank_label",
            "color",
            "icon",
            "track_balance",
            "is_archived",
            "created_at",
        )
        read_only_fields = ("id", "balance", "is_archived", "created_at")


class AccountCreateSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=["bank_card", "other"])
    name = serializers.CharField(max_length=120)
    currency = serializers.ChoiceField(choices=Currency.choices)
    initial_balance = serializers.DecimalField(max_digits=18, decimal_places=2, required=False, default=0)
    card_number_last4 = serializers.CharField(max_length=4, required=False, allow_blank=True)
    bank_label = serializers.CharField(max_length=80, required=False, allow_blank=True)
    color = serializers.CharField(max_length=16, required=False, allow_blank=True)
    icon = serializers.CharField(max_length=64, required=False, allow_blank=True)
    track_balance = serializers.BooleanField(required=False, default=True)


class AccountUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120, required=False)
    card_number_last4 = serializers.CharField(max_length=4, required=False, allow_blank=True)
    bank_label = serializers.CharField(max_length=80, required=False, allow_blank=True)
    color = serializers.CharField(max_length=16, required=False, allow_blank=True)
    icon = serializers.CharField(max_length=64, required=False, allow_blank=True)
    track_balance = serializers.BooleanField(required=False)


class CategorySerializer(serializers.ModelSerializer):
    children = serializers.SerializerMethodField()

    class Meta:
        model = Category
        fields = ("id", "kind", "name", "icon", "color", "parent", "sort_order", "children")

    def get_children(self, obj):
        if obj.parent_id:
            return []
        qs = obj.children.all()
        return CategorySerializer(qs, many=True, context=self.context).data


class CategoryCreateSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=["expense", "income"])
    name = serializers.CharField(max_length=120)
    parent_id = serializers.IntegerField(required=False, allow_null=True)
    icon = serializers.CharField(max_length=64, required=False, allow_blank=True)
    color = serializers.CharField(max_length=16, required=False, allow_blank=True)


class TransactionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Transaction
        fields = (
            "id",
            "type",
            "amount",
            "currency",
            "account",
            "from_account",
            "to_account",
            "category",
            "party",
            "title",
            "note",
            "occurred_on",
            "source_type",
            "source_id",
            "created_at",
        )


class ExpenseIncomeCreateSerializer(serializers.Serializer):
    type = serializers.ChoiceField(choices=["expense", "income"])
    amount = serializers.DecimalField(max_digits=18, decimal_places=2)
    account_id = serializers.IntegerField()
    category_id = serializers.IntegerField(required=False, allow_null=True)
    party_id = serializers.IntegerField(required=False, allow_null=True)
    title = serializers.CharField(max_length=200, required=False, allow_blank=True)
    note = serializers.CharField(required=False, allow_blank=True)
    occurred_on = serializers.DateField()


class TransferCreateSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=18, decimal_places=2)
    from_account_id = serializers.IntegerField()
    to_account_id = serializers.IntegerField()
    title = serializers.CharField(max_length=200, required=False, allow_blank=True)
    note = serializers.CharField(required=False, allow_blank=True)
    occurred_on = serializers.DateField()


class ExpenseIncomeUpdateSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=18, decimal_places=2, required=False)
    account_id = serializers.IntegerField(required=False)
    category_id = serializers.IntegerField(required=False, allow_null=True)
    title = serializers.CharField(max_length=200, required=False, allow_blank=True)
    note = serializers.CharField(required=False, allow_blank=True)
    occurred_on = serializers.DateField(required=False)
