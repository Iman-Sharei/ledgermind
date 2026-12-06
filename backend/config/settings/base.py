import json
import os
from pathlib import Path


def _env_bool(name: str, default: str = "false") -> bool:
    return os.getenv(name, default).lower() in ("1", "true", "yes")


BASE_DIR = Path(__file__).resolve().parent.parent.parent

SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "dev-insecure-change-me-ledgermind-32b-min")
DEBUG = False
ALLOWED_HOSTS = [h.strip() for h in os.getenv("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "corsheaders",
    "rest_framework",
    "django_filters",
    "drf_spectacular",
    "django_celery_beat",
    "django_json_widget",
    "actlog",
    "apps.utils",
    "apps.accounts",
    "apps.authn",
    "apps.ledger",
    "apps.assets",
    "apps.budget",
    "apps.dues",
    "apps.reports",
    "apps.imports",
    "apps.settings_app",
    "apps.agent_ui",
    "apps.billing",
]

MIDDLEWARE = [
    "apps.utils.middleware.RequestIDMiddleware",  # first: every log line (and the response) carries X-Request-ID
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
    "apps.utils.middleware.SecurityHeadersMiddleware",  # after CSP: per-area CSP (admin, docs) + Permissions-Policy
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.getenv("POSTGRES_DB", "ledgermind"),
        "USER": os.getenv("POSTGRES_USER", "ledgermind"),
        "PASSWORD": os.getenv("POSTGRES_PASSWORD", "ledgermind"),
        "HOST": os.getenv("POSTGRES_HOST", "db"),
        "PORT": os.getenv("POSTGRES_PORT", "5432"),
        "CONN_MAX_AGE": int(os.getenv("DB_CONN_MAX_AGE", "60")),
    }
}

AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en"
TIME_ZONE = "Asia/Yerevan"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

CORS_ALLOWED_ORIGINS = [
    o.strip()
    for o in os.getenv(
        "CORS_ALLOWED_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000",
    ).split(",")
    if o.strip()
]
CORS_ALLOW_CREDENTIALS = True
# The double-submit CSRF header and the request id must pass the CORS preflight.
from corsheaders.defaults import default_headers  # noqa: E402

CORS_ALLOW_HEADERS = (*default_headers, "x-csrf-token", "x-request-id")
CORS_EXPOSE_HEADERS = ["X-Request-ID", "Retry-After"]
# Origins allowed to POST forms with cookies (the admin behind HTTPS) and to use the refresh cookie.
CSRF_TRUSTED_ORIGINS = [
    o.strip() for o in os.getenv("CSRF_TRUSTED_ORIGINS", ",".join(CORS_ALLOWED_ORIGINS)).split(",") if o.strip()
]

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "apps.authn.authentication.DeviceSessionJWTAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ],
    "DEFAULT_PAGINATION_CLASS": "apps.utils.pagination.StandardPagination",
    "PAGE_SIZE": 50,
    "EXCEPTION_HANDLER": "apps.utils.exception_handler.coded_exception_handler",
    # Scoped throttles only on brute-forceable endpoints (auth, PIN) and expensive ones (exports, imports, backups).
    "DEFAULT_THROTTLE_RATES": {
        "auth": os.getenv("THROTTLE_AUTH_RATE", "20/min"),
        "pin": os.getenv("THROTTLE_PIN_RATE", "10/min"),
        "heavy": os.getenv("THROTTLE_HEAVY_RATE", "60/hour"),
    },
    # Reverse proxies in front of Django (nginx in compose = 1). DRF then takes the client IP from the
    # X-Forwarded-For entry nginx appended, instead of a header the client could forge to dodge IP throttles.
    "NUM_PROXIES": int(os.getenv("TRUSTED_PROXY_COUNT", "0")),  # 0 = REMOTE_ADDR only (no proxy)
}

