"""Background-job runtime, data retention and database backups (ADR 0006)."""

import hashlib
import json
import shutil
from datetime import timedelta
from pathlib import Path

import pytest
from actlog.models import ActLog
from cryptography.fernet import Fernet
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.db import connection
from django.utils import timezone

from apps.agent_ui.models import AgentEpisode, AgentRun, AgentSuggestion
from apps.settings_app.services.cloud_backup import _storage
from apps.utils import audit_constants, error_codes, tasks_runtime
from apps.utils.exceptions import AppError, ServiceUnavailableError
from apps.utils.logs import request_id_var
from apps.utils.services import db_backup, retention

# ---------------------------------------------------------------- retention


def _age(qs, days: int, field: str = "created_at"):
    qs.update(**{field: timezone.now() - timedelta(days=days)})


@pytest.mark.django_db
def test_retention_deletes_only_what_is_past_each_window(user, settings):
    settings.AUDIT_LOG_RETENTION_DAYS = 365
    settings.AGENT_SUGGESTION_RETENTION_DAYS = 180
    settings.AGENT_EPISODE_RETENTION_DAYS = 365
    settings.AGENT_RUN_RETENTION_DAYS = 90

    old_log = ActLog.objects.create(user=user, action="x.old")
    new_log = ActLog.objects.create(user=user, action="x.new")
    _age(ActLog.objects.filter(id=old_log.id), 400)

    closed_old = AgentSuggestion.objects.create(user=user, status="dismissed")
    closed_new = AgentSuggestion.objects.create(user=user, status="dismissed")
    applied_200d = AgentSuggestion.objects.create(user=user, status="confirmed")  # kept: audit window, not suggestion window
    applied_400d = AgentSuggestion.objects.create(user=user, status="undone")
    _age(AgentSuggestion.objects.filter(id__in=[closed_old.id]), 200, "updated_at")
    _age(AgentSuggestion.objects.filter(id=applied_200d.id), 200, "updated_at")
    _age(AgentSuggestion.objects.filter(id=applied_400d.id), 400, "updated_at")

    run_old = AgentRun.objects.create(user=user, entry="advise")
    run_new = AgentRun.objects.create(user=user, entry="advise")
    _age(AgentRun.objects.filter(id=run_old.id), 91)

    done = retention.purge_expired_data(batch=1)  # batch of 1 proves the loop drains everything

    assert done == {"audit_logs": 1, "agent_applied_suggestions": 1, "agent_suggestions": 1, "agent_runs": 1}
    assert not ActLog.objects.filter(id=old_log.id).exists() and ActLog.objects.filter(id=new_log.id).exists()
    assert set(AgentSuggestion.objects.values_list("id", flat=True)) == {closed_new.id, applied_200d.id}
    assert list(AgentRun.objects.values_list("id", flat=True)) == [run_new.id]
    event = ActLog.objects.get(action=audit_constants.OPS_RETENTION_PURGED)
    assert event.metadata == done and event.user is None


@pytest.mark.django_db
def test_retention_zero_days_keeps_forever(user, settings):
    settings.AUDIT_LOG_RETENTION_DAYS = 0
    settings.AGENT_SUGGESTION_RETENTION_DAYS = 0
    settings.AGENT_EPISODE_RETENTION_DAYS = 0
    settings.AGENT_RUN_RETENTION_DAYS = 0
    ancient = ActLog.objects.create(user=user, action="x.ancient")
    _age(ActLog.objects.filter(id=ancient.id), 5000)
    s = AgentSuggestion.objects.create(user=user, status="dismissed")
    AgentEpisode.objects.create(user=user, suggestion=s, feedback="dismiss")
    _age(AgentEpisode.objects.all(), 5000)

    assert retention.purge_expired_data() == {}
    assert ActLog.objects.filter(id=ancient.id).exists() and AgentEpisode.objects.count() == 1
    assert not ActLog.objects.filter(action=audit_constants.OPS_RETENTION_PURGED).exists()


