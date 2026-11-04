#!/usr/bin/env bash
set -Eeuo pipefail

project_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
bundle_directory="$(dirname "$project_root")"
graphdb_license_path=""
environment_file=""
prompt_environment=0
include_qgis=0
include_local_model=0
skip_docker_images=0
skip_dependencies=0
skip_start=0
production=0
container_only=0

usage() {
  cat <<'EOF'
Usage: ./scripts/install_ubuntu.sh [options]

Options:
  --bundle-dir DIR          Directory containing the private HF snapshot/bundles
  --graphdb-license FILE   Authorized GraphDB licence
  --env-file FILE          Private environment file (never copied to Git)
  --prompt-env             Paste private .env text; finish with __AI_ENERGY_ENV_END__
  --include-qgis           Build and start the QGIS publication layer
  --include-local-model    Install and start the CUDA AI-Su Local service
  --production             Build and serve the frontend from FastAPI
  --skip-docker-images     Do not load optional offline Docker image ZIPs
  --skip-dependencies      Reuse existing Python/Node dependencies
  --skip-start             Install and restore data without starting application processes
  --container-only         Delegate to the canonical one-command container launcher
  -h, --help               Show this help

Run as a normal sudo-capable user on Ubuntu 22.04/24.04. Docker services bind
to loopback. Put the extracted private HF dataset beside the source tree or
pass its directory with --bundle-dir.
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --bundle-dir) bundle_directory="$2"; shift 2 ;;
    --graphdb-license) graphdb_license_path="$2"; shift 2 ;;
    --env-file) environment_file="$2"; shift 2 ;;
    --prompt-env) prompt_environment=1; shift ;;
    --include-qgis) include_qgis=1; shift ;;
    --include-local-model) include_local_model=1; shift ;;
    --production) production=1; shift ;;
    --skip-docker-images) skip_docker_images=1; shift ;;
    --skip-dependencies) skip_dependencies=1; shift ;;
    --skip-start) skip_start=1; shift ;;
    --container-only) container_only=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done

bundle_directory="$(cd "$bundle_directory" && pwd -P)"
if (( container_only == 1 )); then
  container_env="$environment_file"
  if [[ -z "$container_env" ]]; then
    container_env="$project_root/.env"
    [[ -f "$container_env" ]] || container_env="$bundle_directory/.env"
  fi
  container_profile=core
  (( include_qgis == 0 )) || container_profile=full
  up_arguments=(--profile "$container_profile" --env-file "$container_env")
  snapshot_manifest="$(find "$bundle_directory" -type f -name ai-energy-deployment-snapshot.json -print -quit)"
  [[ -z "$snapshot_manifest" ]] || up_arguments+=(--snapshot "$(dirname "$snapshot_manifest")")
  exec "$project_root/scripts/up.sh" "${up_arguments[@]}"
fi
runtime_directory="$project_root/.runtime"
cache_directory="$project_root/.install-cache"
mkdir -p "$runtime_directory" "$cache_directory"

if [[ "$(uname -s)" != "Linux" ]] || [[ ! -r /etc/os-release ]]; then
  echo "This installer targets Ubuntu Linux." >&2
  exit 1
fi
. /etc/os-release
if [[ "${ID:-}" != "ubuntu" ]]; then
  echo "Unsupported distribution: ${PRETTY_NAME:-unknown}. Ubuntu 22.04/24.04 is required." >&2
  exit 1
fi

sudo -v
sudo apt-get update
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y \
  ca-certificates curl unzip jq openssl git build-essential \
  python3 python3-venv python3-dev libmagic1 libgl1 libglib2.0-0 \
  tesseract-ocr tesseract-ocr-kaz tesseract-ocr-rus tesseract-ocr-eng

if ! command -v docker >/dev/null 2>&1; then
  if ! sudo DEBIAN_FRONTEND=noninteractive apt-get install -y docker.io docker-compose-v2; then
    sudo DEBIAN_FRONTEND=noninteractive apt-get install -y docker.io docker-compose-plugin
  fi
  sudo systemctl enable --now docker
fi