SPECTACULAR_SETTINGS = {
    "TITLE": "LedgerMind API",
    "DESCRIPTION": "Personal finance API for Armenia & Europe (ledger, dues, assets, budgets, AI agent)",
    "VERSION": "0.2.0",
    "ENUM_NAME_OVERRIDES": {
        "CurrencyEnum": "apps.ledger.models.Currency",
        "AccountKindEnum": "apps.ledger.models.AccountKind",
        "CategoryKindEnum": "apps.ledger.models.CategoryKind",
        "TransactionTypeEnum": "apps.ledger.models.TransactionType",
        "ExpenseIncomeTypeEnum": ["expense", "income"],  # the expense|income subset used by several inputs
        "PublicKeyCredentialTypeEnum": ["public-key"],  # WebAuthn credential type
        "ChequeStatusEnum": "apps.dues.models.Cheque.Status",
        "PayableReceivableEnum": "apps.dues.models.Cheque.Direction",
        "InstallmentIntervalEnum": "apps.dues.models.InstallmentPlan.Interval",
        "AgentSuggestionStatusEnum": "apps.agent_ui.models.AgentSuggestion.Status",
        "AgentSuggestionKindEnum": "apps.agent_ui.models.AgentSuggestion.Kind",
        "AgentIntentEnum": "apps.agent_ui.models.AgentSuggestion.Intent",
        "ThemeEnum": "apps.settings_app.models.UserSettings.Theme",
        "AssetModeEnum": "apps.assets.models.AssetTransaction.Mode",
    },
}

JWT_SECRET = os.getenv("JWT_SECRET", SECRET_KEY if len(SECRET_KEY) >= 32 else SECRET_KEY + "-pad-to-32-bytes!!")
JWT_ACCESS_TTL_SECONDS = int(os.getenv("JWT_ACCESS_TTL_SECONDS", "900"))
JWT_REFRESH_TTL_SECONDS = int(os.getenv("JWT_REFRESH_TTL_SECONDS", str(14 * 24 * 3600)))
# Key rotation: JWT_SIGNING_KEYS = JSON {"<kid>": "<secret>", ...}; new tokens are signed with JWT_ACTIVE_KID and
# carry it in the `kid` header, the other keys still verify until removed. Unset → one key "k1" = JWT_SECRET.
JWT_SIGNING_KEYS = json.loads(os.getenv("JWT_SIGNING_KEYS") or "{}") or {"k1": JWT_SECRET}
JWT_ACTIVE_KID = os.getenv("JWT_ACTIVE_KID", next(iter(JWT_SIGNING_KEYS)))
JWT_LEEWAY_SECONDS = int(os.getenv("JWT_LEEWAY_SECONDS", "30"))  # clock skew tolerated on exp / iat

# Refresh token in an HttpOnly cookie (ADR 0004); a refresh read from the cookie needs the double-submit CSRF
# header (X-CSRF-Token = the readable lm_csrf cookie). The JSON body no longer carries `refresh` by default, so a
# script on the page can never read it; turn AUTH_REFRESH_IN_BODY on only for API clients that cannot keep
# cookies. The web app and the API must share a site (one origin behind nginx/caddy, or AUTH_COOKIE_DOMAIN).
AUTH_REFRESH_IN_BODY = _env_bool("AUTH_REFRESH_IN_BODY", "false")
AUTH_REFRESH_COOKIE_NAME = os.getenv("AUTH_REFRESH_COOKIE_NAME", "lm_refresh")
AUTH_CSRF_COOKIE_NAME = os.getenv("AUTH_CSRF_COOKIE_NAME", "lm_csrf")
AUTH_CSRF_HEADER = "HTTP_X_CSRF_TOKEN"
AUTH_COOKIE_PATH = os.getenv("AUTH_COOKIE_PATH", "/api/auth/")
AUTH_COOKIE_DOMAIN = os.getenv("AUTH_COOKIE_DOMAIN") or None
AUTH_COOKIE_SAMESITE = os.getenv("AUTH_COOKIE_SAMESITE", "Strict")
AUTH_COOKIE_SECURE = _env_bool("AUTH_COOKIE_SECURE")
# Two tabs refreshing at once present the same refresh token; the one that lost the race gets the current
# pair instead of tripping reuse detection, if it arrives within this many seconds of the rotation.
AUTH_REFRESH_REUSE_GRACE_SECONDS = int(os.getenv("AUTH_REFRESH_REUSE_GRACE_SECONDS", "20"))

