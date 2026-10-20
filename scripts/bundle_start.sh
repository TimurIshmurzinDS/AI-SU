#!/usr/bin/env bash
set -Eeuo pipefail

bundle_root="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
profile="core"
dry_run=0
live_data=0
cloudflare=0
public_domain="aisu.space"
while [[ $# -gt 0 ]]; do
  case "$1" in
    --profile) profile="${2:-}"; shift 2 ;;
    --live-data) live_data=1; shift ;;
    --cloudflare) cloudflare=1; shift ;;
    --domain) public_domain="${2:-}"; shift 2 ;;
    --dry-run) dry_run=1; shift ;;
    *) echo "Usage: ./start.sh [--profile core|full] [--live-data] [--cloudflare] [--domain HOST] [--dry-run]" >&2; exit 2 ;;
  esac
done
[[ "$profile" == "core" || "$profile" == "full" ]] || { echo "Profile must be core or full" >&2; exit 2; }

command -v docker >/dev/null 2>&1 || { echo "Docker Engine with Compose v2 is required." >&2; exit 1; }
docker compose version >/dev/null
image_archive="$bundle_root/ai-su-app.docker.tar"
source_archive="$bundle_root/AI-For-Energy-source.zip"
runtime_root="$bundle_root/runtime"
project_root="$runtime_root/AI-For-Energy"
env_file="$bundle_root/.env"
snapshot_path="$bundle_root/AI-Su-dataset/deployment_snapshot"

if ! docker image inspect ai-su-app:local >/dev/null 2>&1; then
  [[ -f "$image_archive" ]] || { echo "Bundled Docker image is missing: $image_archive" >&2; exit 1; }
  docker image load --input "$image_archive"
fi
if [[ ! -f "$project_root/docker-compose.yml" ]]; then
  [[ -f "$source_archive" ]] || { echo "Source archive is missing: $source_archive" >&2; exit 1; }
  mkdir -p "$runtime_root"
  docker run --rm --user "$(id -u):$(id -g)" --volume "$bundle_root:/bundle" \
    --entrypoint python ai-su-app:local -c \
    "import zipfile; zipfile.ZipFile('/bundle/AI-For-Energy-source.zip').extractall('/bundle/runtime')"
  chmod +x "$project_root"/scripts/*.sh
fi
[[ -f "$env_file" ]] || { echo "Private .env is missing." >&2; exit 1; }
[[ -f "$snapshot_path/ai-energy-deployment-snapshot.json" ]] || { echo "Deployment snapshot is missing." >&2; exit 1; }
export AI_SU_IMAGE="ai-su-app:local"
if [[ "$profile" == "full" ]]; then
  export GRAPHDB_LICENSE_PATH="$snapshot_path/licenses/graphdb.license"
  [[ -f "$GRAPHDB_LICENSE_PATH" ]] || { echo "Bundled GraphDB licence is missing." >&2; exit 1; }
fi

launch_args=(--profile "$profile" --env-file "$env_file" --snapshot "$snapshot_path" --no-build)
(( live_data == 0 )) || launch_args+=(--live-data)
(( cloudflare == 0 )) || launch_args+=(--cloudflare --domain "$public_domain")
(( dry_run == 0 )) || launch_args+=(--dry-run)
"$project_root/scripts/up.sh" "${launch_args[@]}"
