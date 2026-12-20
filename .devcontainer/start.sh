#!/usr/bin/env bash
# Starts Campus Eats inside a GitHub Codespace (SQLite database in instance/).
set -e
cd "$(dirname "$0")/.."
mkdir -p instance

# Demo accounts get a random password, kept in instance/ so restarts reuse it.
if [ ! -s instance/demo_password ]; then
  python -c 'import secrets; print(secrets.token_urlsafe(9))' > instance/demo_password
fi
export DEMO_PASSWORD="$(cat instance/demo_password)"

flask --app backend/wsgi init-db
flask --app backend/wsgi seed-demo

echo
echo "Campus Eats is starting on port 5000 (see the Ports tab for the link)."
echo "Demo password for every demo account: ${DEMO_PASSWORD}"
echo

cd backend
exec gunicorn --workers 1 --threads 50 --bind "0.0.0.0:${PORT:-5000}" --timeout 120 wsgi:app
