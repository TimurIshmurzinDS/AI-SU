#!/bin/sh
set -eu

mode="${1:-serve}"
if [ "$#" -gt 0 ]; then
  shift
fi

case "$mode" in
  "serve")
    python -m scripts.container_runtime
    exec python -m uvicorn backend.api:app --host 0.0.0.0 --port "${PORT:-8000}" "$@"
    ;;
  "migrate")
    exec python -m backend.database.migrate "$@"
    ;;
  "bootstrap")
    exec python -m scripts.container_bootstrap "$@"
    ;;
  "compile")
    export PYTHONPYCACHEPREFIX=/var/cache/ai-su/pyc
    exec python -m compileall -q -f /app/backend /app/scripts
    ;;
  *)
    exec "$mode" "$@"
    ;;
esac
