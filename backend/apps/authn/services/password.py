"""
Password change (signed in) and password reset by e-mail (signed out).

- Change: current password required; every other device session is revoked, the current one stays.
- Reset: the request never reveals whether an address is registered; the link carries Django's
  single-use token (it embeds the password hash, so it dies once the password changes) and expires
  after PASSWORD_RESET_TIMEOUT. Completing it revokes every session.
- E-mail goes through the same SMTP settings as reminders: SMTP needs NOTIFY_EMAIL_ENABLED, while the
  console / locmem / file backends (local, tests) always deliver.
"""

from __future__ import annotations

import logging

from actlog import log_event
from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.db import transaction
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode

from apps.accounts.models import User
from apps.authn.services.auth import check_password_strength
from apps.authn.services.sessions import revoke_sessions
from apps.settings_app.services.data import confirm_password
from apps.utils import audit_constants, error_codes
from apps.utils.exceptions import BusinessRuleViolationError

logger = logging.getLogger(__name__)

RESET_COPY: dict[str, tuple[str, str]] = {
    "en": (
        "Reset your LedgerMind password",
        "Someone (hopefully you) asked to reset the password of {email}.\n"
        "Open this link within {minutes} minutes to choose a new one:\n{link}\n\n"
        "If it wasn't you, ignore this e-mail: your password stays the same.",
    ),
    "hy": (
        "LedgerMind գաղտնաբառի վերականգնում",
        "Ինչ-որ մեկը (հուսով ենք՝ դուք) խնդրել է վերականգնել {email} հաշվի գաղտնաբառը։\n"
        "Բացեք այս հղումը {minutes} րոպեի ընթացքում՝ նոր գաղտնաբառ ընտրելու համար․\n{link}\n\n"
        "Եթե դա դուք չէիք, անտեսեք այս նամակը․ ձեր գաղտնաբառը չի փոխվի։",
    ),
    "ru": (
        "Сброс пароля LedgerMind",
        "Кто-то (надеемся, вы) запросил сброс пароля для {email}.\n"
        "Откройте ссылку в течение {minutes} минут, чтобы задать новый пароль:\n{link}\n\n"
        "Если это были не вы, просто проигнорируйте письмо: пароль останется прежним.",
    ),
    "fa": (
        "بازیابی رمز عبور LedgerMind",
        "کسی (امیدواریم خودتان) درخواست بازیابی رمز عبور {email} را داده است.\n"
        "این لینک را تا {minutes} دقیقه باز کنید و رمز جدید انتخاب کنید:\n{link}\n\n"
        "اگر شما نبودید، این ایمیل را نادیده بگیرید؛ رمز عبورتان تغییری نمی‌کند.",
    ),
}


def email_ready() -> bool:
    return settings.NOTIFY_EMAIL_ENABLED or not settings.EMAIL_BACKEND.endswith("smtp.EmailBackend")


def reset_link(*, user: User, locale: str) -> str:
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    return f"{settings.FRONTEND_URL.rstrip('/')}/{locale}/reset-password?uid={uid}&token={token}"


@transaction.atomic
def change_password(*, user: User, current_password: str, new_password: str, current_session=None) -> int:
    confirm_password(user=user, password=current_password)
    check_password_strength(password=new_password, email=user.email, display_name=user.display_name, user=user)
    user.set_password(new_password)
    user.save(update_fields=["password"])
    revoked = revoke_sessions(user=user, keep=current_session)
    log_event(audit_constants.AUTHN_PASSWORD_CHANGED, user=user, metadata={"sessions_revoked": revoked})
    return revoked


def request_password_reset(*, email: str, locale: str | None = None) -> None:
    """Same response for every address (no account enumeration); mails only an active account."""
    from apps.authn.services.email_verification import may_email

    user = User.objects.filter(email__iexact=(email or "").strip(), is_active=True).first()
    if user is None or not may_email(user):  # unverified address while verification is required: no mail
        return
    lang = next((c for c in (locale, user.locale, "en") if c in RESET_COPY), "en")
    delivered = False
    if not email_ready():
        logger.warning("Password reset requested but e-mail is off (set NOTIFY_EMAIL_ENABLED + SMTP settings).")
    else:
        subject, body = RESET_COPY[lang]
        try:
            send_mail(
                subject=subject,
                message=body.format(email=user.email, minutes=settings.PASSWORD_RESET_TIMEOUT // 60, link=reset_link(user=user, locale=lang)),
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[user.email],
                fail_silently=False,
            )
            delivered = True
        except Exception as exc:  # SMTP down: the caller still gets 202; the audit trail keeps the outcome
            logger.warning("Password reset e-mail failed: %s", exc)
    log_event(audit_constants.AUTHN_PASSWORD_RESET_REQUESTED, user=user, metadata={"delivered": delivered})


@transaction.atomic
def reset_password(*, uid: str, token: str, new_password: str) -> int:
    try:
        pk = int(force_str(urlsafe_base64_decode(uid)))
    except (TypeError, ValueError, OverflowError):
        pk = None
    user = User.objects.select_for_update().filter(pk=pk, is_active=True).first() if pk else None
    if user is None or not default_token_generator.check_token(user, token):
        raise BusinessRuleViolationError(detail="This reset link is invalid or has expired.", code=error_codes.PASSWORD_RESET_INVALID)
    check_password_strength(password=new_password, email=user.email, display_name=user.display_name, user=user)
    user.set_password(new_password)
    user.save(update_fields=["password"])
    revoked = revoke_sessions(user=user)
    log_event(audit_constants.AUTHN_PASSWORD_RESET_COMPLETED, user=user, metadata={"sessions_revoked": revoked})
    return revoked
