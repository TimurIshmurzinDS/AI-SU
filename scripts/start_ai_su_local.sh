#!/usr/bin/env bash
set -euo pipefail

project_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
python_bin="$project_root/.venv-qlora/bin/python"

if [[ ! -x "$python_bin" ]]; then
  python3 -m venv "$project_root/.venv-qlora"
fi
if [[ "${1:-}" == "--install" ]]; then
  "$python_bin" -m pip install -r "$project_root/requirements-local-model.txt"
fi

cd "$project_root"
exec "$python_bin" -m uvicorn backend.ai_su_local_api:app --host 127.0.0.1 --port 8010