@pytest.mark.django_db
def test_retention_task_runs_through_celery(user, settings):
    from apps.utils.tasks import purge_expired_data

    settings.AGENT_RUN_RETENTION_DAYS = 1
    AgentRun.objects.create(user=user, entry="advise")
    _age(AgentRun.objects.all(), 3)
    assert purge_expired_data.delay().get() == {"agent_runs": 1}


# ---------------------------------------------------------------- task runtime


def test_single_instance_skips_while_locked_and_releases_after():
    calls = []

    @tasks_runtime.single_instance(ttl=60)
    def job(x):
        calls.append(x)
        return x

    key = f"task-lock:{job.__module__}.job"
    cache.add(key, "other-run", timeout=60)
    assert job(1) is None and calls == []  # another run holds the lock
    cache.delete(key)
    assert job(2) == 2 and calls == [2]
    assert cache.get(key) is None  # released


def test_single_instance_releases_the_lock_on_error():
    @tasks_runtime.single_instance(ttl=60)
    def boom():
        raise OSError("disk")

    with pytest.raises(OSError):
        boom()
    assert cache.get(f"task-lock:{boom.__module__}.boom") is None


def test_once_per_window():
    assert tasks_runtime.once_per_window("k", 60) is True
    assert tasks_runtime.once_per_window("k", 60) is False


def test_request_id_travels_from_api_into_the_task():
    class Req:
        headers = None
        request_id = None

    class Task:
        name = "apps.x.job"
        request = Req()

    headers = {}
    token = request_id_var.set("rid-123")
    try:
        tasks_runtime._before_publish(headers=headers)
    finally:
        request_id_var.reset(token)
    assert headers == {"request_id": "rid-123"}

    Task.request.headers = headers
    tasks_runtime._prerun(task_id="abcdef1234567890", task=Task())
    assert request_id_var.get() == "rid-123"
    tasks_runtime._postrun(task_id="abcdef1234567890", task=Task(), state="SUCCESS")
    assert request_id_var.get() is None

    Task.request.headers = {}
    tasks_runtime._prerun(task_id="abcdef1234567890", task=Task())
    assert request_id_var.get() == "task-abcdef123456"  # no API request: the task id names the log lines
    request_id_var.set(None)


def test_task_failure_alerts_ops_once_per_cooldown(settings, monkeypatch):
    import httpx

    sent = []
    monkeypatch.setattr(httpx, "post", lambda url, json, timeout: sent.append((url, json)))
    settings.OPS_ALERT_WEBHOOK_URL = "https://ops.example.test/hook"
    settings.OPS_ALERT_COOLDOWN_SECONDS = 600

    class Sender:
        name = "apps.utils.tasks.db_backup"

    for _ in range(3):
        tasks_runtime._failure(sender=Sender(), task_id="t1", exception=RuntimeError("secret detail"))
    assert len(sent) == 1
    url, body = sent[0]
    assert url == "https://ops.example.test/hook"
    assert body == {"source": "ledgermind", "topic": "task:apps.utils.tasks.db_backup", "task": "apps.utils.tasks.db_backup", "error": "RuntimeError", "task_id": "t1"}
    assert "secret detail" not in json.dumps(body)  # only the exception type leaves the server


def test_alerting_is_off_without_url_and_never_raises(settings, monkeypatch):
    import httpx

    settings.OPS_ALERT_WEBHOOK_URL = ""
    assert tasks_runtime.alert_ops("t", {}) is False

    def down(*a, **k):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(httpx, "post", down)
    settings.OPS_ALERT_WEBHOOK_URL = "https://ops.example.test/hook"
    assert tasks_runtime.alert_ops("t2", {}) is False


# ---------------------------------------------------------------- database backups


FAKE_DB = {"NAME": "ledgermind", "HOST": "db", "PORT": "5432", "USER": "u", "PASSWORD": "p"}
COUNTS = {t: 1 for t in db_backup.COUNT_TABLES}


