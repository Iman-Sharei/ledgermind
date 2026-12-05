"""
Data-safety use cases: restore a JSON backup (v2), wipe all financial data, delete the account.

All three are destructive, so they require the account password (`confirm_password`).
A restore runs in ONE transaction: a malformed file leaves the account exactly as it was.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from actlog import log_event
from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils.dateparse import parse_date, parse_datetime

from apps.utils import audit_constants, error_codes
from apps.utils.exceptions import AppError, ConflictError, ForbiddenError
from apps.utils.money import to_money

SUPPORTED_BACKUP_VERSIONS = {2}
# Scheduler-generated reminders are recreated (with their dedupe keys) by `generate_due_reminders`.
GENERATED_REMINDER_SOURCES = {"cheque", "installment", "note", "daily"}


def confirm_password(*, user, password: str | None) -> None:
    if not password or not user.check_password(password):
        raise ForbiddenError(detail="Password confirmation failed.", code=error_codes.PASSWORD_CONFIRMATION_FAILED)


def _owned_models():
    """User-owned data in a delete-safe order (rows before the PROTECTed rows they point at)."""
    from apps.agent_ui.models import AgentEpisode, AgentMemoryChunk, AgentSuggestion, SpendProfile
    from apps.assets.models import AssetTransaction, NonCashAsset
    from apps.budget.models import BudgetLimit
    from apps.dues.models import Cheque, DebtParty, InstallmentPlan, Note, Party, Reminder
    from apps.ledger.models import AccountBook, Category, Transaction

    return (
        AgentEpisode,
        AgentSuggestion,
        AgentMemoryChunk,
        SpendProfile,
        AssetTransaction,
        NonCashAsset,
        BudgetLimit,
        Reminder,
        Note,
        Cheque,
        InstallmentPlan,
        DebtParty,
        Transaction,
        Party,
        AccountBook,
        Category,
    )


def has_financial_data(*, user) -> bool:
    from apps.assets.models import NonCashAsset
    from apps.budget.models import BudgetLimit
    from apps.dues.models import Cheque, InstallmentPlan, Note, Party
    from apps.ledger.models import AccountBook, Transaction

    return any(
        model.objects.filter(user=user).exists()
        for model in (AccountBook, Transaction, Party, Cheque, InstallmentPlan, Note, NonCashAsset, BudgetLimit)
    )


def _wipe(*, user) -> dict[str, int]:
    counts: dict[str, int] = {}
    for model in _owned_models():
        deleted, _ = model.objects.filter(user=user).delete()
        if deleted:
            counts[model._meta.model_name] = deleted
    return counts


def _after_data_change(user_id: int) -> None:
    from apps.agent_ui.services.advisor import invalidate_strip
    from apps.agent_ui.services.profile_builder import invalidate_profile

    invalidate_strip(user_id)
    invalidate_profile(user_id=user_id)


@transaction.atomic
def wipe_user_data(*, user, password: str) -> dict:
    """Delete every financial record but keep the account, its settings and a fresh default taxonomy."""
    from apps.ledger.services.categories import seed_default_categories

    confirm_password(user=user, password=password)
    counts = _wipe(user=user)
    seed_default_categories(user=user)
    transaction.on_commit(lambda: _after_data_change(user.id))
    log_event(audit_constants.SETTINGS_DATA_WIPED, user=user, metadata={"rows": sum(counts.values())})
    return {"deleted": counts}


@transaction.atomic
def delete_account(*, user, password: str) -> None:
    """Erase the user and all their data (audit rows survive anonymised: actlog user → NULL)."""
    from apps.settings_app.services.cloud_backup import delete_cloud_backups

    confirm_password(user=user, password=password)
    user_id = user.id
    log_event(audit_constants.ACCOUNTS_DELETED, user=user, metadata={"user_id": user_id})
    _wipe(user=user)  # explicit order: avoids PROTECT errors inside the user cascade
    user.delete()
    transaction.on_commit(lambda: delete_cloud_backups(user_id=user_id))


# ---------------------------------------------------------------- restore


def _text(value, max_len: int | None = None) -> str:
    text = "" if value is None else str(value)
    return text[:max_len] if max_len else text


def _date(value):
    parsed = parse_date(str(value)) if value not in (None, "") else None
    if parsed is None:
        raise ValueError(f"bad date {value!r}")
    return parsed


def _opt_date(value):
    return None if value in (None, "") else _date(value)


def _datetime(value):
    parsed = parse_datetime(str(value)) if value else None
    if parsed is None:
        raise ValueError(f"bad datetime {value!r}")
    return parsed


def _choice(value, allowed):
    if value not in allowed:
        raise ValueError(f"unexpected value {value!r}")
    return value


def _opt_money(value):
    return None if value in (None, "") else to_money(value)


def _restore_profile(*, user, data: dict) -> None:
    from apps.ledger.models import Currency
    from apps.settings_app.services.preferences import PREFERENCE_FIELDS, get_settings

    profile = data.get("user") or {}
    changed = []
    if isinstance(profile.get("display_name"), str):
        user.display_name = profile["display_name"][:120]
        changed.append("display_name")
    if profile.get("locale") in settings.LEDGERMIND_LOCALES:
        user.locale = profile["locale"]
        changed.append("locale")
    if profile.get("display_currency") in Currency.values:
        user.display_currency = profile["display_currency"]
        changed.append("display_currency")
    if changed:  # the e-mail address (login) is never taken from a file
        user.save(update_fields=changed)

    prefs = get_settings(user=user)
    saved = data.get("settings") or {}
    fields = []
    for key in PREFERENCE_FIELDS:
        if key not in saved:
            continue
        value = saved[key]
        if key == "theme" and value not in type(prefs).Theme.values:
            continue
        if key == "lock_enabled":
            value = bool(value) and bool(prefs.pin_hash)  # the PIN itself is never in a backup
        setattr(prefs, key, value if key == "theme" else bool(value))
        fields.append(key)
    if fields:
        prefs.save(update_fields=[*fields, "updated_at"])


def _import(*, user, data: dict) -> dict[str, int]:
    from apps.assets.models import AssetTransaction, NonCashAsset
    from apps.budget.models import BudgetLimit
    from apps.dues.models import Cheque, InstallmentPlan, Note, Party, Reminder
    from apps.ledger.models import AccountBook, AccountKind, Category, CategoryKind, Currency, Transaction, TransactionType

    ids: dict[str, dict] = {k: {} for k in ("category", "account", "party", "txn", "cheque", "plan", "asset", "asset_txn")}
    counts: dict[str, int] = {}
    _restore_profile(user=user, data=data)

    # Taxonomy: parents first (depth is at most 2), so children can point at their new parent id.
    for row in sorted(data.get("categories") or [], key=lambda r: (r.get("parent_id") is not None, r["id"])):
        parent = ids["category"].get(row.get("parent_id")) if row.get("parent_id") else None
        if row.get("parent_id") and parent is None:
            raise ValueError("category parent missing")
        obj = Category.objects.create(
            user=user,
            kind=_choice(row["kind"], CategoryKind.values),
            name=_text(row["name"], 120),
            icon=_text(row.get("icon"), 64),
            color=_text(row.get("color"), 16),
            parent_id=parent,
            sort_order=int(row.get("sort_order") or 0),
        )
        ids["category"][row["id"]] = obj.id

    for row in data.get("accounts") or []:
        obj = AccountBook.objects.create(
            user=user,
            kind=_choice(row.get("kind") or AccountKind.OTHER, AccountKind.values),
            name=_text(row["name"], 120),
            currency=_choice(row["currency"], Currency.values),
            balance=to_money(row["balance"]),
            card_number_last4=_text(row.get("card_number_last4"), 4),
            bank_label=_text(row.get("bank_label"), 80),
            color=_text(row.get("color"), 16),
            icon=_text(row.get("icon"), 64),
            track_balance=bool(row.get("track_balance", True)),
            is_archived=bool(row.get("is_archived", False)),
        )
        ids["account"][row["id"]] = obj.id

    for row in data.get("parties") or []:
        obj = Party.objects.create(
            user=user,
            name=_text(row["name"], 120),
            icon=_text(row.get("icon"), 64),
            note=_text(row.get("note")),
            currency=_choice(row.get("currency") or Currency.AMD, Currency.values),
            balance=to_money(row.get("balance") or "0"),
        )
        ids["party"][row["id"]] = obj.id

    txn_rows = data.get("transactions") or []
    txns = []
    for row in txn_rows:
        kind = _choice(row["type"], TransactionType.values)
        account = ids["account"].get(row.get("account"))
        src, dst = ids["account"].get(row.get("from_account")), ids["account"].get(row.get("to_account"))
        if (kind == TransactionType.TRANSFER and not (src and dst)) or (kind != TransactionType.TRANSFER and not account):
            raise ValueError(f"transaction {row.get('id')} points at a missing account")
        txns.append(
            Transaction(
                user=user,
                type=kind,
                amount=to_money(row["amount"]),
                currency=_choice(row["currency"], Currency.values),
                account_id=account,
                from_account_id=src,
                to_account_id=dst,
                category_id=ids["category"].get(row.get("category")),
                party_id=ids["party"].get(row.get("party")),
                title=_text(row.get("title"), 200),
                note=_text(row.get("note")),
                occurred_on=_date(row["occurred_on"]),
                source_type=_text(row.get("source_type"), 32),
                to_amount=_opt_money(row.get("to_amount")),
                fx_rate=Decimal(str(row["fx_rate"])) if row.get("fx_rate") not in (None, "") else None,
            )
        )
    for row, obj in zip(txn_rows, Transaction.objects.bulk_create(txns, batch_size=500), strict=True):
        ids["txn"][row["id"]] = obj.id

    for row in data.get("cheques") or []:
        obj = Cheque.objects.create(
            user=user,
            amount=to_money(row["amount"]),
            currency=_choice(row.get("currency") or Currency.AMD, Currency.values),
            due_date=_date(row["due_date"]),
            party=_text(row.get("party"), 120),
            counterparty_id=ids["party"].get(row.get("counterparty")),
            bank_label=_text(row.get("bank_label"), 80),
            cheque_number=_text(row.get("cheque_number"), 64),
            direction=_choice(row["direction"], Cheque.Direction.values),
            status=_choice(row.get("status") or Cheque.Status.IN_PROGRESS, Cheque.Status.values),
            note=_text(row.get("note")),
            linked_transaction_id=ids["txn"].get(row.get("linked_transaction")),
        )
        ids["cheque"][row["id"]] = obj.id

    for row in data.get("installments") or []:
        obj = InstallmentPlan.objects.create(
            user=user,
            title=_text(row["title"], 200),
            installment_amount=to_money(row["installment_amount"]),
            currency=_choice(row.get("currency") or Currency.AMD, Currency.values),
            direction=_choice(row.get("direction") or InstallmentPlan.Direction.PAYABLE, InstallmentPlan.Direction.values),
            count=int(row["count"]),
            paid_count=int(row.get("paid_count") or 0),
            interval=_choice(row.get("interval") or InstallmentPlan.Interval.MONTHLY, InstallmentPlan.Interval.values),
            start_date=_date(row["start_date"]),
            party_id=ids["party"].get(row.get("party")),
            bank_label=_text(row.get("bank_label"), 80),
            note=_text(row.get("note")),
            reminder_enabled=bool(row.get("reminder_enabled", False)),
        )
        ids["plan"][row["id"]] = obj.id

    for row in data.get("notes") or []:
        Note.objects.create(
            user=user,
            title=_text(row["title"], 200),
            body=_text(row.get("body")),
            occurred_on=_date(row["occurred_on"]),
            reminder_on=_opt_date(row.get("reminder_on")),
        )

    for row in data.get("reminders") or []:
        if (row.get("source_type") or "") in GENERATED_REMINDER_SOURCES:
            continue
        Reminder.objects.create(
            user=user,
            title=_text(row["title"], 200),
            due_at=_datetime(row["due_at"]),
            is_done=bool(row.get("is_done", False)),
            note=_text(row.get("note")),
            source_type=_text(row.get("source_type"), 32),
        )

    for row in data.get("assets") or []:
        obj = NonCashAsset.objects.create(
            user=user,
            name=_text(row["name"], 120),
            asset_type=_text(row.get("asset_type"), 64),
            currency=_choice(row.get("currency") or Currency.AMD, Currency.values),
            current_value=to_money(row.get("current_value") or "0"),
            note=_text(row.get("note")),
        )
        ids["asset"][row["id"]] = obj.id

    for row in data.get("asset_transactions") or []:
        obj = AssetTransaction.objects.create(
            user=user,
            asset_id=ids["asset"][row["asset"]],
            mode=_choice(row["mode"], AssetTransaction.Mode.values),
            amount=to_money(row["amount"]),
            occurred_on=_date(row["occurred_on"]),
            note=_text(row.get("note")),
            linked_transaction_id=ids["txn"].get(row.get("linked_transaction")),
        )
        ids["asset_txn"][row["id"]] = obj.id

    for row in data.get("budgets") or []:
        BudgetLimit.objects.create(
            user=user,
            category_id=ids["category"][row["category_id"]],
            account_id=ids["account"].get(row.get("account_id")),
            year=int(row["year"]),
            month=int(row["month"]),
            limit_amount=to_money(row["limit_amount"]),
            currency=_choice(row.get("currency") or Currency.AMD, Currency.values),
        )

    # Cash rows point back at their documents; re-aim those pointers at the new ids.
    targets = {
        "cheque": ids["cheque"],
        "installment": ids["plan"],
        "asset_txn": ids["asset_txn"],
        "party_pay": ids["party"],
        "party_receive": ids["party"],
        "transfer_fee": ids["txn"],
    }
    fixes = []
    for row in txn_rows:
        source_type, source_id = row.get("source_type") or "", row.get("source_id")
        if source_id is None:
            continue
        new_source = targets.get(source_type, {}).get(source_id)
        fixes.append(
            Transaction(id=ids["txn"][row["id"]], source_id=new_source, source_type=source_type if new_source else "")
        )
    Transaction.objects.bulk_update(fixes, ["source_id", "source_type"], batch_size=500)

    for key, mapping in ids.items():
        if mapping:
            counts[key] = len(mapping)
    return counts


def _after_restore(user_id: int) -> None:
    from apps.agent_ui.tasks import reindex_agent_memory

    _after_data_change(user_id)
    reindex_agent_memory.delay(user_id)


@transaction.atomic
def restore_backup(*, user, data, password: str, replace: bool = False) -> dict:
    """Load a v2 backup into this account. Non-empty accounts need `replace=True` (all data is replaced)."""
    confirm_password(user=user, password=password)
    if not isinstance(data, dict) or data.get("version") not in SUPPORTED_BACKUP_VERSIONS:
        raise AppError("Unsupported or invalid backup file.", code=error_codes.BACKUP_INVALID)
    if not replace and has_financial_data(user=user):
        raise ConflictError(
            detail="This account already has data; restoring replaces all of it.", code=error_codes.BACKUP_TARGET_NOT_EMPTY
        )
    _wipe(user=user)  # also drops the seeded taxonomy: the backup brings the user's own
    try:
        counts = _import(user=user, data=data)
    except (KeyError, TypeError, ValueError, AttributeError, InvalidOperation, IntegrityError) as exc:
        raise AppError("The backup file is malformed.", code=error_codes.BACKUP_INVALID) from exc
    transaction.on_commit(lambda: _after_restore(user.id))
    log_event(
        audit_constants.SETTINGS_BACKUP_RESTORED, user=user, metadata={"rows": sum(counts.values()), "replace": replace}
    )
    return {"restored": counts}
