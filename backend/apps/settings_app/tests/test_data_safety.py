"""Backup restore round-trip, wipe, account deletion and the cloud-backup pipeline."""

from datetime import timedelta
from decimal import Decimal

import pytest
from actlog.models import ActLog
from cryptography.fernet import Fernet
from django.utils import timezone

from apps.assets.services.assets import create_asset, post_asset_txn
from apps.budget.services.budget import upsert_budget
from apps.dues.models import Cheque, InstallmentPlan, Party, Reminder
from apps.dues.services import cash_link
from apps.dues.services.cheques import create_cheque
from apps.dues.services.installments import create_installment
from apps.dues.services.notes import create_note
from apps.dues.services.parties import create_party
from apps.dues.services.reminders import create_reminder
from apps.ledger.models import AccountBook, Category, FxRate, Transaction
from apps.ledger.services import transactions as txn_services
from apps.settings_app.models import UserSettings
from apps.settings_app.services import cloud_backup
from apps.settings_app.tasks import cloud_backup_all
from apps.utils import audit_constants, error_codes

PASSWORD = "Str0ng-Ledger-Pass!"
TODAY = timezone.localdate()


def _rich_data(user, make_account, category):
    main = make_account(user, name="Main", balance="100000")
    spare = make_account(user, name="Spare", balance="0")
    euro = make_account(user, name="Euro", currency="EUR", balance="500")
    pets = Category.objects.create(user=user, kind="expense", name="Pets", parent=category("Food & Dining"))
    txn_services.create_expense_income(user=user, txn_type="expense", amount=Decimal("1200"), account_id=main.id, occurred_on=TODAY, category_id=pets.id, title="Vet")
    txn_services.create_transfer(user=user, amount=Decimal("5000"), from_account_id=main.id, to_account_id=spare.id, occurred_on=TODAY)
    txn_services.create_transfer(
        user=user, amount=Decimal("10"), from_account_id=euro.id, to_account_id=main.id, occurred_on=TODAY, fx_rate=Decimal("420"), fee=Decimal("1")
    )
    party = create_party(user=user, name="Aram")
    txn_services.create_party_transfer(user=user, amount=Decimal("700"), account_id=main.id, party_id=party.id, direction="pay", occurred_on=TODAY)
    cheque = create_cheque(user=user, amount=Decimal("2500"), currency="AMD", due_date=TODAY, direction="receivable", party_name="Ani")
    cash_link.link_cheque_to_cash(user=user, cheque_id=cheque.id, account_id=main.id)
    plan = create_installment(user=user, title="Phone", installment_amount=Decimal("3000"), count=4, start_date=TODAY)
    cash_link.pay_installment_with_cash(user=user, plan_id=plan.id, account_id=main.id)
    asset = create_asset(user=user, name="Gold", asset_type="gold", currency="AMD")
    post_asset_txn(user=user, asset_id=asset.id, mode="buy", amount=Decimal("4000"), occurred_on=TODAY, link_cash=True, account_id=main.id)
    upsert_budget(user=user, category_id=pets.id, year=TODAY.year, month=TODAY.month, limit_amount=Decimal("9000"), currency="AMD")
    create_note(user=user, title="Landlord", occurred_on=TODAY, body="call")
    create_reminder(user=user, title="Pay rent", due_at=timezone.now() + timedelta(days=2))
    return main


def _snapshot(user):
    return {
        "balances": {a.name: a.balance for a in AccountBook.objects.filter(user=user)},
        "txns": sorted((t.type, t.amount, t.currency, t.title) for t in Transaction.objects.filter(user=user)),
        "party": {p.name: p.balance for p in Party.objects.filter(user=user)},
        "pets_parent": Category.objects.get(user=user, name="Pets").parent.name,
    }


@pytest.mark.django_db
def test_backup_round_trip_restores_everything_with_links(api, user, make_account, category):
    _rich_data(user, make_account, category)
    before = _snapshot(user)
    backup = api.get("/api/settings/backup/").json()

    wiped = api.post("/api/settings/wipe/", {"password": PASSWORD}, format="json")
    assert wiped.status_code == 200 and not Transaction.objects.filter(user=user).exists()
    assert Category.objects.filter(user=user).exists()  # fresh default taxonomy after a wipe

    restored = api.post("/api/settings/backup/restore/", {"backup": backup, "password": PASSWORD}, format="json")
    assert restored.status_code == 200, restored.json()
    assert _snapshot(user) == before
    cheque = Cheque.objects.get(user=user)
    assert cheque.linked_transaction.amount == Decimal("2500.00")
    plan = InstallmentPlan.objects.get(user=user)
    assert Transaction.objects.get(user=user, source_type="installment").source_id == plan.id
    transfer = Transaction.objects.get(user=user, type="transfer", currency="EUR")
    assert (transfer.to_amount, Transaction.objects.get(user=user, source_type="transfer_fee").source_id) == (Decimal("4200.00"), transfer.id)
    assert Transaction.objects.get(user=user, type="party_transfer").source_id == Party.objects.get(user=user, name="Aram").id
    assert Reminder.objects.filter(user=user, title="Pay rent").exists()
    assert ActLog.objects.filter(user=user, action=audit_constants.SETTINGS_BACKUP_RESTORED).exists()


