from rest_framework import serializers

from apps.settings_app.models import UserSettings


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
            "remind_cheques",
            "notify_email",
            "cloud_backup_enabled",
            "insight_alerts",
        )
        read_only_fields = fields

    def get_pin_set(self, obj) -> bool:
        return bool(obj.pin_hash)


class SettingsUpdateSerializer(serializers.Serializer):
    theme = serializers.ChoiceField(choices=UserSettings.Theme.choices, required=False)
    lock_enabled = serializers.BooleanField(required=False)
    remind_daily_transactions = serializers.BooleanField(required=False)
    remind_notes = serializers.BooleanField(required=False)
    remind_installments = serializers.BooleanField(required=False)
    remind_cheques = serializers.BooleanField(required=False)
    notify_email = serializers.BooleanField(required=False)
    cloud_backup_enabled = serializers.BooleanField(required=False)
    insight_alerts = serializers.ChoiceField(choices=UserSettings.InsightAlerts.choices, required=False)


class PinSetSerializer(serializers.Serializer):
    pin = serializers.CharField(min_length=4, max_length=8)
    current_pin = serializers.CharField(required=False, allow_blank=True, max_length=8)


class PinRemoveSerializer(serializers.Serializer):
    current_pin = serializers.CharField(max_length=8)


class PinVerifySerializer(serializers.Serializer):
    pin = serializers.CharField(min_length=4, max_length=8)


class PinStateSerializer(serializers.Serializer):
    ok = serializers.BooleanField()
    pin_set = serializers.BooleanField(required=False)
    lock_enabled = serializers.BooleanField(required=False)


class PasswordConfirmSerializer(serializers.Serializer):
    password = serializers.CharField(max_length=256, trim_whitespace=False, style={"input_type": "password"})


class RestoreBackupSerializer(PasswordConfirmSerializer):
    backup = serializers.JSONField(help_text="The JSON file produced by GET /api/settings/backup/ (version 2)")
    replace = serializers.BooleanField(required=False, default=False, help_text="Required when the account already has data")


class CloudRestoreSerializer(PasswordConfirmSerializer):
    name = serializers.RegexField(r"^\d{8}T\d{6}Z\.json\.gz(\.enc)?$")


class RestoreResultSerializer(serializers.Serializer):
    restored = serializers.DictField(child=serializers.IntegerField())


class WipeResultSerializer(serializers.Serializer):
    deleted = serializers.DictField(child=serializers.IntegerField())


class CloudBackupSerializer(serializers.Serializer):
    name = serializers.CharField()
    size = serializers.IntegerField()
    created_at = serializers.CharField()
    encrypted = serializers.BooleanField()


class CloudBackupListSerializer(serializers.Serializer):
    storage = serializers.ChoiceField(choices=["local", "remote"])
    encrypted = serializers.BooleanField(help_text="New backups are encrypted (BACKUP_ENCRYPTION_KEY set)")
    results = CloudBackupSerializer(many=True)


# ---------------------------------------------------------------- biometric unlock (WebAuthn JSON, as the browser sends it)


class BiometricCredentialSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    created_at = serializers.DateTimeField()
    last_used_at = serializers.DateTimeField(allow_null=True)


class BiometricOptionsSerializer(serializers.Serializer):
    """`PublicKeyCredentialCreationOptions` / `…RequestOptions` with base64url strings (navigator.credentials)."""

    challenge = serializers.CharField()
    timeout = serializers.IntegerField()


class AttestationResponseSerializer(serializers.Serializer):
    clientDataJSON = serializers.CharField(max_length=4096)
    attestationObject = serializers.CharField(max_length=16384)
    transports = serializers.ListField(child=serializers.CharField(max_length=16), required=False, max_length=8)


class BiometricRegisterSerializer(serializers.Serializer):
    id = serializers.CharField(max_length=1400)
    type = serializers.ChoiceField(choices=["public-key"])
    response = AttestationResponseSerializer()
    name = serializers.CharField(max_length=80, required=False, allow_blank=True, help_text="e.g. “MacBook Touch ID”")


class AssertionResponseSerializer(serializers.Serializer):
    clientDataJSON = serializers.CharField(max_length=4096)
    authenticatorData = serializers.CharField(max_length=4096)
    signature = serializers.CharField(max_length=2048)
    userHandle = serializers.CharField(max_length=512, required=False, allow_blank=True, allow_null=True)


class BiometricUnlockSerializer(serializers.Serializer):
    id = serializers.CharField(max_length=1400)
    type = serializers.ChoiceField(choices=["public-key"])
    response = AssertionResponseSerializer()


class BiometricUnlockResultSerializer(serializers.Serializer):
    unlocked = serializers.BooleanField()


# ---------------------------------------------------------------- web push


class PushKeysSerializer(serializers.Serializer):
    p256dh = serializers.CharField(max_length=128)
    auth = serializers.CharField(max_length=64)


class PushSubscribeInputSerializer(serializers.Serializer):
    """The browser's PushSubscription.toJSON()."""

    endpoint = serializers.URLField(max_length=1024)
    keys = PushKeysSerializer()


class PushUnsubscribeInputSerializer(serializers.Serializer):
    endpoint = serializers.URLField(max_length=1024)


class PushDeviceSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    service = serializers.SerializerMethodField(help_text="Push service host (the endpoint itself is not echoed)")
    user_agent = serializers.CharField()
    created_at = serializers.DateTimeField()
    last_success_at = serializers.DateTimeField(allow_null=True)

    def get_service(self, obj) -> str:
        from urllib.parse import urlsplit

        return urlsplit(obj.endpoint).hostname or ""


class PushStateSerializer(serializers.Serializer):
    enabled = serializers.BooleanField(help_text="False: the server has no VAPID key; hide the switch")
    public_key = serializers.CharField(allow_null=True, help_text="applicationServerKey for pushManager.subscribe()")
    subscriptions = PushDeviceSerializer(many=True)


class PushTestResultSerializer(serializers.Serializer):
    sent = serializers.IntegerField()
    gone = serializers.IntegerField()
    failed = serializers.IntegerField()