docker_prefix=()
if ! docker info >/dev/null 2>&1; then
  sudo docker info >/dev/null
  docker_prefix=(sudo)
  docker_wrapper="$runtime_directory/bin/docker"
  mkdir -p "$(dirname "$docker_wrapper")"
  cat >"$docker_wrapper" <<'EOF'
#!/usr/bin/env sh
exec sudo /usr/bin/docker "$@"
EOF
  chmod 700 "$docker_wrapper"
  export PATH="$runtime_directory/bin:$PATH"
fi
"${docker_prefix[@]}" docker compose version >/dev/null

node_major=0
if command -v node >/dev/null 2>&1; then
  node_major="$(node --version | sed -E 's/^v([0-9]+).*/\1/')"
fi
if (( node_major < 20 )); then
  setup_script="$cache_directory/nodesource_setup_22.x.sh"
  curl --fail --show-error --location https://deb.nodesource.com/setup_22.x -o "$setup_script"
  sudo bash "$setup_script"
  sudo DEBIAN_FRONTEND=noninteractive apt-get install -y nodejs
fi
command -v npm >/dev/null 2>&1 || { echo "npm is unavailable" >&2; exit 1; }

set_env_if_empty() {
  local path="$1" name="$2" value="$3"
  python3 - "$path" "$name" "$value" <<'PY'
from pathlib import Path
import sys
path, name, value = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
lines = path.read_text(encoding="utf-8").splitlines()
found = False
for index, line in enumerate(lines):
    if line.startswith(name + "="):
        found = True
        if not line.split("=", 1)[1].strip():
            lines[index] = name + "=" + value
        break
if not found:
    lines.append(name + "=" + value)
path.write_text("\n".join(lines) + "\n", encoding="utf-8")
PY
}

set_env_value() {
  local path="$1" name="$2" value="$3"
  python3 - "$path" "$name" "$value" <<'PY'
from pathlib import Path
import sys
path, name, value = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
lines = path.read_text(encoding="utf-8").splitlines()
for index, line in enumerate(lines):
    if line.startswith(name + "="):
        lines[index] = name + "=" + value
        break
else:
    lines.append(name + "=" + value)
path.write_text("\n".join(lines) + "\n", encoding="utf-8")
PY
}

new_secret() {
  openssl rand -base64 "$1" | tr '+/' '-_' | tr -d '=\n'
}

env_path="$project_root/.env"
if [[ ! -f "$env_path" ]]; then
  if [[ -n "$environment_file" ]]; then
    cp "$(realpath "$environment_file")" "$env_path"
  elif (( prompt_environment == 1 )); then
    echo "Paste the complete .env content below."
    echo "Finish with a line containing only: __AI_ENERGY_ENV_END__"
    umask 077
    : > "$env_path"
    env_terminated=0
    while IFS= read -r env_line; do
      if [[ "$env_line" == "__AI_ENERGY_ENV_END__" ]]; then
        env_terminated=1
        break
      fi
      printf '%s\n' "$env_line" >> "$env_path"
    done
    if (( env_terminated == 0 )); then
      rm -f "$env_path"
      echo "Environment input ended before __AI_ENERGY_ENV_END__." >&2
      exit 1
    fi
  elif [[ -f "$bundle_directory/.env" ]]; then
    cp "$bundle_directory/.env" "$env_path"
  else
    cp "$project_root/.env.example" "$env_path"
  fi
fi
chmod 600 "$env_path"
set_env_if_empty "$env_path" JWT_SECRET_KEY "$(new_secret 48)"
set_env_if_empty "$env_path" CREDENTIAL_ENCRYPTION_KEY "$(new_secret 32)"
set_env_if_empty "$env_path" APP_DB_PASSWORD "$(new_secret 32)"
set_env_if_empty "$env_path" DWH_DB_PASSWORD "$(new_secret 32)"
if (( include_local_model == 1 )); then
  set_env_value "$env_path" AI_SU_LOCAL_ENABLED true
fi
if (( production == 1 )); then
  set_env_value "$env_path" APP_ENV production
  set_env_if_empty "$env_path" REGISTRATION_ENABLED true
  set_env_value "$env_path" SESSION_COOKIE_SECURE true
fi

