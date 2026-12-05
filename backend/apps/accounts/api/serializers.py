from django.conf import settings
from rest_framework import serializers

from apps.accounts.models import User
from apps.ledger.models import Currency


class MeSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = (
            "id",
            "email",
            "email_verified",
            "display_name",
            "locale",
            "display_currency",
            "timezone",
            "is_plus",
            "created_at",
        )
        read_only_fields = ("id", "email", "email_verified", "is_plus", "created_at")

    email_verified = serializers.BooleanField(read_only=True)


class MeUpdateSerializer(serializers.Serializer):
    display_name = serializers.CharField(max_length=120, required=False, allow_blank=True)
    locale = serializers.ChoiceField(choices=[(c, c) for c in settings.LEDGERMIND_LOCALES], required=False)
    display_currency = serializers.ChoiceField(choices=Currency.choices, required=False)
    timezone = serializers.CharField(max_length=64, required=False, allow_blank=True, help_text="IANA zone, e.g. Asia/Yerevan; empty = server default")

    def validate_timezone(self, value):
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        if value:
            try:
                ZoneInfo(value)
            except (ZoneInfoNotFoundError, ValueError) as exc:
                raise serializers.ValidationError("Unknown time zone.") from exc
        return value
