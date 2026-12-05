"""
Whole-database backups (ADR 0006): pg_dump (custom format) → Fernet → STORAGES["backups"] under `db/`,
with a JSON manifest (sha256, size, row counts) next to each dump, and a restore drill that proves the newest
backup restores: download → decrypt → checksum → pg_restore into a scratch database → compare row counts →
drop the scratch database.

- Leaving the machine means encrypted: a non-local backups storage without BACKUP_ENCRYPTION_KEY is refused
  (same rule as the per-user cloud backups). Losing the key means losing the backups — keep it outside the
  server (password manager / secrets store).
- The newest DB_BACKUP_KEEP dumps are kept. Postgres only (pg_dump / pg_restore from postgresql-client-16).
- ponytail: the dump is encrypted in memory (Fernet is not streaming) — fine for a personal-finance database
  up to a few hundred MB; past that switch to streaming encryption (age / openssl) on a temp file.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import subprocess  # noqa: S404 - fixed argv lists, no shell
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from actlog import log_event
from django.conf import settings
from django.core.files.base import ContentFile
from django.db import connection

from apps.settings_app.services.cloud_backup import _fernet, _storage, is_local_storage
from apps.utils import audit_constants, error_codes, metrics
from apps.utils.exceptions import AppError, ServiceUnavailableError

logger = logging.getLogger(__name__)

PREFIX = "db/"
COUNT_TABLES = ("accounts_user", "ledger_transaction", "ledger_accountbook", "dues_cheque", "dues_installmentplan", "budget_budgetlimit")


def _db() -> dict:
    if connection.vendor != "postgresql":
        raise ServiceUnavailableError(detail="Database backups need PostgreSQL.", code=error_codes.SERVICE_UNAVAILABLE)
    return connection.settings_dict


def _env(db: dict) -> dict:
    return {**os.environ, "PGPASSWORD": str(db.get("PASSWORD") or "")}


def _conn_args(db: dict) -> list[str]:
    return ["-h", str(db.get("HOST") or "localhost"), "-p", str(db.get("PORT") or "5432"), "-U", str(db.get("USER") or "")]


def _tool(name: str) -> str:
    """The client tool, from PG_BIN_DIR first, with the same major version as the server."""
    path = shutil.which(name, path=settings.PG_BIN_DIR or None)
    if path is None:
        raise ServiceUnavailableError(detail=f"{name} is not installed (postgresql-client).", code=error_codes.SERVICE_UNAVAILABLE)
    out = subprocess.run([path, "--version"], capture_output=True, text=True, check=True, timeout=30)  # noqa: S603
    client = re.search(r"(\d+)(?:\.\d+)?", out.stdout)
    server = connection.pg_version // 10000
    if client is None or int(client.group(1)) != server:
        raise ServiceUnavailableError(
            detail=f"{name} major version must match the server ({server}); set PG_BIN_DIR or install postgresql-client-{server}.",
            code=error_codes.SERVICE_UNAVAILABLE,
        )
    return path


def row_counts(database: str | None = None) -> dict[str, int]:
    """Row counts of the key tables (the restore drill compares them); `database` = another DB on the same server."""
    if database is None:
        with connection.cursor() as cur:
            return {t: _count(cur, t) for t in COUNT_TABLES}
    db = _db()
    out = subprocess.run(  # noqa: S603 - fixed argv
        [_tool("psql"), *_conn_args(db), "-d", database, "-At", "-c", "; ".join(f"SELECT count(*) FROM {t}" for t in COUNT_TABLES)],  # noqa: S608 - constant table names
        env=_env(db), capture_output=True, text=True, check=True, timeout=300,
    )
    return dict(zip(COUNT_TABLES, (int(x) for x in out.stdout.split()), strict=True))


def _count(cur, table: str) -> int:
    cur.execute(f"SELECT count(*) FROM {table}")  # noqa: S608 - constant table names
    return int(cur.fetchone()[0])


def list_db_backups() -> list[str]:
    storage = _storage()
    try:
        _dirs, files = storage.listdir(PREFIX)
    except FileNotFoundError:
        return []
    return sorted((f for f in files if ".dump" in f and not f.endswith(".json")), reverse=True)


def create_db_backup() -> dict:
    db = _db()
    fernet = _fernet()
    if fernet is None and not is_local_storage():
        raise AppError("Off-machine backups must be encrypted: set BACKUP_ENCRYPTION_KEY.", code=error_codes.BACKUP_ENCRYPTION_REQUIRED)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    name = f"ledgermind-{stamp}.dump" + (".enc" if fernet else "")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            dump = Path(tmp) / "db.dump"
            subprocess.run(  # noqa: S603 - fixed argv
                [_tool("pg_dump"), *_conn_args(db), "-d", str(db["NAME"]), "--format=custom", "--no-owner", "--no-privileges", "-f", str(dump)],
                env=_env(db), capture_output=True, check=True, timeout=3600,
            )
            raw = dump.read_bytes()
        payload = fernet.encrypt(raw) if fernet else raw
        manifest = {
            "name": name,
            "created_at": stamp,
            "encrypted": bool(fernet),
            "size": len(payload),
            "sha256": hashlib.sha256(payload).hexdigest(),
            "row_counts": row_counts(),
        }
        storage = _storage()
        storage.save(PREFIX + name, ContentFile(payload))
        storage.save(PREFIX + name + ".json", ContentFile(json.dumps(manifest).encode()))
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as exc:
        detail = getattr(exc, "stderr", b"") or b""
        logger.error("database backup failed", extra={"fields": {"error": type(exc).__name__, "stderr": detail[-300:].decode(errors="replace")}})
        log_event(audit_constants.OPS_DB_BACKUP_FAILED, metadata={"error": type(exc).__name__})
        metrics.inc("celery_tasks", task="db_backup", state="failure")
        raise
    pruned = prune_db_backups()
    log_event(audit_constants.OPS_DB_BACKUP_CREATED, metadata={"name": name, "size": manifest["size"], "pruned": pruned})
    return {**manifest, "pruned": pruned}


def prune_db_backups(keep: int | None = None) -> int:
    keep = settings.DB_BACKUP_KEEP if keep is None else keep
    storage = _storage()
    old = list_db_backups()[max(keep, 1) :]
    for name in old:
        for path in (PREFIX + name, PREFIX + name + ".json"):
            if storage.exists(path):
                storage.delete(path)
    return len(old)


def fetch_backup(name: str | None = None) -> tuple[str, bytes, dict]:
    """(name, decrypted dump bytes, manifest) after checking the stored sha256."""
    names = list_db_backups()
    name = name or (names[0] if names else None)
    if not name or name not in names:
        raise AppError("No such database backup.", code=error_codes.BACKUP_NOT_FOUND)
    storage = _storage()
    with storage.open(PREFIX + name, "rb") as fh:
        payload = fh.read()
    manifest = {}
    if storage.exists(PREFIX + name + ".json"):
        with storage.open(PREFIX + name + ".json", "rb") as fh:
            manifest = json.loads(fh.read())
    if manifest.get("sha256") and hashlib.sha256(payload).hexdigest() != manifest["sha256"]:
        raise AppError("Backup checksum mismatch: the file is damaged.", code=error_codes.BACKUP_INVALID)
    if name.endswith(".enc"):
        fernet = _fernet()
        if fernet is None:
            raise AppError("BACKUP_ENCRYPTION_KEY is needed to read this backup.", code=error_codes.BACKUP_ENCRYPTION_REQUIRED)
        from cryptography.fernet import InvalidToken

        try:
            payload = fernet.decrypt(payload)
        except InvalidToken as exc:
            raise AppError("Wrong BACKUP_ENCRYPTION_KEY for this backup.", code=error_codes.BACKUP_DECRYPT_FAILED) from exc
    return name, payload, manifest


def restore_drill(*, name: str | None = None, scratch_db: str = "ledgermind_restore_drill", keep: bool = False) -> dict:
    """Restore a backup into `scratch_db` (created and dropped here) and compare row counts with the manifest."""
    db = _db()
    if scratch_db == db["NAME"]:
        raise AppError("The drill never restores over the live database.", code=error_codes.VALIDATION_ERROR)
    name, dump, manifest = fetch_backup(name)
    admin = [*_conn_args(db), "-d", "postgres"]
    psql = _tool("psql")
    try:
        subprocess.run([psql, *admin, "-c", f'DROP DATABASE IF EXISTS "{scratch_db}"'], env=_env(db), capture_output=True, check=True, timeout=120)  # noqa: S603
        subprocess.run([psql, *admin, "-c", f'CREATE DATABASE "{scratch_db}"'], env=_env(db), capture_output=True, check=True, timeout=120)  # noqa: S603
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "restore.dump"
            path.write_bytes(dump)
            subprocess.run(  # noqa: S603 - fixed argv
                [_tool("pg_restore"), *_conn_args(db), "-d", scratch_db, "--no-owner", "--no-privileges", "--exit-on-error", str(path)],
                env=_env(db), capture_output=True, check=True, timeout=3600,
            )
        restored = row_counts(scratch_db)
        expected = manifest.get("row_counts") or {}
        mismatches = {t: {"backup": expected[t], "restored": restored.get(t)} for t in expected if restored.get(t) != expected[t]}
        ok = not mismatches
    except subprocess.CalledProcessError as exc:
        ok, restored, mismatches = False, {}, {"error": (exc.stderr or b"")[-300:].decode(errors="replace")}
    finally:
        if not keep:
            subprocess.run([psql, *admin, "-c", f'DROP DATABASE IF EXISTS "{scratch_db}"'], env=_env(db), capture_output=True, timeout=120)  # noqa: S603
    log_event(
        audit_constants.OPS_RESTORE_DRILL_PASSED if ok else audit_constants.OPS_RESTORE_DRILL_FAILED,
        metadata={"name": name, "tables": len(restored), "mismatches": len(mismatches)},
    )
    return {"name": name, "ok": ok, "row_counts": restored, "mismatches": mismatches, "kept": keep and scratch_db}