parser_root="$project_root/AI-For-Energy-parser"
cp "$env_path" "$parser_root/.env"
chmod 600 "$parser_root/.env"

license_target="$parser_root/secrets/graphdb.license"
if [[ ! -f "$license_target" ]]; then
  candidates=()
  [[ -n "$graphdb_license_path" ]] && candidates+=("$graphdb_license_path")
  candidates+=("$bundle_directory/graphdb.license" "$bundle_directory/KAZNU_GRAPHDB_FREE_v11.3.license")
  bundled_license="$(find "$bundle_directory" -type f -name graphdb.license -print -quit)"
  [[ -z "$bundled_license" ]] || candidates+=("$bundled_license")
  for candidate in "${candidates[@]}"; do
    if [[ -f "$candidate" ]]; then
      mkdir -p "$(dirname "$license_target")"
      cp "$candidate" "$license_target"
      chmod 600 "$license_target"
      break
    fi
  done
fi

snapshot_manifest="$(find "$bundle_directory" -type f -name ai-energy-deployment-snapshot.json -print -quit)"
if [[ -z "$snapshot_manifest" ]]; then
  echo "Deployment snapshot was not found under $bundle_directory" >&2
  exit 1
fi
snapshot_directory="$(dirname "$snapshot_manifest")"

if [[ -d "$snapshot_directory/ocr/tessdata" ]]; then
  mkdir -p "$parser_root/tessdata"
  cp -a "$snapshot_directory/ocr/tessdata/." "$parser_root/tessdata/"
fi
if [[ -d "$snapshot_directory/gis/mapshape" ]]; then
  mkdir -p "$project_root/mapshape"
  cp -a "$snapshot_directory/gis/mapshape/." "$project_root/mapshape/"
fi
if [[ -d "$snapshot_directory/runtime" ]]; then
  cp -a "$snapshot_directory/runtime/." "$project_root/"
fi

frontend_env="$project_root/frontend/.env.local"
if (( production == 1 )); then
  printf '%s\n' 'VITE_API_URL=' >"$frontend_env"
else
  printf '%s\n' 'VITE_API_URL=http://127.0.0.1:8000' >"$frontend_env"
fi
chmod 600 "$frontend_env"

if (( skip_dependencies == 0 )); then
  if [[ ! -x "$project_root/.venv/bin/python" ]]; then
    python3 -m venv "$project_root/.venv"
  fi
  "$project_root/.venv/bin/python" -m pip install --upgrade pip
  "$project_root/.venv/bin/python" -m pip install -r "$project_root/requirements-all.txt"
  if (( include_local_model == 1 )); then
    command -v nvidia-smi >/dev/null 2>&1 || { echo "nvidia-smi is required for AI-Su Local" >&2; exit 1; }
    if [[ ! -x "$project_root/.venv-qlora/bin/python" ]]; then
      python3 -m venv "$project_root/.venv-qlora"
    fi
    "$project_root/.venv-qlora/bin/python" -m pip install --upgrade pip
    "$project_root/.venv-qlora/bin/python" -m pip install -r "$project_root/requirements-local-model.txt"
  fi
  if [[ -f "$project_root/frontend/package-lock.json" ]]; then
    (cd "$project_root/frontend" && npm ci)
  else
    (cd "$project_root/frontend" && npm install)
  fi
  if (( production == 1 )); then
    (cd "$project_root/frontend" && npm run build)
  fi
fi
if (( production == 1 )) && [[ ! -f "$project_root/frontend/dist/index.html" ]]; then
  echo "Production frontend build is missing. Run without --skip-dependencies first." >&2
  exit 1
fi

if (( skip_docker_images == 0 )); then
  for zip_name in AI-For-Energy-docker-core-images.zip AI-For-Energy-docker-qgis-image.zip; do
    [[ "$zip_name" == *qgis* && $include_qgis -eq 0 ]] && continue
    zip_path="$bundle_directory/$zip_name"
    [[ -f "$zip_path" ]] || continue
    target="$cache_directory/${zip_name%.zip}"
    mkdir -p "$target"
    unzip -o "$zip_path" -d "$target" >/dev/null
    while IFS= read -r -d '' image_tar; do
      docker load --input "$image_tar"
    done < <(find "$target" -type f -name '*.tar' -print0)
  done
