"""
E-mail verification (sign-up) and e-mail change (ADR 0004).

- Links carry a signed, expiring token bound to the user *and* the address, so a link for an old address
  dies once the address changes, and a change link only ever sets the address it was sent to.
- Change: needs the password; the link goes to the NEW address, the old one is told afterwards; completing
  it marks the address verified and signs out the other devices.
- E-mail off (no SMTP configured): sign-up still works (`verification_sent: false`, the account stays
  unverified and fully usable); an address change is refused with `email_delivery_unavailable`, because an
  unverified switch would let a typo or a thief take the account's reset e-mails.
"""

from __future__ import annotations

import logging

from actlog import log_event
from django.conf import settings
from django.core import signing
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.authn.services.password import email_ready
from apps.utils import audit_constants, error_codes
from apps.utils.exceptions import BusinessRuleViolationError, ConflictError, ServiceUnavailableError

logger = logging.getLogger(__name__)

_VERIFY_SALT = "authn.email-verify"
_CHANGE_SALT = "authn.email-change"

COPY: dict[str, dict[str, tuple[str, str]]] = {
    "verify": {
        "en": ("Confirm your LedgerMind e-mail", "Open this link to confirm {email}:\n{link}\n\nIf you did not sign up, ignore this e-mail."),
        "hy": ("Հաստատեք ձեր LedgerMind էլ. փոստը", "Բացեք այս հղումը՝ {email} հասցեն հաստատելու համար․\n{link}\n\nԵթե դուք չեք գրանցվել, անտեսեք այս նամակը։"),
        "ru": ("Подтвердите e-mail в LedgerMind", "Откройте ссылку, чтобы подтвердить {email}:\n{link}\n\nЕсли вы не регистрировались, проигнорируйте письмо."),
        "fa": ("تأیید ایمیل LedgerMind", "برای تأیید {email} این لینک را باز کنید:\n{link}\n\nاگر ثبت‌نام نکرده‌اید، این ایمیل را نادیده بگیرید."),
    },
    "change": {
        "en": ("Confirm your new LedgerMind e-mail", "Open this link to make {email} your sign-in address:\n{link}\n\nIf you did not ask for this, ignore this e-mail."),
        "hy": ("Հաստատեք նոր էլ. փոստը", "Բացեք այս հղումը, որպեսզի {email}-ը դառնա ձեր մուտքի հասցեն․\n{link}\n\nԵթե դուք չեք խնդրել, անտեսեք։"),
        "ru": ("Подтвердите новый e-mail", "Откройте ссылку, чтобы {email} стал адресом для входа:\n{link}\n\nЕсли вы этого не просили, проигнорируйте письмо."),
        "fa": ("تأیید ایمیل جدید", "برای اینکه {email} نشانی ورود شما شود، این لینک را باز کنید:\n{link}\n\nاگر شما درخواست نداده‌اید، نادیده بگیرید."),
    },
    "changed": {
        "en": ("Your LedgerMind e-mail was changed", "The sign-in address of your account is now {email}. If this was not you, reset your password now."),
        "hy": ("Ձեր էլ. փոստը փոխվել է", "Ձեր հաշվի մուտքի հասցեն այժմ {email} է։ Եթե դա դուք չէիք, անմիջապես վերականգնեք գաղտնաբառը։"),
        "ru": ("E-mail в LedgerMind изменён", "Адрес для входа теперь {email}. Если это были не вы, сразу сбросьте пароль."),
        "fa": ("ایمیل LedgerMind تغییر کرد", "نشانی ورود حساب شما اکنون {email} است. اگر شما نبودید، همین حالا رمز را بازیابی کنید."),
    },
}


def _lang(user: User) -> str:
    return user.locale if user.locale in COPY["verify"] else "en"


def _link(path: str, token: str, lang: str) -> str:
    return f"{settings.FRONTEND_URL.rstrip('/')}/{lang}/{path}?token={token}"


def _send(kind: str, *, user: User, to: str, link: str = "") -> bool:
    subject, body = COPY[kind][_lang(user)]
    try:
        send_mail(subject=subject, message=body.format(email=to, link=link), from_email=settings.DEFAULT_FROM_EMAIL, recipient_list=[to])
        return True
    except Exception as exc:  # SMTP down: the caller decides; the audit trail keeps the outcome
        logger.warning("Account e-mail (%s) failed: %s", kind, type(exc).__name__)
        return False


def may_email(user: User) -> bool:
    """Account e-mails (reminders, reset links) go only to verified addresses when verification is required."""
    return not settings.EMAIL_VERIFICATION_REQUIRED or user.email_verified


