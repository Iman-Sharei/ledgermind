"""
Cloud backup pipeline: v2 JSON → gzip → (Fernet) → the `backups` storage.

The storage is any Django storage backend (`STORAGES["backups"]`): a local folder by default, an
S3-compatible bucket in production (django-storages). Backups leaving the machine must be encrypted:
non-local storage without `BACKUP_ENCRYPTION_KEY` is refused.
"""

from __future__ import annotations

import gzip
import json
import logging
import re
from datetime import datetime, UTC

from actlog import log_event
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import storages
from django.utils import timezone

from apps.utils import audit_constants, error_codes
from apps.utils.exceptions import AppError, ResourceNotFoundError, ServiceUnavailableError

logger = logging.getLogger(__name__)

NAME_RE = re.compile(r"^\d{8}T\d{6}Z\.json\.gz(\.enc)?$")
LOCAL_BACKENDS = ("FileSystemStorage", "InMemoryStorage")


def _storage():
    return storages["backups"]


def is_local_storage() -> bool:
    return settings.STORAGES["backups"]["BACKEND"].endswith(LOCAL_BACKENDS)


def _fernet():
    if not settings.BACKUP_ENCRYPTION_KEY:
        return None
    from cryptography.fernet import Fernet

    return Fernet(settings.BACKUP_ENCRYPTION_KEY.encode())


def _prefix(user_id: int) -> str:
    return f"users/{user_id}/"


def _entry(user_id: int, name: str) -> dict:
    storage = _storage()
    path = _prefix(user_id) + name
    stamp = datetime.strptime(name[:16], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
    return {"name": name, "size": storage.size(path), "created_at": stamp.isoformat(), "encrypted": name.endswith(".enc")}


def list_cloud_backups(*, user_id: int) -> list[dict]:
    try:
        _, files = _storage().listdir(_prefix(user_id))
    except FileNotFoundError:
        return []
    except Exception as exc:  # remote storage down / misconfigured
        logger.warning("Backup storage listing failed: %s", exc)
        raise ServiceUnavailableError(detail="Backup storage is unavailable.", code=error_codes.BACKUP_STORAGE_UNAVAILABLE) from exc
    return [_entry(user_id, name) for name in sorted((f for f in files if NAME_RE.match(f)), reverse=True)]


def create_cloud_backup(*, user) -> dict:
    from apps.billing.services.subscriptions import require_feature
    from apps.settings_app.services.preferences import build_backup

    require_feature(user, "cloud_backup")
    fernet = _fernet()
    if fernet is None and not is_local_storage():
        raise AppError("Set BACKUP_ENCRYPTION_KEY before storing backups off this machine.", code=error_codes.BACKUP_ENCRYPTION_REQUIRED)
    raw = gzip.compress(json.dumps(build_backup(user=user), ensure_ascii=False, default=str).encode())
    if fernet is not None:
        raw = fernet.encrypt(raw)
    name = timezone.now().strftime("%Y%m%dT%H%M%SZ") + ".json.gz" + (".enc" if fernet else "")
    try:
        _storage().save(_prefix(user.id) + name, ContentFile(raw))
        prune_cloud_backups(user_id=user.id)
    except Exception as exc:
        log_event(audit_constants.SETTINGS_CLOUD_BACKUP_FAILED, user=user, metadata={"error": type(exc).__name__})
        raise ServiceUnavailableError(detail="Backup storage is unavailable.", code=error_codes.BACKUP_STORAGE_UNAVAILABLE) from exc
    log_event(audit_constants.SETTINGS_CLOUD_BACKUP_CREATED, user=user, metadata={"name": name, "bytes": len(raw)})
    return _entry(user.id, name)


def load_cloud_backup(*, user_id: int, name: str) -> dict:
    if not NAME_RE.match(name or ""):  # also blocks any path traversal: names never contain "/"
        raise ResourceNotFoundError(detail="Backup not found.", code=error_codes.BACKUP_NOT_FOUND)
    storage, path = _storage(), _prefix(user_id) + name
    if not storage.exists(path):
        raise ResourceNotFoundError(detail="Backup not found.", code=error_codes.BACKUP_NOT_FOUND)
    with storage.open(path, "rb") as fh:
        raw = fh.read()
    if name.endswith(".enc"):
        from cryptography.fernet import InvalidToken

        fernet = _fernet()
        if fernet is None:
            raise AppError("This backup is encrypted; BACKUP_ENCRYPTION_KEY is not set.", code=error_codes.BACKUP_DECRYPT_FAILED)
        try:
            raw = fernet.decrypt(raw)
        except InvalidToken as exc:
            raise AppError("This backup was encrypted with another key.", code=error_codes.BACKUP_DECRYPT_FAILED) from exc
    return json.loads(gzip.decompress(raw))


def restore_cloud_backup(*, user, name: str, password: str) -> dict:
    from apps.settings_app.services.data import confirm_password, restore_backup

    confirm_password(user=user, password=password)  # before touching storage
    return restore_backup(user=user, data=load_cloud_backup(user_id=user.id, name=name), password=password, replace=True)


def prune_cloud_backups(*, user_id: int, keep: int | None = None) -> int:
    keep = settings.BACKUP_KEEP if keep is None else keep
    storage = _storage()
    try:
        _, files = storage.listdir(_prefix(user_id))
    except FileNotFoundError:
        return 0
    stale = sorted((f for f in files if NAME_RE.match(f)), reverse=True)[keep:]
    for name in stale:
        storage.delete(_prefix(user_id) + name)
    return len(stale)


def delete_cloud_backups(*, user_id: int) -> int:
    """Account deletion: remove every stored backup of this user (best effort, logged on failure)."""
    try:
        return prune_cloud_backups(user_id=user_id, keep=0)
    except Exception:
        logger.exception("Could not delete backups of user %s", user_id)
        return 0
