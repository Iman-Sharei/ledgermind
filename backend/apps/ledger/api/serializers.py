from decimal import Decimal

from rest_framework import serializers

from apps.ledger.models import AccountBook, AccountKind, Category, CategoryKind, Currency, Transaction, TransactionType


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
        read_only_fields = fields


class AccountCreateSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=AccountKind.choices)
    name = serializers.CharField(max_length=120)
    currency = serializers.ChoiceField(choices=Currency.choices)
    initial_balance = serializers.DecimalField(max_digits=18, decimal_places=2, required=False, default=0, min_value=0)
    card_number_last4 = serializers.RegexField(r"^\d{4}$", required=False, allow_blank=True)
    bank_label = serializers.CharField(max_length=80, required=False, allow_blank=True)
    color = serializers.CharField(max_length=16, required=False, allow_blank=True)
    icon = serializers.CharField(max_length=64, required=False, allow_blank=True)
    track_balance = serializers.BooleanField(required=False, default=True)


class AccountUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120, required=False)
    card_number_last4 = serializers.RegexField(r"^\d{4}$", required=False, allow_blank=True)
    bank_label = serializers.CharField(max_length=80, required=False, allow_blank=True)
    color = serializers.CharField(max_length=16, required=False, allow_blank=True)
    icon = serializers.CharField(max_length=64, required=False, allow_blank=True)
    track_balance = serializers.BooleanField(required=False)
    is_archived = serializers.BooleanField(required=False, help_text="false restores an archived account")


class AccountListQuerySerializer(serializers.Serializer):
    include_archived = serializers.BooleanField(required=False, default=False)


class CategorySerializer(serializers.ModelSerializer):
    children = serializers.SerializerMethodField()

    class Meta:
        model = Category
        fields = ("id", "kind", "name", "icon", "color", "parent", "sort_order", "children")

    def get_children(self, obj) -> list:
        if obj.parent_id:
            return []
        return CategorySerializer(obj.children.all(), many=True, context=self.context).data


class HomeQuerySerializer(serializers.Serializer):
    account_id = serializers.IntegerField(min_value=1, required=False, help_text="Recent list of this account only")


class CategoryListQuerySerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=CategoryKind.choices, required=False)


class CategoryCreateSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=CategoryKind.choices)
    name = serializers.CharField(max_length=120)
    parent_id = serializers.IntegerField(required=False, allow_null=True)
    icon = serializers.CharField(max_length=64, required=False, allow_blank=True)
    color = serializers.CharField(max_length=16, required=False, allow_blank=True)
    sort_order = serializers.IntegerField(required=False, min_value=0)


class CategoryUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120, required=False)
    icon = serializers.CharField(max_length=64, required=False, allow_blank=True)
    color = serializers.CharField(max_length=16, required=False, allow_blank=True)
    sort_order = serializers.IntegerField(required=False, min_value=0)


class TransactionSerializer(serializers.ModelSerializer):
    account_name = serializers.CharField(source="account.name", read_only=True, default=None)
    category_name = serializers.CharField(source="category.name", read_only=True, default=None)
    party_name = serializers.CharField(source="party.name", read_only=True, default=None)

    class Meta:
        model = Transaction
        fields = (
            "id",
            "type",
            "amount",
            "currency",
            "account",
            "account_name",
            "from_account",
            "to_account",
            "category",
            "category_name",
            "party",
            "party_name",
            "title",
            "note",
            "occurred_on",
            "source_type",
            "source_id",
            "to_amount",
            "fx_rate",
            "created_at",
        )
        read_only_fields = fields


