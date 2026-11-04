#!/usr/bin/env bash
set -Eeuo pipefail

project_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
profile="core"
env_file="$project_root/.env"
snapshot_path=""
no_build=0
pull_images=0
dry_run=0
live_data=0
cloudflare=0
local_ai=0
public_domain="aisu.space"

usage() {
  echo "Usage: ./scripts/up.sh [--profile core|full] [--live-data] [--cloudflare] [--domain HOST] [--env-file FILE] [--snapshot DIR] [--no-build] [--pull] [--dry-run]"
}
while [[ $# -gt 0 ]]; do
  case "$1" in
    --profile) profile="$2"; shift 2 ;;
    --env-file) env_file="$2"; shift 2 ;;
    --snapshot) snapshot_path="$2"; shift 2 ;;
    --live-data) live_data=1; shift ;;
    --local-ai) local_ai=1; shift ;;
    --cloudflare) cloudflare=1; shift ;;
    --domain) public_domain="$2"; shift 2 ;;
    --no-build) no_build=1; shift ;;
    --pull) pull_images=1; shift ;;
    --dry-run) dry_run=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done
[[ "$profile" == "core" || "$profile" == "full" ]] || { echo "Profile must be core or full" >&2; exit 2; }
[[ -f "$env_file" ]] || { echo "Private environment file is missing: $env_file" >&2; exit 1; }
env_file="$(cd "$(dirname "$env_file")" && pwd -P)/$(basename "$env_file")"

env_value() {
  awk -v key="$1" 'index($0,key "=")==1 {sub(/^[^=]*=/,""); sub(/\r$/,""); gsub(/^['"'"']|['"'"']$/,""); print; exit}' "$env_file"
}
runtime_value() {
  local name="$1"
  if [[ -v "$name" ]]; then
    printf '%s\n' "${!name}"
  else
    env_value "$name"
  fi
}
for name in APP_DB_PASSWORD DWH_DB_PASSWORD JWT_SECRET_KEY CREDENTIAL_ENCRYPTION_KEY; do
  value="$(env_value "$name")"
  [[ -n "$value" && "$value" != *CHANGE_ME* ]] || { echo "$name is empty or still contains CHANGE_ME" >&2; exit 1; }
done
if (( cloudflare == 1 )); then
  configured_domain="$(env_value AI_SU_PUBLIC_DOMAIN)"
  [[ "$public_domain" != "aisu.space" || -z "$configured_domain" ]] || public_domain="$configured_domain"
  [[ "$public_domain" =~ ^([A-Za-z0-9-]+\.)+[A-Za-z]{2,}$ ]] || { echo "Invalid public domain: $public_domain" >&2; exit 1; }
  tunnel_token="$(env_value CLOUDFLARE_TUNNEL_TOKEN)"
  [[ -n "$tunnel_token" && "$tunnel_token" != *CHANGE_ME* ]] || { echo "CLOUDFLARE_TUNNEL_TOKEN is required with --cloudflare" >&2; exit 1; }
  export CLOUDFLARE_TUNNEL_TOKEN="$tunnel_token"
  export ALLOWED_HOSTS="$public_domain,www.$public_domain,localhost,127.0.0.1"
  export CORS_ORIGINS="https://$public_domain,https://www.$public_domain"
  export FRONTEND_URL="https://$public_domain"
  export SESSION_COOKIE_SECURE="true"
  export PASSWORD_RESET_DEV_MODE="false"
fi

if [[ -n "$snapshot_path" ]]; then
  snapshot_path="$(cd "$snapshot_path" && pwd -P)"
  [[ -f "$snapshot_path/ai-energy-deployment-snapshot.json" ]] || { echo "Snapshot has no ai-energy-deployment-snapshot.json" >&2; exit 1; }
  export SNAPSHOT_ROOT="$snapshot_path"
fi
if [[ "$profile" == "full" ]]; then
  license_path="${GRAPHDB_LICENSE_PATH:-$(env_value GRAPHDB_LICENSE_PATH)}"
  [[ -n "$license_path" ]] || { echo "GRAPHDB_LICENSE_PATH is required for profile full" >&2; exit 1; }
  [[ "$license_path" = /* ]] || license_path="$project_root/$license_path"
  [[ -f "$license_path" ]] || { echo "GraphDB licence was not found: $license_path" >&2; exit 1; }
  export GRAPHDB_LICENSE_PATH="$license_path"
fi

command -v docker >/dev/null 2>&1 || { echo "Docker is required" >&2; exit 1; }
(( dry_run == 1 )) || docker compose version >/dev/null
compose_args=(docker compose --project-directory "$project_root" --file "$project_root/docker-compose.yml")
if [[ -f "$project_root/compose.local.yml" ]]; then
  compose_args+=(--file "$project_root/compose.local.yml")
fi
compose_args+=(--env-file "$env_file" --profile "$profile")
if (( local_ai == 1 )); then
  export AI_SU_LOCAL_ENABLED=true
  export AI_SU_LOCAL_URL=http://aisu-local:8010
  compose_args+=(--profile local-ai)
fi
(( live_data == 0 )) || compose_args+=(--profile live-data)
(( cloudflare == 0 )) || compose_args+=(--profile cloudflare)
running_app=""
if (( dry_run == 0 )); then
  running_app="$("${compose_args[@]}" ps --status running --quiet app 2>/dev/null | head -n 1)"
fi
port_available() {
  local port="$1"
  if (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; then
    exec 3>&- 3<&-
    echo "Host port $port is occupied. Change it in the environment file." >&2
    return 1
  fi
}
if (( dry_run == 0 )) && [[ -z "$running_app" ]]; then
  port_names=(AI_SU_PORT APP_DB_PORT DWH_DB_PORT)
  [[ "$profile" == "core" ]] || port_names+=(GRAPHDB_PORT QGIS_PORT)
  for name in "${port_names[@]}"; do
    value="$(runtime_value "$name")"
    case "$name" in
      AI_SU_PORT) default=8000 ;; APP_DB_PORT) default=5434 ;; DWH_DB_PORT) default=5433 ;;
      GRAPHDB_PORT) default=7201 ;; QGIS_PORT) default=8081 ;;
    esac
    port_available "${value:-$default}"
  done
fi
if (( pull_images == 1 && dry_run == 0 )); then "${compose_args[@]}" pull; fi
up_args=(up)
(( no_build == 1 )) || up_args+=(--build)
up_args+=(-d)
if (( dry_run == 1 )); then
  printf 'DryRun:'; printf ' %q' "${compose_args[@]}" "${up_args[@]}"; printf '\n'
  exit 0
fi
"${compose_args[@]}" "${up_args[@]}"

app_port="$(runtime_value AI_SU_PORT)"; app_port="${app_port:-8000}"
ready_url="http://127.0.0.1:$app_port/api/ready"
for _attempt in $(seq 1 90); do
  if curl --fail --silent --show-error --max-time 3 "$ready_url" >/dev/null 2>&1; then
    echo "AI-SU is ready: http://127.0.0.1:$app_port"
    (( cloudflare == 0 )) || echo "Cloudflare Tunnel target: https://$public_domain"
    exit 0
  fi
  sleep 2
done
"${compose_args[@]}" ps
"${compose_args[@]}" logs --tail 120 app app-migrate dwh-init
echo "AI-SU did not reach /api/ready within 180 seconds." >&2
exit 1