# Password guessing: per-address progressive lock on top of the per-IP `auth` throttle. Keyed by the address
# typed (registered or not), so the answer never reveals whether an account exists.
LOGIN_MAX_FAILURES = int(os.getenv("LOGIN_MAX_FAILURES", "5"))
LOGIN_FAILURE_WINDOW_SECONDS = int(os.getenv("LOGIN_FAILURE_WINDOW_SECONDS", str(15 * 60)))
LOGIN_LOCK_BASE_SECONDS = int(os.getenv("LOGIN_LOCK_BASE_SECONDS", "30"))  # doubles per extra failure
LOGIN_LOCK_MAX_SECONDS = int(os.getenv("LOGIN_LOCK_MAX_SECONDS", str(15 * 60)))

# Two-step sign-in (TOTP, RFC 6238): opt-in for users, required for the admin site.
TOTP_ISSUER = os.getenv("TOTP_ISSUER", "LedgerMind")
MFA_TOKEN_TTL_SECONDS = int(os.getenv("MFA_TOKEN_TTL_SECONDS", "300"))
ADMIN_REQUIRE_2FA = _env_bool("ADMIN_REQUIRE_2FA", "true")
ADMIN_URL_PATH = os.getenv("ADMIN_URL_PATH", "lm-admin/").strip("/") + "/"

# E-mail verification (sign-up) and e-mail change (link to the new address). With EMAIL_VERIFICATION_REQUIRED
# account e-mails (reminders, password reset) only go to verified addresses.
EMAIL_VERIFICATION_REQUIRED = _env_bool("EMAIL_VERIFICATION_REQUIRED")
EMAIL_VERIFY_TTL_SECONDS = int(os.getenv("EMAIL_VERIFY_TTL_SECONDS", str(3 * 24 * 3600)))
EMAIL_CHANGE_TTL_SECONDS = int(os.getenv("EMAIL_CHANGE_TTL_SECONDS", str(24 * 3600)))

# Security headers (Django 6 CSP middleware). The API serves JSON, so the default policy allows nothing to run;
# the admin and the API docs get their own policies in apps.utils.middleware.
from django.utils.csp import CSP  # noqa: E402

SECURE_CSP = {
    "default-src": [CSP.NONE],
    "frame-ancestors": [CSP.NONE],
    "base-uri": [CSP.NONE],
    "form-action": [CSP.SELF],
}
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
PERMISSIONS_POLICY = "camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()"

