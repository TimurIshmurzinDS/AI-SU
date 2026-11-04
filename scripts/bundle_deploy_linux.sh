#!/usr/bin/env bash
set -Eeuo pipefail

bundle_root="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
profile="full"
domain="aisu.space"
live_data=1
cloudflare=1
verify_bundle=1
admin_email=""
local_ai=1
local_demo=0

usage() {
  cat <<'EOF'
AI-SU Linux deployment

Run on Ubuntu 22.04/24.04/25.10 from the extracted private bundle. Root is only
needed to install/start Docker; an unprivileged user may run this when Docker
and Compose are already installed and accessible.
The default launch is equivalent to:
  ./start.sh --profile full --live-data --cloudflare --domain aisu.space

Usage: ./deploy-linux.sh [options]
  --profile core|full   Deployment profile (default: full)
  --domain HOST         Public Cloudflare hostname (default: aisu.space)
  --no-live-data        Do not start GFS/IFS/AIFS/ICON synchronization
  --no-cloudflare       Start without Cloudflare Tunnel
  --no-local-ai         Start the platform without requiring an NVIDIA GPU
  --local-demo          One-command local demo on http://localhost:8000
                        (disables Cloudflare and live forecast downloads)
  --skip-verify         Skip the bundle checksum verification
  --admin-email EMAIL   Initial administrator (default: configured platform admin)
  -h, --help            Show this help
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --profile) profile="${2:-}"; shift 2 ;;
    --domain) domain="${2:-}"; shift 2 ;;
    --no-live-data) live_data=0; shift ;;
    --no-cloudflare) cloudflare=0; shift ;;
    --no-local-ai) local_ai=0; shift ;;
    --local-demo) local_demo=1; shift ;;
    --skip-verify) verify_bundle=0; shift ;;
    --admin-email) admin_email="${2:-}"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done

if (( local_demo == 1 )); then
  cloudflare=0
  live_data=0
  export AI_SU_BIND_ADDRESS="127.0.0.1"
  export AI_SU_PORT="8000"
  export ALLOWED_HOSTS="localhost,127.0.0.1"
  export FRONTEND_URL="http://localhost:8000"
  export CORS_ORIGINS="http://localhost:8000"
  export SESSION_COOKIE_SECURE="false"
  export PASSWORD_RESET_DEV_MODE="true"
fi

[[ "$profile" == "core" || "$profile" == "full" ]] || { echo "Profile must be core or full." >&2; exit 2; }
[[ "$domain" =~ ^([A-Za-z0-9-]+\.)+[A-Za-z]{2,}$ ]] || { echo "Invalid public domain: $domain" >&2; exit 2; }
[[ -z "$admin_email" || "$admin_email" =~ ^[^[:space:]@]+@[^[:space:]@]+\.[^[:space:]@]+$ ]] || {
  echo "Invalid administrator email: $admin_email" >&2
  exit 2
}
[[ -f "$bundle_root/start.sh" ]] || { echo "start.sh is missing from the private bundle." >&2; exit 1; }
[[ -f "$bundle_root/.env" ]] || { echo "Private .env is missing from the bundle." >&2; exit 1; }
if (( verify_bundle == 1 )); then
  [[ -f "$bundle_root/verify.py" ]] || { echo "verify.py is missing from the private bundle." >&2; exit 1; }
  [[ -f "$bundle_root/bundle-manifest.json" ]] || { echo "bundle-manifest.json is missing from the private bundle." >&2; exit 1; }
fi
[[ "$(uname -s)" == "Linux" ]] || { echo "This deployer requires Linux." >&2; exit 1; }
[[ -r /etc/os-release ]] || { echo "Cannot identify the Linux distribution." >&2; exit 1; }
. /etc/os-release
[[ "${ID:-}" == "ubuntu" ]] || { echo "Ubuntu 22.04/24.04/25.10 is required; found ${PRETTY_NAME:-unknown}." >&2; exit 1; }
[[ "${VERSION_ID:-}" == "22.04" || "${VERSION_ID:-}" == "24.04" || "${VERSION_ID:-}" == "25.10" ]] || {
  echo "Ubuntu 22.04/24.04/25.10 is required; found ${PRETTY_NAME:-unknown}." >&2
  exit 1
}

export DEBIAN_FRONTEND=noninteractive
if [[ "${EUID:-$(id -u)}" -eq 0 ]]; then
  if ! command -v docker >/dev/null 2>&1 || ! docker compose version >/dev/null 2>&1; then
    apt-get update
    apt-get install -y ca-certificates curl python3 docker.io
    if ! apt-get install -y docker-compose-v2; then
      apt-get install -y docker-compose-plugin
    fi
  fi
  systemctl enable --now docker
else
  command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1 && docker info >/dev/null 2>&1 || {
    echo "Docker and Compose must already be installed and accessible to this user. Use sudo to install/start Docker, or add the user to the docker group and sign in again." >&2
    exit 1
  }
fi
docker compose version >/dev/null

