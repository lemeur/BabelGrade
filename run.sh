#!/usr/bin/env bash
# Launch the BabelGrade web app.
set -euo pipefail
cd "$(dirname "$0")"
export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"
HOST="${HOST:-0.0.0.0}"
PORT="${PORT:-8090}"

# Ensure the data dir (and its sub-dirs) are writable by the runtime user.
# When the container starts as root (e.g. a bind-mounted host dir owned by
# root, or a named volume whose ownership was not copied), fix ownership
# before dropping to the unprivileged user. No-op when not root.
if [ "$(id -u)" = "0" ]; then
  APP_UID="$(id -u babelgrade 2>/dev/null || echo 1000)"
  chown -R "${APP_UID}:" /app/data
fi

exec uvicorn app.main:app --host "$HOST" --port "$PORT" "$@"
