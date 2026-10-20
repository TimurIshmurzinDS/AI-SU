#!/usr/bin/env bash
set -Eeuo pipefail
project_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
env_file="${1:-$project_root/.env}"
[[ -f "$env_file" ]] || { echo "Environment file is missing: $env_file" >&2; exit 1; }
docker compose --project-directory "$project_root" --env-file "$env_file" down --remove-orphans
echo "AI-SU stopped. Named data volumes were preserved."
