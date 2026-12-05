import uuid

import jwt
from actlog import log_event
from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.authn.models import DeviceSession
from apps.authn.services import lockout, tokens
from apps.utils import audit_constants, error_codes
from apps.utils.exceptions import BusinessRuleViolationError, ConflictError, UnauthorizedError


def check_password_strength(*, password: str, email: str, display_name: str, user: User | None = None) -> None:
    probe = user or User(email=email, display_name=display_name)
    try:
        validate_password(password, user=probe)
    except DjangoValidationError as exc:
        raise BusinessRuleViolationError(detail=" ".join(exc.messages), code=error_codes.WEAK_PASSWORD) from exc


def register_user(*, email: str, password: str, display_name: str = "", user_agent: str = "") -> dict:
    email = email.lower().strip()
    check_password_strength(password=password, email=email, display_name=display_name)
    if User.objects.filter(email__iexact=email).exists():
        raise ConflictError(detail="Email already registered.", code=error_codes.EMAIL_TAKEN)
    try:
        with transaction.atomic():
            user = User.objects.create_user(email=email, password=password, display_name=display_name)
            from apps.ledger.services.categories import seed_default_categories

            seed_default_categories(user=user)
            result = create_session_tokens(user=user, user_agent=user_agent)
    except IntegrityError as exc:  # concurrent register with the same email
        raise ConflictError(detail="Email already registered.", code=error_codes.EMAIL_TAKEN) from exc
    log_event(audit_constants.AUTHN_USER_REGISTERED, user=user, metadata={"user_id": user.id})
    from apps.authn.services.email_verification import send_verification

    result["verification_sent"] = send_verification(user=user)
    return result


def login_user(*, email: str, password: str, user_agent: str = "") -> dict:
    """Password check behind the per-address lock; a 2FA account gets a challenge instead of tokens."""
    from apps.authn.services import mfa

    subject = lockout.subject_key(email)
    lockout.ensure_not_locked(subject)
    user = authenticate(username=email.lower().strip(), password=password)  # unknown address still hashes (same timing)
    if user is None:
        lockout.register_failure(subject)
        log_event(audit_constants.AUTHN_LOGIN_FAILED, metadata={"reason": error_codes.INVALID_CREDENTIALS, "subject": subject[:12]})
        raise UnauthorizedError(detail="Invalid email or password.", code=error_codes.INVALID_CREDENTIALS)
    lockout.clear_failures(subject)
    if mfa.is_enabled(user):
        return {"mfa_required": True, "mfa_token": mfa.issue_challenge(user=user), "user_id": user.id}
    with transaction.atomic():
        result = create_session_tokens(user=user, user_agent=user_agent)
    log_event(audit_constants.AUTHN_LOGIN_SUCCEEDED, user=user, metadata={"user_id": user.id})
    return result


def create_session_tokens(*, user: User, user_agent: str = "") -> dict:
    session = DeviceSession.objects.create(user=user, user_agent=(user_agent or "")[:255])
    access = tokens.issue_access_token(user_id=user.id, session_id=session.id, jti=session.access_jti)
    refresh = tokens.issue_refresh_token(user_id=user.id, session_id=session.id, jti=session.refresh_jti)
    return {"access": access, "refresh": refresh, "user_id": user.id}


def refresh_session(*, refresh_token: str) -> dict:
    """Rotate both jtis. Replaying an already-rotated refresh token revokes the whole session."""
    try:
        payload = tokens.decode_token(refresh_token)
    except jwt.PyJWTError as exc:
        raise UnauthorizedError(detail="Invalid refresh token.", code=error_codes.INVALID_TOKEN) from exc
    if payload.get("typ") != "refresh":
        raise UnauthorizedError(detail="Invalid refresh token.", code=error_codes.INVALID_TOKEN)

    reused = False
    with transaction.atomic():
        session = (
            DeviceSession.objects.select_for_update()
            .select_related("user")
            .filter(id=payload["sid"], revoked_at__isnull=True)
            .first()
        )
        if session is None:
            raise UnauthorizedError(detail="Session revoked or missing.", code=error_codes.INVALID_TOKEN)
        if not session.user.is_active:
            raise UnauthorizedError(detail="User inactive.", code=error_codes.INVALID_TOKEN)
        if str(session.refresh_jti) == str(payload["jti"]):
            session.previous_refresh_jti = session.refresh_jti
            session.rotated_at = timezone.now()
            session.access_jti = uuid.uuid4()
            session.refresh_jti = uuid.uuid4()
            session.save(update_fields=["access_jti", "refresh_jti", "previous_refresh_jti", "rotated_at", "updated_at"])
        elif not _within_grace(session, payload["jti"]):
            # A stale refresh token means it leaked (or a client raced long after): kill the session.
            session.revoked_at = timezone.now()
            session.save(update_fields=["revoked_at", "updated_at"])
            reused = True
        # else: the tab that lost a concurrent refresh race gets the current pair (no second rotation).
    if reused:
        log_event(
            audit_constants.AUTHN_REFRESH_REUSE_DETECTED,
            user=session.user,
            metadata={"session_id": str(session.id)},
        )
        raise UnauthorizedError(detail="Refresh token was already used.", code=error_codes.TOKEN_REUSED)
    log_event(audit_constants.AUTHN_SESSION_REFRESHED, user=session.user, metadata={"session_id": str(session.id)})
    access = tokens.issue_access_token(user_id=session.user_id, session_id=session.id, jti=session.access_jti)
    refresh = tokens.issue_refresh_token(user_id=session.user_id, session_id=session.id, jti=session.refresh_jti)
    return {"access": access, "refresh": refresh, "user_id": session.user_id}


def _within_grace(session: DeviceSession, jti) -> bool:
    if session.previous_refresh_jti is None or session.rotated_at is None:
        return False
    age = (timezone.now() - session.rotated_at).total_seconds()
    return str(session.previous_refresh_jti) == str(jti) and age <= settings.AUTH_REFRESH_REUSE_GRACE_SECONDS


def session_from_refresh(*, refresh_token: str) -> DeviceSession | None:
    """The live session a (valid, current) refresh token belongs to — for cookie-only sign-out."""
    try:
        payload = tokens.decode_token(refresh_token)
    except jwt.PyJWTError:
        return None
    if payload.get("typ") != "refresh":
        return None
    return (
        DeviceSession.objects.select_related("user")
        .filter(id=payload["sid"], refresh_jti=payload["jti"], revoked_at__isnull=True)
        .first()
    )


@transaction.atomic
def logout_session(*, session: DeviceSession) -> None:
    if session.revoked_at is None:
        session.revoked_at = timezone.now()
        session.save(update_fields=["revoked_at", "updated_at"])
        log_event(audit_constants.AUTHN_SESSION_REVOKED, user=session.user, metadata={"session_id": str(session.id)})
