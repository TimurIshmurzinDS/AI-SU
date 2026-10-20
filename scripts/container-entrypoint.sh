#!/bin/sh
set -eu

mode="${1:-serve}"
if [ "$#" -gt 0 ]; then
  shift
fi

case "$mode" in
  "serve")
    exec python -m uvicorn backend.api:app --host 0.0.0.0 --port "${PORT:-8000}" "$@"
    ;;
  "migrate")
    exec python -m backend.database.migrate "$@"
    ;;
  "bootstrap")
    exec python /app/scripts/container_bootstrap.py "$@"
    ;;
  "compile")
    exec python -m compileall -q /app/backend /app/scripts
    ;;
  *)
    exec "$mode" "$@"
    ;;
esac
