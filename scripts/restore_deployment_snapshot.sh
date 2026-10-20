#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
  cat <<'EOF'
Usage: restore_deployment_snapshot.sh SNAPSHOT_DIRECTORY [options]

Options:
  --dwh-container NAME       DWH container (default: hydro-data-platform-dwh)
  --graphdb-url URL          GraphDB base URL (default: http://127.0.0.1:7201)
  --graphdb-repository NAME  Repository ID (default: hydro-kg)
  --skip-graphdb             Restore and verify PostgreSQL only
EOF
}

[[ $# -ge 1 ]] || { usage >&2; exit 2; }
echo "WARNING: explicit restore replaces DWH contents and GraphDB statements; take a backup first." >&2
snapshot_directory="$1"
shift
dwh_container="hydro-data-platform-dwh"
graphdb_url="http://127.0.0.1:7201"
graphdb_repository="hydro-kg"
skip_graphdb=0
python_bin="${PYTHON_BIN:-python3}"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dwh-container) dwh_container="$2"; shift 2 ;;
    --graphdb-url) graphdb_url="$2"; shift 2 ;;
    --graphdb-repository) graphdb_repository="$2"; shift 2 ;;
    --skip-graphdb) skip_graphdb=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done

snapshot_directory="$(cd "$snapshot_directory" && pwd -P)"
manifest_path="$snapshot_directory/ai-energy-deployment-snapshot.json"
dump_path="$snapshot_directory/hydro_dwh.dump"
nquads_path="$snapshot_directory/hydro_kg.nq"
repository_config_path="$snapshot_directory/repository-config.ttl"

required=("$manifest_path" "$dump_path")
if [[ $skip_graphdb -eq 0 ]]; then
  required+=("$nquads_path" "$repository_config_path")
fi
for path in "${required[@]}"; do
  [[ -f "$path" ]] || { echo "Snapshot file is missing: $path" >&2; exit 1; }
done

"$python_bin" - "$snapshot_directory" "$skip_graphdb" <<'PY'
import hashlib
import json
import re
import sys
from pathlib import Path

root = Path(sys.argv[1])
skip_graphdb = sys.argv[2] == "1"
manifest = json.loads((root / "ai-energy-deployment-snapshot.json").read_text(encoding="utf-8"))
names = ["hydro_dwh.dump"]
if not skip_graphdb:
    names += ["hydro_kg.nq", "repository-config.ttl"]
for name in names:
    digest = hashlib.sha256()
    with (root / name).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    expected = manifest["files"][name]["sha256"]
    if digest.hexdigest() != expected:
        raise SystemExit(f"Checksum mismatch: {name}")
for table in manifest["dwh"]["table_row_counts"]:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", table):
        raise SystemExit(f"Unsafe table identifier in manifest: {table}")
print("Snapshot checksums: VERIFIED")
PY

echo "[1/4] Restoring DWH..."
container_dump_path="/tmp/ai-energy-hydro-dwh.dump"
MSYS_NO_PATHCONV=1 docker exec -i "$dwh_container" sh -c \
  "cat > '$container_dump_path'" <"$dump_path"
MSYS_NO_PATHCONV=1 docker exec "$dwh_container" pg_restore -U hydro -d hydro_dwh \
  --clean --if-exists --no-owner --no-acl "$container_dump_path"
MSYS_NO_PATHCONV=1 docker exec "$dwh_container" rm -f "$container_dump_path"

repository_endpoint="${graphdb_url%/}/repositories/$graphdb_repository"
if [[ $skip_graphdb -eq 0 ]]; then
  echo "[2/4] Checking GraphDB repository..."
  if ! curl --silent --show-error --fail "${graphdb_url%/}/rest/repositories" \
      | "$python_bin" -c 'import json,sys; rid=sys.argv[1]; data=json.load(sys.stdin); raise SystemExit(0 if any(x.get("id")==rid for x in data) else 1)' \
        "$graphdb_repository"; then
    curl --silent --show-error --fail -X POST "${graphdb_url%/}/rest/repositories" \
      -F "config=@$repository_config_path" >/dev/null
  fi

  echo "[3/4] Replacing GraphDB statements..."
  curl --silent --show-error --fail -X DELETE "$repository_endpoint/statements" >/dev/null
  curl --silent --show-error --fail -X POST "$repository_endpoint/statements" \
    -H "Content-Type: application/n-quads" --data-binary "@$nquads_path" >/dev/null
fi

echo "[4/4] Verifying counts..."
"$python_bin" - "$manifest_path" "$dwh_container" "$repository_endpoint" "$skip_graphdb" <<'PY'
import json
import subprocess
import sys
import urllib.parse
import urllib.request

manifest = json.load(open(sys.argv[1], encoding="utf-8"))
container, repository, skip_graphdb = sys.argv[2], sys.argv[3], sys.argv[4] == "1"
total = 0
for table, expected in manifest["dwh"]["table_row_counts"].items():
    result = subprocess.run(
        ["docker", "exec", container, "psql", "-U", "hydro", "-d", "hydro_dwh", "-At", "-c", f'SELECT COUNT(*) FROM public."{table}";'],
        check=True, capture_output=True, text=True,
    )
    actual = int(result.stdout.strip())
    if actual != int(expected):
        raise SystemExit(f"DWH count mismatch for {table}: expected {expected}, got {actual}")
    total += actual
if total != int(manifest["dwh"]["table_rows_sum"]):
    raise SystemExit(f"DWH total mismatch: expected {manifest['dwh']['table_rows_sum']}, got {total}")
if skip_graphdb:
    print(f"Restore completed: DWH rows={total}; GraphDB skipped")
    raise SystemExit(0)
query = urllib.parse.urlencode({"query": "SELECT (COUNT(*) AS ?count) WHERE { ?s ?p ?o }"})
request = urllib.request.Request(repository + "?" + query, headers={"Accept": "application/sparql-results+json"})
with urllib.request.urlopen(request, timeout=60) as response:
    triples = int(json.load(response)["results"]["bindings"][0]["count"]["value"])
expected = int(manifest["graphdb"]["total_triples"])
if triples != expected:
    raise SystemExit(f"GraphDB count mismatch: expected {expected}, got {triples}")
print(f"Restore completed: DWH rows={total}; GraphDB triples={triples}")
PY
