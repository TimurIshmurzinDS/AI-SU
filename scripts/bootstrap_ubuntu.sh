#!/usr/bin/env bash
set -Eeuo pipefail

project_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
dataset_repository="TimurIshmurzinDS/AI-Su-dataset"
bundle_directory="$project_root/.runtime/hf-dataset"
include_qgis=0
include_local_model=0
prompt_environment=0
production=0

usage() {
  cat <<'EOF'
Usage: ./scripts/bootstrap_ubuntu.sh [options]

Options:
  --dataset-repo OWNER/NAME  Private Hugging Face dataset repository
  --bundle-dir DIR           Local download destination
  --include-qgis             Install and start QGIS Server
  --include-local-model      Install and start the CUDA AI-Su Local service
  --production               Build and serve the frontend from FastAPI
  --prompt-env               Paste private .env text during installation
  -h, --help                 Show this help

HF_TOKEN must contain a Hugging Face read token. If it is not set, this script
asks for it without echoing. The token is kept in the process environment only.
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dataset-repo) dataset_repository="$2"; shift 2 ;;
    --bundle-dir) bundle_directory="$2"; shift 2 ;;
    --include-qgis) include_qgis=1; shift ;;
    --include-local-model) include_local_model=1; shift ;;
    --production) production=1; shift ;;
    --prompt-env) prompt_environment=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done

if [[ -z "${HF_TOKEN:-}" ]]; then
  read -r -s -p "Hugging Face read token for the private dataset: " HF_TOKEN
  echo
  export HF_TOKEN
fi
[[ -n "$HF_TOKEN" ]] || { echo "HF_TOKEN is required." >&2; exit 1; }

command -v python3 >/dev/null 2>&1 || { echo "python3 is required." >&2; exit 1; }
bootstrap_venv="$project_root/.install-cache/hf-bootstrap"
if [[ ! -x "$bootstrap_venv/bin/python" ]]; then
  mkdir -p "$(dirname "$bootstrap_venv")"
  python3 -m venv "$bootstrap_venv"
fi
"$bootstrap_venv/bin/python" -m pip install --disable-pip-version-check --quiet --upgrade huggingface_hub
mkdir -p "$bundle_directory"
"$bootstrap_venv/bin/python" - "$dataset_repository" "$bundle_directory" <<'PY'
import os
import sys
from huggingface_hub import snapshot_download

snapshot_download(
    repo_id=sys.argv[1],
    repo_type="dataset",
    revision="main",
    local_dir=sys.argv[2],
    token=os.environ["HF_TOKEN"],
)
PY

installer_arguments=(--bundle-dir "$bundle_directory")
(( include_qgis == 0 )) || installer_arguments+=(--include-qgis)
(( include_local_model == 0 )) || installer_arguments+=(--include-local-model)
(( production == 0 )) || installer_arguments+=(--production)
(( prompt_environment == 0 )) || installer_arguments+=(--prompt-env)
exec "$project_root/scripts/install_ubuntu.sh" "${installer_arguments[@]}"

