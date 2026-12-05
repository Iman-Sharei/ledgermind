"""The test settings on PostgreSQL (+ pgvector): CI and `make test-pg` run the whole suite here as well.

Connection from POSTGRES_* (see base.py); the test database is created and dropped by pytest-django.
"""

from .test import *  # noqa: F403  isort: skip
from .base import DATABASES  # noqa: E402, F401  isort: skip  (after test: Postgres wins over SQLite)
