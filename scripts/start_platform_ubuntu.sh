#!/usr/bin/env bash
set -Eeuo pipefail

project_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
runtime="$project_root/.runtime"
env_path="$project_root/.env"
include_qgis=0
[[ "${1:-}" != "--include-qgis" ]] || include_qgis=1
[[ -f "$env_path" ]] || { echo "Missing .env. Run bootstrap_ubuntu.sh first." >&2; exit 1; }
mkdir -p "$runtime"

env_value() {
  local name="$1"
  sed -n "s/^${name}=//p" "$env_path" | tail -n 1
}
stop_managed() {
  local name="$1" pid_file="$runtime/$1.pid" pid=""
  [[ -f "$pid_file" ]] || return 0
  pid="$(cat "$pid_file")"
  if [[ "$pid" =~ ^[0-9]+$ ]] && kill -0 "$pid" 2>/dev/null; then
    kill "$pid" 2>/dev/null || true
    for _ in $(seq 1 20); do kill -0 "$pid" 2>/dev/null || break; sleep 0.5; done
    kill -9 "$pid" 2>/dev/null || true
  fi
  rm -f "$pid_file"
}
start_managed() {
  local name="$1" workdir="$2"; shift 2
  stop_managed "$name"
  (cd "$workdir" && nohup "$@" >"$runtime/$name.stdout.log" 2>"$runtime/$name.stderr.log" & echo $! >"$runtime/$name.pid")
  sleep 2
  kill -0 "$(cat "$runtime/$name.pid")" 2>/dev/null || {
    echo "$name failed to start; inspect .runtime/$name.stderr.log" >&2; exit 1;
  }
}
wait_ready() {
  local url="$1" attempts="${2:-60}"
  for attempt in $(seq 1 "$attempts"); do
    curl --silent --fail "$url" >/dev/null && return 0
    sleep 2
  done
  echo "Readiness check failed: $url" >&2; exit 1
}

docker compose --env-file "$env_path" -f "$project_root/docker-compose.yml" -p ai-energy-app up -d
docker compose --env-file "$env_path" -f "$project_root/AI-For-Energy-parser/docker-compose.dwh.yml" -p ai-energy-dwh up -d
if [[ -f "$project_root/AI-For-Energy-parser/secrets/graphdb.license" ]]; then
  docker compose --env-file "$env_path" -f "$project_root/AI-For-Energy-parser/docker-compose.graphdb.yml" -p ai-energy-graphdb up -d
fi
if (( include_qgis == 1 )); then
  docker compose --env-file "$env_path" -f "$project_root/docker-compose.qgis.yml" -p ai-energy-qgis up -d
fi

if [[ "$(env_value AI_SU_LOCAL_ENABLED)" =~ ^(1|true|yes|on)$ ]]; then
  [[ -x "$project_root/.venv-qlora/bin/python" ]] || { echo "Missing .venv-qlora" >&2; exit 1; }
  start_managed ai-su-local "$project_root" "$project_root/.venv-qlora/bin/python" -m uvicorn backend.ai_su_local_api:app --host 127.0.0.1 --port 8010
  wait_ready http://127.0.0.1:8010/health 90
fi

[[ -x "$project_root/.venv/bin/python" ]] || { echo "Missing .venv" >&2; exit 1; }
"$project_root/.venv/bin/python" -m backend.database.migrate --wait-seconds 60
start_managed backend "$project_root" "$project_root/.venv/bin/python" -m uvicorn backend.api:app --host 127.0.0.1 --port 8000
wait_ready http://127.0.0.1:8000/api/ready
"$project_root/.venv/bin/python" "$project_root/scripts/publish_application_snapshot.py" >/dev/null
if [[ "$(env_value APP_ENV)" == "production" ]]; then
  wait_ready http://127.0.0.1:8000/
  echo "AI-Su started: http://127.0.0.1:8000"
else
  start_managed frontend "$project_root/frontend" npm run dev -- --host 127.0.0.1
  wait_ready http://127.0.0.1:5173
  echo "AI-Su started: http://127.0.0.1:5173"
fi
