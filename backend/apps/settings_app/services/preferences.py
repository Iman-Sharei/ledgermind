"""App settings, PIN lock and backup use cases (Poolaki «تنظیمات»)."""

from __future__ import annotations

from actlog import log_event
from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core.cache import cache
from django.db import transaction

from apps.settings_app.models import UserSettings
from apps.utils import audit_constants, error_codes
from apps.utils.exceptions import AppError, ForbiddenError, RateLimitError

PREFERENCE_FIELDS = (
    "theme",
    "lock_enabled",
    "remind_daily_transactions",
    "remind_notes",
    "remind_installments",
    "remind_cheques",
    "notify_email",
    "cloud_backup_enabled",
    "insight_alerts",
)


def get_settings(*, user) -> UserSettings:
    obj, _ = UserSettings.objects.get_or_create(user=user)
    return obj


@transaction.atomic
def update_settings(*, user, **fields) -> UserSettings:
    obj, _ = UserSettings.objects.select_for_update().get_or_create(user=user)
    if fields.get("lock_enabled") and not obj.pin_hash:
        raise AppError("Set a PIN before enabling the app lock.", code=error_codes.PIN_REQUIRED_FOR_LOCK)
    changed = []
    for key in PREFERENCE_FIELDS:
        if key in fields and fields[key] is not None and getattr(obj, key) != fields[key]:
            setattr(obj, key, fields[key])
            changed.append(key)
    if changed:
        obj.save(update_fields=[*changed, "updated_at"])
        log_event(audit_constants.SETTINGS_UPDATED, user=user, metadata={"fields": changed})
    return obj


# ---------------------------------------------------------------- PIN


def _fail_key(user_id: int) -> str:
    return f"settings:pin_fail:{user_id}"


def _assert_not_locked(user_id: int) -> None:
    if int(cache.get(_fail_key(user_id)) or 0) >= settings.PIN_MAX_FAILED_ATTEMPTS:
        raise RateLimitError(detail="Too many wrong PIN attempts. Try again later.", code=error_codes.PIN_LOCKED)


def _register_failure(user) -> None:
    key = _fail_key(user.id)
    if cache.add(key, 1, timeout=settings.PIN_LOCKOUT_SECONDS):
        attempts = 1
    else:
        try:
            attempts = cache.incr(key)
        except ValueError:  # expired between add and incr
            cache.set(key, 1, timeout=settings.PIN_LOCKOUT_SECONDS)
            attempts = 1
    log_event(audit_constants.SETTINGS_PIN_VERIFY_FAILED, user=user, metadata={"attempts": attempts})


def _check_pin(*, user, obj: UserSettings, pin: str) -> None:
    _assert_not_locked(user.id)
    if not check_password(pin or "", obj.pin_hash):
        _register_failure(user)
        raise ForbiddenError(detail="Invalid PIN.", code=error_codes.PIN_INVALID)
    cache.delete(_fail_key(user.id))


def _validate_new_pin(pin: str) -> None:
    if not pin.isdigit():
        raise AppError("PIN must be numeric.", code=error_codes.PIN_NOT_NUMERIC)


@transaction.atomic
def set_pin(*, user, pin: str, current_pin: str = "") -> UserSettings:
    _validate_new_pin(pin)
    obj, _ = UserSettings.objects.select_for_update().get_or_create(user=user)
    if obj.pin_hash:
        _check_pin(user=user, obj=obj, pin=current_pin)
    obj.pin_hash = make_password(pin)
    obj.lock_enabled = True
    obj.save(update_fields=["pin_hash", "lock_enabled", "updated_at"])
    log_event(audit_constants.SETTINGS_PIN_SET, user=user, metadata={})
    return obj


@transaction.atomic
def remove_pin(*, user, current_pin: str) -> UserSettings:
    obj, _ = UserSettings.objects.select_for_update().get_or_create(user=user)
    if not obj.pin_hash:
        raise AppError("PIN is not set.", code=error_codes.PIN_NOT_SET)
    _check_pin(user=user, obj=obj, pin=current_pin)
    obj.pin_hash = ""
    obj.lock_enabled = False
    obj.save(update_fields=["pin_hash", "lock_enabled", "updated_at"])
    log_event(audit_constants.SETTINGS_PIN_REMOVED, user=user, metadata={})
    return obj


def verify_pin(*, user, pin: str) -> None:
    obj = get_settings(user=user)
    if not obj.pin_hash:
        raise AppError("PIN is not set.", code=error_codes.PIN_NOT_SET)
    _check_pin(user=user, obj=obj, pin=pin)


# ---------------------------------------------------------------- backup


def build_backup(*, user) -> dict:
    """Full JSON snapshot of the user's data (ledger, dues, assets, budgets, settings)."""
    payload = snapshot(user=user)
    log_event(
        audit_constants.SETTINGS_BACKUP_EXPORTED,
        user=user,
        metadata={"transactions": len(payload["transactions"]), "accounts": len(payload["accounts"])},
    )
    return payload


def snapshot(*, user) -> dict:
    """The restorable data (backup format v2), without auditing — callers log their own use case."""
    from apps.assets.api.serializers import AssetSerializer, AssetTxnSerializer
    from apps.assets.models import AssetTransaction, NonCashAsset
    from apps.budget.models import BudgetLimit
    from apps.dues.api.serializers import (
        ChequeSerializer,
        InstallmentSerializer,
        NoteSerializer,
        PartySerializer,
        ReminderSerializer,
    )
    from apps.dues.models import Cheque, InstallmentPlan, Note, Party, Reminder
    from apps.ledger.api.serializers import AccountSerializer, TransactionSerializer
    from apps.ledger.models import AccountBook, Category, Transaction

    prefs = get_settings(user=user)
    payload = {
        "version": 2,
        "user": {
            "email": user.email,
            "display_name": user.display_name,
            "locale": user.locale,
            "display_currency": user.display_currency,
        },
        "settings": {key: getattr(prefs, key) for key in PREFERENCE_FIELDS},
        "accounts": AccountSerializer(AccountBook.objects.filter(user=user).order_by("id"), many=True).data,
        "categories": list(
            Category.objects.filter(user=user)
            .order_by("id")
            .values("id", "kind", "name", "icon", "color", "parent_id", "sort_order")
        ),
        "transactions": TransactionSerializer(
            Transaction.objects.filter(user=user)
            .select_related("account", "category", "party")
            .order_by("occurred_on", "id"),
            many=True,
        ).data,
        "parties": PartySerializer(Party.objects.filter(user=user).order_by("id"), many=True).data,
        "cheques": ChequeSerializer(Cheque.objects.filter(user=user).order_by("id"), many=True).data,
        "installments": InstallmentSerializer(InstallmentPlan.objects.filter(user=user).order_by("id"), many=True).data,
        "notes": NoteSerializer(Note.objects.filter(user=user).order_by("id"), many=True).data,
        "reminders": ReminderSerializer(Reminder.objects.filter(user=user).order_by("id"), many=True).data,
        "assets": AssetSerializer(NonCashAsset.objects.filter(user=user).order_by("id"), many=True).data,
        "asset_transactions": AssetTxnSerializer(AssetTransaction.objects.filter(user=user).order_by("id"), many=True).data,
        "budgets": [
            {**row, "limit_amount": str(row["limit_amount"])}
            for row in BudgetLimit.objects.filter(user=user)
            .order_by("id")
            .values("id", "category_id", "account_id", "year", "month", "limit_amount", "currency")
        ],
    }
    return payload
