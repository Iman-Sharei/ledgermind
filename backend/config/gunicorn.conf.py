"""Gunicorn settings for the API container (env-tunable; defaults match the old CLI flags)."""

import os

bind = os.getenv("GUNICORN_BIND", "0.0.0.0:8000")
workers = int(os.getenv("GUNICORN_WORKERS", "3"))
timeout = int(os.getenv("GUNICORN_TIMEOUT", "120"))
graceful_timeout = 30
max_requests = int(os.getenv("GUNICORN_MAX_REQUESTS", "2000"))  # recycle workers: bounds slow memory growth
max_requests_jitter = 200
accesslog = None  # the API logs each request itself (JSON, with request id)


def child_exit(server, worker):
    """Drop a dead worker's live gauges from the merged /api/metrics/ view (prometheus multiprocess mode)."""
    if os.getenv("PROMETHEUS_MULTIPROC_DIR"):
        from prometheus_client import multiprocess

        multiprocess.mark_process_dead(worker.pid)
