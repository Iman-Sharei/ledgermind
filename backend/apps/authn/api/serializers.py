from django.conf import settings
from rest_framework import serializers


class RegisterSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(min_length=8, write_only=True)
    display_name = serializers.CharField(required=False, allow_blank=True, max_length=120)


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)


class RefreshSerializer(serializers.Serializer):
    refresh = serializers.CharField(
        required=False, help_text="Legacy body mode. Omit it to use the HttpOnly lm_refresh cookie (send X-CSRF-Token)."
    )


class TokenPairSerializer(serializers.Serializer):
    access = serializers.CharField()
    refresh = serializers.CharField(required=False, help_text="Also set as the HttpOnly lm_refresh cookie; omitted when AUTH_REFRESH_IN_BODY is off.")
    user_id = serializers.IntegerField()


class RegisterOutputSerializer(TokenPairSerializer):
    verification_sent = serializers.BooleanField(help_text="False while e-mail delivery is off (the account stays usable).")


class MfaChallengeSerializer(serializers.Serializer):
    mfa_required = serializers.BooleanField()
    mfa_token = serializers.CharField(help_text="Short-lived; exchange it with a code at /api/auth/login/2fa/.")
    user_id = serializers.IntegerField()


class MfaLoginInputSerializer(serializers.Serializer):
    mfa_token = serializers.CharField(max_length=512)
    code = serializers.CharField(max_length=32, help_text="6-digit code from the authenticator app, or a recovery code.")


class MfaStatusSerializer(serializers.Serializer):
    enabled = serializers.BooleanField()
    confirmed_at = serializers.DateTimeField(allow_null=True)
    recovery_codes_left = serializers.IntegerField()


class MfaSetupOutputSerializer(serializers.Serializer):
    secret = serializers.CharField(help_text="Base32 secret for manual entry.")
    otpauth_uri = serializers.CharField(help_text="Render as a QR code for the authenticator app.")


class MfaCodeInputSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=32)


class MfaRecoveryCodesSerializer(serializers.Serializer):
    recovery_codes = serializers.ListField(child=serializers.CharField(), help_text="Shown once; each works one time.")


class MfaDisableInputSerializer(serializers.Serializer):
    password = serializers.CharField(write_only=True)
    code = serializers.CharField(max_length=32)


class EmailTokenInputSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=1024)


class EmailVerifiedOutputSerializer(serializers.Serializer):
    detail = serializers.CharField()
    email = serializers.EmailField()
    email_verified = serializers.BooleanField()


class EmailChangeInputSerializer(serializers.Serializer):
    new_email = serializers.EmailField()
    password = serializers.CharField(write_only=True)


class SentOutputSerializer(serializers.Serializer):
    detail = serializers.CharField()
    sent = serializers.BooleanField()


class PasswordChangeInputSerializer(serializers.Serializer):
    current_password = serializers.CharField(write_only=True)
    new_password = serializers.CharField(min_length=8, write_only=True)


class PasswordChangeOutputSerializer(serializers.Serializer):
    detail = serializers.CharField()
    sessions_revoked = serializers.IntegerField(help_text="Other devices that were signed out")


class PasswordResetRequestInputSerializer(serializers.Serializer):
    email = serializers.EmailField()
    locale = serializers.ChoiceField(choices=[(c, c) for c in settings.LEDGERMIND_LOCALES], required=False)


class PasswordResetConfirmInputSerializer(serializers.Serializer):
    uid = serializers.CharField(max_length=64)
    token = serializers.CharField(max_length=128)
    new_password = serializers.CharField(min_length=8, write_only=True)


class DetailOutputSerializer(serializers.Serializer):
    detail = serializers.CharField()


class SessionOutputSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    user_agent = serializers.CharField()
    created_at = serializers.DateTimeField()
    last_refreshed_at = serializers.DateTimeField()
    current = serializers.BooleanField()


class SessionsRevokedOutputSerializer(serializers.Serializer):
    revoked = serializers.IntegerField()