class TransactionListQuerySerializer(serializers.Serializer):
    occurred_on = serializers.DateField(required=False)
    month = serializers.RegexField(r"^\d{4}-(0[1-9]|1[0-2])$", required=False, help_text="YYYY-MM")
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)
    account_id = serializers.IntegerField(required=False, min_value=1)
    type = serializers.ChoiceField(choices=TransactionType.choices, required=False)
    currency = serializers.ChoiceField(choices=Currency.choices, required=False)
    category_id = serializers.IntegerField(required=False, min_value=1)
    party_id = serializers.IntegerField(required=False, min_value=1)
    source_type = serializers.CharField(required=False, max_length=32)
    q = serializers.CharField(required=False, max_length=100, trim_whitespace=True)

    def validate(self, attrs):
        if attrs.get("date_from") and attrs.get("date_to") and attrs["date_from"] > attrs["date_to"]:
            raise serializers.ValidationError({"date_to": "date_to must be on or after date_from."})
        return attrs


class ExpenseIncomeCreateSerializer(serializers.Serializer):
    type = serializers.ChoiceField(choices=[TransactionType.EXPENSE, TransactionType.INCOME])
    amount = serializers.DecimalField(max_digits=18, decimal_places=2, min_value=Decimal("0.01"))
    account_id = serializers.IntegerField()
    category_id = serializers.IntegerField(required=False, allow_null=True)
    party_id = serializers.IntegerField(required=False, allow_null=True)
    title = serializers.CharField(max_length=200, required=False, allow_blank=True)
    note = serializers.CharField(required=False, allow_blank=True, max_length=4000)
    occurred_on = serializers.DateField()


class TransferCreateSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=18, decimal_places=2, min_value=Decimal("0.01"))
    from_account_id = serializers.IntegerField()
    to_account_id = serializers.IntegerField()
    title = serializers.CharField(max_length=200, required=False, allow_blank=True)
    note = serializers.CharField(required=False, allow_blank=True, max_length=4000)
    occurred_on = serializers.DateField()
    # Cross-currency only (omit both to use the stored rate): what arrived, or the rate used
    to_amount = serializers.DecimalField(max_digits=18, decimal_places=2, min_value=Decimal("0.01"), required=False)
    fx_rate = serializers.DecimalField(max_digits=24, decimal_places=10, min_value=Decimal("0.0000000001"), required=False)
    fee = serializers.DecimalField(
        max_digits=18, decimal_places=2, min_value=Decimal("0.01"), required=False, help_text="Recorded as an expense"
    )


class FxRateQuerySerializer(serializers.Serializer):
    base = serializers.ChoiceField(choices=Currency.choices)
    quote = serializers.ChoiceField(choices=Currency.choices)


class FxRateSerializer(serializers.Serializer):
    base = serializers.CharField()
    quote = serializers.CharField()
    rate = serializers.DecimalField(max_digits=24, decimal_places=10)
    as_of = serializers.DateField()
    source = serializers.CharField()


class ExpenseIncomeUpdateSerializer(serializers.Serializer):
    """Omit a field to keep it. `category_id`/`party_id`: null clears the link (partial update semantics)."""

    amount = serializers.DecimalField(max_digits=18, decimal_places=2, required=False, min_value=Decimal("0.01"))
    account_id = serializers.IntegerField(required=False)
    category_id = serializers.IntegerField(required=False, allow_null=True)
    party_id = serializers.IntegerField(required=False, allow_null=True)
    title = serializers.CharField(max_length=200, required=False, allow_blank=True)
    note = serializers.CharField(required=False, allow_blank=True, max_length=4000)
    occurred_on = serializers.DateField(required=False)


class HomeSummarySerializer(serializers.Serializer):
    balances_by_currency = serializers.DictField(child=serializers.CharField())
    primary_currency = serializers.CharField(allow_null=True, help_text="Currency of the hero total (never summed across currencies)")
    net_worth = serializers.DictField(
        allow_null=True, help_text="All balances converted to primary_currency with stored FX rates; null without rates"
    )
    accounts = AccountSerializer(many=True)
    recent_transactions = TransactionSerializer(many=True)


class SeedResultSerializer(serializers.Serializer):
    status = serializers.CharField()
    created = serializers.BooleanField()
