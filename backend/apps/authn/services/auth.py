from django.contrib.auth import authenticate
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.authn.models import DeviceSession
from apps.authn.services import tokens
from apps.utils import error_codes
from apps.utils.exceptions import AppError, ConflictError


@transaction.atomic
def register_user(*, email: str, password: str, display_name: str = "", user_agent: str = "") -> dict:
    email = email.lower().strip()
    if User.objects.filter(email__iexact=email).exists():
        raise ConflictError(detail="Email already registered.", code=error_codes.EMAIL_TAKEN)
    user = User.objects.create_user(email=email, password=password, display_name=display_name)
    from apps.ledger.services.categories import seed_default_categories

    seed_default_categories(user=user)
    return create_session_tokens(user=user, user_agent=user_agent)


@transaction.atomic
def login_user(*, email: str, password: str, user_agent: str = "") -> dict:
    user = authenticate(username=email.lower().strip(), password=password)
    if user is None:
        raise AppError("Invalid email or password.", code=error_codes.INVALID_CREDENTIALS)
    return create_session_tokens(user=user, user_agent=user_agent)


def create_session_tokens(*, user: User, user_agent: str = "") -> dict:
    session = DeviceSession.objects.create(user=user, user_agent=user_agent[:255])
    access = tokens.issue_access_token(user_id=user.id, session_id=session.id, jti=session.access_jti)
    refresh = tokens.issue_refresh_token(user_id=user.id, session_id=session.id, jti=session.refresh_jti)
    return {"access": access, "refresh": refresh, "user_id": user.id}


@transaction.atomic
def refresh_session(*, refresh_token: str) -> dict:
    try:
        payload = tokens.decode_token(refresh_token)
    except Exception as exc:
        raise AppError("Invalid refresh token.", code=error_codes.UNAUTHORIZED) from exc
    if payload.get("typ") != "refresh":
        raise AppError("Invalid refresh token.", code=error_codes.UNAUTHORIZED)
    session = (
        DeviceSession.objects.select_for_update()
        .filter(id=payload["sid"], refresh_jti=payload["jti"], revoked_at__isnull=True)
        .first()
    )
    if session is None:
        raise AppError("Session revoked or missing.", code=error_codes.UNAUTHORIZED)
    import uuid

    session.access_jti = uuid.uuid4()
    session.refresh_jti = uuid.uuid4()
    session.save(update_fields=["access_jti", "refresh_jti", "updated_at"])
    access = tokens.issue_access_token(user_id=session.user_id, session_id=session.id, jti=session.access_jti)
    refresh = tokens.issue_refresh_token(user_id=session.user_id, session_id=session.id, jti=session.refresh_jti)
    return {"access": access, "refresh": refresh, "user_id": session.user_id}


@transaction.atomic
def logout_session(*, session: DeviceSession) -> None:
    if session.revoked_at is None:
        session.revoked_at = timezone.now()
        session.save(update_fields=["revoked_at", "updated_at"])
