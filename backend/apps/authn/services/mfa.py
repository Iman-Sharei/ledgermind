"""
Two-step sign-in with an authenticator app (TOTP, RFC 6238; stdlib only) — ADR 0004.

- Opt-in for users (setup → confirm with a first code → 10 one-time recovery codes shown once); required for
  the admin site (`ADMIN_REQUIRE_2FA`). Disabling needs the password and a current code.
- Sign-in: when the account has an active device, `login_user` answers `{mfa_required, mfa_token}` instead of
  tokens; `complete_login` exchanges that short-lived signed token + a code for the session.
- A code (time step) is accepted once (`last_used_step`); ±1 step of clock drift is tolerated; wrong codes
  count towards the same progressive lock as passwords (keyed by the user).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote, urlencode

from actlog import log_event
from django.conf import settings
from django.core import signing
from django.db import transaction
from django.utils import timezone

from apps.authn.models import TOTPDevice
from apps.authn.services import lockout
from apps.utils import audit_constants, error_codes
from apps.utils.exceptions import BusinessRuleViolationError, ConflictError, UnauthorizedError

STEP_SECONDS = 30
DIGITS = 6
DRIFT_STEPS = 1
RECOVERY_CODES = 10
_MFA_SALT = "authn.mfa-login"


# ---------------------------------------------------------------- RFC 4226 / 6238


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _key(secret: str) -> bytes:
    return base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)


def hotp(key: bytes, counter: int, *, digits: int = DIGITS) -> str:
    mac = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = mac[-1] & 0x0F
    code = (struct.unpack(">I", mac[offset : offset + 4])[0] & 0x7FFFFFFF) % (10**digits)
    return f"{code:0{digits}d}"


def code_at(secret: str, at: float) -> str:
    return hotp(_key(secret), int(at // STEP_SECONDS))


def matching_step(secret: str, code: str, *, now: float | None = None) -> int | None:
    code = (code or "").strip().replace(" ", "")
    if not (code.isdigit() and len(code) == DIGITS):
        return None
    current = int((now if now is not None else time.time()) // STEP_SECONDS)
    key = _key(secret)
    for step in range(current - DRIFT_STEPS, current + DRIFT_STEPS + 1):
        if hmac.compare_digest(hotp(key, step), code):
            return step
    return None


def provisioning_uri(*, secret: str, email: str) -> str:
    issuer = settings.TOTP_ISSUER
    query = urlencode({"secret": secret, "issuer": issuer, "digits": DIGITS, "period": STEP_SECONDS, "algorithm": "SHA1"})
    return f"otpauth://totp/{quote(issuer)}:{quote(email)}?{query}"


# ---------------------------------------------------------------- recovery codes


def _hash_recovery(code: str) -> str:
    normalized = code.strip().lower().replace("-", "").replace(" ", "")
    return hashlib.sha256(f"{settings.SECRET_KEY}:recovery:{normalized}".encode()).hexdigest()


def _new_recovery_codes() -> tuple[list[str], list[str]]:
    plain = []
    for _ in range(RECOVERY_CODES):
        raw = base64.b32encode(secrets.token_bytes(5)).decode().lower()  # 8 chars, 40 bits
        plain.append(f"{raw[:4]}-{raw[4:]}")
    return plain, [_hash_recovery(c) for c in plain]


# ---------------------------------------------------------------- device lifecycle


def active_device(user) -> TOTPDevice | None:
    device = TOTPDevice.objects.filter(user=user).first()
    return device if device is not None and device.is_active else None


def is_enabled(user) -> bool:
    return active_device(user) is not None


def status(user) -> dict:
    device = TOTPDevice.objects.filter(user=user).first()
    active = device is not None and device.is_active
    return {
        "enabled": active,
        "confirmed_at": device.confirmed_at if active else None,
        "recovery_codes_left": len(device.recovery_codes) if active else 0,
    }


@transaction.atomic
def begin_setup(*, user) -> dict:
    if is_enabled(user):
        raise ConflictError(detail="Two-step sign-in is already on.", code=error_codes.MFA_ALREADY_ENABLED)
    secret = new_secret()
    TOTPDevice.objects.update_or_create(user=user, defaults={"secret": secret, "confirmed_at": None, "last_used_step": 0, "recovery_codes": []})
    return {"secret": secret, "otpauth_uri": provisioning_uri(secret=secret, email=user.email)}


@transaction.atomic
def confirm_setup(*, user, code: str) -> list[str]:
    device = TOTPDevice.objects.select_for_update().filter(user=user).first()
    if device is None:
        raise BusinessRuleViolationError(detail="Start the setup first.", code=error_codes.MFA_SETUP_REQUIRED)
    if device.is_active:
        raise ConflictError(detail="Two-step sign-in is already on.", code=error_codes.MFA_ALREADY_ENABLED)
    step = matching_step(device.secret, code)
    if step is None:
        raise BusinessRuleViolationError(detail="That code is not valid.", code=error_codes.MFA_INVALID_CODE)
    plain, hashed = _new_recovery_codes()
    device.confirmed_at = timezone.now()
    device.last_used_step = step
    device.recovery_codes = hashed
    device.save(update_fields=["confirmed_at", "last_used_step", "recovery_codes", "updated_at"])
    log_event(audit_constants.AUTHN_MFA_ENABLED, user=user, metadata={"recovery_codes": len(hashed)})
    return plain


def _consume(device: TOTPDevice, code: str) -> str | None:
    """'totp' / 'recovery' when the code is accepted (and burned), else None. Caller holds the row lock."""
    step = matching_step(device.secret, code)
    if step is not None and step > device.last_used_step:
        device.last_used_step = step
        device.save(update_fields=["last_used_step", "updated_at"])
        return "totp"
    digest = _hash_recovery(code or "")
    if any(hmac.compare_digest(digest, h) for h in device.recovery_codes):
        device.recovery_codes = [h for h in device.recovery_codes if not hmac.compare_digest(digest, h)]
        device.save(update_fields=["recovery_codes", "updated_at"])
        return "recovery"
    return None


def verify_user_code(*, user, code: str) -> str | None:
    """Check (and burn) a code for an active device; None when wrong or no device."""
    with transaction.atomic():
        device = TOTPDevice.objects.select_for_update().filter(user=user, confirmed_at__isnull=False).first()
        kind = _consume(device, code) if device is not None else None
    if kind == "recovery":
        log_event(audit_constants.AUTHN_MFA_RECOVERY_CODE_USED, user=user, metadata={"left": len(device.recovery_codes)})
    return kind


def disable(*, user, password: str, code: str) -> None:
    from apps.settings_app.services.data import confirm_password

    confirm_password(user=user, password=password)
    if not is_enabled(user):
        raise BusinessRuleViolationError(detail="Two-step sign-in is off.", code=error_codes.MFA_NOT_ENABLED)
    if verify_user_code(user=user, code=code) is None:
        raise BusinessRuleViolationError(detail="That code is not valid.", code=error_codes.MFA_INVALID_CODE)
    TOTPDevice.objects.filter(user=user).delete()
    log_event(audit_constants.AUTHN_MFA_DISABLED, user=user, metadata={})


# ---------------------------------------------------------------- sign-in challenge


def issue_challenge(*, user) -> str:
    log_event(audit_constants.AUTHN_MFA_CHALLENGED, user=user, metadata={"user_id": user.id})
    return signing.dumps({"uid": user.id, "n": secrets.token_hex(8)}, salt=_MFA_SALT)


def complete_login(*, mfa_token: str, code: str, user_agent: str = "") -> dict:
    from apps.accounts.models import User
    from apps.authn.services.auth import create_session_tokens

    try:
        data = signing.loads(mfa_token, salt=_MFA_SALT, max_age=settings.MFA_TOKEN_TTL_SECONDS)
    except signing.BadSignature as exc:  # includes SignatureExpired
        raise UnauthorizedError(detail="Sign in again.", code=error_codes.MFA_TOKEN_INVALID) from exc
    user = User.objects.filter(id=data.get("uid"), is_active=True).first()
    if user is None:
        raise UnauthorizedError(detail="Sign in again.", code=error_codes.MFA_TOKEN_INVALID)
    subject = lockout.subject_key(f"mfa:{user.id}")
    lockout.ensure_not_locked(subject)
    kind = verify_user_code(user=user, code=code)
    if kind is None:
        lockout.register_failure(subject, scope="mfa")
        log_event(audit_constants.AUTHN_MFA_FAILED, user=user, metadata={"user_id": user.id})
        raise UnauthorizedError(detail="That code is not valid.", code=error_codes.MFA_INVALID_CODE)
    lockout.clear_failures(subject)
    with transaction.atomic():
        result = create_session_tokens(user=user, user_agent=user_agent)
    log_event(audit_constants.AUTHN_LOGIN_SUCCEEDED, user=user, metadata={"user_id": user.id, "mfa": kind})
    return result