CELERY_BROKER_URL = os.getenv("CELERY_BROKER_URL", "redis://redis:6379/0")
CELERY_RESULT_BACKEND = os.getenv("CELERY_RESULT_BACKEND", CELERY_BROKER_URL)
CELERY_TASK_ALWAYS_EAGER = False
CELERY_TIMEZONE = TIME_ZONE
# docker-compose worker consumes `-Q default`; without this tasks sat in the "celery" queue forever.
CELERY_TASK_DEFAULT_QUEUE = "default"
# At-least-once delivery: a task is acknowledged after it finishes, so a worker crash re-runs it (tasks are
# idempotent; sweeps hold a single-instance lock). One message at a time per worker process.
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TASK_SOFT_TIME_LIMIT = int(os.getenv("CELERY_TASK_SOFT_TIME_LIMIT", "300"))
CELERY_TASK_TIME_LIMIT = int(os.getenv("CELERY_TASK_TIME_LIMIT", "360"))
# Redis re-delivers an unacknowledged task after this; it must exceed the longest task (incl. countdown/ETA).
CELERY_BROKER_TRANSPORT_OPTIONS = {"visibility_timeout": int(os.getenv("CELERY_VISIBILITY_TIMEOUT", "3600"))}
CELERY_TASK_ROUTES = {
    "apps.agent_ui.tasks.*": {"queue": "agent"},  # LLM / embeddings: slow, rate-limited by the provider
    "apps.settings_app.tasks.*": {"queue": "maintenance"},
    "apps.ledger.tasks.*": {"queue": "maintenance"},
    "apps.utils.tasks.*": {"queue": "maintenance"},
}
OPS_ALERT_WEBHOOK_URL = os.getenv("OPS_ALERT_WEBHOOK_URL", "")  # JSON POST on task failures (off when empty)
OPS_ALERT_COOLDOWN_SECONDS = int(os.getenv("OPS_ALERT_COOLDOWN_SECONDS", "600"))
CELERY_BEAT_SCHEDULE = {
    "agent-rebuild-profiles-nightly": {
        "task": "apps.agent_ui.tasks.rebuild_all_spend_profiles",
        "schedule": 60 * 60 * 24,
    },
    "agent-expire-stale-suggestions": {
        "task": "apps.agent_ui.tasks.expire_stale_suggestions",
        "schedule": 60 * 60,
    },
    "agent-insight-alerts": {  # proactive agent: new high-priority insights → reminders
        "task": "apps.agent_ui.tasks.alert_insights_all",
        "schedule": 60 * 60,  # hourly; each user only at AGENT_ALERT_LOCAL_HOURS of their local time
    },
    "dues-generate-due-reminders": {
        "task": "apps.dues.tasks.generate_due_reminders_all",
        "schedule": 60 * 60 * 6,
    },
    "dues-deliver-due-reminders": {
        "task": "apps.dues.tasks.deliver_due_reminders",
        "schedule": 60 * 5,
    },
    "settings-cloud-backups-daily": {
        "task": "apps.settings_app.tasks.cloud_backup_all",
        "schedule": 60 * 60 * 24,
    },
    "ledger-refresh-fx-rates": {
        "task": "apps.ledger.tasks.refresh_fx_rates",
        "schedule": 60 * 60 * 6,
    },
    "ops-retention-purge-daily": {
        "task": "apps.utils.tasks.purge_expired_data",
        "schedule": 60 * 60 * 24,
    },
    "ops-db-backup-daily": {  # no-op unless DB_BACKUP_ENABLED
        "task": "apps.utils.tasks.db_backup",
        "schedule": 60 * 60 * 24,
    },
}

# Retention windows in days (0 = keep forever); see apps/utils/services/retention.py
AUDIT_LOG_RETENTION_DAYS = int(os.getenv("AUDIT_LOG_RETENTION_DAYS", "365"))
AGENT_SUGGESTION_RETENTION_DAYS = int(os.getenv("AGENT_SUGGESTION_RETENTION_DAYS", "180"))
AGENT_EPISODE_RETENTION_DAYS = int(os.getenv("AGENT_EPISODE_RETENTION_DAYS", "365"))
AGENT_RUN_RETENTION_DAYS = int(os.getenv("AGENT_RUN_RETENTION_DAYS", "90"))

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": os.getenv("REDIS_CACHE_URL", os.getenv("CELERY_BROKER_URL", "redis://redis:6379/1")),
    }
}

LEDGERMIND_CURRENCIES = ("AMD", "EUR", "USD", "GBP", "RUB")
LEDGERMIND_LOCALES = ("en", "hy", "ru", "fa")

# Request bodies (JSON backups can be large); Django default is 2.5 MB
DATA_UPLOAD_MAX_MEMORY_SIZE = int(os.getenv("DATA_UPLOAD_MAX_MEMORY_SIZE", str(10 * 1024 * 1024)))

# CSV import guards
IMPORT_MAX_BYTES = int(os.getenv("IMPORT_MAX_BYTES", str(1024 * 1024)))
IMPORT_MAX_ROWS = int(os.getenv("IMPORT_MAX_ROWS", "5000"))

