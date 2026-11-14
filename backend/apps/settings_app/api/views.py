from django.contrib.auth.hashers import check_password, make_password
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.settings_app.models import UserSettings
from apps.utils.exceptions import AppError


class SettingsSerializer(serializers.ModelSerializer):
    pin_set = serializers.SerializerMethodField()

    class Meta:
        model = UserSettings
        fields = (
            "theme",
            "lock_enabled",
            "pin_set",
            "remind_daily_transactions",
            "remind_notes",
            "remind_installments",
        )

    def get_pin_set(self, obj) -> bool:
        return bool(obj.pin_hash)


class PinSetSerializer(serializers.Serializer):
    pin = serializers.CharField(min_length=4, max_length=8)
    current_pin = serializers.CharField(required=False, allow_blank=True)


class PinVerifySerializer(serializers.Serializer):
    pin = serializers.CharField(min_length=4, max_length=8)


class SettingsView(APIView):
    @extend_schema(responses=SettingsSerializer)
    def get(self, request):
        obj, _ = UserSettings.objects.get_or_create(user=request.user)
        return Response(SettingsSerializer(obj).data)

    @extend_schema(request=SettingsSerializer, responses=SettingsSerializer)
    def patch(self, request):
        obj, _ = UserSettings.objects.get_or_create(user=request.user)
        allowed = (
            "theme",
            "lock_enabled",
            "remind_daily_transactions",
            "remind_notes",
            "remind_installments",
        )
        data = {k: v for k, v in request.data.items() if k in allowed}
        ser = SettingsSerializer(obj, data=data, partial=True)
        ser.is_valid(raise_exception=True)
        ser.save()
        return Response(SettingsSerializer(obj).data)


class PinSetView(APIView):
    @extend_schema(request=PinSetSerializer, responses={200: dict})
    def post(self, request):
        ser = PinSetSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        pin = ser.validated_data["pin"]
        if not pin.isdigit():
            raise AppError("PIN must be numeric.")
        obj, _ = UserSettings.objects.get_or_create(user=request.user)
        if obj.pin_hash:
            current = ser.validated_data.get("current_pin") or ""
            if not check_password(current, obj.pin_hash):
                raise AppError("Current PIN is incorrect.")
        obj.pin_hash = make_password(pin)
        obj.lock_enabled = True
        obj.save(update_fields=["pin_hash", "lock_enabled", "updated_at"])
        return Response({"ok": True, "pin_set": True, "lock_enabled": True})


class PinVerifyView(APIView):
    @extend_schema(request=PinVerifySerializer, responses={200: dict})
    def post(self, request):
        ser = PinVerifySerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        obj, _ = UserSettings.objects.get_or_create(user=request.user)
        if not obj.pin_hash:
            raise AppError("PIN is not set.")
        if not check_password(ser.validated_data["pin"], obj.pin_hash):
            raise AppError("Invalid PIN.")
        return Response({"ok": True})


class BackupExportView(APIView):
    """JSON dump of user ledger for offline backup."""

    @extend_schema(responses={200: dict})
    def get(self, request):
        from apps.ledger.models import AccountBook, Category, Transaction
        from apps.ledger.api.serializers import AccountSerializer, CategorySerializer, TransactionSerializer

        accounts = AccountBook.objects.filter(user=request.user)
        categories = Category.objects.filter(user=request.user)
        txns = Transaction.objects.filter(user=request.user).order_by("occurred_on", "id")
        return Response(
            {
                "version": 1,
                "user": request.user.email,
                "accounts": AccountSerializer(accounts, many=True).data,
                "categories": CategorySerializer(categories, many=True).data,
                "transactions": TransactionSerializer(txns, many=True).data,
            }
        )