ensure_nvidia_container_runtime() {
  (( local_ai == 1 )) || return 0
  [[ -f "$bundle_root/ai-su-local.docker.tar" ]] || return 0
  if ! command -v nvidia-smi >/dev/null 2>&1 || ! nvidia-smi >/dev/null 2>&1; then
    echo "NVIDIA driver is unavailable. Install the host NVIDIA driver, reboot if requested, and rerun this same command." >&2
    return 1
  fi
  if docker info --format '{{json .Runtimes}}' 2>/dev/null | grep -q '"nvidia"'; then
    return 0
  fi
  if [[ "${EUID:-$(id -u)}" -ne 0 ]]; then
    echo "NVIDIA Container Toolkit is not configured for Docker. Rerun deploy-linux.sh with sudo, or configure the runtime as root." >&2
    return 1
  fi
  if ! command -v nvidia-ctk >/dev/null 2>&1; then
    echo "Installing NVIDIA Container Toolkit from the official NVIDIA stable repository..."
    apt-get update
    apt-get install -y --no-install-recommends ca-certificates curl gnupg2
    curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey \
      | gpg --dearmor --yes -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg
    curl -fsSL https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list \
      | sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' \
      > /etc/apt/sources.list.d/nvidia-container-toolkit.list
    apt-get update
    apt-get install -y --no-install-recommends nvidia-container-toolkit
  fi
  nvidia-ctk runtime configure --runtime=docker
  systemctl restart docker
  docker info --format '{{json .Runtimes}}' 2>/dev/null | grep -q '"nvidia"' || {
    echo "NVIDIA Container Toolkit was installed but Docker still has no NVIDIA runtime. Inspect /etc/docker/daemon.json and rerun." >&2
    return 1
  }
}

chmod 700 "$bundle_root/start.sh"
chmod 600 "$bundle_root/.env"

if (( verify_bundle == 1 )); then
  python3 "$bundle_root/verify.py" "$bundle_root"
fi

ensure_nvidia_container_runtime

launch_args=(--profile "$profile")
(( live_data == 0 )) || launch_args+=(--live-data)
(( cloudflare == 0 )) || launch_args+=(--cloudflare --domain "$domain")
(( local_ai == 1 )) || launch_args+=(--no-local-ai)
"$bundle_root/start.sh" "${launch_args[@]}"

# The deployment snapshot deliberately excludes authentication data. Provision
# one local administrator after the fresh application database is ready, while
# keeping the generated password out of logs and shell arguments.
env_value() {
  awk -v key="$1" 'index($0,key "=")==1 {sub(/^[^=]*=/,""); sub(/\r$/,""); gsub(/^['"'"']|['"'"']$/,""); print; exit}' "$bundle_root/.env"
}
if [[ -z "$admin_email" ]]; then
  configured_admins="$(env_value PLATFORM_ADMIN_EMAILS)"
  admin_email="${configured_admins%%,*}"
  admin_email="${admin_email//[[:space:]]/}"
fi
[[ "$admin_email" =~ ^[^[:space:]@]+@[^[:space:]@]+\.[^[:space:]@]+$ ]] || admin_email="admin@$domain"

credentials_path="$bundle_root/initial-admin-credentials.txt"
if [[ -f "$credentials_path" ]]; then
  admin_email="$(awk -F= '$1=="email" {sub(/^[^=]*=/,""); print; exit}' "$credentials_path")"
  admin_password="$(awk -F= '$1=="password" {sub(/^[^=]*=/,""); print; exit}' "$credentials_path")"
  [[ -n "$admin_email" && ${#admin_password} -ge 12 ]] || {
    echo "Initial administrator credentials file is invalid: $credentials_path" >&2
    exit 1
  }
else
  admin_password="$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')"
  umask 077
  printf 'email=%s\npassword=%s\n' "$admin_email" "$admin_password" >"$credentials_path"
  chmod 600 "$credentials_path"
fi

export AI_SU_IMAGE="ai-su-app:local"
export SNAPSHOT_ROOT="$bundle_root/AI-Su-dataset/deployment_snapshot"
if [[ -d "$bundle_root/AI-Su-open-water-archive" ]]; then
  export OPEN_WATER_ARCHIVE_ROOT="$bundle_root/AI-Su-open-water-archive"
else
  export OPEN_WATER_ARCHIVE_ROOT="$bundle_root/runtime/AI-For-Energy/release/empty-open-water-archive"
fi
if [[ "$profile" == "full" ]]; then
  export GRAPHDB_LICENSE_PATH="$SNAPSHOT_ROOT/licenses/graphdb.license"
fi
export AI_ENERGY_INITIAL_ADMIN_PASSWORD="$admin_password"
compose_project="$bundle_root/runtime/AI-For-Energy"
compose_args=(docker compose --project-directory "$compose_project" --file "$compose_project/docker-compose.yml")
if [[ -f "$compose_project/compose.local.yml" ]]; then
  compose_args+=(--file "$compose_project/compose.local.yml")
fi
compose_args+=(--env-file "$bundle_root/.env" --profile "$profile")
"${compose_args[@]}" exec -T -e AI_ENERGY_INITIAL_ADMIN_PASSWORD app \
  python scripts/create_admin.py --email "$admin_email" --name "AI-SU Administrator" \
  --password-env AI_ENERGY_INITIAL_ADMIN_PASSWORD
unset AI_ENERGY_INITIAL_ADMIN_PASSWORD admin_password

echo "Initial administrator credentials: $credentials_path"
if (( cloudflare == 1 )); then
  echo "AI-SU deployment is ready: https://$domain"
else
  frontend_url="${FRONTEND_URL:-$(env_value FRONTEND_URL)}"
  echo "AI-SU deployment is ready: ${frontend_url:-http://localhost:8000}"
fi