# App-lock PIN brute-force guard
PIN_MAX_FAILED_ATTEMPTS = int(os.getenv("PIN_MAX_FAILED_ATTEMPTS", "5"))
PIN_LOCKOUT_SECONDS = int(os.getenv("PIN_LOCKOUT_SECONDS", "300"))

# Dues reminders (respect UserSettings.remind_* toggles)
DUES_REMINDER_LEAD_DAYS = int(os.getenv("DUES_REMINDER_LEAD_DAYS", "3"))

# Agent (LangGraph + LangChain)
AGENT_ENABLED = os.getenv("AGENT_ENABLED", "false").lower() in ("1", "true", "yes")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
# Optional OpenAI-compatible gateway (e.g. OpenRouter / local vLLM); empty = api.openai.com
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "")
OPENAI_EMBEDDING_MODEL = os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small")
AGENT_EMBEDDING_DIMS = int(os.getenv("AGENT_EMBEDDING_DIMS", "1536"))
AGENT_PROFILE_MIN_MONTHS = int(os.getenv("AGENT_PROFILE_MIN_MONTHS", "1"))
AGENT_PROFILE_MIN_TXNS = int(os.getenv("AGENT_PROFILE_MIN_TXNS", "5"))
AGENT_RATE_LIMIT_PER_MINUTE = int(os.getenv("AGENT_RATE_LIMIT_PER_MINUTE", "20"))
# One assistant run per user at a time (an agent request can hold a worker thread ~40 s); the lock expires on
# its own after this many seconds if a worker dies mid-run. Keep it at or above GUNICORN_TIMEOUT.
AGENT_BUSY_LOCK_SECONDS = int(os.getenv("AGENT_BUSY_LOCK_SECONDS", "120"))
AGENT_STRIP_CACHE_TTL_SECONDS = int(os.getenv("AGENT_STRIP_CACHE_TTL_SECONDS", "300"))
AGENT_RAG_TOP_K = int(os.getenv("AGENT_RAG_TOP_K", "5"))
AGENT_DEFAULT_LOCALE = os.getenv("AGENT_DEFAULT_LOCALE", "fa")
# Per-request budgets for the LLM path (graceful fallback to rule-based when hit)
AGENT_LLM_TIMEOUT_SECONDS = float(os.getenv("AGENT_LLM_TIMEOUT_SECONDS", "20"))
# Retries are ours (exponential backoff + full jitter, never past the run's deadline); the SDK's own are off.
AGENT_LLM_MAX_RETRIES = int(os.getenv("AGENT_LLM_MAX_RETRIES", "2"))
AGENT_LLM_BACKOFF_BASE_SECONDS = float(os.getenv("AGENT_LLM_BACKOFF_BASE_SECONDS", "0.5"))
AGENT_LLM_BACKOFF_MAX_SECONDS = float(os.getenv("AGENT_LLM_BACKOFF_MAX_SECONDS", "4"))
AGENT_LLM_MAX_OUTPUT_TOKENS = int(os.getenv("AGENT_LLM_MAX_OUTPUT_TOKENS", "800"))
# Circuit breaker (shared through the cache): N failed calls within the window → rules-only for the cooldown.
AGENT_LLM_BREAKER_THRESHOLD = int(os.getenv("AGENT_LLM_BREAKER_THRESHOLD", "5"))
AGENT_LLM_BREAKER_WINDOW_SECONDS = int(os.getenv("AGENT_LLM_BREAKER_WINDOW_SECONDS", "60"))
AGENT_LLM_BREAKER_COOLDOWN_SECONDS = int(os.getenv("AGENT_LLM_BREAKER_COOLDOWN_SECONDS", "60"))
# USD per 1M tokens of OPENAI_MODEL (defaults: gpt-4o-mini list price; check the provider's pricing page).
AGENT_LLM_PRICE_INPUT_PER_MTOK = float(os.getenv("AGENT_LLM_PRICE_INPUT_PER_MTOK", "0.15"))
AGENT_LLM_PRICE_CACHED_INPUT_PER_MTOK = float(os.getenv("AGENT_LLM_PRICE_CACHED_INPUT_PER_MTOK", "0.075"))
AGENT_LLM_PRICE_OUTPUT_PER_MTOK = float(os.getenv("AGENT_LLM_PRICE_OUTPUT_PER_MTOK", "0.60"))
# Spend ceilings (0 = off). Over a cap the agent keeps answering with the deterministic rules.
AGENT_DAILY_TOKEN_CAP = int(os.getenv("AGENT_DAILY_TOKEN_CAP", "200000"))
AGENT_DAILY_COST_CAP_USD = float(os.getenv("AGENT_DAILY_COST_CAP_USD", "0.50"))
AGENT_GLOBAL_DAILY_COST_CAP_USD = float(os.getenv("AGENT_GLOBAL_DAILY_COST_CAP_USD", "0"))
AGENT_MAX_TOOL_STEPS = int(os.getenv("AGENT_MAX_TOOL_STEPS", "4"))
AGENT_SUGGESTION_TTL_HOURS = int(os.getenv("AGENT_SUGGESTION_TTL_HOURS", "72"))
AGENT_STRIP_REUSE_HOURS = int(os.getenv("AGENT_STRIP_REUSE_HOURS", "12"))
AGENT_DISMISS_SNOOZE_DAYS = int(os.getenv("AGENT_DISMISS_SNOOZE_DAYS", "7"))
# A confirmed agent change can be reversed (compensating domain actions) for this long.
AGENT_UNDO_WINDOW_HOURS = int(os.getenv("AGENT_UNDO_WINDOW_HOURS", "24"))
# Proactive insight alerts are produced at these hours of the USER's local time (User.timezone, else TIME_ZONE).
AGENT_ALERT_LOCAL_HOURS = [int(h) for h in os.getenv("AGENT_ALERT_LOCAL_HOURS", "9,18").split(",") if h.strip()]


