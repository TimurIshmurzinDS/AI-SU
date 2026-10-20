#!/usr/bin/env bash
set -Eeuo pipefail

bundle_root="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
profile="full"
domain="aisu.space"
live_data=1
cloudflare=1
verify_bundle=1

usage() {
  cat <<'EOF'
AI-SU Linux deployment

Run as root on Ubuntu 22.04/24.04 from the extracted private bundle.
The default launch is equivalent to:
  ./start.sh --profile full --live-data --cloudflare --domain aisu.space

Usage: ./deploy-linux.sh [options]
  --profile core|full   Deployment profile (default: full)
  --domain HOST         Public Cloudflare hostname (default: aisu.space)
  --no-live-data        Do not start GFS/IFS/AIFS/ICON synchronization
  --no-cloudflare       Start without Cloudflare Tunnel
  --skip-verify         Skip the bundle checksum verification
  -h, --help            Show this help
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --profile) profile="${2:-}"; shift 2 ;;
    --domain) domain="${2:-}"; shift 2 ;;
    --no-live-data) live_data=0; shift ;;
    --no-cloudflare) cloudflare=0; shift ;;
    --skip-verify) verify_bundle=0; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done

[[ "$profile" == "core" || "$profile" == "full" ]] || { echo "Profile must be core or full." >&2; exit 2; }
[[ "$domain" =~ ^([A-Za-z0-9-]+\.)+[A-Za-z]{2,}$ ]] || { echo "Invalid public domain: $domain" >&2; exit 2; }
[[ -f "$bundle_root/start.sh" ]] || { echo "start.sh is missing from the private bundle." >&2; exit 1; }
[[ -f "$bundle_root/.env" ]] || { echo "Private .env is missing from the bundle." >&2; exit 1; }
if (( verify_bundle == 1 )); then
  [[ -f "$bundle_root/verify.py" ]] || { echo "verify.py is missing from the private bundle." >&2; exit 1; }
  [[ -f "$bundle_root/bundle-manifest.json" ]] || { echo "bundle-manifest.json is missing from the private bundle." >&2; exit 1; }
fi
[[ "$(uname -s)" == "Linux" ]] || { echo "This deployer requires Linux." >&2; exit 1; }
[[ "${EUID:-$(id -u)}" -eq 0 ]] || { echo "Run: sudo su, then ./deploy-linux.sh" >&2; exit 1; }
[[ -r /etc/os-release ]] || { echo "Cannot identify the Linux distribution." >&2; exit 1; }
. /etc/os-release
[[ "${ID:-}" == "ubuntu" ]] || { echo "Ubuntu 22.04/24.04 is required; found ${PRETTY_NAME:-unknown}." >&2; exit 1; }
[[ "${VERSION_ID:-}" == "22.04" || "${VERSION_ID:-}" == "24.04" ]] || {
  echo "Ubuntu 22.04/24.04 is required; found ${PRETTY_NAME:-unknown}." >&2
  exit 1
}

export DEBIAN_FRONTEND=noninteractive
if ! command -v docker >/dev/null 2>&1 || ! docker compose version >/dev/null 2>&1; then
  apt-get update
  apt-get install -y ca-certificates curl python3 docker.io
  if ! apt-get install -y docker-compose-v2; then
    apt-get install -y docker-compose-plugin
  fi
fi
systemctl enable --now docker
docker compose version >/dev/null

chmod 700 "$bundle_root/start.sh"
chmod 600 "$bundle_root/.env"

if (( verify_bundle == 1 )); then
  python3 "$bundle_root/verify.py" "$bundle_root"
fi

launch_args=(--profile "$profile")
(( live_data == 0 )) || launch_args+=(--live-data)
(( cloudflare == 0 )) || launch_args+=(--cloudflare --domain "$domain")
exec "$bundle_root/start.sh" "${launch_args[@]}"