def send_verification(*, user: User) -> bool:
    if user.email_verified:
        return False
    if not email_ready():
        logger.warning("E-mail verification skipped: e-mail delivery is off (NOTIFY_EMAIL_ENABLED + SMTP).")
        return False
    token = signing.dumps({"uid": user.id, "email": user.email.lower()}, salt=_VERIFY_SALT)
    sent = _send("verify", user=user, to=user.email, link=_link("verify-email", token, _lang(user)))
    log_event(audit_constants.AUTHN_EMAIL_VERIFICATION_SENT, user=user, metadata={"delivered": sent})
    return sent


def resend_verification(*, user: User) -> bool:
    if user.email_verified:
        raise ConflictError(detail="This address is already confirmed.", code=error_codes.EMAIL_ALREADY_VERIFIED)
    if not email_ready():
        raise ServiceUnavailableError(detail="E-mail is not available right now.", code=error_codes.EMAIL_DELIVERY_UNAVAILABLE)
    return send_verification(user=user)


def _load(token: str, *, salt: str, max_age: int) -> dict:
    try:
        data = signing.loads(token or "", salt=salt, max_age=max_age)
    except signing.BadSignature as exc:
        raise BusinessRuleViolationError(detail="This link is invalid or has expired.", code=error_codes.EMAIL_VERIFY_INVALID) from exc
    if not isinstance(data, dict):
        raise BusinessRuleViolationError(detail="This link is invalid or has expired.", code=error_codes.EMAIL_VERIFY_INVALID)
    return data


@transaction.atomic
def verify_email(*, token: str) -> User:
    data = _load(token, salt=_VERIFY_SALT, max_age=settings.EMAIL_VERIFY_TTL_SECONDS)
    user = User.objects.select_for_update().filter(id=data.get("uid"), is_active=True).first()
    if user is None or user.email.lower() != str(data.get("email", "")).lower():
        raise BusinessRuleViolationError(detail="This link is invalid or has expired.", code=error_codes.EMAIL_VERIFY_INVALID)
    if not user.email_verified:
        user.email_verified_at = timezone.now()
        user.save(update_fields=["email_verified_at", "updated_at"])
        log_event(audit_constants.AUTHN_EMAIL_VERIFIED, user=user, metadata={"user_id": user.id})
    return user


def request_email_change(*, user: User, new_email: str, password: str) -> None:
    from apps.settings_app.services.data import confirm_password

    confirm_password(user=user, password=password)
    new_email = (new_email or "").strip().lower()
    if new_email == user.email.lower():
        raise BusinessRuleViolationError(detail="That is already your address.", code=error_codes.EMAIL_UNCHANGED)
    if User.objects.filter(email__iexact=new_email).exclude(id=user.id).exists():
        raise ConflictError(detail="Email already registered.", code=error_codes.EMAIL_TAKEN)
    if not email_ready():
        raise ServiceUnavailableError(detail="E-mail is not available right now.", code=error_codes.EMAIL_DELIVERY_UNAVAILABLE)
    token = signing.dumps({"uid": user.id, "old": user.email.lower(), "new": new_email}, salt=_CHANGE_SALT)
    sent = _send("change", user=user, to=new_email, link=_link("confirm-email", token, _lang(user)))
    log_event(audit_constants.AUTHN_EMAIL_CHANGE_REQUESTED, user=user, metadata={"delivered": sent})
    if not sent:
        raise ServiceUnavailableError(detail="E-mail is not available right now.", code=error_codes.EMAIL_DELIVERY_UNAVAILABLE)


def confirm_email_change(*, token: str) -> User:
    from apps.authn.services.sessions import revoke_sessions

    data = _load(token, salt=_CHANGE_SALT, max_age=settings.EMAIL_CHANGE_TTL_SECONDS)
    try:
        with transaction.atomic():
            user = User.objects.select_for_update().filter(id=data.get("uid"), is_active=True).first()
            # Bound to the address it replaced: a second link (or one for an old address) cannot apply.
            if user is None or user.email.lower() != str(data.get("old", "")).lower():
                raise BusinessRuleViolationError(detail="This link is invalid or has expired.", code=error_codes.EMAIL_VERIFY_INVALID)
            old = user.email
            user.email = str(data["new"])
            user.email_verified_at = timezone.now()
            user.save(update_fields=["email", "email_verified_at", "updated_at"])
            revoked = revoke_sessions(user=user)
    except IntegrityError as exc:  # someone registered the address meanwhile
        raise ConflictError(detail="Email already registered.", code=error_codes.EMAIL_TAKEN) from exc
    log_event(audit_constants.AUTHN_EMAIL_CHANGED, user=user, metadata={"sessions_revoked": revoked})
    if email_ready():
        _send("changed", user=user, to=old)
    return user