# ---------------------------------------------------------------- integrations (all optional)
# Unset → the feature degrades gracefully; production only needs env values (envs/backend.env.example).
# `python manage.py check_integrations [--ping]` reports what is configured and whether it answers.

# Reminder delivery. Reminders are always shown in-app; these channels push them out when configured.
NOTIFY_EMAIL_ENABLED = _env_bool("NOTIFY_EMAIL_ENABLED")
EMAIL_BACKEND = os.getenv("EMAIL_BACKEND", "django.core.mail.backends.smtp.EmailBackend")
EMAIL_HOST = os.getenv("EMAIL_HOST", "localhost")
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = _env_bool("EMAIL_USE_TLS", "true")
EMAIL_TIMEOUT = int(os.getenv("EMAIL_TIMEOUT", "10"))
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", "LedgerMind <no-reply@ledgermind.local>")
# Links in account e-mails (password reset) point at the web client.
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:3000")
# LedgerMind Plus (ADR 0003): off by default → every feature is free. On: PLUS_FEATURES need a subscription,
# which only a verified payment-provider webhook can grant (generic HMAC format or Stripe's).
BILLING_ENABLED = _env_bool("BILLING_ENABLED")
BILLING_PROVIDER = os.getenv("BILLING_PROVIDER", "generic")  # generic | stripe
BILLING_WEBHOOK_SECRET = os.getenv("BILLING_WEBHOOK_SECRET", "")
BILLING_WEBHOOK_TOLERANCE_SECONDS = int(os.getenv("BILLING_WEBHOOK_TOLERANCE_SECONDS", "300"))
BILLING_CHECKOUT_URL = os.getenv("BILLING_CHECKOUT_URL", "")  # payment link; {user_id} / {email} are filled in
# Self-service: the provider's customer portal (manage card, invoices, cancel); {user_id} / {email} filled in.
BILLING_PORTAL_URL = os.getenv("BILLING_PORTAL_URL", "")
# Stripe secret key: lets the app itself schedule / undo "cancel at period end" (else the portal does it).
BILLING_API_KEY = os.getenv("BILLING_API_KEY", "")
BILLING_API_TIMEOUT_SECONDS = float(os.getenv("BILLING_API_TIMEOUT_SECONDS", "10"))
# Days a past-due subscription keeps Plus while the provider retries the card (0 = off: past due loses Plus).
BILLING_GRACE_DAYS = int(os.getenv("BILLING_GRACE_DAYS", "0"))
PLUS_FEATURES = [f.strip() for f in os.getenv("PLUS_FEATURES", "").split(",") if f.strip()]  # agent,cloud_backup,export,import

