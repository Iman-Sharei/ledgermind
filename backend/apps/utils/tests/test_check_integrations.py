"""`manage.py check_integrations`: every optional service is listed, misconfigurations fail the gate, no secrets printed."""

from io import StringIO

import pytest
from django.core.management import call_command

from apps.settings_app.services import webpush


def _run(*args) -> tuple[int, str]:
    out, err = StringIO(), StringIO()
    try:
        call_command("check_integrations", *args, stdout=out, stderr=err)
        code = 0
    except SystemExit as exc:
        code = exc.code
    return code, out.getvalue() + err.getvalue()


@pytest.mark.django_db
def test_lists_every_integration_and_passes_when_all_off():
    code, text = _run()
    assert code == 0, text
    for name in (
        "OpenAI", "Reminder e-mail", "Browser notifications (Web Push)", "Billing", "Celery broker",
        "Error tracking (Sentry)", "Prometheus metrics", "Ops alerts", "Whole-database backups", "E-mail verification required",
    ):
        assert name in text


@pytest.mark.django_db
def test_valid_push_and_ops_config_pass(settings, monkeypatch):
    private, _ = webpush.generate_vapid_keys()
    settings.WEBPUSH_VAPID_PRIVATE_KEY = private
    settings.WEBPUSH_VAPID_SUBJECT = "mailto:ops@example.com"
    settings.OPS_ALERT_WEBHOOK_URL = "https://hooks.example.com/ops"
    calls = []

    class _Res:
        def raise_for_status(self):
            return None

    monkeypatch.setattr("httpx.post", lambda url, **kw: calls.append((url, kw["json"])) or _Res())
    code, text = _run("--ping")
    assert code == 0, text
    assert "✔  Browser notifications (Web Push)" in text
    assert "✔  Ops alerts (failed background jobs)" in text and "webhook accepted a ping" in text
    assert calls == [("https://hooks.example.com/ops", {"source": "ledgermind", "topic": "ping"})]


@pytest.mark.django_db
def test_misconfigurations_fail_the_gate(settings, monkeypatch):
    settings.WEBPUSH_VAPID_PRIVATE_KEY = "not-a-key"
    settings.WEBPUSH_VAPID_SUBJECT = "ops@example.com"  # no mailto:
    settings.METRICS_ENABLED = True
    settings.METRICS_TOKEN = ""
    settings.EMAIL_VERIFICATION_REQUIRED = True
    settings.NOTIFY_EMAIL_ENABLED = False
    settings.EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    settings.DB_BACKUP_ENABLED = True
    settings.BACKUP_ENCRYPTION_KEY = ""
    settings.BILLING_ENABLED = True
    settings.BILLING_PROVIDER = "generic"
    settings.BILLING_API_KEY = "rk_live_do-not-print"
    monkeypatch.setattr("apps.settings_app.services.cloud_backup.is_local_storage", lambda: False)
    code, text = _run()
    assert code == 1
    for problem in (
        "not a P-256 key", "WEBPUSH_VAPID_SUBJECT must be", "METRICS_TOKEN is empty", "no one can verify",
        "the backup is refused", "only used with BILLING_PROVIDER=stripe",
    ):
        assert problem in text, problem


@pytest.mark.django_db
def test_secrets_are_never_printed(settings):
    settings.SENTRY_DSN = "https://publickey-s3cr3t@o0.ingest.sentry.io/1"
    settings.METRICS_ENABLED = True
    settings.METRICS_TOKEN = "metrics-s3cr3t"
    settings.OPS_ALERT_WEBHOOK_URL = "https://hooks.example.com/ops-s3cr3t"
    settings.BILLING_ENABLED = True
    settings.BILLING_PROVIDER = "stripe"
    settings.BILLING_API_KEY = "rk_live_s3cr3t"
    settings.WEBPUSH_VAPID_PRIVATE_KEY, _ = webpush.generate_vapid_keys()
    settings.WEBPUSH_VAPID_SUBJECT = "mailto:ops@example.com"
    _, text = _run()
    assert "s3cr3t" not in text
    assert settings.WEBPUSH_VAPID_PRIVATE_KEY not in text