fi

docker volume inspect ai_energy_postgres_data >/dev/null 2>&1 || docker volume create ai_energy_postgres_data >/dev/null
docker network inspect ai-energy-gis >/dev/null 2>&1 || docker network create ai-energy-gis >/dev/null
docker compose --env-file "$env_path" -f "$project_root/docker-compose.yml" -p ai-energy-app up -d
docker compose --env-file "$env_path" -f "$parser_root/docker-compose.dwh.yml" -p ai-energy-dwh up -d

for attempt in $(seq 1 90); do
  if docker exec ai-energy-postgres pg_isready -U ai_energy -d ai_energy >/dev/null 2>&1; then break; fi
  [[ $attempt -lt 90 ]] || { echo "Application database did not become ready" >&2; exit 1; }
  sleep 2
done

graphdb_started=0
if [[ -f "$license_target" ]]; then
  docker compose --env-file "$env_path" -f "$parser_root/docker-compose.graphdb.yml" -p ai-energy-graphdb up -d
  graphdb_started=1
else
  echo "GraphDB licence is missing; exact KG/QGIS deployment cannot be completed." >&2
fi

for attempt in $(seq 1 90); do
  if docker exec hydro-data-platform-dwh pg_isready -U hydro -d hydro_dwh >/dev/null 2>&1; then break; fi
  [[ $attempt -lt 90 ]] || { echo "DWH did not become ready" >&2; exit 1; }
  sleep 2
done
if (( graphdb_started == 1 )); then
  for attempt in $(seq 1 120); do
    if curl --silent --fail http://127.0.0.1:7201/rest/repositories >/dev/null; then break; fi
    [[ $attempt -lt 120 ]] || { echo "GraphDB did not become ready" >&2; exit 1; }
    sleep 2
  done
  "$project_root/scripts/restore_deployment_snapshot.sh" "$snapshot_directory"
else
  "$project_root/scripts/restore_deployment_snapshot.sh" "$snapshot_directory" --skip-graphdb
fi

if (( include_qgis == 1 )); then
  if [[ -d "$snapshot_directory/gis/qgis-data" ]]; then
    mkdir -p "$project_root/qgis/data/generated" "$project_root/qgis/projects"
    cp -a "$snapshot_directory/gis/qgis-data/." "$project_root/qgis/data/generated/"
    [[ ! -f "$snapshot_directory/gis/energy_kz.qgz" ]] || cp "$snapshot_directory/gis/energy_kz.qgz" "$project_root/qgis/projects/energy_kz.qgz"
  fi
  if [[ ! -f "$project_root/qgis/projects/energy_kz.qgz" ]]; then
    "$project_root/scripts/build_qgis_project.sh"
  fi
  docker compose --env-file "$env_path" -f "$project_root/docker-compose.qgis.yml" -p ai-energy-qgis up -d
fi