# Biometric app unlock (WebAuthn). RP id = the web client's host; origins = where the client is served.
WEBAUTHN_RP_ID = os.getenv("WEBAUTHN_RP_ID", "localhost")
WEBAUTHN_RP_NAME = os.getenv("WEBAUTHN_RP_NAME", "LedgerMind")
WEBAUTHN_ORIGINS = [o.strip() for o in os.getenv("WEBAUTHN_ORIGINS", "").split(",") if o.strip()]  # empty → CORS + FRONTEND_URL
PASSWORD_RESET_TIMEOUT = int(os.getenv("PASSWORD_RESET_TIMEOUT", str(60 * 60)))  # seconds; the link is single-use
# Signed JSON webhook for any push / SMS / chat provider (OneSignal, Novu, a Telegram relay, …)
NOTIFY_WEBHOOK_URL = os.getenv("NOTIFY_WEBHOOK_URL", "")
NOTIFY_WEBHOOK_SECRET = os.getenv("NOTIFY_WEBHOOK_SECRET", "")
NOTIFY_WEBHOOK_TIMEOUT_SECONDS = float(os.getenv("NOTIFY_WEBHOOK_TIMEOUT_SECONDS", "5"))
NOTIFY_LEAD_MINUTES = int(os.getenv("NOTIFY_LEAD_MINUTES", "0"))
NOTIFY_MAX_ATTEMPTS = int(os.getenv("NOTIFY_MAX_ATTEMPTS", "3"))

# Web Push (browser notifications, RFC 8030 / 8291 / 8292). Off until a VAPID private key is set; generate one
# with `python manage.py webpush_keys`. The public key the browser needs is derived from it (GET /api/settings/push/).
WEBPUSH_VAPID_PRIVATE_KEY = os.getenv("WEBPUSH_VAPID_PRIVATE_KEY", "")  # base64url raw P-256 scalar
WEBPUSH_VAPID_SUBJECT = os.getenv("WEBPUSH_VAPID_SUBJECT", "")  # mailto:ops@your-domain or https://your-domain
# Only these push services may receive our POSTs (a subscription endpoint comes from the browser: SSRF guard).
WEBPUSH_ALLOWED_HOSTS = [
    h.strip().lower()
    for h in os.getenv(
        "WEBPUSH_ALLOWED_HOSTS",
        "fcm.googleapis.com,updates.push.services.mozilla.com,push.services.mozilla.com,notify.windows.com,push.apple.com",
    ).split(",")
    if h.strip()
]
WEBPUSH_TIMEOUT_SECONDS = float(os.getenv("WEBPUSH_TIMEOUT_SECONDS", "10"))
WEBPUSH_MAX_FAILURES = int(os.getenv("WEBPUSH_MAX_FAILURES", "5"))  # a device failing this often in a row is dropped