@pytest.mark.django_db
def test_restore_guards_and_rollback(api, user, make_account, category):
    _rich_data(user, make_account, category)
    backup = api.get("/api/settings/backup/").json()
    before = _snapshot(user)
    wrong = api.post("/api/settings/backup/restore/", {"backup": backup, "password": "nope"}, format="json")
    assert wrong.status_code == 403 and wrong.json()["code"] == error_codes.PASSWORD_CONFIRMATION_FAILED
    busy = api.post("/api/settings/backup/restore/", {"backup": backup, "password": PASSWORD}, format="json")
    assert busy.status_code == 409 and busy.json()["code"] == error_codes.BACKUP_TARGET_NOT_EMPTY
    old = api.post("/api/settings/backup/restore/", {"backup": {**backup, "version": 1}, "password": PASSWORD, "replace": True}, format="json")
    assert old.status_code == 400 and old.json()["code"] == error_codes.BACKUP_INVALID
    broken = {**backup, "transactions": [*backup["transactions"], {"id": 999, "type": "expense", "amount": "5", "currency": "AMD", "account": 424242, "occurred_on": "2026-01-01"}]}
    bad = api.post("/api/settings/backup/restore/", {"backup": broken, "password": PASSWORD, "replace": True}, format="json")
    assert bad.status_code == 400 and bad.json()["code"] == error_codes.BACKUP_INVALID
    assert _snapshot(user) == before  # the wipe inside the failed restore was rolled back too


@pytest.mark.django_db
def test_delete_account_erases_user_but_keeps_anonymised_audit(api, user, make_account, category, django_capture_on_commit_callbacks):
    _rich_data(user, make_account, category)
    cloud_backup.create_cloud_backup(user=user)
    user_id = user.id
    assert api.delete("/api/accounts/me/", {"password": "wrong"}, format="json").status_code == 403
    with django_capture_on_commit_callbacks(execute=True):  # backups are removed after the DB commit
        resp = api.delete("/api/accounts/me/", {"password": PASSWORD}, format="json")
    assert resp.status_code == 204
    assert not AccountBook.objects.filter(user_id=user_id).exists()
    entry = ActLog.objects.get(action=audit_constants.ACCOUNTS_DELETED)
    assert entry.user_id is None and entry.metadata == {"user_id": user_id}
    assert cloud_backup.list_cloud_backups(user_id=user_id) == []


@pytest.mark.django_db
def test_cloud_backup_create_list_restore_and_prune(api, user, make_account, category, settings):
    settings.BACKUP_KEEP = 2
    _rich_data(user, make_account, category)
    before = _snapshot(user)
    first = api.post("/api/settings/backups/").json()
    assert first["encrypted"] is False and first["size"] > 0
    listing = api.get("/api/settings/backups/").json()
    assert listing["storage"] == "local" and [b["name"] for b in listing["results"]] == [first["name"]]
    Transaction.objects.filter(user=user, title="Vet").update(title="changed")
    restored = api.post("/api/settings/backups/restore/", {"name": first["name"], "password": PASSWORD}, format="json")
    assert restored.status_code == 200 and _snapshot(user) == before
    assert api.post("/api/settings/backups/restore/", {"name": "../../etc/passwd", "password": PASSWORD}, format="json").status_code == 400
    missing = api.post("/api/settings/backups/restore/", {"name": "20990101T000000Z.json.gz", "password": PASSWORD}, format="json")
    assert missing.status_code == 404 and missing.json()["code"] == error_codes.BACKUP_NOT_FOUND
    for _ in range(3):
        cloud_backup.prune_cloud_backups(user_id=user.id)
    assert len(cloud_backup.list_cloud_backups(user_id=user.id)) <= 2


@pytest.mark.django_db
def test_cloud_backups_are_encrypted_and_required_for_remote_storage(user, make_account, settings):
    make_account(user, balance="10")
    settings.BACKUP_ENCRYPTION_KEY = Fernet.generate_key().decode()
    entry = cloud_backup.create_cloud_backup(user=user)
    assert entry["encrypted"] and entry["name"].endswith(".enc")
    with cloud_backup._storage().open(f"users/{user.id}/{entry['name']}", "rb") as fh:
        assert b"Main" not in fh.read() and b"Cash" not in fh.read()
    assert cloud_backup.load_cloud_backup(user_id=user.id, name=entry["name"])["version"] == 2
    settings.BACKUP_ENCRYPTION_KEY = Fernet.generate_key().decode()
    with pytest.raises(Exception) as other_key:
        cloud_backup.load_cloud_backup(user_id=user.id, name=entry["name"])
    assert getattr(other_key.value, "code", None) == error_codes.BACKUP_DECRYPT_FAILED

    settings.BACKUP_ENCRYPTION_KEY = ""
    settings.STORAGES = {**settings.STORAGES, "backups": {"BACKEND": "storages.backends.s3.S3Storage", "OPTIONS": {"bucket_name": "x"}}}
    with pytest.raises(Exception) as remote:
        cloud_backup.create_cloud_backup(user=user)
    assert getattr(remote.value, "code", None) == error_codes.BACKUP_ENCRYPTION_REQUIRED


@pytest.mark.django_db
def test_daily_cloud_backup_only_for_opted_in_users(user, other_user, make_account):
    make_account(user, balance="1")
    UserSettings.objects.update_or_create(user=user, defaults={"cloud_backup_enabled": True})
    UserSettings.objects.update_or_create(user=other_user, defaults={"cloud_backup_enabled": False})
    assert cloud_backup_all() == 1
    assert len(cloud_backup.list_cloud_backups(user_id=user.id)) == 1
    assert cloud_backup.list_cloud_backups(user_id=other_user.id) == []
    assert FxRate.objects.count() == 0  # sanity: nothing else touched
