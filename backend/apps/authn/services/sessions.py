"""Device sessions of the signed-in user: list them, revoke one, or revoke every other one."""

from __future__ import annotations

from actlog import log_event
from django.db import transaction
from django.utils import timezone

from apps.authn.models import DeviceSession
from apps.utils import audit_constants, error_codes
from apps.utils.exceptions import ResourceNotFoundError


def revoke_sessions(*, user, keep: DeviceSession | None = None) -> int:
    """Revoke the user's live sessions (all, or all but `keep`); access + refresh tokens die with them."""
    qs = DeviceSession.objects.filter(user=user, revoked_at__isnull=True)
    if keep is not None:
        qs = qs.exclude(id=keep.id)
    now = timezone.now()
    return qs.update(revoked_at=now, updated_at=now)


def list_sessions(*, user, current: DeviceSession | None = None) -> list[dict]:
    rows = DeviceSession.objects.filter(user=user, revoked_at__isnull=True).order_by("-updated_at")
    return [
        {
            "id": s.id,
            "user_agent": s.user_agent,
            "created_at": s.created_at,
            "last_refreshed_at": s.updated_at,
            "current": current is not None and s.id == current.id,
        }
        for s in rows
    ]


@transaction.atomic
def revoke_session(*, user, session_id) -> None:
    session = DeviceSession.objects.select_for_update().filter(id=session_id, user=user, revoked_at__isnull=True).first()
    if session is None:
        raise ResourceNotFoundError(detail="Session not found.", code=error_codes.SESSION_NOT_FOUND)
    session.revoked_at = timezone.now()
    session.save(update_fields=["revoked_at", "updated_at"])
    log_event(audit_constants.AUTHN_SESSION_REVOKED, user=user, metadata={"session_id": str(session.id)})


def revoke_other_sessions(*, user, current: DeviceSession | None) -> int:
    revoked = revoke_sessions(user=user, keep=current)
    log_event(audit_constants.AUTHN_SESSIONS_REVOKED, user=user, metadata={"revoked": revoked})
    return revoked