if (( skip_start == 0 )); then
  stop_managed_process() {
    local pid_file="$1"
    [[ -f "$pid_file" ]] || return 0
    local managed_pid
    managed_pid="$(cat "$pid_file")"
    if [[ "$managed_pid" =~ ^[0-9]+$ ]] && kill -0 "$managed_pid" 2>/dev/null; then
      kill "$managed_pid"
      for _ in $(seq 1 20); do kill -0 "$managed_pid" 2>/dev/null || break; sleep 0.5; done
      kill -9 "$managed_pid" 2>/dev/null || true
    fi
    rm -f "$pid_file"
  }
  stop_managed_process "$runtime_directory/backend.pid"
  stop_managed_process "$runtime_directory/frontend.pid"
  if (( include_local_model == 1 )); then
    stop_managed_process "$runtime_directory/ai-su-local.pid"
    [[ -x "$project_root/.venv-qlora/bin/python" ]] || { echo "AI-Su Local environment is missing" >&2; exit 1; }
    nohup "$project_root/.venv-qlora/bin/python" -m uvicorn backend.ai_su_local_api:app \
      --host 127.0.0.1 --port 8010 \
      >"$runtime_directory/ai-su-local.stdout.log" 2>"$runtime_directory/ai-su-local.stderr.log" &
    echo $! >"$runtime_directory/ai-su-local.pid"
    sleep 2
    kill -0 "$(cat "$runtime_directory/ai-su-local.pid")" 2>/dev/null || { echo "AI-Su Local failed to start" >&2; exit 1; }
  fi
  "$project_root/.venv/bin/python" -m backend.database.migrate --wait-seconds 60
  nohup "$project_root/.venv/bin/python" -m uvicorn backend.api:app \
    --host 127.0.0.1 --port 8000 \
    >"$runtime_directory/backend.stdout.log" 2>"$runtime_directory/backend.stderr.log" &
  echo $! >"$runtime_directory/backend.pid"
  sleep 2
  kill -0 "$(cat "$runtime_directory/backend.pid")" 2>/dev/null || { echo "Backend failed to start; check whether port 8000 is occupied" >&2; exit 1; }
  if (( production == 0 )); then
    (cd "$project_root/frontend" && nohup npm run dev -- --host 127.0.0.1 \
      >"$runtime_directory/frontend.stdout.log" 2>"$runtime_directory/frontend.stderr.log" & echo $! >"$runtime_directory/frontend.pid")
  fi
  for attempt in $(seq 1 60); do
    if curl --silent --fail http://127.0.0.1:8000/api/ready >/dev/null; then break; fi
    [[ $attempt -lt 60 ]] || { echo "Backend readiness check failed" >&2; exit 1; }
    sleep 2
  done
  "$project_root/.venv/bin/python" "$project_root/scripts/publish_application_snapshot.py" >/dev/null
  if (( include_local_model == 1 )); then
    for attempt in $(seq 1 90); do
      if curl --silent --fail http://127.0.0.1:8010/health >/dev/null; then break; fi
      [[ $attempt -lt 90 ]] || { echo "AI-Su Local readiness check failed" >&2; exit 1; }
      sleep 2
    done
    "$project_root/.venv/bin/python" "$project_root/scripts/smoke_ai_su_local.py"
  fi
  if (( production == 1 )); then
    curl --silent --fail http://127.0.0.1:8000/ >/dev/null || { echo "Production frontend readiness check failed" >&2; exit 1; }
  else
    for attempt in $(seq 1 60); do
      if curl --silent --fail http://127.0.0.1:5173 >/dev/null; then break; fi
      [[ $attempt -lt 60 ]] || { echo "Frontend readiness check failed" >&2; exit 1; }
      sleep 2
    done
  fi
fi

admin_email="admin@ai-energy.local"
admin_password="$(new_secret 24)"
AI_ENERGY_INITIAL_ADMIN_PASSWORD="$admin_password" \
  "$project_root/.venv/bin/python" "$project_root/scripts/create_admin.py" \
  --email "$admin_email" --password-env AI_ENERGY_INITIAL_ADMIN_PASSWORD \
  --reset-existing-password
credentials_path="$runtime_directory/initial_admin.txt"
printf 'email=%s\npassword=%s\n' "$admin_email" "$admin_password" >"$credentials_path"
chmod 600 "$credentials_path"

echo
echo "AI-For-Energy Ubuntu installation completed."
if (( production == 1 )); then
  echo "Frontend: http://127.0.0.1:8000"
else
  echo "Frontend: http://127.0.0.1:5173"
fi
if (( production == 1 )); then
  echo "Backend:  http://127.0.0.1:8000/api/ready"
else
  echo "Backend:  http://127.0.0.1:8000/docs"
fi
echo "DWH:      127.0.0.1:5433"
echo "App DB:   127.0.0.1:5434"
(( graphdb_started == 0 )) || echo "GraphDB:  http://127.0.0.1:7201"
(( include_qgis == 0 )) || echo "QGIS:     http://127.0.0.1:8081/qgis-server/"
(( include_local_model == 0 )) || echo "AI-Su:    http://127.0.0.1:8010/health (CUDA inference verified)"
echo "Initial admin credentials: $credentials_path (mode 600)"
echo "Runtime logs: $runtime_directory"
