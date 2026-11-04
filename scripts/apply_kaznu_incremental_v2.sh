#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
  cat <<'EOF'
Usage: bash APPLY_UPDATE.sh PROJECT_ROOT [ENV_FILE]

Applies the AI-SU KazNU 2026-10-22 v2 code-only update, builds the app image,
runs the existing application migration, recreates only the app container and
checks readiness. PostgreSQL, GraphDB, Docker volumes, Nginx, DNS, TLS and
Cloudflare configuration are not changed.
EOF
}

[[ $# -ge 1 && $# -le 2 ]] || { usage >&2; exit 2; }

bundle_root="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
project_root="$(cd "$1" && pwd -P)"
env_file="${2:-}"

[[ -f "$bundle_root/SHA256SUMS" ]] || { echo "SHA256SUMS is missing from the update bundle." >&2; exit 1; }
[[ -f "$project_root/docker-compose.yml" && -f "$project_root/Dockerfile" ]] || {
  echo "PROJECT_ROOT is not an AI-SU source directory: $project_root" >&2
  exit 1
}

if [[ -z "$env_file" ]]; then
  for candidate in "$project_root/.env" "$project_root/../../.env"; do
    if [[ -f "$candidate" ]]; then
      env_file="$candidate"
      break
    fi
  done
fi
[[ -n "$env_file" && -f "$env_file" ]] || {
  echo "Existing .env was not found. Pass its absolute path as the second argument." >&2
  exit 1
}
env_file="$(cd "$(dirname "$env_file")" && pwd -P)/$(basename "$env_file")"

command -v sha256sum >/dev/null || { echo "sha256sum is required." >&2; exit 1; }
command -v docker >/dev/null || { echo "Docker is required." >&2; exit 1; }
docker compose version >/dev/null

(cd "$bundle_root" && sha256sum --check --strict SHA256SUMS)

timestamp="$(date -u +%Y%m%dT%H%M%SZ)"
backup_root="$project_root/.update-backups/kaznu-incremental-v2-$timestamp"
mkdir -p "$backup_root"

while read -r _hash relative_path; do
  [[ "$relative_path" == AI-For-Energy/* ]] || continue
  source_path="$bundle_root/$relative_path"
  project_relative="${relative_path#AI-For-Energy/}"
  destination="$project_root/$project_relative"
  if [[ -f "$destination" ]]; then
    mkdir -p "$backup_root/$(dirname "$project_relative")"
    cp -a "$destination" "$backup_root/$project_relative"
  fi
  mkdir -p "$(dirname "$destination")"
  cp -a "$source_path" "$destination"
done < "$bundle_root/SHA256SUMS"

compose=(docker compose --project-directory "$project_root" --file "$project_root/docker-compose.yml" --env-file "$env_file" --profile core)
"${compose[@]}" config --quiet
"${compose[@]}" build app
"${compose[@]}" run --rm app-migrate
"${compose[@]}" up -d --no-deps app

bind_address="$(awk -F= '/^AI_SU_BIND_ADDRESS=/{print $2}' "$env_file" | tail -n1 | tr -d '\r' || true)"
port="$(awk -F= '/^AI_SU_PORT=/{print $2}' "$env_file" | tail -n1 | tr -d '\r' || true)"
[[ -n "$bind_address" && "$bind_address" != "0.0.0.0" ]] || bind_address="127.0.0.1"
[[ -n "$port" ]] || port="8000"

ready_url="http://$bind_address:$port/api/ready"
for _ in $(seq 1 60); do
  if curl --fail --silent --show-error "$ready_url" >/dev/null; then
    echo "AI-SU v2 update is ready: $ready_url"
    echo "Backup of replaced files: $backup_root"
    exit 0
  fi
  sleep 3
done

echo "The app container did not become ready: $ready_url" >&2
"${compose[@]}" logs --tail 150 app >&2 || true
echo "Backup of replaced files: $backup_root" >&2
exit 1
