"""
Reminder delivery pipeline (beat every 5 min): due reminders → configured channels.

Reminders are always visible in-app. Channels only push them out once the operator configures them:
- e-mail:   NOTIFY_EMAIL_ENABLED + SMTP settings (per user: UserSettings.notify_email);
- webhook:  NOTIFY_WEBHOOK_URL (+ NOTIFY_WEBHOOK_SECRET → `X-LedgerMind-Signature: sha256=<hmac>`),
            a generic hook for any push / SMS / chat provider;
- push:     WEBPUSH_VAPID_PRIVATE_KEY → the user's subscribed browsers (apps.settings_app.services.webpush).
A failing channel is retried on the next run up to NOTIFY_MAX_ATTEMPTS; every outcome is audited.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
from datetime import timedelta

from actlog import log_event
from django.conf import settings
from django.core.mail import send_mail
from django.db.models import F
from django.utils import timezone

from apps.dues.models import Reminder
from apps.settings_app.models import PushSubscription
from apps.settings_app.services import webpush
from apps.utils import audit_constants

logger = logging.getLogger(__name__)


def configured_channels() -> list[str]:
    channels = []
    if settings.NOTIFY_EMAIL_ENABLED:
        channels.append("email")
    if settings.NOTIFY_WEBHOOK_URL:
        channels.append("webhook")
    if webpush.enabled():
        channels.append("push")
    return channels


def _wants_email(reminder: Reminder) -> bool:
    from apps.authn.services.email_verification import may_email

    prefs = getattr(reminder.user, "app_settings", None)
    return bool(reminder.user.email) and (prefs is None or prefs.notify_email) and may_email(reminder.user)


def _send_email(reminder: Reminder) -> None:
    due = timezone.localtime(reminder.due_at).strftime("%Y-%m-%d %H:%M")
    body = f"{reminder.title}\n{due}\n\n{reminder.note}".strip()
    send_mail(
        subject=f"LedgerMind: {reminder.title}"[:150],
        message=body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[reminder.user.email],
        fail_silently=False,
    )


def sign(body: bytes) -> str:
    return "sha256=" + hmac.new(settings.NOTIFY_WEBHOOK_SECRET.encode(), body, hashlib.sha256).hexdigest()


def webhook_payload(reminder: Reminder) -> dict:
    return {
        "event": "reminder.due",
        "reminder": {"id": reminder.id, "title": reminder.title, "note": reminder.note, "due_at": reminder.due_at.isoformat()},
        "user": {"id": reminder.user_id, "email": reminder.user.email, "locale": reminder.user.locale},
    }


def post_webhook(payload: dict) -> None:
    import httpx

    body = json.dumps(payload, ensure_ascii=False).encode()
    headers = {"Content-Type": "application/json", "User-Agent": "LedgerMind-Notify/1"}
    if settings.NOTIFY_WEBHOOK_SECRET:
        headers["X-LedgerMind-Signature"] = sign(body)
    response = httpx.post(settings.NOTIFY_WEBHOOK_URL, content=body, headers=headers, timeout=settings.NOTIFY_WEBHOOK_TIMEOUT_SECONDS)
    response.raise_for_status()


def push_payload(reminder: Reminder) -> dict:
    due = timezone.localtime(reminder.due_at).strftime("%Y-%m-%d %H:%M")
    return {"title": reminder.title[:120], "body": due, "url": "/reminders", "tag": f"reminder-{reminder.id}"}


def _send_push(reminder: Reminder) -> None:
    counts = webpush.notify_user(reminder.user, push_payload(reminder))
    if counts["failed"] and not counts["sent"]:
        raise ConnectionError("no device accepted the push")  # retried on the next run


def _deliver(reminder: Reminder, channels: list[str]) -> tuple[list[str], list[str]]:
    sent, failed = [], []
    senders = {"email": _send_email, "webhook": lambda r: post_webhook(webhook_payload(r)), "push": _send_push}
    for channel in channels:
        if channel == "email" and not _wants_email(reminder):
            continue
        if channel == "push" and not PushSubscription.objects.filter(user_id=reminder.user_id).exists():
            continue
        try:
            senders[channel](reminder)
            sent.append(channel)
        except Exception as exc:  # one bad channel must not block the others / the batch
            logger.warning("Reminder %s %s delivery failed: %s", reminder.id, channel, exc)
            failed.append(channel)
    return sent, failed


def deliver_due_reminders(*, now=None, limit: int = 500) -> dict:
    now = now or timezone.now()
    channels = configured_channels()
    due = (
        Reminder.objects.filter(
            is_done=False,
            notified_at__isnull=True,
            notify_attempts__lt=settings.NOTIFY_MAX_ATTEMPTS,
            due_at__lte=now + timedelta(minutes=settings.NOTIFY_LEAD_MINUTES),
        )
        .select_related("user", "user__app_settings")
        .order_by("due_at")[:limit]
    )
    stats = {"delivered": 0, "failed": 0, "in_app_only": 0}
    for reminder in due:
        if not channels:  # nothing to push to: the reminder stays visible in-app
            Reminder.objects.filter(id=reminder.id).update(notified_at=now)
            stats["in_app_only"] += 1
            continue
        sent, failed = _deliver(reminder, channels)
        attempts = reminder.notify_attempts + 1
        if failed and attempts < settings.NOTIFY_MAX_ATTEMPTS:
            Reminder.objects.filter(id=reminder.id).update(notify_attempts=F("notify_attempts") + 1)
        else:
            Reminder.objects.filter(id=reminder.id).update(notified_at=now, notify_attempts=attempts)
        if sent:
            stats["delivered"] += 1
            log_event(audit_constants.DUES_REMINDER_NOTIFIED, user=reminder.user, metadata={"reminder_id": reminder.id, "channels": sent})
        if failed:
            stats["failed"] += 1
            log_event(
                audit_constants.DUES_REMINDER_NOTIFY_FAILED,
                user=reminder.user,
                metadata={"reminder_id": reminder.id, "channels": failed, "attempt": attempts},
            )
    return stats
