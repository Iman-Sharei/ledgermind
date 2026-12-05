#!/bin/sh
set -e

# Volumes created by an older (root) image are root-owned: say how to fix it instead of failing later.
for dir in /app/var/backups /app/staticfiles; do
  if [ -d "$dir" ] && [ ! -w "$dir" ]; then
    echo "entrypoint: $dir is not writable by uid $(id -u). One-time fix:" >&2
    echo "  docker compose run --rm --user 0 --entrypoint chown api -R 10001:10001 $dir" >&2
    exit 1
  fi
done

# Prometheus multiprocess files from a previous run would double-count (gunicorn workers write them).
if [ -n "${PROMETHEUS_MULTIPROC_DIR:-}" ]; then
  rm -rf "$PROMETHEUS_MULTIPROC_DIR"
  mkdir -p "$PROMETHEUS_MULTIPROC_DIR"
fi

# Only the API container should migrate/collectstatic (avoids race with worker/beat).
if [ "${RUN_DB_SETUP:-0}" = "1" ] || [ "$1" = "gunicorn" ]; then
  python manage.py migrate --noinput
  python manage.py collectstatic --noinput
fi

exec "$@"
