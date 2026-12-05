from apps.utils.logs import logging_config

from .base import *  # noqa: F403

DEBUG = False
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

DATABASES = {  # noqa: F405
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}

CELERY_TASK_ALWAYS_EAGER = True
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "agent-tests",
    }
}

AGENT_ENABLED = True
AGENT_LLM_BACKOFF_BASE_SECONDS = 0  # retries without sleeping
AGENT_ALERT_LOCAL_HOURS = []  # alert on every run; tests pin hours explicitly
OPENAI_API_KEY = ""

# Integrations stay offline in tests; individual tests switch them on.
NOTIFY_WEBHOOK_URL = ""
FX_RATES_URL = ""
BACKUP_ENCRYPTION_KEY = ""
STORAGES = {  # noqa: F405
    **STORAGES,  # noqa: F405
    "backups": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
}


# Throttles/lockouts stay testable but never trip across unrelated tests.
REST_FRAMEWORK = {  # noqa: F405
    **REST_FRAMEWORK,  # noqa: F405
    "DEFAULT_THROTTLE_RATES": {"auth": "1000/min", "pin": "1000/min", "heavy": "1000/min"},
}
LOGGING = logging_config(fmt="text", level="WARNING")
ACCESS_LOG_ENABLED = False
METRICS_ENABLED = False
SENTRY_DSN = ""
