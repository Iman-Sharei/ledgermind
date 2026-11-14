#!/bin/sh
set -e

# Only the API container should migrate/collectstatic (avoids race with worker/beat).
if [ "${RUN_DB_SETUP:-0}" = "1" ] || [ "$1" = "gunicorn" ]; then
  python manage.py migrate --noinput
  python manage.py collectstatic --noinput
fi

exec "$@"
