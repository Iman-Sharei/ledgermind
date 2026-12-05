from django.conf import settings
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.settings_app.api.serializers import (
    BiometricCredentialSerializer,
    BiometricOptionsSerializer,
    BiometricRegisterSerializer,
    BiometricUnlockResultSerializer,
    BiometricUnlockSerializer,
    CloudBackupListSerializer,
    CloudBackupSerializer,
    CloudRestoreSerializer,
    PasswordConfirmSerializer,
    PinRemoveSerializer,
    PinSetSerializer,
    PinStateSerializer,
    PinVerifySerializer,
    RestoreBackupSerializer,
    RestoreResultSerializer,
    SettingsSerializer,
    SettingsUpdateSerializer,
    WipeResultSerializer,
)
from apps.settings_app.services import cloud_backup, data, personal_export, preferences, webauthn
from apps.utils import error_codes
from apps.utils.api.schema import errors
from apps.utils.api.throttling import HeavyThrottleMixin

_CONFIRM_ERRORS = errors(400, 401, 403, 429, s403=error_codes.PASSWORD_CONFIRMATION_FAILED)


class SettingsView(APIView):
    @extend_schema(summary="Get app settings", responses={200: SettingsSerializer, **errors(401)})
    def get(self, request):
        return Response(SettingsSerializer(preferences.get_settings(user=request.user)).data)

    @extend_schema(
        summary="Update theme / lock / reminder / delivery / cloud-backup preferences",
        request=SettingsUpdateSerializer,
        responses={200: SettingsSerializer, **errors(400, 401, s400=error_codes.PIN_REQUIRED_FOR_LOCK)},
    )
    def patch(self, request):
        ser = SettingsUpdateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        obj = preferences.update_settings(user=request.user, **ser.validated_data)
        return Response(SettingsSerializer(obj).data)


class _PinView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "pin"


