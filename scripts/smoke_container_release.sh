#!/usr/bin/env bash
set -Eeuo pipefail
project_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
env_file="${1:-$project_root/.env}"
project_name="ai-su-smoke-$(date +%s)-$$"
exec python3 "$project_root/tests/smoke/test_container_release.py" \
  --env-file "$env_file" --project-name "$project_name" --cleanup
