"""
`python manage.py check_integrations [--ping]` — which optional services are configured, and do they answer?

Without --ping nothing leaves the machine. With --ping each configured integration gets one cheap
probe; the command exits 1 when a configured integration fails (use it as a deploy gate).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from collections.abc import Callable

from django.conf import settings
from django.core.management.base import BaseCommand


@dataclass
class Integration:
    name: str
    configured: bool
    detail: str
    when_off: str
    ping: Callable[[], str] | None = None
    problems: list[str] = field(default_factory=list)


def _ping_openai() -> str:
    from openai import OpenAI

    client = OpenAI(api_key=settings.OPENAI_API_KEY, base_url=settings.OPENAI_BASE_URL or None, timeout=10)
    return f"{len(client.models.list().data)} models visible"


def _ping_email() -> str:
    from django.core.mail import get_connection

    connection = get_connection(fail_silently=False)
    connection.open()
    connection.close()
    return "SMTP connection opened"


def _ping_webhook() -> str:
    from apps.dues.services.notifications import post_webhook

    post_webhook({"event": "ping", "source": "check_integrations"})
    return "webhook accepted a signed ping"


def _ping_backups() -> str:
    from django.core.files.base import ContentFile
    from django.core.files.storage import storages

    storage = storages["backups"]
    name = storage.save("healthchecks/probe.txt", ContentFile(b"ok"))
    storage.delete(name)
    return "write + delete succeeded"


def _ping_fx() -> str:
    from apps.ledger.services.fx import fetch_rates

    return f"{len(fetch_rates('EUR'))} EUR rates returned"


def _ping_broker() -> str:
    from config.celery import app

    with app.connection_for_write() as conn:
        conn.ensure_connection(max_retries=1)
    return "broker reachable"


def _ping_pg_tools() -> str:
    from apps.utils.services.db_backup import _tool

    _tool("pg_dump"), _tool("pg_restore")
    return "pg_dump / pg_restore match the server's major version"


def _ping_ops() -> str:
    import httpx

    httpx.post(settings.OPS_ALERT_WEBHOOK_URL, json={"source": "ledgermind", "topic": "ping"}, timeout=5).raise_for_status()
    return "webhook accepted a ping"


def _push() -> Integration:
    from apps.settings_app.services import webpush

    subject = settings.WEBPUSH_VAPID_SUBJECT
    item = Integration(
        "Browser notifications (Web Push)",
        bool(settings.WEBPUSH_VAPID_PRIVATE_KEY),
        f"VAPID subject {subject or 'MISSING'}, {len(settings.WEBPUSH_ALLOWED_HOSTS)} allowed push services",
        "reminders reach in-app / e-mail / webhook only",
    )
    if item.configured:
        try:
            webpush.b64u_encode(webpush._public_bytes(webpush._vapid_private_key()))
        except ValueError:
            item.problems.append("WEBPUSH_VAPID_PRIVATE_KEY is not a P-256 key (generate one: manage.py webpush_keys)")
        if not subject.startswith(("mailto:", "https://")):
            item.problems.append("WEBPUSH_VAPID_SUBJECT must be a mailto: or https:// contact (push stays off without it)")
    return item


def _ops_items(local_backups: bool) -> list[Integration]:
    from apps.authn.services.password import email_ready

    metrics = Integration(
        "Prometheus metrics",
        settings.METRICS_ENABLED,
        "/api/metrics/ (bearer METRICS_TOKEN)" + (", multi-process" if os.getenv("PROMETHEUS_MULTIPROC_DIR") else ""),
        "no /api/metrics/ (404)",
    )
    if metrics.configured and not settings.METRICS_TOKEN:
        metrics.problems.append("METRICS_TOKEN is empty: /api/metrics/ stays 404")
    db_backup = Integration(
        "Whole-database backups",
        settings.DB_BACKUP_ENABLED,
        f"daily pg_dump to backup storage, newest {settings.DB_BACKUP_KEEP} kept, encryption {'on' if settings.BACKUP_ENCRYPTION_KEY else 'off'}",
        "no automatic database backup (run manage.py db_backup by hand, or back up the volume)",
        _ping_pg_tools,
    )
    if db_backup.configured and not local_backups and not settings.BACKUP_ENCRYPTION_KEY:
        db_backup.problems.append("remote storage needs BACKUP_ENCRYPTION_KEY (the backup is refused until it is set)")
    verification = Integration(
        "E-mail verification required",
        settings.EMAIL_VERIFICATION_REQUIRED,
        "account e-mails go to verified addresses only",
        "e-mails go to the address on file (verification is offered, not required)",
    )
    if verification.configured and not email_ready():
        verification.problems.append("e-mail delivery is off, so no one can verify: set NOTIFY_EMAIL_ENABLED + SMTP")
    return [
        Integration(
            "Error tracking (Sentry)",
            bool(settings.SENTRY_DSN),
            f"environment {settings.SENTRY_ENVIRONMENT}, traces {settings.SENTRY_TRACES_SAMPLE_RATE:g}",
            "errors are only in the logs",
        ),
        metrics,
        Integration(
            "Ops alerts (failed background jobs)",
            bool(settings.OPS_ALERT_WEBHOOK_URL),
            f"one alert per job per {settings.OPS_ALERT_COOLDOWN_SECONDS} s",
            "failed jobs are only in the logs / Sentry",
            _ping_ops,
        ),
        db_backup,
        verification,
    ]


def integrations() -> list[Integration]:
    from apps.settings_app.services.cloud_backup import is_local_storage

    local_backups = is_local_storage()
    backups = Integration(
        name="Backup storage",
        configured=True,
        detail=f"{settings.STORAGES['backups']['BACKEND'].rsplit('.', 1)[-1]}; encryption {'on' if settings.BACKUP_ENCRYPTION_KEY else 'off'}",
        when_off="",
        ping=_ping_backups,
    )
    if not local_backups and not settings.BACKUP_ENCRYPTION_KEY:
        backups.problems.append("remote storage needs BACKUP_ENCRYPTION_KEY (backups are refused until it is set)")
    tracing = os.getenv("LANGSMITH_TRACING", "").lower() in ("1", "true") and bool(os.getenv("LANGSMITH_API_KEY"))
    billing = Integration(
        "Billing (LedgerMind Plus)",
        settings.BILLING_ENABLED,
        f"{settings.BILLING_PROVIDER} webhook {'signed' if settings.BILLING_WEBHOOK_SECRET else 'WITHOUT SECRET'}, "
        f"checkout {'set' if settings.BILLING_CHECKOUT_URL else 'missing'}, portal {'set' if settings.BILLING_PORTAL_URL else 'missing'}, "
        f"in-app cancel {'on' if settings.BILLING_API_KEY else 'off'}, grace {settings.BILLING_GRACE_DAYS} d, "
        f"Plus features: {', '.join(settings.PLUS_FEATURES) or 'none'}",
        "every feature is free",
    )
    if billing.configured and settings.BILLING_API_KEY and settings.BILLING_PROVIDER != "stripe":
        billing.problems.append("BILLING_API_KEY is only used with BILLING_PROVIDER=stripe")
    return [
        Integration(
            "OpenAI (agent LLM + embeddings)",
            bool(settings.OPENAI_API_KEY),
            f"model {settings.OPENAI_MODEL}, embeddings {settings.OPENAI_EMBEDDING_MODEL}"
            + (f", gateway {settings.OPENAI_BASE_URL}" if settings.OPENAI_BASE_URL else ""),
            "agent answers with deterministic rules and hashed lexical embeddings",
            _ping_openai,
        ),
        Integration("LangSmith tracing", tracing, "LANGSMITH_TRACING + LANGSMITH_API_KEY", "agent runs are not traced"),
        Integration(
            "Reminder e-mail",
            settings.NOTIFY_EMAIL_ENABLED,
            f"{settings.EMAIL_BACKEND.rsplit('.', 2)[-2]} via {settings.EMAIL_HOST}:{settings.EMAIL_PORT}",
            "reminders are shown in-app only",
            _ping_email,
        ),
        Integration(
            "Reminder webhook (push / SMS / chat)",
            bool(settings.NOTIFY_WEBHOOK_URL),
            "signed" if settings.NOTIFY_WEBHOOK_SECRET else "UNSIGNED (set NOTIFY_WEBHOOK_SECRET)",
            "no push notifications",
            _ping_webhook,
        ),
        backups,
        Integration(
            "FX rate feed",
            bool(settings.FX_RATES_URL),
            f"path '{settings.FX_RATES_JSON_PATH}', refreshed every 6 h",
            "rates only from Django admin; cross-currency transfers need the user's rate",
            _ping_fx,
        ),
        _push(),
        billing,
        Integration(
            "Celery broker",
            bool(settings.CELERY_BROKER_URL) and not settings.CELERY_TASK_ALWAYS_EAGER,
            "worker + beat: reminders, backups, FX, agent",
            "tasks run inline (CELERY_TASK_ALWAYS_EAGER); nothing scheduled",
            _ping_broker,
        ),
        *_ops_items(local_backups),
    ]


class Command(BaseCommand):
    help = "Report optional integrations (LLM, e-mail, push, backups, FX, billing, broker, ops) and optionally ping them."

    def add_arguments(self, parser):
        parser.add_argument("--ping", action="store_true", help="Probe every configured integration (network calls).")

    def handle(self, *args, ping: bool = False, **options):
        failed = 0
        for item in integrations():
            if not item.configured:
                self.stdout.write(f"–  {item.name}: not configured → {item.when_off}")
                continue
            line = f"✔  {item.name}: {item.detail}"
            if ping and item.ping is not None:
                try:
                    line += f" · {item.ping()}"
                except Exception as exc:  # report, never print secrets
                    failed += 1
                    line = f"✘  {item.name}: {item.detail} · {type(exc).__name__}: {str(exc)[:120]}"
            self.stdout.write(line)
            for problem in item.problems:
                failed += 1
                self.stdout.write(f"   ! {problem}")
        if failed:
            self.stderr.write(f"{failed} integration problem(s).")
            raise SystemExit(1)
