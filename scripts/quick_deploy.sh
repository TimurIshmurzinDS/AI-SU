#!/usr/bin/env bash
# One-command AI-SU deployment for Linux / macOS:
#   curl -fsSL https://raw.githubusercontent.com/TimurIshmurzinDS/AI-SU/main/scripts/quick_deploy.sh | bash
# Or inside a cloned repo:
#   ./scripts/quick_deploy.sh [--profile core|full] [--local-ai] [--build]
set -Eeuo pipefail

REPO_URL="${AI_SU_REPO_URL:-https://github.com/TimurIshmurzinDS/AI-SU.git}"
TARGET_DIR="${AI_SU_DIR:-AI-SU}"
PROFILE="core"
USE_BUILD=0
LOCAL_AI=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --profile) PROFILE="$2"; shift 2 ;;
    --build) USE_BUILD=1; shift ;;
    --local-ai) LOCAL_AI=1; shift ;;
    --dir) TARGET_DIR="$2"; shift 2 ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
done

for cmd in git docker python3; do
  command -v "$cmd" >/dev/null 2>&1 || { echo "ERROR: '$cmd' is required." >&2; exit 1; }
done
docker compose version >/dev/null 2>&1 || { echo "ERROR: Docker Compose v2 is required." >&2; exit 1; }

if [[ -f "./docker-compose.yml" && -f "./scripts/download_hf_dataset.py" ]]; then
  PROJECT_ROOT="$(pwd -P)"
else
  if [[ ! -d "$TARGET_DIR/.git" ]]; then
    echo "[1/4] Cloning $REPO_URL -> $TARGET_DIR ..."
    git clone "$REPO_URL" "$TARGET_DIR"
  fi
  cd "$TARGET_DIR"
  PROJECT_ROOT="$(pwd -P)"
fi

echo "[2/4] Downloading AI-SU dataset, DWH/GraphDB snapshot, ML models & container from Hugging Face..."
python3 -m venv .venv-deploy >/dev/null 2>&1 || true
if [[ -x ".venv-deploy/bin/pip" ]]; then
  .venv-deploy/bin/pip install -q --upgrade huggingface_hub
  DL_PY=".venv-deploy/bin/python"
else
  python3 -m pip install -q --user huggingface_hub
  DL_PY="python3"
fi

if (( USE_BUILD == 1 )); then
  "$DL_PY" scripts/download_hf_dataset.py --dest ./dataset
else
  "$DL_PY" scripts/download_hf_dataset.py --dest ./dataset --load-containers
fi

if [[ ! -f ".env" ]]; then
  echo "[3/4] Generating secure local .env from .env.container.example..."
  "$DL_PY" - <<'PY'
import base64, secrets
from pathlib import Path

template = Path(".env.container.example").read_text(encoding="utf-8")
replacements = {
    "CHANGE_ME_APP_DB": secrets.token_urlsafe(24),
    "CHANGE_ME_DWH_DB": secrets.token_urlsafe(24),
    "CHANGE_ME_64_RANDOM_CHARS": secrets.token_hex(32),
    "CHANGE_ME_FERNET_KEY": base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii"),
}
for old, new in replacements.items():
    template = template.replace(old, new)
Path(".env").write_text(template, encoding="utf-8")
PY
  chmod 600 .env
else
  echo "[3/4] Existing .env preserved."
fi

echo "[4/4] Starting AI-SU stack (profile: $PROFILE)..."
chmod +x scripts/*.sh
UP_ARGS=(--profile "$PROFILE")
(( USE_BUILD == 1 )) || UP_ARGS+=(--no-build)
(( LOCAL_AI == 0 )) || UP_ARGS+=(--local-ai)
./scripts/up.sh "${UP_ARGS[@]}"

echo ""
echo "AI-SU is live at http://127.0.0.1:8000"
echo "Open http://127.0.0.1:8000/register to create the initial administrator account."
