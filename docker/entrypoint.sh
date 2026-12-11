#!/bin/sh
set -e

# Create tables if they don't exist yet.
flask --app wsgi init-db

# Load demo outlets and accounts on an empty database when asked.
# Never seed the well-known local password into a container: generate one if none was given.
if [ "${SEED_DEMO:-0}" = "1" ]; then
  if [ -z "${DEMO_PASSWORD:-}" ]; then
    DEMO_PASSWORD="$(python -c 'import secrets; print(secrets.token_urlsafe(12))')"
    export DEMO_PASSWORD
    echo "DEMO_PASSWORD was not set. Demo accounts (if seeded now) use: ${DEMO_PASSWORD}"
  fi
  flask --app wsgi seed-demo
fi

# One worker is required so SocketIO rooms stay in one process; threads handle concurrency.
exec gunicorn --workers 1 --threads "${GUNICORN_THREADS:-50}" \
  --bind "0.0.0.0:${PORT:-5000}" --timeout 120 \
  --access-logfile - --error-logfile - \
  wsgi:app