# Cloud backups: any Django storage backend. A local folder by default; S3-compatible in production:
#   BACKUP_STORAGE_BACKEND=storages.backends.s3.S3Storage
#   BACKUP_STORAGE_OPTIONS={"bucket_name": "...", "endpoint_url": "...", "access_key": "...", "secret_key": "..."}
BACKUP_ROOT = os.getenv("BACKUP_ROOT", str(BASE_DIR / "var" / "backups"))
BACKUP_STORAGE_BACKEND = os.getenv("BACKUP_STORAGE_BACKEND", "django.core.files.storage.FileSystemStorage")
BACKUP_STORAGE_OPTIONS = json.loads(os.getenv("BACKUP_STORAGE_OPTIONS") or "{}")
BACKUP_ENCRYPTION_KEY = os.getenv("BACKUP_ENCRYPTION_KEY", "")  # Fernet key; required for non-local storage
BACKUP_KEEP = int(os.getenv("BACKUP_KEEP", "14"))
# Whole-database backups (pg_dump -Fc → Fernet → STORAGES["backups"]/db/); restore drill: `manage.py db_restore_drill`
DB_BACKUP_ENABLED = os.getenv("DB_BACKUP_ENABLED", "false").lower() in ("1", "true", "yes")
DB_BACKUP_KEEP = int(os.getenv("DB_BACKUP_KEEP", "7"))
# Where pg_dump / pg_restore / psql live when PATH has another major version (e.g. /usr/lib/postgresql/16/bin);
# their major version must equal the server's or the backup is refused (a newer dump may not restore).
PG_BIN_DIR = os.getenv("PG_BIN_DIR", "")
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    "backups": {
        "BACKEND": BACKUP_STORAGE_BACKEND,
        "OPTIONS": BACKUP_STORAGE_OPTIONS
        or ({"location": BACKUP_ROOT} if BACKUP_STORAGE_BACKEND.endswith("FileSystemStorage") else {}),
    },
}

# FX rates: any JSON API with a `{base}` placeholder, e.g. https://open.er-api.com/v6/latest/{base}
# (rates at FX_RATES_JSON_PATH, dotted). Without a feed, rates can be entered in Django admin.
FX_RATES_URL = os.getenv("FX_RATES_URL", "")
FX_RATES_JSON_PATH = os.getenv("FX_RATES_JSON_PATH", "rates")
FX_RATES_API_KEY = os.getenv("FX_RATES_API_KEY", "")
FX_RATES_API_KEY_HEADER = os.getenv("FX_RATES_API_KEY_HEADER", "Authorization")
FX_RATES_TIMEOUT_SECONDS = float(os.getenv("FX_RATES_TIMEOUT_SECONDS", "10"))
FX_RATE_MAX_AGE_DAYS = int(os.getenv("FX_RATE_MAX_AGE_DAYS", "7"))


# ---------------------------------------------------------------- observability (ADR 0006; all env-driven)
from apps.utils.logs import logging_config  # noqa: E402

LOG_FORMAT = os.getenv("LOG_FORMAT", "json")  # json | text
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
LOGGING = logging_config(fmt=LOG_FORMAT, level=LOG_LEVEL)
ACCESS_LOG_ENABLED = _env_bool("ACCESS_LOG_ENABLED", "true")
# Prometheus scrape endpoint /api/metrics/ (bearer METRICS_TOKEN). gunicorn workers share numbers through
# PROMETHEUS_MULTIPROC_DIR (set in docker-compose).
METRICS_ENABLED = _env_bool("METRICS_ENABLED")
METRICS_TOKEN = os.getenv("METRICS_TOKEN", "")
# Error tracking: any Sentry-compatible DSN (Sentry, GlitchTip, …). No PII is sent (see apps.utils.sentry).
SENTRY_DSN = os.getenv("SENTRY_DSN", "")
SENTRY_ENVIRONMENT = os.getenv("SENTRY_ENVIRONMENT", os.getenv("DJANGO_ENV", "local"))
SENTRY_TRACES_SAMPLE_RATE = float(os.getenv("SENTRY_TRACES_SAMPLE_RATE", "0"))
if SENTRY_DSN:
    from apps.utils.sentry import init_sentry  # noqa: E402

    init_sentry(dsn=SENTRY_DSN, environment=SENTRY_ENVIRONMENT, traces_sample_rate=SENTRY_TRACES_SAMPLE_RATE)
