import os

from apps.utils.logs import logging_config

from .base import *  # noqa: F403

DEBUG = True
ALLOWED_HOSTS = ["*"]

DATABASES = {  # noqa: F405
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",  # noqa: F405
    }
}

CELERY_TASK_ALWAYS_EAGER = True
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"  # reminder emails print to the console

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "ledgermind-local",
    }
}

AGENT_ENABLED = True

LOGGING = logging_config(fmt=os.getenv("LOG_FORMAT", "text"), level=os.getenv("LOG_LEVEL", "INFO"))