@pytest.fixture
def fake_pg(monkeypatch):
    """Pretend to be on Postgres with pg_dump writing a known dump (SQLite test DB)."""
    calls = []

    def run(argv, **kwargs):
        calls.append(argv)
        if "-f" in argv:
            Path(argv[argv.index("-f") + 1]).write_bytes(b"PGDMP-fake-dump")
        return None

    monkeypatch.setattr(db_backup, "_db", lambda: FAKE_DB)
    monkeypatch.setattr(db_backup, "_tool", lambda name: name)
    monkeypatch.setattr(db_backup, "row_counts", lambda database=None: COUNTS)
    monkeypatch.setattr(db_backup.subprocess, "run", run)
    return calls


@pytest.mark.django_db
def test_backup_needs_postgres():
    if connection.vendor != "sqlite":
        pytest.skip("SQLite only")
    with pytest.raises(ServiceUnavailableError):
        db_backup.create_db_backup()


def test_client_tools_must_match_the_server_major_version(monkeypatch, settings):
    """pg_dump 18 against server 16 writes `SET transaction_timeout`, which 16 cannot restore: refuse it."""
    import subprocess
    from types import SimpleNamespace

    settings.PG_BIN_DIR = ""
    monkeypatch.setattr(db_backup.shutil, "which", lambda name, path=None: f"/usr/bin/{name}")
    monkeypatch.setattr(db_backup, "connection", SimpleNamespace(pg_version=160004))
    version = {"out": "pg_dump (PostgreSQL) 18.6 (Ubuntu 18.6-0ubuntu0.26.04.1)"}
    monkeypatch.setattr(db_backup.subprocess, "run", lambda argv, **k: subprocess.CompletedProcess(argv, 0, stdout=version["out"]))
    with pytest.raises(ServiceUnavailableError) as exc:
        db_backup._tool("pg_dump")
    assert "PG_BIN_DIR" in str(exc.value.detail)
    version["out"] = "pg_dump (PostgreSQL) 16.16 (Debian 16.16-1.pgdg12+1)"
    assert db_backup._tool("pg_dump") == "/usr/bin/pg_dump"


@pytest.mark.django_db
def test_backup_is_encrypted_with_a_checksummed_manifest(fake_pg, settings):
    settings.BACKUP_ENCRYPTION_KEY = Fernet.generate_key().decode()
    result = db_backup.create_db_backup()

    assert result["encrypted"] and result["name"].endswith(".dump.enc")
    argv = fake_pg[0]
    assert argv[0] == "pg_dump" and "--format=custom" in argv and "p" not in argv  # password only via PGPASSWORD
    storage = _storage()
    payload = storage.open("db/" + result["name"]).read()
    assert b"PGDMP" not in payload
    manifest = json.loads(storage.open("db/" + result["name"] + ".json").read())
    assert manifest["sha256"] == hashlib.sha256(payload).hexdigest() and manifest["row_counts"] == COUNTS
    name, dump, _ = db_backup.fetch_backup()
    assert name == result["name"] and dump == b"PGDMP-fake-dump"
    log = ActLog.objects.get(action=audit_constants.OPS_DB_BACKUP_CREATED)
    assert set(log.metadata) == {"name", "size", "pruned"}


@pytest.mark.django_db
def test_off_machine_backup_without_key_is_refused(fake_pg, settings):
    settings.STORAGES = {**settings.STORAGES, "backups": {"BACKEND": "storages.backends.s3.S3Storage", "OPTIONS": {"bucket_name": "x"}}}
    settings.BACKUP_ENCRYPTION_KEY = ""
    with pytest.raises(AppError) as exc:
        db_backup.create_db_backup()
    assert exc.value.code == error_codes.BACKUP_ENCRYPTION_REQUIRED
    assert fake_pg == []  # nothing was dumped


@pytest.mark.django_db
def test_failed_dump_is_audited_and_raised(fake_pg, monkeypatch):
    import subprocess

    def fail(argv, **kwargs):
        raise subprocess.CalledProcessError(1, argv, stderr=b"pg_dump: error: connection refused")

    monkeypatch.setattr(db_backup.subprocess, "run", fail)
    with pytest.raises(subprocess.CalledProcessError):
        db_backup.create_db_backup()
    assert ActLog.objects.get(action=audit_constants.OPS_DB_BACKUP_FAILED).metadata == {"error": "CalledProcessError"}
    assert db_backup.list_db_backups() == []


