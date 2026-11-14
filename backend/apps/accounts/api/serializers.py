from rest_framework import serializers

from apps.accounts.models import User


class MeSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = (
            "id",
            "email",
            "display_name",
            "locale",
            "display_currency",
            "is_plus",
            "created_at",
        )
        read_only_fields = ("id", "email", "is_plus", "created_at")


class MeUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("display_name", "locale", "display_currency")
