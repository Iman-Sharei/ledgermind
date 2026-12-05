"""Reminder delivery pipeline: channels are optional, failures retry, every outcome is audited."""

import hashlib
import hmac
import json
from datetime import timedelta

import pytest
from actlog.models import ActLog
from django.core import mail
from django.utils import timezone

from apps.dues.models import Reminder
from apps.dues.services import notifications
from apps.dues.services.reminders import create_reminder
from apps.settings_app.models import UserSettings
from apps.utils import audit_constants


def _due(user, title="Pay rent", minutes=-1, **extra):
    return create_reminder(user=user, title=title, due_at=timezone.now() + timedelta(minutes=minutes), **extra)


class _Response:
    def __init__(self, status=200):
        self.status_code = status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


@pytest.mark.django_db
def test_without_channels_reminders_stay_in_app_only(user):
    due = _due(user)
    later = _due(user, title="Later", minutes=60 * 24)
    assert notifications.deliver_due_reminders() == {"delivered": 0, "failed": 0, "in_app_only": 1}
    due.refresh_from_db()
    later.refresh_from_db()
    assert due.notified_at is not None and later.notified_at is None
    assert mail.outbox == []


@pytest.mark.django_db
def test_email_respects_user_preference(user, other_user, settings):
    settings.NOTIFY_EMAIL_ENABLED = True
    _due(user)
    _due(other_user)
    UserSettings.objects.update_or_create(user=other_user, defaults={"notify_email": False})
    stats = notifications.deliver_due_reminders()
    assert stats["delivered"] == 1
    assert [m.to for m in mail.outbox] == [[user.email]] and "Pay rent" in mail.outbox[0].subject
    assert ActLog.objects.filter(action=audit_constants.DUES_REMINDER_NOTIFIED, user=user).exists()
    assert not Reminder.objects.filter(notified_at__isnull=True).exists()  # opted-out user: marked, not mailed


@pytest.mark.django_db
def test_webhook_is_signed_and_retried_then_given_up(user, settings, monkeypatch):
    settings.NOTIFY_WEBHOOK_URL = "https://hooks.example.test/ledgermind"
    settings.NOTIFY_WEBHOOK_SECRET = "s3cret"
    settings.NOTIFY_MAX_ATTEMPTS = 2
    calls = []

    def fake_post(url, content, headers, timeout):
        calls.append((url, content, headers))
        return _Response(500 if len(calls) <= 2 else 200)

    monkeypatch.setattr("httpx.post", fake_post)
    reminder = _due(user, note="landlord")
    assert notifications.deliver_due_reminders()["failed"] == 1
    reminder.refresh_from_db()
    assert (reminder.notified_at, reminder.notify_attempts) == (None, 1)  # will retry
    notifications.deliver_due_reminders()
    reminder.refresh_from_db()
    assert reminder.notified_at is not None and reminder.notify_attempts == 2  # gave up after the max
    assert notifications.deliver_due_reminders()["failed"] == 0 and len(calls) == 2

    url, body, headers = calls[0]
    payload = json.loads(body)
    assert payload["event"] == "reminder.due" and payload["reminder"]["note"] == "landlord"
    expected = "sha256=" + hmac.new(b"s3cret", body, hashlib.sha256).hexdigest()
    assert headers["X-LedgerMind-Signature"] == expected
    assert ActLog.objects.filter(action=audit_constants.DUES_REMINDER_NOTIFY_FAILED).count() == 2


@pytest.mark.django_db
def test_done_reminders_are_never_sent(user, settings):
    settings.NOTIFY_EMAIL_ENABLED = True
    _due(user, is_done=True)
    assert notifications.deliver_due_reminders() == {"delivered": 0, "failed": 0, "in_app_only": 0}
    assert mail.outbox == []