@pytest.mark.django_db
def test_prune_keeps_the_newest(settings):
    storage = _storage()
    for day in ("20261201", "20261202", "20261203"):
        storage.save(f"db/ledgermind-{day}T000000Z.dump", ContentFile(b"x"))
        storage.save(f"db/ledgermind-{day}T000000Z.dump.json", ContentFile(b"{}"))
    assert db_backup.prune_db_backups(keep=2) == 1
    assert db_backup.list_db_backups() == ["ledgermind-20261203T000000Z.dump", "ledgermind-20261202T000000Z.dump"]
    assert not storage.exists("db/ledgermind-20261201T000000Z.dump.json")


@pytest.mark.django_db
def test_fetch_detects_damage_and_wrong_keys(settings):
    storage = _storage()
    key = Fernet.generate_key()
    payload = Fernet(key).encrypt(b"PGDMP")
    storage.save("db/ledgermind-20261205T000000Z.dump.enc", ContentFile(payload))
    storage.save("db/ledgermind-20261205T000000Z.dump.enc.json", ContentFile(json.dumps({"sha256": hashlib.sha256(payload).hexdigest()}).encode()))

    settings.BACKUP_ENCRYPTION_KEY = ""
    with pytest.raises(AppError) as exc:
        db_backup.fetch_backup()
    assert exc.value.code == error_codes.BACKUP_ENCRYPTION_REQUIRED

    settings.BACKUP_ENCRYPTION_KEY = Fernet.generate_key().decode()
    with pytest.raises(AppError) as exc:
        db_backup.fetch_backup()
    assert exc.value.code == error_codes.BACKUP_DECRYPT_FAILED

    settings.BACKUP_ENCRYPTION_KEY = key.decode()
    assert db_backup.fetch_backup()[1] == b"PGDMP"

    storage.delete("db/ledgermind-20261205T000000Z.dump.enc")
    storage.save("db/ledgermind-20261205T000000Z.dump.enc", ContentFile(payload[:-1] + b"A"))  # one byte flipped
    with pytest.raises(AppError) as exc:
        db_backup.fetch_backup()
    assert exc.value.code == error_codes.BACKUP_INVALID

    with pytest.raises(AppError) as exc:
        db_backup.fetch_backup("ledgermind-19990101T000000Z.dump")
    assert exc.value.code == error_codes.BACKUP_NOT_FOUND


@pytest.mark.django_db
def test_restore_drill_never_targets_the_live_database(fake_pg):
    with pytest.raises(AppError) as exc:
        db_backup.restore_drill(scratch_db=FAKE_DB["NAME"])
    assert exc.value.code == error_codes.VALIDATION_ERROR
    assert fake_pg == []


@pytest.mark.django_db
def test_backup_task_is_off_by_default(settings, fake_pg):
    from apps.utils.tasks import db_backup as task

    settings.DB_BACKUP_ENABLED = False
    assert task.delay().get() is None and fake_pg == []


_PG_TOOLS = all(shutil.which(t) for t in ("pg_dump", "pg_restore", "psql"))


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(not _PG_TOOLS, reason="needs postgresql-client")
def test_real_backup_and_restore_drill_on_postgres(user, make_account, settings):
    """Postgres only: a real pg_dump → encrypt → restore into a scratch DB → row counts match."""
    if connection.vendor != "postgresql":
        pytest.skip("PostgreSQL only")
    settings.BACKUP_ENCRYPTION_KEY = Fernet.generate_key().decode()
    make_account(user, name="Drill")
    created = db_backup.create_db_backup()
    assert created["row_counts"]["accounts_user"] >= 1 and created["row_counts"]["ledger_accountbook"] >= 1

    result = db_backup.restore_drill(scratch_db="ledgermind_restore_drill_test")
    assert result["ok"], result["mismatches"]
    assert result["row_counts"] == created["row_counts"]
    assert ActLog.objects.filter(action=audit_constants.OPS_RESTORE_DRILL_PASSED).exists()