class _PasswordConfirmedView(APIView):
    """Destructive operations: password required, throttled like login."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"


class PinSetView(_PinView):
    @extend_schema(
        summary="Set or change the app-lock PIN",
        request=PinSetSerializer,
        responses={200: PinStateSerializer, **errors(400, 401, 403, 429, s403=error_codes.PIN_INVALID, s429=error_codes.PIN_LOCKED)},
    )
    def post(self, request):
        ser = PinSetSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        preferences.set_pin(
            user=request.user,
            pin=ser.validated_data["pin"],
            current_pin=ser.validated_data.get("current_pin") or "",
        )
        return Response({"ok": True, "pin_set": True, "lock_enabled": True})

    @extend_schema(
        summary="Remove the PIN and disable the app lock",
        request=PinRemoveSerializer,
        responses={200: PinStateSerializer, **errors(400, 401, 403, 429, s403=error_codes.PIN_INVALID, s429=error_codes.PIN_LOCKED)},
    )
    def delete(self, request):
        ser = PinRemoveSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        preferences.remove_pin(user=request.user, current_pin=ser.validated_data["current_pin"])
        return Response({"ok": True, "pin_set": False, "lock_enabled": False})


class PinVerifyView(_PinView):
    @extend_schema(
        summary="Verify the app-lock PIN (locks out after repeated failures)",
        request=PinVerifySerializer,
        responses={200: PinStateSerializer, **errors(400, 401, 403, 429, s403=error_codes.PIN_INVALID, s429=error_codes.PIN_LOCKED)},
    )
    def post(self, request):
        ser = PinVerifySerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        preferences.verify_pin(user=request.user, pin=ser.validated_data["pin"])
        return Response({"ok": True})


class BackupExportView(HeavyThrottleMixin, APIView):
    """JSON dump of all user data for offline backup."""

    @extend_schema(summary="Export a full JSON backup", responses={200: dict, **errors(401, 429)})
    def get(self, request):
        return Response(preferences.build_backup(user=request.user))


class PersonalDataExportView(_PasswordConfirmedView):
    """Everything held about me (right of access / portability); password asked again, throttled like sign-in."""

    @extend_schema(
        summary="Download all my personal data (profile, security, finance data, assistant data, my audit log)",
        request=PasswordConfirmSerializer,
        responses={200: OpenApiTypes.OBJECT, **_CONFIRM_ERRORS},
    )
    def post(self, request):
        ser = PasswordConfirmSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        payload = personal_export.export_personal_data(user=request.user, password=ser.validated_data["password"])
        response = Response(payload)
        response["Content-Disposition"] = f'attachment; filename="ledgermind-personal-data-{timezone.localdate():%Y%m%d}.json"'
        response["Cache-Control"] = "no-store"
        return response


class BackupRestoreView(_PasswordConfirmedView):
    @extend_schema(
        summary="Restore a JSON backup file (all-or-nothing; replaces existing data only with replace=true)",
        request=RestoreBackupSerializer,
        responses={
            200: RestoreResultSerializer,
            **_CONFIRM_ERRORS,
            **errors(409, s409=error_codes.BACKUP_TARGET_NOT_EMPTY),
        },
    )
    def post(self, request):
        ser = RestoreBackupSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        v = ser.validated_data
        return Response(data.restore_backup(user=request.user, data=v["backup"], password=v["password"], replace=v["replace"]))


class CloudBackupListView(HeavyThrottleMixin, APIView):
    @extend_schema(
        summary="List stored cloud backups",
        responses={200: CloudBackupListSerializer, **errors(401, 503, s503=error_codes.BACKUP_STORAGE_UNAVAILABLE)},
    )
    def get(self, request):
        return Response(
            {
                "storage": "local" if cloud_backup.is_local_storage() else "remote",
                "encrypted": bool(settings.BACKUP_ENCRYPTION_KEY),
                "results": cloud_backup.list_cloud_backups(user_id=request.user.id),
            }
        )

    @extend_schema(
        summary="Back up now to the configured backup storage",
        request=None,
        responses={
            201: CloudBackupSerializer,
            **errors(400, 401, 429, 503, s400=error_codes.BACKUP_ENCRYPTION_REQUIRED, s503=error_codes.BACKUP_STORAGE_UNAVAILABLE),
        },
    )
    def post(self, request):
        return Response(cloud_backup.create_cloud_backup(user=request.user), status=status.HTTP_201_CREATED)


class CloudBackupRestoreView(_PasswordConfirmedView):
    @extend_schema(
        summary="Restore a stored cloud backup (replaces all current data)",
        request=CloudRestoreSerializer,
        responses={200: RestoreResultSerializer, **_CONFIRM_ERRORS, **errors(404, s404=error_codes.BACKUP_NOT_FOUND)},
    )
    def post(self, request):
        ser = CloudRestoreSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        return Response(cloud_backup.restore_cloud_backup(user=request.user, **ser.validated_data))


class WipeDataView(_PasswordConfirmedView):
    @extend_schema(
        summary="Delete all financial data (account and settings stay; default categories are re-seeded)",
        request=PasswordConfirmSerializer,
        responses={200: WipeResultSerializer, **_CONFIRM_ERRORS},
    )
    def post(self, request):
        ser = PasswordConfirmSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        return Response(data.wipe_user_data(user=request.user, password=ser.validated_data["password"]))


# ---------------------------------------------------------------- biometric unlock (WebAuthn)

_BIOMETRIC_FAILED = errors(400, 401, 403, 429, s403=error_codes.BIOMETRIC_VERIFICATION_FAILED)


class BiometricListView(APIView):
    @extend_schema(summary="List my biometric unlock devices", responses={200: BiometricCredentialSerializer(many=True), **errors(401)})
    def get(self, request):
        return Response(BiometricCredentialSerializer(webauthn.list_credentials(user=request.user), many=True).data)


class BiometricRegisterOptionsView(APIView):
    @extend_schema(
        summary="Start adding a biometric unlock (WebAuthn creation options; a PIN must exist)",
        request=None,
        responses={200: BiometricOptionsSerializer, **errors(400, 401, s400=error_codes.PIN_NOT_SET)},
    )
    def post(self, request):
        return Response(webauthn.registration_options(user=request.user))


class BiometricRegisterView(APIView):
    @extend_schema(
        summary="Finish adding a biometric unlock (verifies the new credential)",
        request=BiometricRegisterSerializer,
        responses={
            201: BiometricCredentialSerializer,
            **_BIOMETRIC_FAILED,
            **errors(409, s409=error_codes.BIOMETRIC_ALREADY_REGISTERED),
        },
    )
    def post(self, request):
        ser = BiometricRegisterSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        obj = webauthn.register_credential(user=request.user, credential=ser.validated_data, name=ser.validated_data.get("name", ""))
        return Response(BiometricCredentialSerializer(obj).data, status=status.HTTP_201_CREATED)


class BiometricUnlockOptionsView(_PinView):
    @extend_schema(
        summary="Start a biometric unlock (WebAuthn request options)",
        request=None,
        responses={200: BiometricOptionsSerializer, **errors(400, 401, 429, s400=error_codes.BIOMETRIC_NOT_SET)},
    )
    def post(self, request):
        return Response(webauthn.unlock_options(user=request.user))


class BiometricUnlockView(_PinView):
    @extend_schema(
        summary="Open the app lock with a biometric assertion (instead of the PIN)",
        request=BiometricUnlockSerializer,
        responses={200: BiometricUnlockResultSerializer, **_BIOMETRIC_FAILED},
    )
    def post(self, request):
        ser = BiometricUnlockSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        webauthn.verify_unlock(user=request.user, credential=ser.validated_data)
        return Response({"unlocked": True})


class BiometricDetailView(APIView):
    @extend_schema(
        summary="Remove a biometric unlock device",
        request=None,
        responses={204: None, **errors(401, 404, s404=error_codes.BIOMETRIC_NOT_FOUND)},
    )
    def delete(self, request, credential_id: int):
        webauthn.remove_credential(user=request.user, credential_pk=credential_id)
        return Response(status=status.HTTP_204_NO_CONTENT)
